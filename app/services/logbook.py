"""Staj defteri analizi: deterministik ölçümler + YZ özeti."""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime

from app.services.ai import call_with_fallback
from app.services.ai.base import AIProvider
from app.services.calendar import extract_dates
from app.services.document_reader import read_pdf
from app.services.textutils import jaccard

MIN_WORDS_PER_PAGE = 30  # şablon satırları (başlık, imza alanı) hariç


def _norm(line: str) -> str:
    return re.sub(r"[\d.]+", "#", line.strip().lower())


def strip_template(pages: list[str]) -> list[str]:
    """Sayfaların çoğunda tekrar eden satırları (başlık, "Tarih: … Gün: …", imza alanı) çıkarır;
    böylece kelime sayımı, kopya tespiti ve özet yalnızca öğrencinin yazdığı içeriğe bakar."""
    if len(pages) < 3:
        return pages
    counts = Counter()
    for p in pages:
        counts.update({_norm(ln) for ln in p.splitlines() if ln.strip()})
    common = {k for k, c in counts.items() if c >= max(3, 0.6 * len(pages))}
    return ["\n".join(ln for ln in p.splitlines() if ln.strip() and _norm(ln) not in common) for p in pages]


def analyze_pages(pages: list[str], start=None, end=None) -> dict:
    """LLM'den bağımsız, tekrarlanabilir kontroller (boş sayfa, kopya sayfa, tarih dışı kayıt)."""
    flags: list[dict] = []
    bodies = strip_template(pages)
    words = [len(b.split()) for b in bodies]
    for i, p in enumerate(pages, start=1):
        body = bodies[i - 1]
        if words[i - 1] < MIN_WORDS_PER_PAGE:
            flags.append({"page": i, "reason": f"İçerik çok kısa ({words[i - 1]} kelime)."})
            continue
        for j in range(i - 1):
            if words[j] >= MIN_WORDS_PER_PAGE and jaccard(body, bodies[j]) > 0.8:
                flags.append({"page": i, "reason": f"Sayfa {j + 1} ile neredeyse aynı içerik (kopya olabilir)."})
                break
        if start and end:
            out = [d for d in extract_dates(p, default_year=start.year) if not (start <= d <= end)]
            if out:
                flags.append({"page": i, "reason": f"Staj tarihleri dışında kayıt: {out[0]:%d.%m.%Y}."})
    return {
        "metrics": {"sayfa": len(pages), "toplam_kelime": sum(words),
                    "ortalama_kelime": round(sum(words) / max(1, len(pages)))},
        "flags": flags,
    }


def summarize_logbook(pdf_bytes: bytes, provider: AIProvider, start=None, end=None) -> dict:
    pdf = read_pdf(pdf_bytes)
    analysis = analyze_pages(pdf.pages, start, end)
    bodies = strip_template(pdf.pages)
    result, used, error = call_with_fallback("summarize_logbook", provider, bodies, analysis)
    return {
        **result,
        "analysis": analysis,
        "provider": used,
        "error": error,
        "is_scanned": pdf.is_scanned,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
