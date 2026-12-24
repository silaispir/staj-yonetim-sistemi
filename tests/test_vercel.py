"""Vercel (geçici disk) uyarlaması ve oturumun kişiye bağlanması."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.config import DEFAULT_SECRET, Settings, _apply_vercel, get_settings, normalize_db_url
from app.models import User
from app.services import export, sample_docs, storage
from tests.conftest import register_student


def test_vercelde_varsayilan_anahtar_reddedilir():
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        _apply_vercel(Settings(secret_key=DEFAULT_SECRET))


def test_vercelde_yalnizca_gecici_klasore_yazilir():
    s = Settings(secret_key="x" * 40, max_upload_mb=20, secure_cookies=False, database_url="sqlite:///var/staj.db")
    _apply_vercel(s)
    assert s.storage_dir.name == "uploads" and s.storage_dir.parent.name == "staj"
    assert s.database_url.endswith("/staj/staj.db") and s.storage_backend == "disk"
    assert s.secure_cookies and s.ephemeral and s.max_upload_mb == 4


def test_vercelde_postgresql_baglanirsa_kayitlar_kalicidir():
    s = Settings(secret_key="x" * 40, seed_demo_data=True,
                 database_url="postgres://kisi:parola@db.ornek.test/staj?sslmode=require")
    _apply_vercel(s)
    assert not s.ephemeral and s.public_demo        # kayıtlar kalıcı; demo hesapları ortak olduğu için uyarı sürer
    assert s.storage_backend == "db"                # dosyalar geçici diske değil veritabanına
    assert normalize_db_url(s.database_url).startswith("postgresql+psycopg://kisi:parola@db.ornek.test/")
    assert normalize_db_url("sqlite:///x.db") == "sqlite:///x.db"


def test_dosyalar_veritabaninda_saklanabilir(monkeypatch):
    monkeypatch.setattr(get_settings(), "storage_backend", "db")
    name, digest = storage.save(b"%PDF-1.4 deneme", "pdf")
    assert storage.read(name) == b"%PDF-1.4 deneme" and len(digest) == 64
    assert not (get_settings().storage_dir / name).exists()        # diske yazılmadı
    storage.write(name, b"%PDF-1.4 yeni")                           # aynı adla üzerine yazılır
    assert storage.read(name) == b"%PDF-1.4 yeni"
    storage.delete(name)
    assert storage.read_optional(name) is None
    with pytest.raises(FileNotFoundError):
        storage.read(name)
    assert export.read_advisor_list() is None


def test_yazi_tipi_projeyle_gelir():
    assert "assets" in sample_docs.FONT_PATH


def test_oturum_ayni_numarayi_alan_baska_kisiye_gecmez(client, db):
    register_student(client)
    assert client.get("/basvurularim").status_code == 200
    # Veritabanı sıfırlanmış ve aynı kimlik numarası başkasına verilmiş gibi
    u = db.scalar(select(User).where(User.email == "ayse@test.edu.tr"))
    u.email = "baska@test.edu.tr"
    db.commit()
    r = client.get("/basvurularim")
    assert r.status_code == 303 and r.headers["location"].startswith("/giris")
