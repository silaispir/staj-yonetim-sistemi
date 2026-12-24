from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def _make_engine(url: str):
    kwargs = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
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


def alembic_config():
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS).replace("%", "%%"))
    return cfg


def init_db() -> None:
    """Şemayı en güncel sürüme getirir. Yeni sütun/tablo eklemek için:
    `alembic revision --autogenerate -m "açıklama"` — mevcut kayıtlar korunur."""
    logging.getLogger("alembic.runtime.plugins").setLevel(logging.WARNING)  # açılışta gereksiz satırlar
    from alembic import command
    from sqlalchemy import inspect

    cfg = alembic_config()
    tables = set(inspect(engine).get_table_names())
    if "users" in tables and "alembic_version" not in tables:
        command.stamp(cfg, BASELINE)  # eski kurulum: tablolar var, sürüm kaydı yok
    command.upgrade(cfg, "head")
