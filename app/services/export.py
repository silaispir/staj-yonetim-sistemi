"""Excel çıktıları: staj bürosu toplu gönderim listesi ve danışman aktarım listesi."""
from __future__ import annotations

import io
from datetime import datetime

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.config import get_settings
from app.models import Application
from app.services import storage

HEADER_FILL = PatternFill("solid", fgColor="1F3A5F")
HEADER_FONT = Font(bold=True, color="FFFFFF")

STAJ_BUROSU_COLUMNS = ["Sıra", "Öğrenci No", "Ad Soyad", "T.C. Kimlik No", "Telefon", "Bölüm / Program", "Staj Türü",
                       "Firma Adı", "Firma Adresi", "Firma Telefonu", "Başlangıç", "Bitiş", "İş Günü", "Cumartesi",
                       "Ücretli"]
DANISMAN_COLUMNS = ["Öğrenci No", "Ad Soyad", "Danışman", "Staj Türü", "Firma Adı", "Başlangıç", "Bitiş", "İş Günü",
                    "Komisyon Onay Tarihi", "Aktarım Tarihi"]


def _style_header(ws, ncols: int) -> None:
    for c in range(1, ncols + 1):
        cell = ws.cell(row=1, column=c)
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.freeze_panes = "A2"


def _autosize(ws) -> None:
    for col in ws.columns:
        width = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(10, width + 2), 50)


def staj_burosu_excel(apps: list[Application]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Sigorta Girişi"
    ws.append(STAJ_BUROSU_COLUMNS)
    for i, a in enumerate(apps, start=1):
        ws.append([i, a.student.student_no, a.student.full_name, a.tc_no, a.phone, a.student.program, a.internship_type,
                   a.company_name, a.company_address, a.company_phone, a.start_date.strftime("%d.%m.%Y"),
                   a.end_date.strftime("%d.%m.%Y"), a.workdays, "Evet" if a.saturday_included else "Hayır",
                   "Evet" if a.paid else "Hayır"])
    _style_header(ws, len(STAJ_BUROSU_COLUMNS))
    _autosize(ws)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


ADVISOR_LIST = "danisman_listesi.xlsx"


def advisor_list_path():
    return get_settings().storage_dir.parent / ADVISOR_LIST


def read_advisor_list() -> bytes | None:
    """Ortak liste: diskte `var/danisman_listesi.xlsx`, veritabanı saklamada aynı adlı kayıt."""
    if get_settings().storage_backend == "db":
        return storage.read_optional(ADVISOR_LIST)
    path = advisor_list_path()
    return path.read_bytes() if path.exists() else None


def append_to_advisor_list(apps: list[Application]) -> list[dict]:
    """Danışmanların not girişi için baktığı ortak listeye satır ekler."""
    current = read_advisor_list()
    if current:
        wb = load_workbook(io.BytesIO(current))
        ws = wb.active
    else:
        wb = Workbook()
        ws = wb.active
        ws.title = "Tamamlanan Stajlar"
        ws.append(DANISMAN_COLUMNS)
        _style_header(ws, len(DANISMAN_COLUMNS))
    rows = []
    now = datetime.now()
    for a in apps:
        row = {
            "Öğrenci No": a.student.student_no, "Ad Soyad": a.student.full_name, "Danışman": a.student.advisor_name or "",
            "Staj Türü": a.internship_type, "Firma Adı": a.company_name,
            "Başlangıç": a.start_date.strftime("%d.%m.%Y"), "Bitiş": a.end_date.strftime("%d.%m.%Y"),
            "İş Günü": a.workdays,
            "Komisyon Onay Tarihi": a.internship_approved_at.strftime("%d.%m.%Y") if a.internship_approved_at else "",
            "Aktarım Tarihi": now.strftime("%d.%m.%Y %H:%M"),
        }
        ws.append([row[c] for c in DANISMAN_COLUMNS])
        rows.append(row)
    _autosize(ws)
    buf = io.BytesIO()
    wb.save(buf)
    if get_settings().storage_backend == "db":
        storage.write(ADVISOR_LIST, buf.getvalue())
    else:
        advisor_list_path().write_bytes(buf.getvalue())
    return rows
