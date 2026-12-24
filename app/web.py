"""Şablon motoru ve ortak görünüm yardımcıları."""
from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select

from app.config import get_settings
from app.database import SessionLocal
from app.models import AppStatus, Notification, User
from app.security import csrf_token
from app.services import settings_store
from app.services.ai import PROVIDERS

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


TRT = timezone(timedelta(hours=3), "TRT")  # Türkiye 2016'dan beri sabit UTC+3


def _tr_date(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, datetime):
        # Veritabanında zaman UTC (saat dilimsiz) tutulur; ekranda Türkiye saati gösterilir
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(TRT).strftime("%d.%m.%Y %H:%M")
    if isinstance(value, date):
        return value.strftime("%d.%m.%Y")
    if isinstance(value, str):
        # Rapor zamanı metin olarak (sunucunun yerel saatiyle) saklanır
        try:
            return datetime.fromisoformat(value).astimezone(TRT).strftime("%d.%m.%Y %H:%M")
        except ValueError:
            return value
    return str(value)


templates.env.filters["trdate"] = _tr_date
templates.env.globals["AppStatus"] = AppStatus
templates.env.globals["app_name"] = get_settings().app_name
templates.env.globals["ephemeral"] = get_settings().ephemeral
templates.env.globals["public_demo"] = get_settings().public_demo


def _asset_version() -> str:
    """CSS/JS değişince tarayıcı ve service worker önbelleği eski dosyayı göstermesin diye sürüm eki."""
    static = Path(__file__).parent / "static"
    files = sorted([*static.glob("css/*.css"), *static.glob("js/*.js")])
    return _content_hash(tuple((str(f), f.stat().st_mtime_ns) for f in files))


@lru_cache(maxsize=4)
def _content_hash(files: tuple[tuple[str, int], ...]) -> str:
    # Sunucuya yüklenen dosyaların tarihi hep aynı olabilir; bu yüzden sürüm içerikten hesaplanır
    return hashlib.sha256(b"".join(Path(f).read_bytes() for f, _ in files)).hexdigest()[:10]


templates.env.globals["asset_v"] = _asset_version()  # render() dışındaki şablonlar için


def render(request: Request, name: str, user: User | None = None, status_code: int = 200, **ctx):
    unread = 0
    with SessionLocal() as db:
        provider = settings_store.get(db, "ai_provider")
        if user:
            unread = db.scalar(select(func.count(Notification.id)).where(Notification.user_id == user.id, Notification.read_at.is_(None))) or 0
    flashes = request.session.pop("flash", [])
    return templates.TemplateResponse(
        request,
        name,
        {"user": user, "csrf": csrf_token(request), "flashes": flashes, "unread": unread,
         "ai_provider": provider, "ai_provider_label": PROVIDERS.get(provider, provider),
         "ai_external": provider == "claude", "asset_v": _asset_version(), **ctx},
        status_code=status_code,
    )


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)
