"""Chatbot bilgi tabanı: staj yönergesi + komisyonun onayladığı soru-cevaplar."""
from __future__ import annotations

import json
import math
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import KnowledgeItem
from app.services.textutils import TfidfIndex, tokenize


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


def seed_knowledge(db: Session) -> int:
    if db.scalar(select(KnowledgeItem.id).limit(1)):
        return 0
    kdir = get_settings().knowledge_dir
    count = 0
    directive = kdir / "staj_yonergesi.md"
    if directive.exists():
        for title, body in load_directive_articles(directive.read_text(encoding="utf-8")):
            db.add(KnowledgeItem(kind="yonerge", title=title, content=body, source="Staj Yönergesi"))
            count += 1
    faq = kdir / "sss.json"
    if faq.exists():
        for qa in json.loads(faq.read_text(encoding="utf-8")):
            db.add(KnowledgeItem(kind="sss", title=qa["soru"], content=f"Soru: {qa['soru']}\nCevap: {qa['cevap']}",
                                 source="Geçmiş soru-cevaplar"))
            count += 1
    db.commit()
    return count


def search(db: Session, query: str, k: int = 4) -> list[dict]:
    items = db.scalars(select(KnowledgeItem).where(KnowledgeItem.is_active.is_(True))).all()
    if not items:
        return []
    # Başlık iki kez eklenerek ağırlıklandırılır
    index = TfidfIndex([f"{it.title} {it.title} {it.content}" for it in items])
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
