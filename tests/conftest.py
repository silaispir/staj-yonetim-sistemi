"""Testler geçici bir veritabanı ve dosya alanı kullanır; gerçek veriye dokunmaz."""
from __future__ import annotations

import os
import re
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="staj-test-"))
os.environ.update({
    # TEST_DATABASE_URL verilirse testler o veritabanında (örn. PostgreSQL) çalışır; tabloları silinip yeniden kurulur
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(_TMP / 'test.db').as_posix()}",
    "STORAGE_BACKEND": os.environ.get("TEST_STORAGE_BACKEND", "disk"),
    "STORAGE_DIR": str(_TMP / "uploads"),
    "OUTBOX_DIR": str(_TMP / "outbox"),
    "SEED_DEMO_DATA": "false",
    "AI_PROVIDER": "rule",
    "ENFORCE_LOGBOOK_AFTER_END": "false",
    "SMTP_HOST": "",
    "TELEGRAM_BOT_TOKEN": "",
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.database import HEAD, Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Role, User  # noqa: E402
from app.security import hash_password  # noqa: E402
from app.services import knowledge  # noqa: E402

STAFF = ("komisyon@test.edu.tr", "Komisyon123!")


@pytest.fixture(autouse=True)
def fresh_db():
    # Hız için tablolar modellerden kurulur ve "güncel" olarak işaretlenir; göç dosyalarının aynı
    # şemayı ürettiğini test_guvenlik.py doğrular.
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)"))
        conn.execute(text("DELETE FROM alembic_version"))
        conn.execute(text("INSERT INTO alembic_version (version_num) VALUES (:v)"), {"v": HEAD})
    s = get_settings()
    for d in (s.storage_dir, s.outbox_dir):
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        knowledge.seed_knowledge(db)
        db.add(User(role=Role.KOMISYON, email=STAFF[0], full_name="Test Komisyon", password_hash=hash_password(STAFF[1])))
        db.commit()
    yield


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


def csrf_of(client: TestClient, url: str = "/giris") -> str:
    html = client.get(url).text
    return re.search(r'name="csrf-token" content="([^"]+)"', html).group(1)


def login(client: TestClient, email: str, password: str) -> None:
    tok = csrf_of(client)
    r = client.post("/giris", data={"email": email, "password": password, "csrf_token": tok})
    assert r.status_code == 303, r.text


@pytest.fixture
def client():
    with TestClient(app, follow_redirects=False) as c:
        yield c


@pytest.fixture
def staff_client():
    with TestClient(app, follow_redirects=False) as c:
        login(c, *STAFF)
        yield c


def register_student(client: TestClient, no: str = "220201001", email: str = "ayse@test.edu.tr", name: str = "Ayşe Yılmaz") -> None:
    tok = csrf_of(client, "/kayit")
    r = client.post("/kayit", data={
        "full_name": name, "student_no": no, "email": email, "program": "Bilgisayar Mühendisliği",
        "advisor_name": "Doç. Dr. Test", "password": "Ogrenci123!", "password2": "Ogrenci123!", "kvkk": "1", "csrf_token": tok,
    })
    assert r.status_code == 303, r.text
