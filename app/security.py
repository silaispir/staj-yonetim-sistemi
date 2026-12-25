"""Kimlik doğrulama, yetkilendirme, CSRF ve denetim kaydı."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AuditLog, Role, User

_ITERATIONS = 600_000


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ITERATIONS)
    return f"pbkdf2_sha256${_ITERATIONS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _algo, iters, salt, digest = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iters))
        return hmac.compare_digest(dk.hex(), digest)
    except (ValueError, AttributeError):
        return False


class LoginRequired(Exception):
    pass


def _user_key(user: User) -> str:
    return hashlib.sha256(user.email.encode()).hexdigest()[:16]


def start_session(request: Request, user: User) -> None:
    request.session.clear()  # oturum sabitleme (session fixation) koruması
    request.session["uid"] = user.id
    # Veritabanı sıfırlanırsa aynı numara başka bir kişiye verilebilir; oturum e-postaya da bağlanır
    request.session["ukey"] = _user_key(user)


def client_ip(request: Request | None) -> str | None:
    if request is None:
        return None
    if os.getenv("VERCEL"):  # Vercel bu başlığı kendisi yazar, istemci değiştiremez
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if forwarded:
            return forwarded
    return request.client.host if request.client else None


def current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    uid = request.session.get("uid")
    if not uid:
        return None
    user = db.get(User, uid)
    if not user or not user.is_active or request.session.get("ukey") != _user_key(user):
        request.session.clear()
        return None
    return user


def require_user(user: User | None = Depends(current_user)) -> User:
    if user is None:
        raise LoginRequired()
    return user


def require_student(user: User = Depends(require_user)) -> User:
    if user.role != Role.OGRENCI:
        raise HTTPException(403, "Bu sayfa yalnızca öğrenciler içindir.")
    return user


def require_staff(user: User = Depends(require_user)) -> User:
    if user.role != Role.KOMISYON:
        raise HTTPException(403, "Bu sayfa yalnızca staj komisyonu içindir.")
    return user


# --- CSRF ---------------------------------------------------------------------
def csrf_token(request: Request) -> str:
    tok = request.session.get("csrf")
    if not tok:
        tok = secrets.token_urlsafe(32)
        request.session["csrf"] = tok
    return tok


async def verify_csrf(request: Request) -> None:
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    sent = request.headers.get("x-csrf-token")
    if not sent:
        form = await request.form()
        sent = form.get("csrf_token")
    expected = request.session.get("csrf")
    if not expected or not sent or not hmac.compare_digest(str(sent), expected):
        raise HTTPException(403, "Güvenlik doğrulaması başarısız (CSRF). Sayfayı yenileyip tekrar deneyin.")


# --- Denetim kaydı (KVKK) --------------------------------------------------------
def audit(db: Session, request: Request | None, user: User | None, action: str, target: str | None = None) -> None:
    ip = client_ip(request)
    db.add(AuditLog(user_id=user.id if user else None, action=action, target=target, ip=ip))


def flash(request: Request, message: str, kind: str = "info") -> None:
    # Liste yerinde değiştirilmez, anahtar yeniden atanır: yeni Starlette sürümleri oturumu yalnızca
    # anahtar atandığında kaydeder; yerinde eklenen ikinci bildirim kaybolurdu.
    request.session["flash"] = [*request.session.get("flash", []), {"m": message, "k": kind}]
