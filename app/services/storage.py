"""Güvenli dosya saklama.

* Dosyalar web kökü DIŞINDA, rastgele (UUID) adlarla saklanır; özgün dosya adı
  yalnızca veritabanında tutulur.
* Tür (sihirli bayt) ve boyut kontrolü yapılır.
* SHA-256 özeti tutulur (bütünlük / aynı dosyanın tekrar yüklenmesi tespiti).
"""
from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

from app.config import get_settings

ALLOWED = {
    "pdf": (b"%PDF", "application/pdf"),
    "xlsx": (b"PK\x03\x04", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
}


class UploadError(ValueError):
    pass


def validate(data: bytes, filename: str, allowed: tuple[str, ...] = ("pdf",)) -> tuple[str, str]:
    s = get_settings()
    if not data:
        raise UploadError("Dosya boş.")
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise UploadError(f"Dosya {s.max_upload_mb} MB sınırını aşıyor.")
    ext = Path(filename or "").suffix.lower().lstrip(".")
    if ext not in allowed:
        raise UploadError(f"Yalnızca şu türler kabul edilir: {', '.join(allowed).upper()}.")
    magic, mime = ALLOWED[ext]
    if not data.startswith(magic):
        raise UploadError("Dosya içeriği uzantısıyla uyuşmuyor.")
    return ext, mime


def save(data: bytes, ext: str) -> tuple[str, str]:
    name = f"{uuid.uuid4().hex}.{ext}"
    (get_settings().storage_dir / name).write_bytes(data)
    return name, hashlib.sha256(data).hexdigest()


def path_of(stored_name: str) -> Path:
    base = get_settings().storage_dir.resolve()
    p = (base / stored_name).resolve()
    if base not in p.parents:  # dizin geçişi (path traversal) koruması
        raise UploadError("Geçersiz dosya yolu")
    return p


def read(stored_name: str) -> bytes:
    return path_of(stored_name).read_bytes()


def delete(stored_name: str) -> None:
    p = path_of(stored_name)
    if p.exists():
        p.unlink()
