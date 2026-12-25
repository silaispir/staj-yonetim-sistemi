"""Staj süreci iş akışı (durum makinesi).

    Başvuru ──YZ ön kontrol──► [Ön kontrolde eksik] ──düzelt/itiraz──┐
       │                                                            ▼
       └──────────────────────────────────────────────► [Komisyon incelemesinde]
                                                          │            │
                                              [Düzeltme istendi]   [Onaylandı]
                                                                       │ (toplu Excel + e-posta)
                                                             [Staj bürosuna gönderildi]
                                                                       │ (onaylı belge yüklenir)
                                                               [Staj devam ediyor]
                                                                       │ (defter yüklenir + YZ özeti)
                                       [Defterde düzeltme] ◄──► [Defter incelemede]
                                                                       │
                                                               [Staj onaylandı]
                                                                       │ ("Aktar")
                                                [Tamamlandı — danışman not girişi bekleniyor]
"""
from __future__ import annotations

from datetime import date

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AppStatus, Application, Batch, Document, DocKind, StatusEvent, User, utcnow
from app.services import export, notifications, record_sheet, settings_store, storage
from app.services.ai.base import AIProvider
from app.services.document_checks import run_checks
from app.services.document_reader import page_count
from app.services.logbook import summarize_logbook

S = AppStatus

TRANSITIONS: dict[AppStatus | None, set[AppStatus]] = {
    None: {S.YZ_DUZELTME, S.INCELEMEDE},
    S.YZ_DUZELTME: {S.YZ_DUZELTME, S.INCELEMEDE, S.IPTAL},
    S.INCELEMEDE: {S.ONAYLANDI, S.DUZELTME_ISTENDI, S.IPTAL},
    S.DUZELTME_ISTENDI: {S.INCELEMEDE, S.YZ_DUZELTME, S.IPTAL},
    S.ONAYLANDI: {S.STAJ_BUROSUNDA, S.DUZELTME_ISTENDI},
    S.STAJ_BUROSUNDA: {S.STAJDA},
    S.STAJDA: {S.DEFTER_INCELEMEDE},
    S.DEFTER_INCELEMEDE: {S.DEFTER_INCELEMEDE, S.DEFTER_DUZELTME, S.STAJ_ONAYLANDI},
    S.DEFTER_DUZELTME: {S.DEFTER_INCELEMEDE},
    S.STAJ_ONAYLANDI: {S.AKTARILDI},
    S.AKTARILDI: set(),
    S.IPTAL: set(),
}

STUDENT_MESSAGES: dict[AppStatus, tuple[str, str]] = {
    S.YZ_DUZELTME: ("Staj evraklarınızda eksiklikler tespit edildi",
                    "Ön kontrolde staj evraklarınızda eksiklikler tespit edilmiştir. Ayrıntıları inceleyip başvuru "
                    "evrağınızı tekrar yükleyiniz. Hatalı tespit olduğunu düşünüyorsanız gerekçenizle komisyona iletebilirsiniz."),
    S.INCELEMEDE: ("Başvurunuz komisyon incelemesinde", "Staj başvurunuz alınmış olup staj komisyonu incelemesindedir."),
    S.DUZELTME_ISTENDI: ("Staj evraklarınızda düzeltme istendi",
                         "Staj evraklarınızda eksiklikler tespit edilmiştir, lütfen staj başvuru evrağını tekrar yükleyiniz."),
    S.ONAYLANDI: ("Staj evraklarınız onaylandı", "Staj evraklarınız doğru olarak onaylanmıştır. Sigorta girişiniz için "
                  "bilgileriniz staj bürosuna iletilecektir."),
    S.STAJ_BUROSUNDA: ("Bilgileriniz staj bürosuna gönderildi",
                       "Sigorta girişiniz için bilgileriniz fakülte staj bürosuna gönderilmiştir. Staja başlamadan önce "
                       "e-Devlet üzerinden SGK işe giriş bildirgenizi kontrol ediniz."),
    S.STAJDA: ("Onaylı staj kabul belgeniz hazır",
               "Staj kabulünüze dair onaylı belge sisteme yüklenmiştir. İndirip işyerinize gösterebilirsiniz. İyi stajlar!"),
    S.DEFTER_INCELEMEDE: ("Staj defteriniz alındı", "Staj defteriniz sisteme yüklenmiş ve komisyon incelemesine alınmıştır."),
    S.DEFTER_DUZELTME: ("Staj defterinizde düzeltme istendi",
                        "Staj defterinizin bazı sayfaları kabul edilmemiştir. Ayrıntıları inceleyip düzeltilmiş defteri yeniden yükleyiniz."),
    S.STAJ_ONAYLANDI: ("Stajınız onaylandı", "Stajınız staj komisyonu tarafından onaylanmıştır."),
    S.AKTARILDI: ("Staj süreciniz tamamlandı",
                  "Staj süreciniz staj komisyonu tarafından tamamlanmıştır. Danışmanınızın not girişi beklenmektedir."),
    S.IPTAL: ("Başvurunuz iptal edildi", "Staj başvurunuz iptal edilmiştir."),
}


class WorkflowError(ValueError):
    pass


def transition(db: Session, app: Application, to: AppStatus, actor: User | None, note: str | None = None, notify: bool = True) -> None:
    allowed = TRANSITIONS.get(app.status if app.id else None, set())
    if to not in allowed:
        cur = app.status.label if app.status else "yeni"
        raise WorkflowError(f"'{cur}' durumundan '{to.label}' durumuna geçilemez.")
    db.add(StatusEvent(application=app, from_status=app.status if app.id else None, to_status=to, note=note,
                       actor_id=actor.id if actor else None))
    app.status = to
    if notify and to in STUDENT_MESSAGES:
        title, body = STUDENT_MESSAGES[to]
        if note:
            body += f"\n\nKomisyon notu: {note}"
        notifications.notify(db, app.student, title, body, link=f"/basvurularim/{app.id}" if app.id else "/basvurularim")


def _add_document(db: Session, app: Application, kind: DocKind, data: bytes, filename: str, user: User,
                  allowed: tuple[str, ...] = ("pdf",)) -> Document:
    ext, mime = storage.validate(data, filename, allowed)
    stored, digest = storage.save(data, ext)
    for old in app.documents:
        if old.kind == kind and old.is_active:
            old.is_active = False  # eski sürüm silinmez, geçmişte kalır
    doc = Document(application=app, kind=kind, original_name=filename[:300], stored_name=stored, mime=mime,
                   size=len(data), sha256=digest, page_count=page_count(data) if ext == "pdf" else None,
                   uploaded_by_id=user.id, is_active=True)
    db.add(doc)  # application=app ilişkisi belgeyi app.documents listesine de ekler
    return doc


def _form_snapshot(app: Application) -> dict:
    return {
        "full_name": app.student.full_name, "student_no": app.student.student_no, "tc_no": app.tc_no,
        "company_name": app.company_name, "start_date": app.start_date, "end_date": app.end_date,
        "saturday_included": app.saturday_included, "paid": app.paid,
        "workdays": app.workdays, "supervisor_name": app.supervisor_name,
    }


def run_precheck(app: Application, provider: AIProvider, submitted_on: date | None = None) -> dict:
    form_doc = app.active_doc(DocKind.BASVURU_FORMU)
    ek2 = app.active_doc(DocKind.EK2_UCRET)
    excel = app.active_doc(DocKind.BILGI_EXCEL)
    report = run_checks(
        _form_snapshot(app), storage.read(form_doc.stored_name),
        ek2_bytes=storage.read(ek2.stored_name) if ek2 else None,
        excel_bytes=storage.read(excel.stored_name) if excel else None,
        submitted_on=submitted_on or (app.created_at.date() if app.created_at else date.today()),
        provider=provider,
    )
    app.ai_report = report
    return report


def submit_application(db: Session, student: User, data: dict, files: dict[DocKind, tuple[bytes, str]],
                       provider: AIProvider) -> Application:
    app = Application(student=student, **data)
    db.add(app)
    for kind, (content, name) in files.items():
        _add_document(db, app, kind, content, name, student, ("xlsx",) if kind == DocKind.BILGI_EXCEL else ("pdf",))
    db.flush()
    report = run_precheck(app, provider, submitted_on=date.today())
    target = S.YZ_DUZELTME if report["decision"] == "duzeltme" else S.INCELEMEDE
    db.add(StatusEvent(application=app, from_status=None, to_status=target, note="Ön kontrol tamamlandı", actor_id=student.id))
    app.status = target
    title, body = STUDENT_MESSAGES[target]
    notifications.notify(db, student, title, body, link=f"/basvurularim/{app.id}")
    db.commit()
    return app


def resubmit(db: Session, app: Application, student: User, files: dict[DocKind, tuple[bytes, str]], provider: AIProvider) -> Application:
    if app.status not in (S.YZ_DUZELTME, S.DUZELTME_ISTENDI):
        raise WorkflowError("Bu aşamada evrak yeniden yüklenemez.")
    for kind, (content, name) in files.items():
        _add_document(db, app, kind, content, name, student, ("xlsx",) if kind == DocKind.BILGI_EXCEL else ("pdf",))
    db.flush()
    report = run_precheck(app, provider, submitted_on=date.today())
    app.student_objection = None
    transition(db, app, S.YZ_DUZELTME if report["decision"] == "duzeltme" else S.INCELEMEDE, student, "Evrak yeniden yüklendi")
    db.commit()
    return app


def object_to_precheck(db: Session, app: Application, student: User, reason: str) -> None:
    """Öğrenci 'İmzam tam, sistem göremiyor' diyorsa başvuru yine de komisyona gider."""
    if app.status != S.YZ_DUZELTME:
        raise WorkflowError("Yalnızca ön kontrolde eksik bulunan başvurulara itiraz edilebilir.")
    app.student_objection = reason.strip()[:2000]
    transition(db, app, S.INCELEMEDE, student, f"Öğrenci itirazı: {app.student_objection}")
    db.commit()


def commission_decide(db: Session, app: Application, staff: User, approve: bool, note: str | None) -> None:
    app.commission_note = note
    if approve:
        app.approved_at = utcnow()
        transition(db, app, S.ONAYLANDI, staff, note)
    else:
        if not note:
            raise WorkflowError("Düzeltme isterken öğrenciye bir açıklama yazmalısınız.")
        transition(db, app, S.DUZELTME_ISTENDI, staff, note)
    db.commit()


def send_to_staj_burosu(db: Session, apps: list[Application], staff: User) -> Batch:
    if not apps:
        raise WorkflowError("En az bir başvuru seçmelisiniz.")
    bad = [a for a in apps if a.status != S.ONAYLANDI]
    if bad:
        raise WorkflowError(f"{len(bad)} başvuru 'Evraklar onaylandı' durumunda değil.")
    recipient = settings_store.get(db, "staj_burosu_email")
    xlsx = export.staj_burosu_excel(apps)
    stored, _ = storage.save(xlsx, "xlsx")
    batch = Batch(recipient=recipient, excel_stored_name=stored, created_by_id=staff.id)
    db.add(batch)
    names = "\n".join(f"- {a.student.student_no} {a.student.full_name} ({a.company_name})" for a in apps)
    delivery = notifications.send_email(
        recipient,
        f"Staj sigorta girişi — {len(apps)} öğrenci",
        f"Sayın Staj Bürosu,\n\nAşağıdaki {len(apps)} öğrencinin staj evrakları komisyonumuzca onaylanmıştır. "
        f"Sigorta girişlerinin yapılmasını rica ederiz. Ayrıntılar ekteki Excel dosyasındadır.\n\n{names}\n\n"
        f"{settings_store.get(db, 'komisyon_adi')}",
        attachments=[(f"staj_sigorta_listesi_{utcnow():%Y%m%d}.xlsx", xlsx, storage.ALLOWED["xlsx"][1])],
    )
    for a in apps:
        a.batch = batch
        transition(db, a, S.STAJ_BUROSUNDA, staff)
    db.commit()
    batch.delivery = delivery  # "smtp": posta gitti · "outbox": sunucu ayarlı değil, yalnızca dosyaya yazıldı
    return batch


def upload_approval_document(db: Session, app: Application, staff: User, data: bytes, filename: str) -> None:
    if app.status != S.STAJ_BUROSUNDA:
        raise WorkflowError("Onay belgesi yalnızca staj bürosuna gönderilmiş başvurulara yüklenebilir.")
    _add_document(db, app, DocKind.ONAY_BELGESI, data, filename, staff)
    transition(db, app, S.STAJDA, staff)
    db.commit()


def upload_logbook(db: Session, app: Application, student: User, data: bytes, filename: str, provider: AIProvider) -> None:
    if app.status not in (S.STAJDA, S.DEFTER_DUZELTME, S.DEFTER_INCELEMEDE):
        raise WorkflowError("Staj defteri bu aşamada yüklenemez.")
    if app.status == S.STAJDA and get_settings().enforce_logbook_after_end and date.today() < app.end_date:
        raise WorkflowError(f"Staj defteri staj bitiminden ({app.end_date:%d.%m.%Y}) sonra yüklenebilir.")
    doc = _add_document(db, app, DocKind.STAJ_DEFTERI, data, filename, student)
    db.flush()
    app.logbook_summary = {**summarize_logbook(data, provider, app.start_date, app.end_date), "document_id": doc.id}
    app.logbook_rejected_pages, app.logbook_note = None, None
    transition(db, app, S.DEFTER_INCELEMEDE, student, "Staj defteri yüklendi")
    db.commit()


def reject_logbook_pages(db: Session, app: Application, staff: User, pages: list[int], note: str) -> None:
    if app.status != S.DEFTER_INCELEMEDE:
        raise WorkflowError("Defter incelemede değil.")
    if not pages and not note:
        raise WorkflowError("Reddedilen sayfaları veya bir açıklama belirtmelisiniz.")
    app.logbook_rejected_pages, app.logbook_note = sorted(set(pages)), note
    msg = (f"Kabul edilmeyen sayfalar: {', '.join(map(str, app.logbook_rejected_pages))}. " if pages else "") + (note or "")
    transition(db, app, S.DEFTER_DUZELTME, staff, msg)
    db.commit()


def upload_record_sheet(db: Session, app: Application, staff: User, data: bytes, filename: str,
                        provider: AIProvider | None = None) -> dict:
    """Elden teslim alınan staj sicil fişinin taranmış kopyası arşive eklenir ve ön kontrolden geçer."""
    if app.status in (S.YZ_DUZELTME, S.INCELEMEDE, S.DUZELTME_ISTENDI, S.ONAYLANDI, S.IPTAL):
        raise WorkflowError("Sicil fişi staj başladıktan sonra yüklenebilir.")
    _add_document(db, app, DocKind.SICIL_FISI, data, filename, staff)
    app.record_sheet_report = record_sheet.run_checks(_form_snapshot(app), data, provider)
    db.commit()
    return app.record_sheet_report


def recheck_record_sheet(db: Session, app: Application, provider: AIProvider | None = None) -> dict:
    """Arşivdeki sicil fişini (ör. YZ sağlayıcısı değiştikten sonra) yeniden kontrol eder."""
    doc = app.active_doc(DocKind.SICIL_FISI)
    if not doc:
        raise WorkflowError("Bu başvuru için sicil fişi yüklenmemiş.")
    app.record_sheet_report = record_sheet.run_checks(_form_snapshot(app), storage.read(doc.stored_name), provider)
    db.commit()
    return app.record_sheet_report


def approve_internship(db: Session, app: Application, staff: User, note: str | None = None) -> None:
    app.internship_approved_at = utcnow()
    transition(db, app, S.STAJ_ONAYLANDI, staff, note)
    db.commit()


def transfer_to_advisors(db: Session, apps: list[Application], staff: User) -> list[dict]:
    if not apps:
        raise WorkflowError("En az bir öğrenci seçmelisiniz.")
    bad = [a for a in apps if a.status != S.STAJ_ONAYLANDI]
    if bad:
        raise WorkflowError(f"{len(bad)} başvuru 'Staj onaylandı' durumunda değil.")
    rows = export.append_to_advisor_list(apps)
    hook = settings_store.get(db, "danisman_webhook_url")
    if hook:  # örn. Google Apps Script / Power Automate ile çevrim içi Excel'e yazma
        try:
            httpx.post(hook, json={"rows": rows}, timeout=15).raise_for_status()
        except httpx.HTTPError as exc:
            raise WorkflowError(f"Çevrim içi listeye aktarılamadı: {exc}") from exc
    for a in apps:
        a.transferred_at = utcnow()
        transition(db, a, S.AKTARILDI, staff)
    db.commit()
    return rows
