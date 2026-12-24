"""Vercel (geçici disk) uyarlaması ve oturumun kişiye bağlanması."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.config import DEFAULT_SECRET, Settings, _apply_vercel
from app.models import User
from app.services import sample_docs
from tests.conftest import register_student


def test_vercelde_varsayilan_anahtar_reddedilir():
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        _apply_vercel(Settings(secret_key=DEFAULT_SECRET))


def test_vercelde_yalnizca_gecici_klasore_yazilir():
    s = Settings(secret_key="x" * 40, max_upload_mb=20, secure_cookies=False)
    _apply_vercel(s)
    assert s.storage_dir.name == "uploads" and s.storage_dir.parent.name == "staj"
    assert s.database_url.endswith("/staj/staj.db")
    assert s.secure_cookies and s.ephemeral and s.max_upload_mb == 4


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
