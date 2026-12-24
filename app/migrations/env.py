"""Alembic ortamı: bağlantı ve şema bilgisi uygulamanın kendi ayarlarından gelir."""
from __future__ import annotations

from alembic import context

from app import models  # noqa: F401  (tabloların kaydı için)
from app.database import Base, engine

target_metadata = Base.metadata


def run_migrations() -> None:
    with engine.connect() as connection:
        # render_as_batch: SQLite sütun değiştirmeyi desteklemediği için tablo yeniden kurulur
        context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True,
                          compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
