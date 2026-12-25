"""Demo verisini sıfırlama, yapay zekâ açıklama sayfası ve asistanın görünümü."""
from __future__ import annotations

import pytest
from sqlalchemy import func, select

from app import seed
from app.config import get_settings
from app.models import Application, AuditLog, Document, Role, User
from app.security import hash_password
from app.services import storage
from tests.conftest import STAFF, csrf_of, login


@pytest.fixture
def demo(db):
    """Demo kurulumu: SEED_DEMO_DATA açık ve demo komisyon hesabı var."""
    s = get_settings()
    old, s.seed_demo_data = s.seed_demo_data, True
    db.add(User(role=Role.KOMISYON, email=seed.STAFF_EMAIL, full_name="Demo Komisyon",
                password_hash=hash_password(seed.STAFF_PASSWORD)))
    db.commit()
    yield
    s.seed_demo_data = old


def _reset(client, word: str):
    tok = csrf_of(client, "/komisyon/ayarlar")
    return client.post("/komisyon/demo-sifirla", data={"onay": word, "csrf_token": tok})


def test_demo_sifirlama_ilk_hale_dondurur(client, demo, db):
    db.add(User(role=Role.OGRENCI, email="gecici@test.edu.tr", full_name="Geçici Kayıt", password_hash="x"))
    db.commit()
    login(client, seed.STAFF_EMAIL, seed.STAFF_PASSWORD)
    assert "Demo verisini sıfırla" in client.get("/komisyon/ayarlar").text

    # Onay sözcüğü yazılmadan hiçbir şey silinmez
    assert _reset(client, "evet").headers["location"] == "/komisyon/ayarlar"
    assert db.scalar(select(User.id).where(User.email == "gecici@test.edu.tr")) is not None
    db.rollback()  # açık sorgu oturumu PostgreSQL'de tabloları kilitli tutar; sıfırlamadan önce kapatılır

    r = _reset(client, "sıfırla")
    assert r.status_code == 303 and r.headers["location"] == "/komisyon"
    assert db.scalar(select(User.id).where(User.email == "gecici@test.edu.tr")) is None  # sonradan eklenen kayıt gitti
    assert db.scalar(select(func.count(User.id))) == 2 + len(seed.DEMO_STUDENTS)
    assert db.scalar(select(func.count(Application.id))) == len(seed.DEMO_STUDENTS)
    docs = db.scalars(select(Document)).all()
    assert docs and all(storage.read(d.stored_name) for d in docs)                       # belgeler yeniden yazıldı
    assert db.scalar(select(AuditLog.id).where(AuditLog.action == "demo_sifirlandi")) is not None
    assert client.get("/komisyon").status_code == 200                                     # oturum açık kalır


def test_gercek_kurulumda_sifirlama_kapalidir(staff_client, db):
    """Demo verisi kullanmayan kurulumda düğme görünmez, istek de reddedilir; kayıtlara dokunulmaz."""
    assert "Demo verisini sıfırla" not in staff_client.get("/komisyon/ayarlar").text
    assert _reset(staff_client, "SIFIRLA").status_code == 404
    s = get_settings()
    old, s.seed_demo_data = s.seed_demo_data, True   # ayar açık kalmış ama demo hesabı yok: yine kapalı
    try:
        assert _reset(staff_client, "SIFIRLA").status_code == 404
    finally:
        s.seed_demo_data = old
    assert db.scalar(select(User.id).where(User.email == STAFF[0])) is not None


def test_ogrenci_sifirlayamaz(client, demo, db):
    db.add(User(role=Role.OGRENCI, email="ogr@test.edu.tr", full_name="Öğrenci Bir", password_hash=hash_password("Ogrenci123!")))
    db.commit()
    login(client, "ogr@test.edu.tr", "Ogrenci123!")
    tok = csrf_of(client, "/basvurularim")
    r = client.post("/komisyon/demo-sifirla", data={"onay": "SIFIRLA", "csrf_token": tok})
    assert r.status_code == 403
    assert db.scalar(select(func.count(Application.id))) == 0  # demo verisi kurulmadı


def test_yapay_zeka_sayfasi_ve_asistanin_yuzu(client):
    page = client.get("/yapay-zeka").text
    assert "Şu an etkin: Kural tabanlı" in page and "kararı kod verir" in page
    home = client.get("/").text
    assert 'href="/yapay-zeka"' in home                      # alt bilgiden ulaşılır
    assert "Asistana sor" in home and 'class="bot ' in home  # düğmede asistanın yüzü ve adı var
    assert "ben Staj Asistanı" in home and "İnsan değilim" in home
