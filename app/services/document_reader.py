"""PDF / Excel belgelerinden metin, alan ve görsel konumlarını çıkarır.

Tamamen yereldir (on-prem); hiçbir veri dışarı gönderilmez.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

from pypdf import PdfReader

from app.services.form_template import FIELDS, FORM_CODE_PREFIX, SIGNATURE_REGIONS


@dataclass
class PdfContent:
    pages: list[str] = field(default_factory=list)
    # sayfa numarası -> [(x, y, genişlik, yükseklik), ...] görsel yerleşimleri
    images: dict[int, list[tuple[float, float, float, float]]] = field(default_factory=dict)
    error: str | None = None

    @property
    def text(self) -> str:
        return "\n".join(self.pages)

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def is_scanned(self) -> bool:
        """Metin katmanı yoksa belge taranmış görüntüdür (OCR / görsel model gerekir)."""
        return self.page_count > 0 and len(self.text.strip()) < 40


def read_pdf(data: bytes) -> PdfContent:
    content = PdfContent()
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:  # bozuk / şifreli PDF
        content.error = f"PDF okunamadı: {exc}"
        return content
    for i, page in enumerate(reader.pages):
        placements: list[tuple[float, float, float, float]] = []

        def visitor(op, args, cm, tm, _p=placements):
            # "Do" operatörü bir XObject'i (görsel) mevcut dönüşüm matrisiyle çizer
            if op == b"Do":
                a, _b, _c, d, e, f = cm
                _p.append((float(e), float(f), float(a), float(d)))

        try:
            text = page.extract_text(visitor_operand_before=visitor) or ""
        except Exception:
            text = ""
        content.pages.append(text)
        content.images[i] = placements
    return content


def parse_form_fields(text: str, fields: dict[str, str] | None = None) -> dict[str, str]:
    """Formdaki 'Etiket: değer' satırlarını alan sözlüğüne çevirir (varsayılan: başvuru formu alanları)."""
    values: dict[str, str] = {}
    lines = [ln.strip() for ln in text.splitlines()]
    for key, label in (fields or FIELDS).items():
        pattern = re.compile(rf"^{re.escape(label)}\s*:\s*(.*)$", re.IGNORECASE)
        for ln in lines:
            m = pattern.match(ln)
            if m:
                values[key] = m[1].strip()
                break
    m = re.search(rf"{re.escape(FORM_CODE_PREFIX)}\s*([^\n]+)", text)
    if m:
        values["form_kodu"] = m[1].strip()
    return values


def signatures_present(content: PdfContent, page_index: int = 0,
                       regions: dict[str, tuple[float, float, float, float]] | None = None) -> dict[str, bool]:
    """Şablondaki imza/kaşe bölgelerinde görsel (taranmış imza/kaşe) var mı?"""
    placements = content.images.get(page_index, [])
    result = {}
    for key, (x0, y0, x1, y1) in (regions or SIGNATURE_REGIONS).items():
        found = False
        for (x, y, w, h) in placements:
            cx, cy = x + w / 2, y + h / 2
            if x0 <= cx <= x1 and y0 <= cy <= y1 and w > 5 and h > 5:
                found = True
                break
        result[key] = found
    return result


def read_excel_headers(data: bytes) -> tuple[list[str], list[list[str]]]:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    ws = wb.active
    rows = [[("" if c is None else str(c)).strip() for c in row] for row in ws.iter_rows(values_only=True)]
    wb.close()
    if not rows:
        return [], []
    return rows[0], rows[1:]


def page_count(data: bytes) -> int | None:
    try:
        return len(PdfReader(io.BytesIO(data)).pages)
    except Exception:
        return None
