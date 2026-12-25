"""Staj komisyonu paneli."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import seed
from app.config import get_settings
from app.database import get_db, startup_lock
from app.models import AppStatus, Application, AuditLog, Batch, DocKind, KnowledgeItem, Question, QuestionStatus, User
from app.security import audit, flash, require_staff, start_session, verify_csrf
from app.services import chatbot, export, settings_store, workflow
from app.services.ai import PROVIDERS, get_provider
from app.services.storage import ALLOWED, UploadError
from app.web import redirect, render

router = APIRouter(prefix="/komisyon")


def _app(db: Session, app_id: int) -> Application:
    app = db.get(Application, app_id)
    if not app:
        raise HTTPException(404, "Başvuru bulunamadı")
    return app


@router.get("")
def dashboard(request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    counts = dict(db.execute(select(Application.status, func.count()).group_by(Application.status)).all())
    pending_q = db.scalar(select(func.count(Question.id)).where(Question.status == QuestionStatus.YANIT_BEKLIYOR)) or 0
    unverified_q = db.scalar(select(func.count(Question.id)).where(Question.status == QuestionStatus.YZ_YANITLADI)) or 0
    recent = db.scalars(select(Application).order_by(Application.updated_at.desc()).limit(8)).all()
    todo = [
        ("Komisyon incelemesi bekleyen başvuru", counts.get(AppStatus.INCELEMEDE, 0), "/komisyon/basvurular?durum=incelemede"),
        ("Staj bürosuna gönderilecek", counts.get(AppStatus.ONAYLANDI, 0), "/komisyon/basvurular?durum=onaylandi"),
        ("Onay belgesi yüklenecek", counts.get(AppStatus.STAJ_BUROSUNDA, 0), "/komisyon/basvurular?durum=staj_burosunda"),
        ("İncelenecek staj defteri", counts.get(AppStatus.DEFTER_INCELEMEDE, 0), "/komisyon/basvurular?durum=defter_incelemede"),
        ("Danışmana aktarılacak", counts.get(AppStatus.STAJ_ONAYLANDI, 0), "/komisyon/basvurular?durum=staj_onaylandi"),
        ("Yanıt bekleyen soru", pending_q, "/komisyon/sorular?durum=yanit_bekliyor"),
        ("Doğrulanmamış otomatik yanıt", unverified_q, "/komisyon/sorular?durum=yz_yanitladi"),
    ]
    return render(request, "admin/dashboard.html", user=user, counts=counts, todo=todo, recent=recent,
                  total=sum(counts.values()))


@router.get("/basvurular")
def applications(request: Request, durum: str | None = None, q: str | None = None,
                 user: User = Depends(require_staff), db: Session = Depends(get_db)):
    stmt = select(Application).join(Application.student).order_by(Application.updated_at.desc())
    status = None
    if durum:
        try:
            status = AppStatus(durum)
            stmt = stmt.where(Application.status == status)
        except ValueError:
            pass
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.full_name.ilike(like), User.student_no.ilike(like), Application.company_name.ilike(like)))
    apps = db.scalars(stmt).all()
    return render(request, "admin/applications.html", user=user, apps=apps, status=status, q=q or "")


@router.get("/basvurular/{app_id}")
def application_detail(app_id: int, request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    app = _app(db, app_id)
    audit(db, request, user, "basvuru_goruntuleme", f"application:{app.id}")
    db.commit()
    return render(request, "admin/detail.html", user=user, app=app, DocKind=DocKind)


@router.post("/basvurular/{app_id}/karar", dependencies=[Depends(verify_csrf)])
def decide(app_id: int, request: Request, decision: str = Form(...), note: str = Form(""),
           user: User = Depends(require_staff), db: Session = Depends(get_db)):
    app = _app(db, app_id)
    try:
        workflow.commission_decide(db, app, user, decision == "onay", note.strip() or None)
        flash(request, "Karar kaydedildi ve öğrenciye bildirildi.", "success")
    except workflow.WorkflowError as exc:
        flash(request, str(exc), "error")
    return redirect(f"/komisyon/basvurular/{app_id}")


@router.post("/basvurular/{app_id}/yeniden-kontrol", dependencies=[Depends(verify_csrf)])
def recheck(app_id: int, request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    app = _app(db, app_id)
    workflow.run_precheck(app, get_provider(settings_store.get(db, "ai_provider")))
    db.commit()
    flash(request, "Ön kontrol seçili yapay zekâ sağlayıcısıyla yeniden çalıştırıldı.", "success")
    return redirect(f"/komisyon/basvurular/{app_id}")


@router.post("/staj-burosu-gonder", dependencies=[Depends(verify_csrf)])
async def send_batch(request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    form = await request.form()
    ids = [int(x) for x in form.getlist("ids") if str(x).isdigit()]
    apps = [a for a in (db.get(Application, i) for i in ids) if a]
    try:
        batch = workflow.send_to_staj_burosu(db, apps, user)
        if batch.delivery == "smtp":
            flash(request, f"{len(apps)} öğrencinin bilgileri tek Excel dosyasıyla {batch.recipient} adresine gönderildi.", "success")
        else:
            flash(request, f"{len(apps)} öğrencinin listesi hazırlandı, ancak e-posta sunucusu ayarlı olmadığı için "
                           f"{batch.recipient} adresine posta gönderilmedi. Excel dosyasını Gönderimler sayfasından indirip "
                           "kendiniz iletebilirsiniz.", "warning")
    except workflow.WorkflowError as exc:
        flash(request, str(exc), "error")
    return redirect("/komisyon/basvurular?durum=onaylandi")


@router.post("/aktar", dependencies=[Depends(verify_csrf)])
async def transfer(request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    form = await request.form()
    ids = [int(x) for x in form.getlist("ids") if str(x).isdigit()]
    apps = [a for a in (db.get(Application, i) for i in ids) if a]
    try:
        rows = workflow.transfer_to_advisors(db, apps, user)
        flash(request, f"{len(rows)} öğrenci danışman listesine aktarıldı; öğrencilere bildirim gönderildi.", "success")
    except workflow.WorkflowError as exc:
        db.rollback()
        flash(request, str(exc), "error")
    return redirect("/komisyon/basvurular?durum=staj_onaylandi")


@router.post("/basvurular/{app_id}/onay-belgesi", dependencies=[Depends(verify_csrf)])
async def approval_doc(app_id: int, request: Request, belge: UploadFile = File(...),
                       user: User = Depends(require_staff), db: Session = Depends(get_db)):
    app = _app(db, app_id)
    try:
        workflow.upload_approval_document(db, app, user, await belge.read(), belge.filename or "onay.pdf")
        flash(request, "Onaylı belge yüklendi; öğrenci bilgilendirildi.", "success")
    except (UploadError, workflow.WorkflowError) as exc:
        db.rollback()
        flash(request, str(exc), "error")
    return redirect(f"/komisyon/basvurular/{app_id}")


@router.post("/basvurular/{app_id}/sicil-fisi", dependencies=[Depends(verify_csrf)])
async def record_sheet(app_id: int, request: Request, belge: UploadFile = File(...),
                       user: User = Depends(require_staff), db: Session = Depends(get_db)):
    app = _app(db, app_id)
    try:
        report = workflow.upload_record_sheet(db, app, user, await belge.read(), belge.filename or "sicil.pdf",
                                              get_provider(settings_store.get(db, "ai_provider")))
        flash(request, f"Sicil fişi arşive eklendi; ön kontrolde {report['summary']['gecti']}/{report['total']} madde geçti.",
              "success" if report["decision"] == "uygun" else "warning")
    except (UploadError, workflow.WorkflowError) as exc:
        db.rollback()
        flash(request, str(exc), "error")
    return redirect(f"/komisyon/basvurular/{app_id}")


@router.post("/basvurular/{app_id}/sicil-kontrol", dependencies=[Depends(verify_csrf)])
def recheck_record_sheet(app_id: int, request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    app = _app(db, app_id)
    try:
        workflow.recheck_record_sheet(db, app, get_provider(settings_store.get(db, "ai_provider")))
        flash(request, "Sicil fişi yeniden kontrol edildi.", "success")
    except workflow.WorkflowError as exc:
        flash(request, str(exc), "error")
    return redirect(f"/komisyon/basvurular/{app_id}")


@router.post("/basvurular/{app_id}/defter-karar", dependencies=[Depends(verify_csrf)])
async def logbook_decision(app_id: int, request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    app = _app(db, app_id)
    form = await request.form()
    decision = form.get("decision")
    note = str(form.get("note") or "").strip()
    try:
        if decision == "onay":
            workflow.approve_internship(db, app, user, note or None)
            flash(request, "Staj onaylandı.", "success")
        else:
            pages = [int(p) for p in form.getlist("pages") if str(p).isdigit()]
            workflow.reject_logbook_pages(db, app, user, pages, note)
            flash(request, "Düzeltme talebi öğrenciye iletildi.", "success")
    except workflow.WorkflowError as exc:
        flash(request, str(exc), "error")
    return redirect(f"/komisyon/basvurular/{app_id}")


@router.post("/basvurular/{app_id}/defter-ozet", dependencies=[Depends(verify_csrf)])
def resummarize(app_id: int, request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    from app.services import storage
    from app.services.logbook import summarize_logbook

    app = _app(db, app_id)
    doc = app.active_doc(DocKind.STAJ_DEFTERI)
    if doc:
        summary = summarize_logbook(storage.read(doc.stored_name), get_provider(settings_store.get(db, "ai_provider")),
                                    app.start_date, app.end_date)
        app.logbook_summary = {**summary, "document_id": doc.id}
        db.commit()
        flash(request, "Defter özeti yeniden oluşturuldu.", "success")
    return redirect(f"/komisyon/basvurular/{app_id}")


# --- Soru-cevap yönetimi --------------------------------------------------------
@router.get("/sorular")
def questions(request: Request, durum: str = "yanit_bekliyor", user: User = Depends(require_staff), db: Session = Depends(get_db)):
    try:
        status = QuestionStatus(durum)
    except ValueError:
        status = QuestionStatus.YANIT_BEKLIYOR
    items = db.scalars(select(Question).where(Question.status == status).order_by(Question.id.desc()).limit(200)).all()
    counts = dict(db.execute(select(Question.status, func.count()).group_by(Question.status)).all())
    similar = {q.id: len(chatbot.similar_pending(db, q)) for q in items} if status == QuestionStatus.YANIT_BEKLIYOR else {}
    return render(request, "admin/questions.html", user=user, items=items, status=status, counts=counts,
                  QuestionStatus=QuestionStatus, similar=similar)


@router.post("/sorular/{qid}/dogrula", dependencies=[Depends(verify_csrf)])
def verify_question(qid: int, request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    q = db.get(Question, qid)
    if not q or q.status != QuestionStatus.YZ_YANITLADI:
        raise HTTPException(404, "Doğrulanacak soru bulunamadı")
    chatbot.staff_verify(db, q, user)
    flash(request, "Yanıt doğrulandı; öğrenciye 'Size verilen yanıt doğrudur' bildirimi gönderildi.", "success")
    return redirect("/komisyon/sorular?durum=yz_yanitladi")


@router.post("/sorular/{qid}/yanitla", dependencies=[Depends(verify_csrf)])
def answer_question(qid: int, request: Request, answer: str = Form(...), add_to_kb: str = Form(""),
                    apply_similar: str = Form(""), back: str = Form("yanit_bekliyor"),
                    user: User = Depends(require_staff), db: Session = Depends(get_db)):
    q = db.get(Question, qid)
    if not q:
        raise HTTPException(404)
    n = chatbot.staff_answer(db, q, user, answer.strip(), add_to_kb=bool(add_to_kb), apply_to_similar=bool(apply_similar))
    flash(request, f"{n} soru yanıtlandı; öğrencilere 'Sorunuz cevaplanmıştır' bildirimi gönderildi.", "success")
    return redirect(f"/komisyon/sorular?durum={back}")


# --- Bilgi tabanı ------------------------------------------------------------------
@router.get("/bilgi-tabani")
def knowledge_base(request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    items = db.scalars(select(KnowledgeItem).order_by(KnowledgeItem.kind, KnowledgeItem.id.desc())).all()
    return render(request, "admin/knowledge.html", user=user, items=items)


@router.post("/bilgi-tabani", dependencies=[Depends(verify_csrf)])
def knowledge_add(request: Request, kind: str = Form(...), title: str = Form(...), content: str = Form(...),
                  user: User = Depends(require_staff), db: Session = Depends(get_db)):
    if kind == "sss":
        content = f"Soru: {title.strip()}\nCevap: {content.strip()}"
    db.add(KnowledgeItem(kind="sss" if kind == "sss" else "yonerge", title=title.strip(), content=content.strip(),
                         source="Komisyon"))
    db.commit()
    flash(request, "Bilgi tabanına eklendi.", "success")
    return redirect("/komisyon/bilgi-tabani")


@router.post("/bilgi-tabani/{item_id}/durum", dependencies=[Depends(verify_csrf)])
def knowledge_toggle(item_id: int, request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    item = db.get(KnowledgeItem, item_id)
    if item:
        item.is_active = not item.is_active
        db.commit()
    return redirect("/komisyon/bilgi-tabani")


# --- Ayarlar, gönderimler, denetim -------------------------------------------------
@router.get("/ayarlar")
def settings_page(request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    values = {k: settings_store.get(db, k) for k in
              ("staj_burosu_email", "danisman_webhook_url", "komisyon_adi", "ai_provider")}
    return render(request, "admin/settings.html", user=user, values=values, providers=PROVIDERS,
                  demo=seed.demo_install(db), mail_on=bool(get_settings().smtp_host))


@router.post("/demo-sifirla", dependencies=[Depends(verify_csrf)])
def demo_reset(request: Request, onay: str = Form(""), user: User = Depends(require_staff), db: Session = Depends(get_db)):
    """Tanıtım kurulumunu ilk hâline döndürür. Gerçek kayıt tutan kurulumda kapalıdır."""
    if not seed.demo_install(db):
        raise HTTPException(404, "Bu kurulumda demo verisi yok")
    if onay.strip().upper() != "SIFIRLA":
        flash(request, "Sıfırlamak için kutuya SIFIRLA yazın.", "error")
        return redirect("/komisyon/ayarlar")
    try:
        with startup_lock():
            seed.reset_demo(db)
    except OperationalError:  # tablolar o anda başka bir istekçe kullanılıyor (kilit süresi doldu)
        db.rollback()
        flash(request, "Sistem şu an meşgul olduğu için sıfırlanamadı; hiçbir kayıt silinmedi. Birkaç saniye sonra yeniden deneyin.", "error")
        return redirect("/komisyon/ayarlar")
    staff = db.scalar(select(User).where(User.email == seed.STAFF_EMAIL))
    start_session(request, staff)  # eski kullanıcı kaydı silindi; oturum yeni kayda bağlanır
    audit(db, request, staff, "demo_sifirlandi", "Tüm kayıtlar silindi, demo verisi yeniden kuruldu")
    db.commit()
    flash(request, "Demo verisi ilk hâline döndürüldü.", "success")
    return redirect("/komisyon")


@router.post("/ayarlar", dependencies=[Depends(verify_csrf)])
def settings_save(request: Request, staj_burosu_email: str = Form(...), danisman_webhook_url: str = Form(""),
                  komisyon_adi: str = Form(...), ai_provider: str = Form(...),
                  user: User = Depends(require_staff), db: Session = Depends(get_db)):
    if ai_provider not in PROVIDERS:
        raise HTTPException(400, "Geçersiz sağlayıcı")
    settings_store.set_(db, "staj_burosu_email", staj_burosu_email.strip())
    settings_store.set_(db, "danisman_webhook_url", danisman_webhook_url.strip())
    settings_store.set_(db, "komisyon_adi", komisyon_adi.strip())
    settings_store.set_(db, "ai_provider", ai_provider)
    audit(db, request, user, "ayar_degisikligi", f"ai_provider={ai_provider}")
    db.commit()
    flash(request, "Ayarlar kaydedildi.", "success")
    return redirect("/komisyon/ayarlar")


@router.get("/gonderimler")
def batches(request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    items = db.scalars(select(Batch).order_by(Batch.id.desc())).all()
    return render(request, "admin/batches.html", user=user, items=items, mail_on=bool(get_settings().smtp_host))


XLSX_MIME = ALLOWED["xlsx"][1]


def _xlsx(data: bytes, filename: str) -> Response:
    return Response(data, media_type=XLSX_MIME, headers={
        "Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"})


@router.get("/gonderimler/{batch_id}/excel")
def batch_excel(batch_id: int, request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    from app.services import storage

    b = db.get(Batch, batch_id)
    if not b:
        raise HTTPException(404)
    audit(db, request, user, "excel_indirme", f"batch:{b.id}")
    db.commit()
    return _xlsx(storage.read(b.excel_stored_name), f"staj_burosu_gonderim_{b.id}.xlsx")


@router.get("/danisman-listesi.xlsx")
def advisor_list(request: Request, user: User = Depends(require_staff)):
    data = export.read_advisor_list()
    if data is None:
        flash(request, "Henüz aktarılan öğrenci yok.", "info")
        return redirect("/komisyon")
    return _xlsx(data, export.ADVISOR_LIST)


@router.get("/denetim")
def audit_log(request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    items = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(300)).all()
    return render(request, "admin/audit.html", user=user, items=items)
