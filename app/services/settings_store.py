"""Komisyon panelinden değiştirilebilen çalışma zamanı ayarları."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import SettingKV

DEFAULTS = {
    "staj_burosu_email": "stajburosu@ornek.edu.tr",
    "staj_burosu_yontem": "email",          # ileride: "api", "ebys" ...
    "danisman_webhook_url": "",             # çevrim içi Excel / Google Sheets / SharePoint entegrasyonu
    "komisyon_adi": "Bilgisayar Mühendisliği Staj Komisyonu",
}


def get(db: Session, key: str) -> str:
    row = db.get(SettingKV, key)
    if row is not None:
        return row.value
    if key == "ai_provider":
        return get_settings().ai_provider
    return DEFAULTS.get(key, "")


def set_(db: Session, key: str, value: str) -> None:
    row = db.get(SettingKV, key)
    if row is None:
        db.add(SettingKV(key=key, value=value))
    else:
        row.value = value
