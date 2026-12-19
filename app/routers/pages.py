"""Bilgilendirme sayfaları: süreç, belgeler, SSS, takvim/hesaplayıcı, KVKK, bildirimler."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import KnowledgeItem, Notification, Question, User, utcnow
from app.security import current_user, require_user
from app.services.calendar import fmt, get_calendar
from app.services.document_checks import CHECKS
from app.web import render

router = APIRouter()

PROCESS_STEPS = [
    ("search", "Staj yeri bulun", "Bölümün staj yönergesine uygun bir işyeri bulun. İşyerinde mühendis gözetiminde çalışacağınızdan emin olun."),
    ("file", "Güncel formu indirin", "Belgeler sayfasından güncel Staj Başvuru Formu'nu (STJ-F01 Rev.4) indirin; eski formlar otomatik reddedilir."),
    ("pen", "Formu doldurup imzalatın", "Formu bilgisayarda doldurun; kendi imzanızı atın, işyeri yetkilisine imzalatıp kaşeletin."),
    ("upload", "Sisteme yükleyin", "Formu tarayıp PDF olarak yükleyin. Ücretli stajda Ek-2, ayrıca öğrenci bilgi Excel dosyası gerekir."),
    ("cpu", "Otomatik ön kontrol", "Sistem 28 maddelik kontrolü saniyeler içinde yapar: tarih, iş günü, T.C. no, imza, kaşe, form sürümü…"),
    ("check", "Komisyon onayı", "Komisyon başvurunuzu inceler. Onay/düzeltme bilgisi size e-posta ve/veya Telegram ile anında iletilir."),
    ("shield", "Sigorta girişi", "Onaylanan başvurular toplu olarak staj bürosuna iletilir. Staja başlamadan e-Devlet'ten işe giriş bildirgenizi kontrol edin."),
    ("briefcase", "Stajınızı yapın", "Onaylı kabul belgenizi sistemden indirip işyerine gösterebilirsiniz. Staj defterinizi her gün düzenli doldurun."),
    ("book", "Defteri yükleyin", "Staj bitince defterinizi tarayıp yükleyin. Sicil fişi işyerince mühürlü zarfta komisyona teslim edilir."),
    ("award", "Değerlendirme", "Komisyon stajınızı onaylayıp danışman listesine aktarır; danışmanınız OBS'ye notunuzu girer."),
]

DOCUMENTS = [
    ("Staj Başvuru Formu (STJ-F01 Rev.4)", "Tüm öğrenciler — zorunlu", "/static/forms/staj_basvuru_formu_bos.pdf"),
    ("Ek-2 Ücret Bildirim Formu", "Yalnızca ücretli stajlarda", "/static/forms/ek2_ucret_formu_bos.pdf"),
    ("Öğrenci Bilgi Excel Şablonu", "Tüm öğrenciler — zorunlu", "/static/forms/ogrenci_bilgi_sablonu.xlsx"),
    ("Staj Defteri Şablonu", "Staj süresince doldurulur", "/static/forms/staj_defteri_sablonu.pdf"),
]


@router.get("/")
def home(request: Request, user: User | None = Depends(current_user)):
    cal = get_calendar()
    # Ana sayfadaki canlandırma için gerçek kontrol listesi; örnekte kaşe "komisyon kontrolü"ne düşer
    checks = [(c.title, c.group, "belirsiz" if c.id == "firma_kase" else "gecti") for c in CHECKS]
    return render(request, "pages/home.html", user=user, steps=PROCESS_STEPS[:5], windows=cal.upcoming_windows(), fmt=fmt, checks=checks)


@router.get("/surec")
def process(request: Request, user: User | None = Depends(current_user)):
    return render(request, "pages/process.html", user=user, steps=PROCESS_STEPS)


@router.get("/belgeler")
def documents(request: Request, user: User | None = Depends(current_user)):
    return render(request, "pages/documents.html", user=user, documents=DOCUMENTS)


@router.get("/sss")
def faq(request: Request, user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    items = db.scalars(select(KnowledgeItem).where(KnowledgeItem.kind == "sss", KnowledgeItem.is_active.is_(True))
                       .order_by(KnowledgeItem.id.desc())).all()
    articles = db.scalars(select(KnowledgeItem).where(KnowledgeItem.kind == "yonerge", KnowledgeItem.is_active.is_(True))
                          .order_by(KnowledgeItem.id)).all()
    return render(request, "pages/faq.html", user=user, items=items, articles=articles)


@router.get("/takvim")
def calendar_page(request: Request, start: str | None = None, workdays: int | None = None, saturday: str | None = None,
                  user: User | None = Depends(current_user)):
    cal = get_calendar()
    s = get_settings()
    result = None
    if start:
        try:
            d = date.fromisoformat(start)
            n = max(1, min(workdays or s.min_internship_workdays, 120))
            sat = bool(saturday)
            first = cal.next_workday(d, sat)
            end = cal.add_workdays(first, n, sat)
            result = {
                "start": fmt(first), "shifted": first != d, "end": fmt(end), "n": n, "sat": sat,
                "holidays": [h for h in cal.holidays_between(first, end) if not h.half_day],
                "problems": [p for p in cal.validate(first, end, sat) if "Beyan" not in p],
            }
        except ValueError:
            result = {"error": "Geçerli bir tarih girin."}
    return render(request, "pages/calendar.html", user=user, cal=cal, fmt=fmt, result=result,
                  form={"start": start or "", "workdays": workdays or s.min_internship_workdays, "saturday": bool(saturday)})


@router.get("/kvkk")
def kvkk(request: Request, user: User | None = Depends(current_user)):
    return render(request, "pages/kvkk.html", user=user, retention=get_settings().retention_years)


@router.get("/bildirimler")
def notifications_page(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    items = db.scalars(select(Notification).where(Notification.user_id == user.id).order_by(Notification.id.desc()).limit(100)).all()
    html = render(request, "pages/notifications.html", user=user, items=items)
    for n in items:
        if n.read_at is None:
            n.read_at = utcnow()
    db.commit()
    return html


@router.get("/sorularim")
def my_questions(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    items = db.scalars(select(Question).where(Question.student_id == user.id).order_by(Question.id.desc())).all()
    return render(request, "pages/my_questions.html", user=user, items=items)
