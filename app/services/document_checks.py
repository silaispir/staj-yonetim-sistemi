"""Staj başvuru evrakı ön kontrolü (28 maddelik kontrol listesi).

Tasarım ilkesi — "YZ algılar, kod karar verir":
  * Yapay zekâ (Claude / yerel LLM) yalnızca *algılama* yapar: taranmış belgeyi
    okur, alanları çıkarır, imza/kaşe var mı bakar.
  * Kararı her zaman bu dosyadaki deterministik kurallar verir (T.C. kimlik
    algoritması, takvim hesabı, form sürümü...). Böylece sonuç açıklanabilir,
    denetlenebilir ve tekrarlanabilir olur; LLM "uydurma" yapsa bile hesap
    hatası oluşmaz.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Callable

from app.config import get_settings
from app.services.calendar import get_calendar
from app.services.document_reader import (
    PdfContent,
    parse_form_fields,
    read_excel_headers,
    read_pdf,
    signatures_present,
)
from app.services.form_template import EXCEL_REQUIRED_COLUMNS, SECTIONS, SIGNATURE_LABELS

GECTI, KALDI, BELIRSIZ = "gecti", "kaldi", "belirsiz"


# --- yardımcı doğrulayıcılar --------------------------------------------------
def tr_lower(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower().strip()


def similar(a: str | None, b: str | None, threshold: float = 0.85) -> bool:
    if not a or not b:
        return False
    a, b = re.sub(r"\s+", " ", tr_lower(a)), re.sub(r"\s+", " ", tr_lower(b))
    return a == b or difflib.SequenceMatcher(None, a, b).ratio() >= threshold


def valid_tc(tc: str | None) -> bool:
    if not tc or not re.fullmatch(r"[1-9]\d{10}", tc):
        return False
    d = [int(c) for c in tc]
    d10 = ((d[0] + d[2] + d[4] + d[6] + d[8]) * 7 - (d[1] + d[3] + d[5] + d[7])) % 10
    return d10 == d[9] and sum(d[:10]) % 10 == d[10]


def digits(s: str | None) -> str:
    return re.sub(r"\D", "", s or "")


def normalize_phone(s: str | None) -> str:
    n = digits(s)
    if n.startswith("90") and len(n) == 12:
        n = n[2:]
    if n.startswith("0") and len(n) == 11:
        n = n[1:]
    return n


def valid_mobile(s: str | None) -> bool:
    return bool(re.fullmatch(r"5\d{9}", normalize_phone(s)))


def valid_landline_or_mobile(s: str | None) -> bool:
    return bool(re.fullmatch(r"[2-5]\d{9}", normalize_phone(s)))


def valid_email(s: str | None) -> bool:
    return bool(s and re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", s.strip()))


def parse_date(s: str | None) -> date | None:
    if not s:
        return None
    s = s.strip()
    for f in ("%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            continue
    return None


# --- veri yapıları --------------------------------------------------------------
@dataclass
class CheckResult:
    id: str
    group: str
    title: str
    severity: str  # "kritik" | "uyari"
    status: str    # gecti | kaldi | belirsiz
    message: str
    source: str = "kural"


@dataclass
class CheckContext:
    form: dict                      # öğrencinin web formuna girdiği bilgiler
    doc: dict                       # belgeden okunan alanlar
    pdf: PdfContent
    signatures: dict[str, bool | None]
    has_ek2: bool
    excel: tuple[list[str], list[list[str]]] | None
    submitted_on: date
    ai_notes: list[str]


CheckFn = Callable[[CheckContext], tuple[str, str]]


@dataclass
class CheckDef:
    id: str
    group: str
    title: str
    severity: str
    fn: CheckFn


def _field_match(key: str, form_key: str, label: str, fuzzy: bool = True) -> CheckFn:
    def fn(c: CheckContext):
        doc_val, form_val = c.doc.get(key), c.form.get(form_key)
        if not doc_val:
            return KALDI, f"Belgede '{label}' alanı boş veya okunamadı."
        ok = similar(doc_val, form_val) if fuzzy else digits(doc_val) == digits(form_val)
        return (GECTI, f"{label} belge ile uyumlu.") if ok else (KALDI, f"Belgedeki {label} ('{doc_val}') sistemdeki bilgiyle ('{form_val}') uyuşmuyor.")
    return fn


def _required(key: str, label: str, validator: Callable[[str], bool] | None = None, hint: str = "") -> CheckFn:
    def fn(c: CheckContext):
        val = c.doc.get(key)
        if not val:
            return KALDI, f"'{label}' alanı boş bırakılmış."
        if validator and not validator(val):
            return KALDI, f"'{label}' geçersiz görünüyor ('{val}'). {hint}".strip()
        return GECTI, f"{label} dolu ve geçerli."
    return fn


def _form_version(c: CheckContext):
    expected = get_settings().current_form_version
    code = c.doc.get("form_kodu")
    if not code:
        return KALDI, "Form numarası/revizyonu bulunamadı. Bölüm sayfasındaki güncel formu kullanın."
    if tr_lower(code) != tr_lower(expected):
        return KALDI, f"Eski form sürümü kullanılmış ('{code}'). Güncel sürüm: {expected}."
    return GECTI, f"Güncel form sürümü ({expected})."


def _layout(c: CheckContext):
    if c.pdf.error:
        return KALDI, c.pdf.error
    if c.pdf.page_count != 1:
        return KALDI, f"Form tek sayfa olmalı; yüklenen belge {c.pdf.page_count} sayfa. Sayfa düzeni bozulmuş olabilir."
    missing = [s for s in SECTIONS if s not in c.pdf.text.upper()]
    if missing and not c.pdf.is_scanned:
        return KALDI, f"Formda şu bölümler eksik/bozuk: {', '.join(missing)}."
    return GECTI, "Sayfa düzeni ve bölümler tam."


def _tc_valid(c: CheckContext):
    tc = digits(c.doc.get("tc_no"))
    if not tc:
        return KALDI, "T.C. kimlik numarası okunamadı."
    return (GECTI, "T.C. kimlik numarası algoritmik olarak geçerli.") if valid_tc(tc) else (KALDI, f"T.C. kimlik numarası ({tc}) geçersiz (kontrol haneleri tutmuyor).")


def _dates_match(c: CheckContext):
    s, e = parse_date(c.doc.get("baslangic")), parse_date(c.doc.get("bitis"))
    if not s or not e:
        return KALDI, "Staj başlangıç/bitiş tarihleri belgede okunamadı veya biçimi hatalı (GG.AA.YYYY)."
    if s != c.form["start_date"] or e != c.form["end_date"]:
        return KALDI, (f"Belgedeki tarihler ({s:%d.%m.%Y} – {e:%d.%m.%Y}) sistemde girilen tarihlerle "
                       f"({c.form['start_date']:%d.%m.%Y} – {c.form['end_date']:%d.%m.%Y}) uyuşmuyor.")
    return GECTI, "Tarihler belge ile uyumlu."


def _workday_consistency(c: CheckContext):
    cal = get_calendar()
    s, e = c.form["start_date"], c.form["end_date"]
    sat = c.form.get("saturday_included", False)
    actual = cal.count_workdays(s, e, sat)
    declared = digits(c.doc.get("is_gunu"))
    if not declared:
        return KALDI, "Belgede toplam iş günü yazılmamış."
    if int(declared) != actual:
        return KALDI, f"Belgedeki iş günü ({declared}) takvime göre hesaplanan değerle ({actual}) uyuşmuyor (resmî tatiller düşülerek)."
    return GECTI, f"İş günü sayısı doğru ({actual})."


def _min_workdays(c: CheckContext):
    s = get_settings()
    actual = get_calendar().count_workdays(c.form["start_date"], c.form["end_date"], c.form.get("saturday_included", False))
    if actual < s.min_internship_workdays:
        return KALDI, f"Staj süresi en az {s.min_internship_workdays} iş günü olmalı (hesaplanan {actual})."
    if actual > s.max_internship_workdays:
        return KALDI, f"Staj süresi en fazla {s.max_internship_workdays} iş günü olabilir (hesaplanan {actual})."
    return GECTI, f"Süre yönergeye uygun ({actual} iş günü)."


def _academic_calendar(c: CheckContext):
    cal = get_calendar()
    s, e = c.form["start_date"], c.form["end_date"]
    sat = c.form.get("saturday_included", False)
    msgs = []
    if not cal.is_workday(s, sat):
        msgs.append("başlangıç günü iş günü değil")
    if not cal.is_workday(e, sat):
        msgs.append("bitiş günü iş günü değil")
    if cal.windows and not cal.window_for(s, e):
        conflicts = cal.conflicting_periods(s, e)
        msgs.append("staj dönemi dışında" + (f" ({', '.join(p.name for p in conflicts)} ile çakışıyor)" if conflicts else ""))
    return (KALDI, "Akademik takvime aykırı: " + "; ".join(msgs) + ".") if msgs else (GECTI, "Akademik takvime uygun.")


def _lead_time(c: CheckContext):
    need = get_settings().min_days_before_start
    diff = (c.form["start_date"] - c.submitted_on).days
    if diff < need:
        return KALDI, f"Başvuru staj başlangıcından en az {need} gün önce yapılmalı (kalan {diff} gün)."
    return GECTI, f"Başvuru zamanında yapıldı ({diff} gün önce)."


def _saturday(c: CheckContext):
    val = tr_lower(c.doc.get("cumartesi", ""))
    if val not in ("evet", "hayır", "hayir"):
        return KALDI, "Cumartesi çalışma durumu (Evet/Hayır) belirtilmemiş."
    doc_sat = val == "evet"
    if doc_sat != bool(c.form.get("saturday_included")):
        return KALDI, "Cumartesi çalışma beyanı sistemdeki bilgiyle uyuşmuyor."
    return GECTI, "Cumartesi çalışma beyanı tutarlı."


def _form_date(c: CheckContext):
    d = parse_date(c.doc.get("duzenleme_tarihi"))
    if not d:
        return KALDI, "Form düzenleme tarihi yok veya okunamadı."
    if d > c.form["start_date"]:
        return KALDI, "Form düzenleme tarihi staj başlangıcından sonra olamaz."
    if (c.submitted_on - d).days > 180:
        return KALDI, f"Form {d:%d.%m.%Y} tarihli; 6 aydan eski formlar kabul edilmez."
    return GECTI, "Form düzenleme tarihi uygun."


def _signature(key: str) -> CheckFn:
    label = SIGNATURE_LABELS[key]

    def fn(c: CheckContext):
        v = c.signatures.get(key)
        if v is None:
            return BELIRSIZ, f"{label} otomatik doğrulanamadı (taranmış belge) — komisyon kontrol edecek."
        return (GECTI, f"{label} mevcut.") if v else (KALDI, f"{label} eksik.")
    return fn


def _ek2(c: CheckContext):
    if not c.form.get("paid"):
        return GECTI, "Ücretli staj değil; Ek-2 gerekmiyor."
    return (GECTI, "Ek-2 ücret formu yüklendi.") if c.has_ek2 else (KALDI, "Ücretli stajlarda Ek-2 ücret formu zorunludur.")


def _excel(c: CheckContext):
    if c.excel is None:
        return KALDI, "Öğrenci bilgi Excel dosyası yüklenmemiş."
    headers, rows = c.excel
    missing = [col for col in EXCEL_REQUIRED_COLUMNS if not any(similar(col, h, 0.9) for h in headers)]
    if missing:
        return KALDI, f"Excel dosyasında eksik sütunlar: {', '.join(missing)}."
    if not rows or not any(any(r) for r in rows):
        return KALDI, "Excel dosyasında veri satırı yok."
    return GECTI, "Excel dosyası gerekli sütunları içeriyor."


CHECKS: list[CheckDef] = [
    CheckDef("form_surumu", "Belge", "Güncel form sürümü kullanılmış", "kritik", _form_version),
    CheckDef("sayfa_duzeni", "Belge", "Sayfa düzeni bozulmamış, tüm bölümler mevcut", "kritik", _layout),
    CheckDef("ad_soyad", "Öğrenci", "Ad soyad sistemdeki bilgiyle aynı", "kritik", _field_match("ad_soyad", "full_name", "Ad soyad")),
    CheckDef("ogrenci_no", "Öğrenci", "Öğrenci numarası doğru", "kritik", _field_match("ogrenci_no", "student_no", "Öğrenci numarası", fuzzy=False)),
    CheckDef("tc_gecerli", "Öğrenci", "T.C. kimlik numarası geçerli", "kritik", _tc_valid),
    CheckDef("tc_ayni", "Öğrenci", "T.C. kimlik numarası sistemdekiyle aynı", "kritik", _field_match("tc_no", "tc_no", "T.C. kimlik no", fuzzy=False)),
    CheckDef("telefon", "Öğrenci", "Cep telefonu geçerli", "uyari", _required("telefon", "Cep telefonu", valid_mobile, "05XX XXX XX XX biçiminde olmalı.")),
    CheckDef("program", "Öğrenci", "Bölüm/program bilgisi dolu", "uyari", _required("program", "Bölüm / Program")),
    CheckDef("staj_turu", "Öğrenci", "Staj türü belirtilmiş", "uyari", _required("staj_turu", "Staj türü")),
    CheckDef("firma_adi", "İşyeri", "Firma adı sistemdekiyle uyumlu", "kritik", _field_match("firma_adi", "company_name", "Firma adı")),
    CheckDef("firma_adres", "İşyeri", "Firma adresi dolu", "kritik", _required("firma_adres", "Firma adresi")),
    CheckDef("firma_telefon", "İşyeri", "Firma telefonu geçerli", "uyari", _required("firma_telefon", "Firma telefonu", valid_landline_or_mobile)),
    CheckDef("firma_eposta", "İşyeri", "Firma e-posta adresi geçerli", "uyari", _required("firma_eposta", "Firma e-posta", valid_email)),
    CheckDef("vergi_no", "İşyeri", "Vergi numarası mevcut (10/11 hane)", "kritik", _required("vergi_no", "Vergi numarası", lambda v: len(digits(v)) in (10, 11))),
    CheckDef("yetkili", "İşyeri", "Yetkili adı soyadı dolu", "kritik", _required("yetkili", "Yetkili adı soyadı")),
    CheckDef("yetkili_unvan", "İşyeri", "Yetkili unvanı dolu", "uyari", _required("yetkili_unvan", "Yetkili unvanı")),
    CheckDef("tarihler", "Tarih", "Başlangıç/bitiş tarihleri sistemdekiyle aynı", "kritik", _dates_match),
    CheckDef("is_gunu", "Tarih", "İş günü sayısı takvime göre doğru", "kritik", _workday_consistency),
    CheckDef("min_sure", "Tarih", "Asgari/azami staj süresi sağlanıyor", "kritik", _min_workdays),
    CheckDef("akademik_takvim", "Tarih", "Akademik takvime uygun (ders/sınav çakışması yok)", "kritik", _academic_calendar),
    CheckDef("basvuru_zamani", "Tarih", "Başvuru zamanında yapılmış", "uyari", _lead_time),
    CheckDef("cumartesi", "Tarih", "Cumartesi çalışma beyanı tutarlı", "uyari", _saturday),
    CheckDef("form_tarihi", "Tarih", "Form düzenleme tarihi geçerli", "uyari", _form_date),
    CheckDef("ogrenci_imza", "İmza / Onay", "Öğrenci imzası var", "kritik", _signature("ogrenci_imza")),
    CheckDef("firma_imza", "İmza / Onay", "İşyeri yetkilisi imzası var", "kritik", _signature("firma_imza")),
    CheckDef("firma_kase", "İmza / Onay", "İşyeri kaşesi var", "kritik", _signature("firma_kase")),
    CheckDef("ek2", "Ekler", "Ücretli stajda Ek-2 formu yüklenmiş", "kritik", _ek2),
    CheckDef("excel", "Ekler", "Öğrenci bilgi Excel dosyası uygun", "uyari", _excel),
]


# Belgeden okunan değere bağlı kontroller (taranmış belgede okunamazsa "belirsiz" olur)
DOC_DEPENDENT = {"form_surumu", "ad_soyad", "ogrenci_no", "tc_gecerli", "tc_ayni", "telefon", "program", "staj_turu",
                 "firma_adi", "firma_adres", "firma_telefon", "firma_eposta", "vergi_no", "yetkili", "yetkili_unvan",
                 "tarihler", "is_gunu", "cumartesi", "form_tarihi"}


def run_checks(
    form: dict,
    pdf_bytes: bytes,
    *,
    ek2_bytes: bytes | None = None,
    excel_bytes: bytes | None = None,
    submitted_on: date | None = None,
    provider=None,
) -> dict:
    """Tüm kontrolleri çalıştırır ve JSON'a dönüştürülebilir bir rapor döndürür."""
    pdf = read_pdf(pdf_bytes)
    doc_fields = parse_form_fields(pdf.text) if not pdf.is_scanned else {}
    signatures: dict[str, bool | None] = signatures_present(pdf) if not pdf.is_scanned else {k: None for k in SIGNATURE_LABELS}
    ai_notes: list[str] = []
    used_ai = None

    # Taranmış belgede ya da görsel yetenekli bir sağlayıcı varsa YZ'den algılama iste
    if provider is not None and provider.can_read_documents and (pdf.is_scanned or provider.has_vision):
        try:
            perception = provider.read_application_document(pdf_bytes, pdf.text)
            used_ai = provider.name
            for k, v in (perception.get("fields") or {}).items():
                if v and not doc_fields.get(k):
                    doc_fields[k] = str(v)
            # Dijital (metin katmanlı) formda imza alanı tespiti şablondan yapılır ve
            # kesindir; YZ'nin görsel tespiti yalnızca taranmış belgede kullanılır.
            if pdf.is_scanned:
                for k, v in (perception.get("signatures") or {}).items():
                    if k in signatures and v is not None:
                        signatures[k] = bool(v)
            ai_notes = [str(n) for n in (perception.get("notes") or [])][:10]
        except Exception as exc:  # YZ hatası ön kontrolü durdurmamalı
            ai_notes = [f"Yapay zekâ servisine ulaşılamadı, yalnızca kural tabanlı kontrol yapıldı ({type(exc).__name__})."]

    excel = None
    if excel_bytes:
        try:
            excel = read_excel_headers(excel_bytes)
        except Exception:
            excel = ([], [])

    ctx = CheckContext(form=form, doc=doc_fields, pdf=pdf, signatures=signatures, has_ek2=bool(ek2_bytes),
                       excel=excel, submitted_on=submitted_on or date.today(), ai_notes=ai_notes)
    results: list[CheckResult] = []
    unreadable = pdf.is_scanned and not doc_fields
    for chk in CHECKS:
        try:
            status, msg = chk.fn(ctx)
        except Exception as exc:
            status, msg = BELIRSIZ, f"Kontrol çalıştırılamadı: {exc}"
        if unreadable and chk.id in DOC_DEPENDENT and status == KALDI:
            # Taranmış belge okunamadıysa "eksik" demek haksızlık olur: komisyona bırak
            status, msg = BELIRSIZ, "Taranmış belge otomatik okunamadı (OCR/YZ gerekli) — komisyon kontrol edecek."
        source = "kural"
        if chk.id in SIGNATURE_LABELS and used_ai and pdf.is_scanned:
            source = f"yz:{used_ai}"
        results.append(CheckResult(chk.id, chk.group, chk.title, chk.severity, status, msg, source))

    critical_fail = [r for r in results if r.status == KALDI and r.severity == "kritik"]
    summary = {s: sum(1 for r in results if r.status == s) for s in (GECTI, KALDI, BELIRSIZ)}
    return {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "provider": used_ai or "kural",
        "is_scanned": pdf.is_scanned,
        "decision": "duzeltme" if critical_fail else "inceleme",
        "summary": summary,
        "total": len(results),
        "results": [asdict(r) for r in results],
        "extracted": {k: v for k, v in doc_fields.items()},
        "ai_notes": ai_notes,
    }
