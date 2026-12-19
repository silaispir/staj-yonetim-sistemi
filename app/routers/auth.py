from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Role, User, utcnow
from app.security import audit, current_user, flash, hash_password, require_user, verify_csrf, verify_password
from app.web import redirect, render

router = APIRouter()


@router.get("/giris")
def login_page(request: Request, user: User | None = Depends(current_user)):
    if user:
        return redirect("/komisyon" if user.is_staff else "/basvurularim")
    return render(request, "auth/login.html")


@router.post("/giris", dependencies=[Depends(verify_csrf)])
def login(request: Request, email: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if not user or not user.is_active or not verify_password(password, user.password_hash):
        audit(db, request, None, "giris_basarisiz", email[:200])
        db.commit()
        return render(request, "auth/login.html", error="E-posta veya şifre hatalı.", email=email, status_code=401)
    request.session.clear()  # oturum sabitleme (session fixation) koruması
    request.session["uid"] = user.id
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
    request.session.clear()
    request.session["uid"] = user.id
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
