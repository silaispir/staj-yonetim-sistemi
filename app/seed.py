"""Demo verisi: komisyon + öğrenci hesapları ve sürecin her aşamasından örnek başvurular.

Tüm kişi ve firma bilgileri SAHTEDİR. Demo hesap şifreleri README'de listelenir.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import Base
from app.models import (AppStatus, Application, Batch, DocKind, Document, Question, QuestionStatus, Role, StatusEvent,
                        User, utcnow)
from app.security import hash_password
from app.services import export, knowledge, record_sheet, sample_docs as sd, storage
from app.services.ai.rule_provider import RuleProvider
from app.services.calendar import get_calendar
from app.services.logbook import summarize_logbook
from app.services.workflow import _add_document, _form_snapshot, run_precheck

STAFF_EMAIL, STAFF_PASSWORD = "komisyon@ornek.edu.tr", "Komisyon123!"
STUDENT_EMAIL, STUDENT_PASSWORD = "ogrenci@ornek.edu.tr", "Ogrenci123!"

DEMO_STUDENTS = [
    # ad, no, e-posta, firma, başlangıç, bitiş, hedef durum, varyant
    ("Mehmet Demir", "220201002", "mehmet@ornek.edu.tr", "Anadolu Bilişim Ltd. Şti.", date(2027, 7, 5), date(2027, 8, 2), AppStatus.INCELEMEDE, "ok"),
    ("Zeynep Arslan", "220201003", "zeynep@ornek.edu.tr", "Kuzey Yazılım A.Ş.", date(2027, 7, 5), date(2027, 8, 2), AppStatus.YZ_DUZELTME, "kasesiz"),
    ("Can Öztürk", "220201004", "can@ornek.edu.tr", "Delta Siber Güvenlik A.Ş.", date(2027, 7, 12), date(2027, 8, 9), AppStatus.ONAYLANDI, "ok"),
    ("Elif Şahin", "220201005", "elif@ornek.edu.tr", "Pusula Veri Analitiği Ltd.", date(2027, 7, 19), date(2027, 8, 16), AppStatus.ONAYLANDI, "ok"),
    ("Burak Çelik", "220201006", "burak@ornek.edu.tr", "Mavi Bulut Teknoloji A.Ş.", date(2026, 7, 6), date(2026, 8, 3), AppStatus.STAJDA, "ok"),
    ("Selin Aydın", "220201007", "selin@ornek.edu.tr", "Örnek Yazılım Teknolojileri A.Ş.", date(2026, 7, 6), date(2026, 8, 3), AppStatus.DEFTER_INCELEMEDE, "ok"),
    ("Emre Koç", "220201008", "emre@ornek.edu.tr", "Ege Gömülü Sistemler A.Ş.", date(2026, 8, 3), date(2026, 8, 31), AppStatus.STAJ_ONAYLANDI, "ok"),
]

PATH = [AppStatus.INCELEMEDE, AppStatus.ONAYLANDI, AppStatus.STAJ_BUROSUNDA, AppStatus.STAJDA,
        AppStatus.DEFTER_INCELEMEDE, AppStatus.STAJ_ONAYLANDI]


def _fields_for(u: User, tc: str, company: str, start: date, end: date, workdays: int) -> dict:
    return sd.default_fields(ad_soyad=u.full_name, ogrenci_no=u.student_no, tc_no=tc, firma_adi=company,
                             baslangic=start.strftime("%d.%m.%Y"), bitis=end.strftime("%d.%m.%Y"), is_gunu=str(workdays),
                             duzenleme_tarihi=(start - timedelta(days=30)).strftime("%d.%m.%Y"))


def seed_demo(db: Session) -> bool:
    if db.scalar(select(User.id).limit(1)):
        return False
    knowledge.seed_knowledge(db)
    now = utcnow()
    student_hash = hash_password(STUDENT_PASSWORD)  # demo öğrencilerin şifresi aynı; açılış süresini kısaltır
    staff = User(role=Role.KOMISYON, email=STAFF_EMAIL, full_name="Dr. Öğr. Üyesi Deniz Kaya (Staj Komisyonu Bşk.)",
                 password_hash=hash_password(STAFF_PASSWORD), kvkk_consent_at=now)
    student = User(role=Role.OGRENCI, email=STUDENT_EMAIL, full_name="Ayşe Yılmaz", student_no="220201001",
                   program="Bilgisayar Mühendisliği", advisor_name="Doç. Dr. Ali Yıldız", phone="0532 111 22 33",
                   password_hash=student_hash, kvkk_consent_at=now)
    db.add_all([staff, student])
    db.flush()

    cal = get_calendar()
    rule = RuleProvider()
    for i, (name, no, email, company, start, end, target, variant) in enumerate(DEMO_STUDENTS, start=2):
        u = User(role=Role.OGRENCI, email=email, full_name=name, student_no=no, program="Bilgisayar Mühendisliği",
                 advisor_name="Doç. Dr. Ali Yıldız", password_hash=student_hash, kvkk_consent_at=now,
                 notify_email=False)
        db.add(u)
        db.flush()
        tc = sd.make_tc(i)
        wd = cal.count_workdays(start, end)
        app = Application(student=u, tc_no=tc, phone="0532 111 22 3" + str(i % 10), internship_type="Staj I",
                          company_name=company, company_address="Teknokent Ar-Ge Binası No:5", company_phone="0312 444 55 66",
                          company_email="ik@ornekfirma.com.tr", supervisor_name="Mert Aksoy",
                          supervisor_title="Bilgisayar Mühendisi", start_date=start, end_date=end, workdays=wd)
        app.created_at = datetime.combine(start - timedelta(days=25), datetime.min.time())
        db.add(app)
        f = _fields_for(u, tc, company, start, end, wd)
        sigs = ("ogrenci_imza", "firma_imza") if variant == "kasesiz" else ("ogrenci_imza", "firma_imza", "firma_kase")
        if variant == "kasesiz":
            f["is_gunu"] = str(wd - 2)
        _add_document(db, app, DocKind.BASVURU_FORMU, sd.application_form_pdf(f, signatures=sigs, seed=i), "staj_basvuru_formu.pdf", u)
        xl = sd.info_excel([{"Öğrenci No": no, "Ad Soyad": name, "T.C. Kimlik No": tc, "Firma Adı": company,
                             "Başlangıç": f["baslangic"], "Bitiş": f["bitis"]}])
        _add_document(db, app, DocKind.BILGI_EXCEL, xl, "ogrenci_bilgi.xlsx", u, ("xlsx",))
        db.flush()
        report = run_precheck(app, rule, submitted_on=start - timedelta(days=25))

        first = AppStatus.YZ_DUZELTME if report["decision"] == "duzeltme" else AppStatus.INCELEMEDE
        db.add(StatusEvent(application=app, from_status=None, to_status=first, note="Ön kontrol tamamlandı", actor_id=u.id))
        app.status = first
        if target in PATH:
            for st in PATH[1:PATH.index(target) + 1]:
                db.add(StatusEvent(application=app, from_status=app.status, to_status=st, actor_id=staff.id))
                app.status = st
                if st == AppStatus.ONAYLANDI:
                    app.approved_at = now
                if st == AppStatus.STAJDA:
                    _add_document(db, app, DocKind.ONAY_BELGESI, sd.approval_pdf(name, no, company, start, end), "onay_belgesi.pdf", staff)
                if st == AppStatus.DEFTER_INCELEMEDE:
                    lb = sd.logbook_pdf(name, company, start, copy_page=True)  # demo: kopya sayfa tespiti gösterilsin
                    doc = _add_document(db, app, DocKind.STAJ_DEFTERI, lb, "staj_defteri.pdf", u)
                    db.flush()
                    app.logbook_summary = {**summarize_logbook(lb, rule, start, end), "document_id": doc.id}
                    # Sicil fişi: stajı onaylanan öğrencide eksiksiz, incelemedekinde kaşesiz (demo)
                    complete = target == AppStatus.STAJ_ONAYLANDI
                    sheet = sd.record_sheet_pdf(
                        sd.default_record_fields(ad_soyad=name, ogrenci_no=no, firma_adi=company, baslangic=f["baslangic"],
                                                 bitis=f["bitis"], calisilan_gun=str(wd),
                                                 duzenleme_tarihi=(end + timedelta(days=1)).strftime("%d.%m.%Y")),
                        signatures=("firma_imza", "firma_kase") if complete else ("firma_imza",), seed=i)
                    _add_document(db, app, DocKind.SICIL_FISI, sheet, "staj_sicil_fisi.pdf", staff)
                    app.record_sheet_report = record_sheet.run_checks(_form_snapshot(app), sheet, rule)
                if st == AppStatus.STAJ_ONAYLANDI:
                    app.internship_approved_at = now
    db.flush()

    db.add_all([
        Question(student_id=student.id, text="Staj yerimde mühendis yok ama teknisyen var, staj kabul edilir mi?",
                 status=QuestionStatus.YANIT_BEKLIYOR, answer="Sorunuz staj komisyonuna iletildi."),
        Question(student_id=student.id, text="Erasmus stajı için kaç gün önce başvurmalıyım?",
                 status=QuestionStatus.YZ_YANITLADI,
                 answer="Madde 14 – Yurt dışında staj uyarınca: Yurt dışında (Erasmus+ dahil) yapılacak stajlar için başvuru en az 30 gün önce yapılır."),
    ])
    db.commit()
    return True


def seed_minimal(db: Session) -> None:
    knowledge.seed_knowledge(db)


def demo_install(db: Session) -> bool:
    """Bu kurulum demo verisiyle mi çalışıyor?

    Sıfırlama yalnızca burada açıktır. Gerçek kayıt tutan bir kurulumda (SEED_DEMO_DATA=false ya da demo
    komisyon hesabı yok) sıfırlama düğmesi görünmez ve isteği reddedilir."""
    return bool(get_settings().seed_demo_data) and db.scalar(select(User.id).where(User.email == STAFF_EMAIL)) is not None


def reset_demo(db: Session) -> None:
    """Bütün kayıtları ve yüklenen dosyaları siler, demo verisini baştan kurar (sunum öncesi temiz başlangıç)."""
    files = [*db.scalars(select(Document.stored_name)), *db.scalars(select(Batch.excel_stored_name))]
    tables = Base.metadata.sorted_tables
    db.expunge_all()
    if db.get_bind().dialect.name == "postgresql":
        # Numaralar da baştan başlasın: demo başvuruları her sıfırlamada aynı numarayı alır
        names = ", ".join(f'"{t.name}"' for t in tables)
        # Başka bir istek tabloları kullanıyorsa sonsuza dek beklenmez; hata verilir ve hiçbir şey silinmez
        db.execute(text("SET LOCAL lock_timeout = '8s'"))
        db.execute(text(f"TRUNCATE TABLE {names} RESTART IDENTITY CASCADE"))
    else:
        for t in reversed(tables):
            db.execute(t.delete())
    db.commit()
    if get_settings().storage_backend != "db":  # veritabanında tutulan dosyalar tabloyla birlikte silindi
        for name in files:
            storage.delete(name)
        export.advisor_list_path().unlink(missing_ok=True)
    seed_demo(db)
