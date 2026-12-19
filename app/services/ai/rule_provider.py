"""Kural tabanlı sağlayıcı — LLM kullanmaz, internete çıkmaz.

Müşteriye sunulan "düşük maliyetli" alternatifin karşılığıdır: başarımı LLM'e göre
düşüktür ama hiçbir donanım/abonelik gerektirmez ve tamamen deterministiktir.
"""
from __future__ import annotations

import re
from collections import Counter

from app.services.ai.base import AIProvider
from app.services.textutils import TfidfIndex, split_sentences, tokenize

TECH_TERMS = [
    "Python", "Java", "C#", "C++", "JavaScript", "TypeScript", "React", "Angular", "Vue", "Node.js", "Django",
    "Flask", "FastAPI", "Spring", ".NET", "ASP.NET", "SQL", "PostgreSQL", "MySQL", "MongoDB", "Redis", "Docker",
    "Kubernetes", "Git", "GitHub", "GitLab", "Jenkins", "Linux", "AWS", "Azure", "REST", "API", "Flutter",
    "Kotlin", "Swift", "TensorFlow", "PyTorch", "Excel", "Jira", "Scrum", "Figma", "HTML", "CSS", "PHP", "Laravel",
]

_THRESHOLD = 0.32  # bu skorun altındaki eşleşmeler "cevap yok" sayılır
_MIN_COVERAGE = 0.62  # sorudaki terimlerin en az bu oranı kaynakta geçmeli
_SURE_SCORE = 0.55  # bu skorun üstünde kapsama şartı aranmaz


def confident(best: dict) -> bool:
    """Bilgi tabanı eşleşmesi otomatik yanıt için yeterince güçlü mü?"""
    if best["score"] >= _SURE_SCORE:
        return True
    return best["score"] >= _THRESHOLD and best.get("coverage", 1.0) >= _MIN_COVERAGE


class RuleProvider(AIProvider):
    name = "kural"

    def summarize_logbook(self, pages: list[str], analysis: dict) -> dict:
        full = "\n".join(pages)
        sentences = list(dict.fromkeys(split_sentences(full)))  # kopya sayfadaki tekrarları ele
        overall = ""
        if sentences:
            idx = TfidfIndex(sentences)
            centroid = " ".join(tok for toks in idx.docs_tokens for tok in toks)
            ranked = idx.query(centroid, k=min(5, len(sentences)))
            chosen = sorted(i for i, _ in ranked)
            overall = " ".join(sentences[i] for i in chosen)
        techs = [t for t in TECH_TERMS if re.search(rf"(?<![\w.]){re.escape(t)}(?![\w])", full, re.IGNORECASE)]
        page_items = []
        flags_by_page: dict[int, str] = {}
        for f in analysis.get("flags", []):
            flags_by_page[f["page"]] = (flags_by_page.get(f["page"], "") + " " + f["reason"]).strip()
        for i, p in enumerate(pages, start=1):
            ss = split_sentences(p)
            page_items.append({"page": i, "summary": ss[0] if ss else "(metin yok)", "concern": flags_by_page.get(i, "")})
        concerns = [f"Sayfa {f['page']}: {f['reason']}" for f in analysis.get("flags", [])]
        ratio = len(concerns) / max(1, len(pages))
        assessment = "uygun" if ratio == 0 else ("incelenmeli" if ratio < 0.3 else "yetersiz")
        return {"overall": overall or "Özet çıkarılamadı (metin katmanı yok).", "technologies": techs,
                "pages": page_items, "concerns": concerns, "assessment": assessment}

    def answer_question(self, question: str, contexts: list[dict], facts: str | None) -> dict:
        if facts:
            return {"on_topic": True, "answerable": True, "answer": facts, "used_source_ids": []}
        if not contexts or not confident(contexts[0]):
            return {"on_topic": True, "answerable": False, "answer": "", "used_source_ids": []}
        best = contexts[0]
        if best["kind"] == "sss":
            # Komisyonun daha önce verdiği cevabı aynen kullan
            answer = best["content"].split("Cevap:", 1)[-1].strip()
        else:
            # Yönergeden en ilgili cümleleri seç
            sents = split_sentences(best["content"]) or [best["content"]]
            q = Counter(tokenize(question))
            sents.sort(key=lambda s: -sum(q[t] for t in tokenize(s)))
            answer = " ".join(sents[:2])
            answer = f"{best['title']} uyarınca: {answer}"
        return {"on_topic": True, "answerable": True, "answer": answer, "used_source_ids": [best["id"]]}
