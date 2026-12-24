"""Şifre deneme koruması ve veritabanı şema güncellemeleri."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import inspect, select, text

from app.database import BASELINE, HEAD, Base, SessionLocal, alembic_config, engine, init_db, startup_lock
from app.models import AuditLog, User, utcnow
from app.routers.auth import LOGIN_WINDOW_MINUTES, MAX_FAILS_PER_ACCOUNT_AND_IP
from app.services import export, storage
from tests.conftest import STAFF, csrf_of


def _try(client, email: str, password: str) -> int:
    return client.post("/giris", data={"email": email, "password": password, "csrf_token": csrf_of(client)}).status_code


def test_bes_hatali_denemeden_sonra_dogru_sifre_de_reddedilir(client, db):
    for _ in range(MAX_FAILS_PER_ACCOUNT_AND_IP):
        assert _try(client, STAFF[0], "yanlis-sifre") == 401
    assert _try(client, STAFF[0], STAFF[1]) == 429          # doğru şifre bile beklemeli
    assert _try(client, " " + STAFF[0].upper(), STAFF[1]) == 429  # büyük harf/boşlukla atlatılamaz
    assert db.scalar(select(AuditLog).where(AuditLog.action == "giris_engellendi")) is not None


def test_sure_dolunca_giris_yeniden_acilir(client, db):
    for _ in range(MAX_FAILS_PER_ACCOUNT_AND_IP):
        _try(client, STAFF[0], "yanlis-sifre")
    assert _try(client, STAFF[0], STAFF[1]) == 429
    for log in db.scalars(select(AuditLog).where(AuditLog.action == "giris_basarisiz")):
        log.created_at = utcnow() - timedelta(minutes=LOGIN_WINDOW_MINUTES + 1)
    db.commit()
    assert _try(client, STAFF[0], STAFF[1]) == 303


def test_baska_hesabin_hatali_denemeleri_bu_hesabi_kilitlemez(client):
    for _ in range(MAX_FAILS_PER_ACCOUNT_AND_IP):
        _try(client, "baskasi@test.edu.tr", "yanlis-sifre")
    assert _try(client, STAFF[0], STAFF[1]) == 303


# --- şema güncellemeleri (Alembic) -----------------------------------------------------
def _drop_everything() -> None:
    Base.metadata.drop_all(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))


def test_kodda_yazan_son_surum_goc_dosyalariyla_aynidir():
    from alembic.script import ScriptDirectory

    assert ScriptDirectory.from_config(alembic_config()).get_current_head() == HEAD


def test_acilis_kilidi_altinda_guncel_sema_yeniden_kurulmaz():
    with startup_lock():   # PostgreSQL'de danışma kilidi; SQLite'ta etkisiz
        init_db()          # güncel şemada hiçbir şey yapmadan döner
    with SessionLocal() as db:
        assert db.scalar(select(User.email)) == STAFF[0]


def test_bos_veritabaninda_goc_dosyalari_modellerle_ayni_semayi_kurar():
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    _drop_everything()
    init_db()
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == [], diff  # model değişti ama göç dosyası yazılmadıysa burada yakalanır


def test_eski_kurulum_veri_kaybetmeden_guncellenir():
    from alembic import command

    _drop_everything()
    command.upgrade(alembic_config(), BASELINE)       # Alembic'ten önceki şema…
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE alembic_version"))  # …ve sürüm kaydı olmayan eski veritabanı
        conn.execute(text("INSERT INTO users (role, email, password_hash, full_name, notify_email, notify_telegram, "
                          "is_active, created_at) VALUES ('OGRENCI', 'eski@test.edu.tr', 'x', 'Eski Kayıt', :t, :f, :t, "
                          "'2026-01-01 00:00:00')"), {"t": True, "f": False})
    assert "record_sheet_report" not in {c["name"] for c in inspect(engine).get_columns("applications")}

    init_db()

    assert "record_sheet_report" in {c["name"] for c in inspect(engine).get_columns("applications")}
    with SessionLocal() as db:
        assert db.scalar(select(User.full_name).where(User.email == "eski@test.edu.tr")) == "Eski Kayıt"
