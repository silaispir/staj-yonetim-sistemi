from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def _make_engine(url: str):
    kwargs = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        # Sunucusuz ortamda kopya başına az bağlantı; uykudan dönen kopyanın kopmuş bağlantısı yenilenir.
        # Bağlantı havuzlayıcı (pgbouncer) arkasında hazırlanmış sorgular kapalı tutulur.
        kwargs.update(pool_pre_ping=True, pool_size=2, max_overflow=3, pool_recycle=280,
                      connect_args={"prepare_threshold": None})
    eng = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _fk_on(dbapi_conn, _):  # SQLite'ta yabancı anahtar kısıtlarını aç
            dbapi_conn.execute("PRAGMA foreign_keys=ON")
    return eng


engine = _make_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


MIGRATIONS = Path(__file__).parent / "migrations"
BASELINE = "0001"  # Alembic eklenmeden önce `create_all` ile kurulmuş veritabanlarının şeması
HEAD = "0003"      # en yeni göç dosyası (tests/test_guvenlik.py dosyalarla aynı olduğunu doğrular)
STARTUP_LOCK = 7_112_025


@contextmanager
def startup_lock():
    """Aynı anda açılan sunucu kopyaları şemayı ve demo verisini iki kez kurmasın (PostgreSQL).

    Kilit bir işlemin içinde tutulur ve işlem bitince kendiliğinden bırakılır; bu yüzden bağlantı
    havuzlayıcı arkasında da güvenlidir."""
    if engine.dialect.name != "postgresql":
        yield
        return
    with engine.connect() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": STARTUP_LOCK})
        yield
        conn.commit()


def schema_version() -> str | None:
    try:
        with engine.connect() as conn:
            return conn.scalar(text("SELECT version_num FROM alembic_version"))
    except DBAPIError:
        return None  # tablo yok: boş ya da Alembic'ten önceki veritabanı


def alembic_config():
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS).replace("%", "%%"))
    return cfg


def init_db() -> None:
    """Şemayı en güncel sürüme getirir. Yeni sütun/tablo eklemek için:
    `alembic revision --autogenerate -m "açıklama"` — mevcut kayıtlar korunur."""
    if schema_version() == HEAD:
        return  # güncel: Alembic'i yüklemeye gerek yok (soğuk açılış süresi)
    logging.getLogger("alembic.runtime.plugins").setLevel(logging.WARNING)  # açılışta gereksiz satırlar
    from alembic import command
    from sqlalchemy import inspect

    cfg = alembic_config()
    tables = set(inspect(engine).get_table_names())
    if "users" in tables and "alembic_version" not in tables:
        command.stamp(cfg, BASELINE)  # eski kurulum: tablolar var, sürüm kaydı yok
    command.upgrade(cfg, "head")
