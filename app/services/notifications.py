"""Bildirim servisi: web (uygulama içi) + e-posta + Telegram.

Kullanıcı hangi kanallardan bildirim alacağını profilinden seçer. SMTP veya
Telegram yapılandırılmamışsa mesajlar `var/outbox/` klasörüne yazılır (geliştirme
ortamında gerçek gönderim yapmadan akışı test edebilmek için).
"""
from __future__ import annotations

import logging
import smtplib
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Notification, User

log = logging.getLogger("staj.notify")


def _outbox_write(prefix: str, content: bytes) -> Path:
    path = get_settings().outbox_dir / f"{datetime.now():%Y%m%d-%H%M%S-%f}-{prefix}"
    path.write_bytes(content)
    return path


def send_email(to: str, subject: str, body: str, attachments: list[tuple[str, bytes, str]] | None = None) -> str:
    """E-posta gönderir. Dönüş: 'smtp' veya 'outbox'."""
    s = get_settings()
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.smtp_from, to, subject
    msg.set_content(body)
    for filename, data, mime in attachments or []:
        maintype, _, subtype = mime.partition("/")
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    if not s.smtp_host:
        _outbox_write("mail.eml", bytes(msg))
        return "outbox"
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
        smtp.starttls()
        if s.smtp_user:
            smtp.login(s.smtp_user, s.smtp_password)
        smtp.send_message(msg)
    return "smtp"


def send_telegram(chat_id: str, text: str) -> str:
    token = get_settings().telegram_bot_token
    if not token:
        _outbox_write("telegram.txt", f"chat_id={chat_id}\n{text}".encode())
        return "outbox"
    r = httpx.post(f"https://api.telegram.org/bot{token}/sendMessage", json={"chat_id": chat_id, "text": text}, timeout=15)
    r.raise_for_status()
    return "telegram"


def notify(db: Session, user: User, title: str, body: str, link: str | None = None) -> Notification:
    channels = ["web"]
    n = Notification(user_id=user.id, title=title, body=body, link=link, channels=channels)
    db.add(n)
    text = f"{title}\n\n{body}"
    if user.notify_email and user.email:
        try:
            send_email(user.email, f"[Staj Sistemi] {title}", text)
            channels.append("email")
        except Exception as exc:  # bildirim hatası iş akışını durdurmamalı
            log.warning("E-posta gönderilemedi: %s", exc)
    if user.notify_telegram and user.telegram_chat_id:
        try:
            send_telegram(user.telegram_chat_id, text)
            channels.append("telegram")
        except Exception as exc:
            log.warning("Telegram gönderilemedi: %s", exc)
    n.channels = list(channels)
    return n
