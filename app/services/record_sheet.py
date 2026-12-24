"""Staj sicil fişi (STJ-F03) ön kontrolü — 15 madde.

Başvuru formundaki ilkeyle aynıdır ("YZ algılar, kod karar verir"): yapay zekâ
yalnızca taranmış fişi okur; kararı buradaki kurallar verir. Fiş, komisyonun
onayladığı başvurudaki bilgilerle karşılaştırılır.

Sicil fişi işyerinden mühürlü zarfla, yani kâğıt olarak gelir. Komisyon tarayıp
yüklediğinde belge çoğunlukla görüntüdür: metin katmanı yoksa ve görsel okuyabilen
bir sağlayıcı seçili değilse maddeler "komisyon kontrolü" olarak işaretlenir,
sistem tahmin yürütmez.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Callable

from app.config import get_settings
from app.services.document_checks import BELIRSIZ, GECTI, KALDI, CheckResult, digits, parse_date, similar, tr_lower
from app.services.document_reader import PdfContent, parse_form_fields, read_pdf, signatures_present
from app.services.form_template import (
    FORM_TITLE,
    RECORD_CODE,
    RECORD_CRITERIA,
    RECORD_FIELDS,
    RECORD_SIGNATURE_LABELS,
    RECORD_SIGNATURE_REGIONS,
    RECORD_TITLE,
)

Check = tuple[str, str]


@dataclass
class RecordContext:
    app: dict                       # onaylı başvurudaki bilgiler
    doc: dict                       # fişten okunan alanlar
    pdf: PdfContent
    signatures: dict[str, bool | None]


def _int(value: str | None) -> int | None:
    m = re.fullmatch(r"\s*(\d{1,3})\s*(?:gün)?\s*", value or "", re.IGNORECASE)
    return int(m[1]) if m else None


def score_of(value: str | None) -> int | None:
    """"85" veya "85/100" biçimindeki puanı okur; 0–100 dışındaki değer geçersizdir."""
    m = re.fullmatch(r"\s*(\d{1,3})\s*(?:/\s*100)?\s*", value or "")
    return int(m[1]) if m and int(m[1]) <= 100 else None


def scores_of(doc: dict) -> dict[str, int | None]:
    return {key: score_of(doc.get(key)) for key in RECORD_CRITERIA}


def outcome_of(doc: dict) -> str | None:
    value = tr_lower(doc.get("sonuc") or "")
    if value.startswith("başarısız"):
        return "Başarısız"
    if value.startswith("başarılı"):
        return "Başarılı"
    return None


# --- kontroller -----------------------------------------------------------------
def _readable(c: RecordContext) -> Check:
    if c.pdf.error:
        return KALDI, c.pdf.error
    if not c.pdf.page_count:
        return KALDI, "PDF'te sayfa yok."
    return GECTI, f"{c.pdf.page_count} sayfa okundu."


def _form_kind(c: RecordContext) -> Check:
    code = c.doc.get("form_kodu") or ""
    if RECORD_TITLE in c.pdf.text or code.startswith(RECORD_CODE):
        return GECTI, "Belge staj sicil fişi."
    if FORM_TITLE in c.pdf.text:
        return KALDI, "Yüklenen belge staj başvuru formu; sicil fişi yüklenmeli."
    return KALDI, "Belge staj sicil fişi şablonuna benzemiyor."


def _form_version(c: RecordContext) -> Check:
    code, current = c.doc.get("form_kodu"), get_settings().current_record_sheet_version
    if not code:
        return KALDI, "Form numarası okunamadı."
    if code == current:
        return GECTI, f"Güncel sürüm ({current})."
    return KALDI, f"Fiş {code} sürümüyle doldurulmuş; güncel sürüm {current}."


def _name(c: RecordContext) -> Check:
    if similar(c.doc.get("ad_soyad"), c.app["full_name"]):
        return GECTI, "Başvurudaki ad soyad ile aynı."
    return KALDI, f"Fişte “{c.doc.get('ad_soyad') or '—'}”, başvuruda “{c.app['full_name']}”."


def _student_no(c: RecordContext) -> Check:
    if digits(c.doc.get("ogrenci_no")) and digits(c.doc.get("ogrenci_no")) == digits(c.app["student_no"]):
        return GECTI, "Başvurudaki öğrenci numarası ile aynı."
    return KALDI, f"Fişte “{c.doc.get('ogrenci_no') or '—'}”, başvuruda “{c.app['student_no']}”."


def _company(c: RecordContext) -> Check:
    if similar(c.doc.get("firma_adi"), c.app["company_name"], 0.8):
        return GECTI, "Onaylanan işyeri ile aynı."
    return KALDI, f"Fişte “{c.doc.get('firma_adi') or '—'}”, onaylanan işyeri “{c.app['company_name']}”."


def _dates(c: RecordContext) -> Check:
    start, end = parse_date(c.doc.get("baslangic")), parse_date(c.doc.get("bitis"))
    if not start or not end:
        return KALDI, "Staj tarihleri okunamadı."
    if (start, end) == (c.app["start_date"], c.app["end_date"]):
        return GECTI, f"{start:%d.%m.%Y} – {end:%d.%m.%Y}, onaylanan tarihlerle aynı."
    return KALDI, (f"Fişte {start:%d.%m.%Y} – {end:%d.%m.%Y}, onaylanan tarihler "
                   f"{c.app['start_date']:%d.%m.%Y} – {c.app['end_date']:%d.%m.%Y}.")


def _worked_days(c: RecordContext) -> Check:
    worked, expected = _int(c.doc.get("calisilan_gun")), c.app["workdays"]
    if worked is None:
        return KALDI, "Çalışılan iş günü okunamadı."
    if worked < expected:
        return KALDI, (f"Fişte {worked} iş günü, onaylanan staj {expected} iş günü: {expected - worked} gün eksik. "
                       "Eksik günler tamamlanmadan staj kabul edilmez (Madde 13).")
    return GECTI, f"{worked} iş günü çalışılmış (onaylanan: {expected})."


def _absence(c: RecordContext) -> Check:
    worked, absent = _int(c.doc.get("calisilan_gun")), _int(c.doc.get("devamsizlik"))
    if worked is None or absent is None:
        return KALDI, "Devamsızlık bilgisi okunamadı."
    if worked + absent != c.app["workdays"]:
        return KALDI, (f"Çalışılan {worked} + devamsız {absent} = {worked + absent} gün; "
                       f"onaylanan staj {c.app['workdays']} iş günü.")
    return GECTI, "Devamsızlık yok." if absent == 0 else f"{absent} gün devamsızlık beyan edilmiş."


def _scores(c: RecordContext) -> Check:
    scores = scores_of(c.doc)
    missing = [RECORD_CRITERIA[k] for k, v in scores.items() if v is None]
    if missing:
        return KALDI, "Puanı eksik veya 0–100 dışında: " + ", ".join(missing) + "."
    return GECTI, f"{len(scores)} ölçütün tamamı puanlanmış (ortalama {sum(scores.values()) / len(scores):.0f})."


def _outcome(c: RecordContext) -> Check:
    outcome = outcome_of(c.doc)
    if not outcome:
        return KALDI, "Sonuç (Başarılı / Başarısız) işaretlenmemiş."
    values = [v for v in scores_of(c.doc).values() if v is not None]
    if values:
        average = sum(values) / len(values)
        if (average < 50) == (outcome == "Başarılı"):
            return BELIRSIZ, f"Sonuç “{outcome}” ama puan ortalaması {average:.0f}; komisyon değerlendirmeli."
    return GECTI, f"Sonuç: {outcome}."


def _supervisor(c: RecordContext) -> Check:
    if similar(c.doc.get("yetkili"), c.app["supervisor_name"]):
        return GECTI, "Değerlendiren kişi başvurudaki işyeri yetkilisi."
    return KALDI, f"Fişi “{c.doc.get('yetkili') or '—'}” değerlendirmiş; başvurudaki yetkili “{c.app['supervisor_name']}”."


def _issue_date(c: RecordContext) -> Check:
    issued = parse_date(c.doc.get("duzenleme_tarihi"))
    if not issued:
        return KALDI, "Düzenleme tarihi okunamadı."
    if issued < c.app["end_date"]:
        return KALDI, f"Fiş {issued:%d.%m.%Y} tarihli; staj {c.app['end_date']:%d.%m.%Y} tarihinde bitiyor."
    return GECTI, f"{issued:%d.%m.%Y}, staj bitiminden sonra düzenlenmiş."


def _signature(key: str) -> Callable[[RecordContext], Check]:
    def check(c: RecordContext) -> Check:
        present = c.signatures.get(key)
        if present is None:
            return BELIRSIZ, "Taranmış belgede otomatik tespit edilemedi — komisyon kontrol edecek."
        label = RECORD_SIGNATURE_LABELS[key]
        return (GECTI, f"{label} var.") if present else (KALDI, f"{label} bulunamadı.")
    return check


# (kimlik, grup, başlık, önem, işlev)
CHECKS: list[tuple[str, str, str, str, Callable[[RecordContext], Check]]] = [
    ("okunabilir", "Belge", "Belge okunabiliyor", "kritik", _readable),
    ("form_turu", "Belge", "Belge staj sicil fişi", "kritik", _form_kind),
    ("form_surumu", "Belge", "Güncel sicil fişi sürümü", "uyari", _form_version),
    ("ad_soyad", "Kimlik", "Ad soyad başvuruyla aynı", "kritik", _name),
    ("ogrenci_no", "Kimlik", "Öğrenci numarası başvuruyla aynı", "kritik", _student_no),
    ("firma_adi", "İşyeri", "İşyeri onaylanan işyeriyle aynı", "kritik", _company),
    ("tarihler", "Tarih", "Staj tarihleri onaylanan tarihlerle aynı", "kritik", _dates),
    ("calisilan_gun", "Tarih", "Çalışılan iş günü eksiksiz", "kritik", _worked_days),
    ("devamsizlik", "Tarih", "Devamsızlık beyanı tutarlı", "uyari", _absence),
    ("puanlar", "Değerlendirme", "Tüm ölçütler puanlanmış", "kritik", _scores),
    ("sonuc", "Değerlendirme", "Sonuç belirtilmiş ve puanlarla tutarlı", "kritik", _outcome),
    ("yetkili", "Onay", "Değerlendiren kişi başvurudaki yetkili", "uyari", _supervisor),
    ("duzenleme_tarihi", "Onay", "Fiş staj bitiminden sonra düzenlenmiş", "uyari", _issue_date),
    ("firma_imza", "Onay", "İşyeri yetkilisi imzası var", "kritik", _signature("firma_imza")),
    ("firma_kase", "Onay", "İşyeri kaşesi var", "kritik", _signature("firma_kase")),
]
NOT_DOC_DEPENDENT = {"okunabilir", "firma_imza", "firma_kase"}


def run_checks(app: dict, pdf_bytes: bytes, provider=None) -> dict:
    """Sicil fişini onaylı başvuruyla karşılaştırır; JSON'a dönüştürülebilir rapor döndürür."""
    pdf = read_pdf(pdf_bytes)
    fields = {**RECORD_FIELDS, **RECORD_CRITERIA}
    doc = parse_form_fields(pdf.text, fields) if not pdf.is_scanned else {}
    signatures: dict[str, bool | None] = (signatures_present(pdf, regions=RECORD_SIGNATURE_REGIONS) if not pdf.is_scanned
                                          else {k: None for k in RECORD_SIGNATURE_LABELS})
    ai_notes: list[str] = []
    used_ai = None

    # Taranmış fişte ya da görsel yetenekli bir sağlayıcı varsa YZ'den algılama iste
    if provider is not None and provider.can_read_documents and (pdf.is_scanned or provider.has_vision):
        try:
            perception = provider.read_record_sheet(pdf_bytes, pdf.text)
            used_ai = provider.name
            for k, v in (perception.get("fields") or {}).items():
                if v and not doc.get(k):
                    doc[k] = str(v)
            if pdf.is_scanned:  # dijital belgede imza alanı şablondan kesin olarak bulunur
                for k, v in (perception.get("signatures") or {}).items():
                    if k in signatures and v is not None:
                        signatures[k] = bool(v)
            ai_notes = [str(n) for n in (perception.get("notes") or [])][:10]
        except Exception as exc:  # YZ hatası kontrolü durdurmamalı
            ai_notes = [f"Yapay zekâ servisine ulaşılamadı, yalnızca kural tabanlı kontrol yapıldı ({type(exc).__name__})."]

    ctx = RecordContext(app=app, doc=doc, pdf=pdf, signatures=signatures)
    unreadable = pdf.is_scanned and not doc
    results: list[CheckResult] = []
    for check_id, group, title, severity, fn in CHECKS:
        try:
            status, message = fn(ctx)
        except Exception as exc:
            status, message = BELIRSIZ, f"Kontrol çalıştırılamadı: {exc}"
        if unreadable and check_id not in NOT_DOC_DEPENDENT and status == KALDI:
            status, message = BELIRSIZ, "Taranmış fiş otomatik okunamadı (görsel okuyabilen YZ gerekli) — komisyon kontrol edecek."
        source = f"yz:{used_ai}" if used_ai and pdf.is_scanned and check_id != "okunabilir" else "kural"
        results.append(CheckResult(check_id, group, title, severity, status, message, source))

    summary = {s: sum(1 for r in results if r.status == s) for s in (GECTI, KALDI, BELIRSIZ)}
    critical_fail = any(r.status == KALDI and r.severity == "kritik" for r in results)
    scores = scores_of(doc)
    values = [v for v in scores.values() if v is not None]
    return {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "provider": used_ai or "kural",
        "is_scanned": pdf.is_scanned,
        # eksik: kritik bir madde kaldı · incelenmeli: uyarı ya da okunamayan madde var · uygun: hepsi geçti
        "decision": "eksik" if critical_fail else ("incelenmeli" if summary[KALDI] or summary[BELIRSIZ] else "uygun"),
        "summary": summary,
        "total": len(results),
        "results": [asdict(r) for r in results],
        "extracted": {{**fields, "form_kodu": "Form No"}.get(k, k): v for k, v in doc.items()},
        "ai_notes": ai_notes,
        "scores": [{"label": RECORD_CRITERIA[k], "value": v} for k, v in scores.items()],
        "average": round(sum(values) / len(values), 1) if values else None,
        "outcome": outcome_of(doc),
    }
