"""Chatbot bilgi tabanı: staj yönergesi + komisyonun onayladığı soru-cevaplar."""
from __future__ import annotations

import json
import math
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import KnowledgeItem
from app.services.textutils import TfidfIndex, expand, tokenize


def load_directive_articles(markdown: str) -> list[tuple[str, str]]:
    """'## Madde N – Başlık' ile ayrılmış yönergeyi maddelere böler."""
    items = []
    for block in re.split(r"(?m)^##\s+", markdown):
        block = block.strip()
        if not block or block.startswith("#"):
            continue
        title, _, body = block.partition("\n")
        items.append((title.strip(), body.strip()))
    return items


SYSTEM_SOURCE = "Sistem bilgisi"


def _system_items() -> list[tuple[str, str]]:
    """Sitedeki belgeler, süreç, kontrol listesi ve akademik takvimden üretilen bilgi kayıtları."""
    from app.services.calendar import fmt, get_calendar
    from app.services.content import COMMON_MISTAKES, DOCUMENTS, PROCESS_STEPS, RESPONSIBILITIES, SICIL_NOTE
    from app.services.document_checks import CHECKS

    s = get_settings()
    cal = get_calendar()
    groups: dict[str, list[str]] = {}
    for c in CHECKS:
        groups.setdefault(c.group, []).append(c.title + (" (kritik)" if c.severity == "kritik" else ""))
    windows = "; ".join(f"{w.name}: {fmt(w.start)} – {fmt(w.end)}" for w in cal.upcoming_windows())
    periods = "; ".join(f"{p.name}: {fmt(p.start)} – {fmt(p.end)}" for p in cal.periods if p.kind in ("sinav", "yaz_okulu"))
    holidays = "; ".join(f"{h.name} ({h.day:%d.%m.%Y}){' yarım gün' if h.half_day else ''}" for h in cal.holidays_between(
        cal.windows[0].start if cal.windows else cal.periods[0].start, cal.windows[-1].end if cal.windows else cal.periods[-1].end))
    return [
        ("Staj belgeleri: hangi evrak kimler için gerekli",
         " ".join(f"{n}: {w}." for n, w, _ in DOCUMENTS) + f" {SICIL_NOTE} Belgelerin güncel sürümleri Belgeler sayfasından indirilir."),
        ("Staj süreci adım adım", " ".join(f"{i}. {t}: {d}" for i, (_, t, d) in enumerate(PROCESS_STEPS, 1))),
        ("Staj sürecinde kim ne yapar", " ".join(f"{a}: {w}." for a, w in RESPONSIBILITIES)),
        ("Başvuru formunda ön kontrolde denetlenen 28 madde",
         " ".join(f"{g}: {', '.join(t)}." for g, t in groups.items())
         + " Kritik maddelerden biri eksikse başvuru öğrenciye geri gönderilir; diğerleri komisyonun dikkatine sunulur."),
        ("Başvuruda sık yapılan hatalar", " ".join(COMMON_MISTAKES)),
        ("Akademik takvim: staj dönemleri, sınavlar ve resmî tatiller",
         f"{cal.year_label} staj dönemleri: {windows}. Sınav ve yaz okulu dönemleri: {periods}. "
         f"Resmî tatiller: {holidays}. Staj en az {s.min_internship_workdays}, en fazla {s.max_internship_workdays} iş günüdür; "
         f"başvuru staj başlangıcından en az {s.min_days_before_start} gün önce yapılır."),
    ]


def seed_knowledge(db: Session) -> int:
    """Bilgi tabanını dosyalarla eşitler; her açılışta güvenle çağrılabilir.

    * Yönerge maddeleri dosyadan güncellenir (başlığa göre), eksikler eklenir.
    * Geçmiş soru-cevaplardan eksik olanlar eklenir.
    * Sitedeki belge/süreç/takvim bilgilerinden üretilen kayıtlar güncellenir.
    Komisyonun pasifleştirdiği kayıtlar pasif kalır; komisyonun eklediği kayıtlara dokunulmaz.
    """
    kdir = get_settings().knowledge_dir
    existing = {(it.kind, it.title): it for it in db.scalars(select(KnowledgeItem))}
    count = 0

    def upsert(kind: str, title: str, content: str, source: str) -> None:
        nonlocal count
        it = existing.get((kind, title))
        if it is None:
            db.add(KnowledgeItem(kind=kind, title=title, content=content, source=source))
            count += 1
        elif it.source == source and it.content != content:
            it.content = content

    directive = kdir / "staj_yonergesi.md"
    if directive.exists():
        for title, body in load_directive_articles(directive.read_text(encoding="utf-8")):
            upsert("yonerge", title, body, "Staj Yönergesi")
    faq = kdir / "sss.json"
    if faq.exists():
        for qa in json.loads(faq.read_text(encoding="utf-8")):
            upsert("sss", qa["soru"], f"Soru: {qa['soru']}\nCevap: {qa['cevap']}", "Geçmiş soru-cevaplar")
    for title, body in _system_items():
        upsert("sistem", title, body, SYSTEM_SOURCE)
    db.commit()
    return count


def search(db: Session, query: str, k: int = 4) -> list[dict]:
    items = db.scalars(select(KnowledgeItem).where(KnowledgeItem.is_active.is_(True))).all()
    if not items:
        return []
    # Başlık iki kez eklenerek ağırlıklandırılır
    index = TfidfIndex([f"{it.title} {it.title} {it.content}" for it in items])
    query = expand(query)
    q_terms = set(tokenize(query))
    max_idf = math.log(1 + len(items)) + 1
    results = []
    for i, score in index.query(query, k=k):
        it = items[i]
        # Sorudaki terimlerin (IDF ağırlıklı) ne kadarı kaynakta geçiyor? Bilgi tabanında hiç
        # geçmeyen bir terim (ör. "teknisyen") en yüksek ağırlığı alır; böylece genel kelimelerle
        # yakalanan yanlış eşleşmelerle cevap uydurulmaz.
        doc_terms = set(index.docs_tokens[i])
        total = sum(index.idf.get(t, max_idf) for t in q_terms) or 1.0
        coverage = sum(index.idf.get(t, max_idf) for t in q_terms & doc_terms) / total
        # Komisyonun onayladığı soru-cevaplar yönergeye göre hafif öncelikli
        boost = 1.1 if it.kind == "sss" else 1.0
        results.append({"id": it.id, "kind": it.kind, "title": it.title, "content": it.content,
                        "source": it.source, "score": round(score * boost, 3), "coverage": round(coverage, 2)})
    results.sort(key=lambda r: r["score"], reverse=True)
    return results


def add_faq(db: Session, question: str, answer: str) -> KnowledgeItem:
    item = KnowledgeItem(kind="sss", title=question[:300], content=f"Soru: {question}\nCevap: {answer}",
                         source="Komisyon yanıtı")
    db.add(item)
    return item
