"""Akademik takvim ve iş günü hesapları.

Chatbot'un "Ne zaman staj yapabilirim?", "1 Temmuz'da başlarsam ne zaman biter?"
gibi sorularına *hesaplayarak* (uydurmadan) cevap vermesi bu modüle dayanır.
Ayrıca başvuru ön kontrolündeki tarih kuralları da buradan beslenir.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from app.config import get_settings

TR_MONTHS = {
    "ocak": 1, "şubat": 2, "subat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "mayis": 5,
    "haziran": 6, "temmuz": 7, "ağustos": 8, "agustos": 8, "eylül": 9, "eylul": 9,
    "ekim": 10, "kasım": 11, "kasim": 11, "aralık": 12, "aralik": 12,
}
TR_MONTH_NAMES = ["", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz",
                  "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
TR_DAY_NAMES = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


def fmt(d: date) -> str:
    return f"{d.day} {TR_MONTH_NAMES[d.month]} {d.year} {TR_DAY_NAMES[d.weekday()]}"


@dataclass(frozen=True)
class Period:
    name: str
    start: date
    end: date
    kind: str = ""

    def contains(self, d: date) -> bool:
        return self.start <= d <= self.end

    def overlaps(self, start: date, end: date) -> bool:
        return self.start <= end and start <= self.end


@dataclass(frozen=True)
class Holiday:
    day: date
    name: str
    half_day: bool = False


class AcademicCalendar:
    def __init__(self, data: dict):
        self.year_label: str = data.get("akademik_yil", "")
        self.periods = [Period(p["ad"], date.fromisoformat(p["baslangic"]), date.fromisoformat(p["bitis"]), p.get("tur", ""))
                        for p in data.get("donemler", [])]
        self.windows = [Period(p["ad"], date.fromisoformat(p["baslangic"]), date.fromisoformat(p["bitis"]), "staj")
                        for p in data.get("staj_donemleri", [])]
        self.holidays = {h.day: h for h in (Holiday(date.fromisoformat(x["tarih"]), x["ad"], x.get("yarim_gun", False))
                                            for x in data.get("resmi_tatiller", []))}

    # --- temel iş günü işlemleri -------------------------------------------
    def is_holiday(self, d: date) -> bool:
        h = self.holidays.get(d)
        return bool(h and not h.half_day)  # yarım gün arifeler iş günü sayılır

    def is_workday(self, d: date, saturday: bool = False) -> bool:
        if d.weekday() == 6 or (d.weekday() == 5 and not saturday):
            return False
        return not self.is_holiday(d)

    def count_workdays(self, start: date, end: date, saturday: bool = False) -> int:
        if end < start:
            return 0
        return sum(1 for i in range((end - start).days + 1) if self.is_workday(start + timedelta(days=i), saturday))

    def add_workdays(self, start: date, n: int, saturday: bool = False) -> date:
        """`start` gününden itibaren (dahil) `n` iş günü sonra biten tarihi döndürür."""
        if n <= 0:
            raise ValueError("İş günü sayısı pozitif olmalı")
        d, counted = start, 0
        while True:
            if self.is_workday(d, saturday):
                counted += 1
                if counted == n:
                    return d
            d += timedelta(days=1)

    def next_workday(self, d: date, saturday: bool = False) -> date:
        while not self.is_workday(d, saturday):
            d += timedelta(days=1)
        return d

    def holidays_between(self, start: date, end: date) -> list[Holiday]:
        return [h for day, h in sorted(self.holidays.items()) if start <= day <= end]

    def window_for(self, start: date, end: date) -> Period | None:
        for w in self.windows:
            if w.start <= start and end <= w.end:
                return w
        return None

    def conflicting_periods(self, start: date, end: date) -> list[Period]:
        """Stajın çakıştığı ders/sınav dönemleri."""
        return [p for p in self.periods if p.kind in ("ders", "sinav") and p.overlaps(start, end)]

    # --- doğrulama -----------------------------------------------------------
    def validate(self, start: date, end: date, saturday: bool = False, declared_workdays: int | None = None) -> list[str]:
        s = get_settings()
        problems: list[str] = []
        if end < start:
            return ["Bitiş tarihi başlangıç tarihinden önce olamaz."]
        if not self.is_workday(start, saturday):
            problems.append(f"Başlangıç tarihi ({fmt(start)}) iş günü değil.")
        if not self.is_workday(end, saturday):
            problems.append(f"Bitiş tarihi ({fmt(end)}) iş günü değil.")
        actual = self.count_workdays(start, end, saturday)
        if declared_workdays is not None and actual != declared_workdays:
            problems.append(f"Beyan edilen iş günü ({declared_workdays}) ile takvime göre hesaplanan iş günü ({actual}) uyuşmuyor.")
        if actual < s.min_internship_workdays:
            problems.append(f"Staj süresi en az {s.min_internship_workdays} iş günü olmalı (hesaplanan: {actual}).")
        if actual > s.max_internship_workdays:
            problems.append(f"Staj süresi en fazla {s.max_internship_workdays} iş günü olabilir (hesaplanan: {actual}).")
        if self.windows and not self.window_for(start, end):
            conflicts = self.conflicting_periods(start, end)
            detail = ", ".join(p.name for p in conflicts) if conflicts else "tanımlı staj dönemlerinin dışında"
            problems.append(f"Staj tarihleri izin verilen staj dönemine uymuyor ({detail}).")
        return problems

    def upcoming_windows(self, today: date | None = None) -> list[Period]:
        today = today or date.today()
        return [w for w in self.windows if w.end >= today] or self.windows[-1:]

    def describe_windows(self) -> str:
        lines = [f"{self.year_label} akademik yılı için staj yapılabilecek dönemler:"]
        for w in self.upcoming_windows():
            wd = self.count_workdays(w.start, w.end)
            lines.append(f"• {w.name}: {fmt(w.start)} – {fmt(w.end)} (hafta içi {wd} iş günü)")
        return "\n".join(lines)


@lru_cache
def get_calendar() -> AcademicCalendar:
    path: Path = get_settings().knowledge_dir / "akademik_takvim.json"
    return AcademicCalendar(json.loads(path.read_text(encoding="utf-8")))


# --- Doğal dilden tarih çıkarma (chatbot için) ---------------------------------
_NUM_DATE = re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b")
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_TXT_DATE = re.compile(r"\b(\d{1,2})\s+(" + "|".join(TR_MONTHS) + r")(?:\s+(\d{4}))?", re.IGNORECASE)


def extract_dates(text: str, default_year: int | None = None) -> list[date]:
    found: list[tuple[int, date]] = []
    for m in _ISO_DATE.finditer(text):
        try:
            found.append((m.start(), date(int(m[1]), int(m[2]), int(m[3]))))
        except ValueError:
            pass
    for m in _NUM_DATE.finditer(text):
        try:
            found.append((m.start(), date(int(m[3]), int(m[2]), int(m[1]))))
        except ValueError:
            pass
    for m in _TXT_DATE.finditer(text.lower()):
        year = int(m[3]) if m[3] else (default_year or date.today().year)
        try:
            found.append((m.start(), date(year, TR_MONTHS[m[2].lower()], int(m[1]))))
        except ValueError:
            pass
    return [d for _, d in sorted(found, key=lambda x: x[0])]


_WORKDAY_N = re.compile(r"(\d{1,3})\s*(?:iş\s*günü|is\s*gunu|işgünü|gün)", re.IGNORECASE)


def extract_workday_count(text: str) -> int | None:
    m = _WORKDAY_N.search(text)
    return int(m[1]) if m else None
