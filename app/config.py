"""Uygulama ayarları.

Tüm ayarlar ortam değişkenlerinden (veya `.env` dosyasından) okunur.
Örnek değerler için `.env.example` dosyasına bakın.
"""
from __future__ import annotations

import os
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SECRET = "degistir-beni-uretimde"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Staj Yönetim Sistemi"
    secret_key: str = DEFAULT_SECRET  # Üretimde mutlaka değiştirilmeli
    database_url: str = f"sqlite:///{(BASE_DIR / 'var' / 'staj.db').as_posix()}"
    storage_dir: Path = BASE_DIR / "var" / "uploads"
    # disk: dosyalar storage_dir altında · db: dosya içeriği veritabanında (kalıcı diski olmayan barındırmalar)
    storage_backend: Literal["disk", "db"] = "disk"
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
    current_record_sheet_version: str = "STJ-F03 Rev.2"
    # KVKK: belgelerin saklanma süresi (yıl)
    retention_years: int = 5
    # Staj defteri yalnızca staj bitiş tarihinden sonra yüklenebilsin mi?
    enforce_logbook_after_end: bool = True

    # Geçici disk (Vercel, veritabanı bağlanmamışsa): kayıtlar sunucu uykuya geçince sıfırlanır
    ephemeral: bool = False
    # Herkese açık tanıtım kurulumu: demo hesapları ortak olduğu için sitede uyarı gösterilir
    public_demo: bool = False


def normalize_db_url(url: str) -> str:
    """Barındırma servisleri `postgres://…` verir; SQLAlchemy'ye sürücüsüyle birlikte (psycopg 3) iletilir."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


def _apply_vercel(s: Settings) -> None:
    """Vercel'de proje klasörü salt okunurdur; yalnızca geçici klasöre yazılabilir ve istek boyu 4,5 MB ile sınırlıdır.

    Projeye bir PostgreSQL veritabanı bağlanmışsa (`DATABASE_URL`) kayıtlar ve yüklenen dosyalar orada tutulur,
    yani kalıcıdır. Bağlanmamışsa geçici klasördeki SQLite kullanılır ve sitede uyarı gösterilir."""
    if s.secret_key == DEFAULT_SECRET:
        # Varsayılan anahtar herkese açık depoda yazılı; onunla oturum çerezi taklit edilebilir
        raise RuntimeError("Vercel'de SECRET_KEY ortam değişkeni tanımlanmalı (uzun, rastgele bir değer).")
    tmp = Path(tempfile.gettempdir()) / "staj"
    s.storage_dir, s.outbox_dir = tmp / "uploads", tmp / "outbox"
    if normalize_db_url(s.database_url).startswith("postgresql"):
        s.storage_backend = "db"
    else:
        s.database_url = f"sqlite:///{(tmp / 'staj.db').as_posix()}"
        s.storage_backend = "disk"
        s.ephemeral = True
    s.max_upload_mb = min(s.max_upload_mb, 4)
    s.secure_cookies = True
    s.public_demo = s.seed_demo_data


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if os.getenv("VERCEL"):
        _apply_vercel(s)
    s.database_url = normalize_db_url(s.database_url)
    s.storage_dir.mkdir(parents=True, exist_ok=True)
    s.outbox_dir.mkdir(parents=True, exist_ok=True)
    if s.database_url.startswith("sqlite:///"):
        Path(s.database_url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    return s
