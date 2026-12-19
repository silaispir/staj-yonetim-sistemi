"""Türkçe metin işleme yardımcıları: normalizasyon, kök bulma (basit), TF-IDF,
cümle bölme ve kişisel veri maskeleme. Harici kütüphane gerektirmez."""
from __future__ import annotations

import math
import re
from collections import Counter

STOPWORDS = set("""
acaba ama ancak artık aslında az bana bazı belki ben beni benim bir biri birkaç birşey biz bize bizi
bu buna bunda bundan bunu bunun burada çok çünkü da daha de defa diye dolayı en gibi göre hem hep hepsi
her hiç için ile ise kadar ki kim mi mu mü mı nasıl ne neden nerde nerede nereye niçin niye o olan olarak
oldu olduğu olsa olur ona ondan onlar onu onun öyle sadece siz şey şu şunu tüm ve veya ya yani yine
var yok mı mi musun misin miyim hocam merhaba lütfen acaba sayın teşekkürler teşekkür ederim selam
kaç içinde içerisinde mıyım muyum müyüm miyiz mıyız etmeliyim etmem yapmalıyım yapabilir yapabilirim
olabilir olabilir mi lazım gerekiyor gerekir mı mıdır midir mudur müdür hangi
""".split())


_MASKS = [
    (re.compile(r"\b[1-9]\d{10}\b"), "[TC_NO]"),
    (re.compile(r"(?:\+?90[\s-]?)?0?5\d{2}[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}"), "[TELEFON]"),
    (re.compile(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}"), "[E-POSTA]"),
    (re.compile(r"\bTR\d{2}[\s\d]{20,30}\b", re.IGNORECASE), "[IBAN]"),
]


def mask_pii(text: str) -> str:
    """Harici bir servise gönderilmeden önce metindeki kişisel verileri maskeler (KVKK)."""
    for rx, repl in _MASKS:
        text = rx.sub(repl, text)
    return text


def tr_lower(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


def stem(word: str) -> str:
    """Türkçe için "ilk 5 harf" (F5) köklemesi: eklemeli dilde basit ama etkili bir yöntemdir
    (defteri / defterini / defterimi → "defte"). Sayılar olduğu gibi bırakılır."""
    if word.isdigit():
        return word
    return word[:5]


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-zçğıöşü0-9]+", tr_lower(text))
    return [stem(w) for w in words if w not in STOPWORDS and len(w) > 1]


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    parts = re.split(r"(?<=[.!?])\s+(?=[A-ZÇĞİÖŞÜ0-9])", text)
    return [p.strip() for p in parts if len(p.strip()) > 15]


class TfidfIndex:
    """Küçük bilgi tabanları için yeterli, bağımlılıksız TF-IDF + kosinüs benzerliği."""

    def __init__(self, docs: list[str]):
        self.docs_tokens = [tokenize(d) for d in docs]
        n = len(docs)
        df: Counter = Counter()
        for toks in self.docs_tokens:
            df.update(set(toks))
        self.idf = {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}
        self.vectors = [self._vec(toks) for toks in self.docs_tokens]

    def _vec(self, toks: list[str]) -> dict[str, float]:
        tf = Counter(toks)
        v = {t: (1 + math.log(c)) * self.idf.get(t, 0.0) for t, c in tf.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / norm for t, x in v.items()}

    def query(self, text: str, k: int = 5) -> list[tuple[int, float]]:
        q = self._vec(tokenize(text))
        scores = [(i, sum(w * vec.get(t, 0.0) for t, w in q.items())) for i, vec in enumerate(self.vectors)]
        scores.sort(key=lambda x: x[1], reverse=True)
        return [s for s in scores[:k] if s[1] > 0]


def similarity(a: str, b: str) -> float:
    idx = TfidfIndex([a, b])
    va, vb = idx.vectors
    return sum(w * vb.get(t, 0.0) for t, w in va.items())


def jaccard(a: str, b: str) -> float:
    sa, sb = set(tokenize(a)), set(tokenize(b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)
