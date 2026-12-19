"""Uygulama ayarları.

Tüm ayarlar ortam değişkenlerinden (veya `.env` dosyasından) okunur.
Örnek değerler için `.env.example` dosyasına bakın.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Staj Yönetim Sistemi"
    secret_key: str = "degistir-beni-uretimde"  # Üretimde mutlaka değiştirilmeli
    database_url: str = f"sqlite:///{(BASE_DIR / 'var' / 'staj.db').as_posix()}"
    storage_dir: Path = BASE_DIR / "var" / "uploads"
    outbox_dir: Path = BASE_DIR / "var" / "outbox"
    knowledge_dir: Path = BASE_DIR / "data" / "knowledge"
    max_upload_mb: int = 20
    seed_demo_data: bool = True
    # Çerez yalnızca HTTPS üzerinden gönderilsin mi? (Üretimde True)
    secure_cookies: bool = False

    # --- Yapay zekâ sağlayıcısı -------------------------------------------
    # rule   : Kural tabanlı, tamamen yerel, internetsiz (varsayılan, KVKK-dostu)
    # ollama : On-prem yerel LLM (Ollama sunucusu)
    # claude : Anthropic Claude API — SADECE geliştirme/demo; gerçek kişisel veri
    #          yurt dışına aktarılacağı için KVKK açısından üretimde kullanılmamalı.
    ai_provider: Literal["rule", "ollama", "claude"] = "rule"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_vision_model: str = ""  # örn. "qwen2.5vl:7b" — boşsa görsel kontrol yapılmaz
    claude_model: str = "claude-opus-5-5"

    # --- Bildirim kanalları -------------------------------------------------
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "staj@ornek.edu.tr"
    telegram_bot_token: str = ""

    # --- İş kuralları --------------------------------------------------------
    min_internship_workdays: int = 20
    max_internship_workdays: int = 60
    # Staj başvurusunun staj başlangıcından en az kaç gün önce yapılması gerektiği
    min_days_before_start: int = 15
    current_form_version: str = "STJ-F01 Rev.4"
    # KVKK: belgelerin saklanma süresi (yıl)
    retention_years: int = 5
    # Staj defteri yalnızca staj bitiş tarihinden sonra yüklenebilsin mi?
    enforce_logbook_after_end: bool = True


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.storage_dir.mkdir(parents=True, exist_ok=True)
    s.outbox_dir.mkdir(parents=True, exist_ok=True)
    if s.database_url.startswith("sqlite:///"):
        Path(s.database_url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    return s
