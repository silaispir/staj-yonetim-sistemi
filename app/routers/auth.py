from __future__ import annotations

import re
from datetime import timedelta

from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AuditLog, Role, User, utcnow
from app.security import audit, client_ip, current_user, flash, hash_password, require_user, start_session, verify_csrf, verify_password
from app.web import redirect, render

router = APIRouter()

# Şifre deneme (kaba kuvvet) koruması: sayaç denetim kaydından okunur, sunucu yeniden başlasa da korunur
LOGIN_WINDOW_MINUTES = 15
MAX_FAILS_PER_ACCOUNT_AND_IP = 5   # aynı adresten aynı hesaba
MAX_FAILS_PER_ACCOUNT = 20         # farklı adreslerden aynı hesaba (dağıtık deneme)
MAX_FAILS_PER_IP = 30              # aynı adresten farklı hesaplara


def _too_many_failures(db: Session, account: str, ip: str | None) -> bool:
    since = utcnow() - timedelta(minutes=LOGIN_WINDOW_MINUTES)
    failed = select(func.count(AuditLog.id)).where(AuditLog.action == "giris_basarisiz", AuditLog.created_at >= since)
    by_account = db.scalar(failed.where(AuditLog.target == account)) or 0
    by_ip = (db.scalar(failed.where(AuditLog.ip == ip)) or 0) if ip else 0
    by_both = (db.scalar(failed.where(AuditLog.target == account, AuditLog.ip == ip)) or 0) if ip else by_account
    return by_both >= MAX_FAILS_PER_ACCOUNT_AND_IP or by_account >= MAX_FAILS_PER_ACCOUNT or by_ip >= MAX_FAILS_PER_IP


@router.get("/giris")
def login_page(request: Request, user: User | None = Depends(current_user)):
    if user:
        return redirect("/komisyon" if user.is_staff else "/basvurularim")
    return render(request, "auth/login.html")


@router.post("/giris", dependencies=[Depends(verify_csrf)])
def login(request: Request, email: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    account = email.strip().lower()[:200]
    if _too_many_failures(db, account, client_ip(request)):
        audit(db, request, None, "giris_engellendi", account)
        db.commit()
        return render(request, "auth/login.html", email=email, status_code=429,
                      error=f"Çok fazla hatalı deneme yapıldı. Lütfen {LOGIN_WINDOW_MINUTES} dakika sonra tekrar deneyin.")
    user = db.scalar(select(User).where(User.email == account))
    if not user or not user.is_active or not verify_password(password, user.password_hash):
        audit(db, request, None, "giris_basarisiz", account)
        db.commit()
        return render(request, "auth/login.html", error="E-posta veya şifre hatalı.", email=email, status_code=401)
    start_session(request, user)
    audit(db, request, user, "giris")
    db.commit()
    nxt = request.query_params.get("next", "")
    if nxt.startswith("/") and not nxt.startswith("//"):
        return redirect(nxt)
    return redirect("/komisyon" if user.is_staff else "/basvurularim")


@router.get("/cikis")
def logout(request: Request):
    request.session.clear()
    return redirect("/")


@router.get("/kayit")
def register_page(request: Request):
    return render(request, "auth/register.html", form={})


@router.post("/kayit", dependencies=[Depends(verify_csrf)])
def register(
    request: Request,
    full_name: str = Form(...), student_no: str = Form(...), email: str = Form(...), program: str = Form(...),
    advisor_name: str = Form(""), password: str = Form(...), password2: str = Form(...), kvkk: str = Form(""),
    db: Session = Depends(get_db),
):
    form = {"full_name": full_name, "student_no": student_no, "email": email, "program": program, "advisor_name": advisor_name}
    errors = []
    email = email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", email):
        errors.append("Geçerli bir e-posta adresi girin.")
    if not re.fullmatch(r"\d{6,12}", student_no.strip()):
        errors.append("Öğrenci numarası 6-12 haneli olmalıdır.")
    if len(password) < 8:
        errors.append("Şifre en az 8 karakter olmalıdır.")
    if password != password2:
        errors.append("Şifreler uyuşmuyor.")
    if not kvkk:
        errors.append("Devam etmek için KVKK aydınlatma metnini onaylamalısınız.")
    if db.scalar(select(User.id).where((User.email == email) | (User.student_no == student_no.strip()))):
        errors.append("Bu e-posta veya öğrenci numarasıyla kayıtlı bir hesap var.")
    if errors:
        return render(request, "auth/register.html", errors=errors, form=form, status_code=400)
    user = User(role=Role.OGRENCI, email=email, full_name=full_name.strip(), student_no=student_no.strip(),
                program=program.strip(), advisor_name=advisor_name.strip() or None,
                password_hash=hash_password(password), kvkk_consent_at=utcnow())
    db.add(user)
    db.flush()
    audit(db, request, user, "kayit_kvkk_onay")
    db.commit()
    start_session(request, user)
    flash(request, "Hesabınız oluşturuldu. Staj başvurunuzu yapabilirsiniz.", "success")
    return redirect("/basvurularim")


@router.get("/profil")
def profile_page(request: Request, user: User = Depends(require_user)):
    return render(request, "auth/profile.html", user=user)


@router.post("/profil", dependencies=[Depends(verify_csrf)])
def profile_save(
    request: Request, phone: str = Form(""), telegram_chat_id: str = Form(""), notify_email: str = Form(""),
    notify_telegram: str = Form(""), user: User = Depends(require_user), db: Session = Depends(get_db),
):
    user = db.merge(user)
    user.phone = phone.strip() or None
    user.telegram_chat_id = telegram_chat_id.strip() or None
    user.notify_email = bool(notify_email)
    user.notify_telegram = bool(notify_telegram) and bool(user.telegram_chat_id)
    db.commit()
    flash(request, "Bildirim tercihleriniz kaydedildi.", "success")
    return redirect("/profil")
