"""Güvenli dosya saklama.

* Dosyalar web kökü DIŞINDA, rastgele (UUID) adlarla saklanır; özgün dosya adı
  yalnızca veritabanında tutulur.
* Tür (sihirli bayt) ve boyut kontrolü yapılır.
* SHA-256 özeti tutulur (bütünlük / aynı dosyanın tekrar yüklenmesi tespiti).
* `STORAGE_BACKEND=db` ise içerik diske değil veritabanına (`stored_files`) yazılır: Vercel gibi
  kalıcı diski olmayan barındırmalarda belgeler böylece kaybolmaz.
"""
from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

from app.config import get_settings
from app.database import SessionLocal
from app.models import StoredFile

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


def _in_db() -> bool:
    return get_settings().storage_backend == "db"


def write(name: str, data: bytes) -> None:
    """Dosyayı verilen adla yazar (varsa üzerine)."""
    if not _in_db():
        path_of(name).write_bytes(data)
        return
    with SessionLocal() as db:
        db.merge(StoredFile(name=name, data=data, size=len(data)))
        db.commit()


def save(data: bytes, ext: str) -> tuple[str, str]:
    name = f"{uuid.uuid4().hex}.{ext}"
    write(name, data)
    return name, hashlib.sha256(data).hexdigest()


def path_of(stored_name: str) -> Path:
    base = get_settings().storage_dir.resolve()
    p = (base / stored_name).resolve()
    if base not in p.parents:  # dizin geçişi (path traversal) koruması
        raise UploadError("Geçersiz dosya yolu")
    return p


def read_optional(stored_name: str) -> bytes | None:
    if not _in_db():
        p = path_of(stored_name)
        return p.read_bytes() if p.exists() else None
    with SessionLocal() as db:
        row = db.get(StoredFile, stored_name)
        return bytes(row.data) if row else None


def read(stored_name: str) -> bytes:
    data = read_optional(stored_name)
    if data is None:
        raise FileNotFoundError(stored_name)
    return data


def delete(stored_name: str) -> None:
    if not _in_db():
        p = path_of(stored_name)
        if p.exists():
            p.unlink()
        return
    with SessionLocal() as db:
        row = db.get(StoredFile, stored_name)
        if row:
            db.delete(row)
            db.commit()
