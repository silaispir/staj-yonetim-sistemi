"""Yapay zekâ sağlayıcı arayüzü ve ortak istem/şema tanımları.

Sistem üç sağlayıcıyı aynı arayüzle destekler (Strategy deseni):
  * RuleProvider   — tamamen yerel, LLM yok (ucuz, düşük başarım; OCR alternatifi)
  * OllamaProvider — on-prem yerel LLM (KVKK uyumlu üretim senaryosu)
  * ClaudeProvider — bulut LLM (yalnızca geliştirme/demo; yurt dışı aktarım!)
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from app.services.form_template import FIELDS, RECORD_CRITERIA, RECORD_FIELDS, RECORD_SIGNATURE_LABELS, SIGNATURE_LABELS


class AIProvider(ABC):
    name: str = "base"
    can_read_documents: bool = False  # taranmış belgeden alan okuyabilir mi
    has_vision: bool = False          # imza/kaşe gibi görsel öğeleri görebilir mi
    is_external: bool = False         # veri kurum dışına çıkıyor mu (KVKK uyarısı)

    def read_application_document(self, pdf_bytes: bytes, text: str) -> dict:
        """Belgeden alanları ve imza/kaşe varlığını algılar.
        Dönüş: {"fields": {...}, "signatures": {...}, "notes": [...]}"""
        return {}

    def read_record_sheet(self, pdf_bytes: bytes, text: str) -> dict:
        """Staj sicil fişinden alanları, puanları ve imza/kaşe varlığını algılar (aynı dönüş biçimi)."""
        return {}

    @abstractmethod
    def summarize_logbook(self, pages: list[str], analysis: dict) -> dict:
        """Staj defterini özetler. Dönüş: {"overall", "technologies", "pages", "concerns", "assessment"}"""

    @abstractmethod
    def answer_question(self, question: str, contexts: list[dict], facts: str | None) -> dict:
        """Bilgi tabanına dayanarak soruyu yanıtlar.
        Dönüş: {"on_topic": bool, "answerable": bool, "answer": str, "used_source_ids": [int]}"""


# --- Ortak istemler ve JSON şemaları ----------------------------------------------
DOC_READ_PROMPT = f"""Sen bir üniversite staj komisyonu için belge okuma asistanısın.
Ekteki belge bir "Staj Başvuru Formu"dur (taranmış veya dijital olabilir).
Görevin YALNIZCA belgede gördüklerini aktarmak; yorum veya tahmin yapma.

1) Aşağıdaki alanları belgede yazdığı haliyle çıkar (okunamıyorsa boş string ver):
{chr(10).join(f'   - {k}: "{v}"' for k, v in FIELDS.items())}
   - form_kodu: sayfadaki "Form No:" değeri
2) signatures: şu öğelerin belgede GERÇEKTEN bulunup bulunmadığını true/false ver:
{chr(10).join(f'   - {k}: {v}' for k, v in SIGNATURE_LABELS.items())}
   İmza alanı boş, sadece çizgi veya "imza" yazısı varsa false ver.
3) notes: Komisyonun bilmesi gereken görsel sorunlar (kesik sayfa, silinti/kazıntı, farklı
   mürekkep, okunaksız bölüm, eski şablon görünümü vb.). Sorun yoksa boş liste.
Tarihleri GG.AA.YYYY biçiminde yaz."""

DOC_READ_SCHEMA = {
    "type": "object",
    "properties": {
        "fields": {
            "type": "object",
            "properties": {k: {"type": "string"} for k in [*FIELDS, "form_kodu"]},
            "required": [*FIELDS, "form_kodu"],
            "additionalProperties": False,
        },
        "signatures": {
            "type": "object",
            "properties": {k: {"type": "boolean"} for k in SIGNATURE_LABELS},
            "required": list(SIGNATURE_LABELS),
            "additionalProperties": False,
        },
        "notes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["fields", "signatures", "notes"],
    "additionalProperties": False,
}

_RECORD_KEYS = [*RECORD_FIELDS, *RECORD_CRITERIA, "form_kodu"]

RECORD_READ_PROMPT = f"""Sen bir üniversite staj komisyonu için belge okuma asistanısın.
Ekteki belge, işyeri yetkilisinin doldurduğu bir "Staj Sicil Fişi"nin taranmış hâlidir.
Görevin YALNIZCA belgede gördüklerini aktarmak; yorum veya tahmin yapma.

1) Aşağıdaki alanları belgede yazdığı haliyle çıkar (okunamıyorsa boş string ver):
{chr(10).join(f'   - {k}: "{v}"' for k, v in RECORD_FIELDS.items())}
   - form_kodu: sayfadaki "Form No:" değeri
2) Değerlendirme puanlarını yalnızca sayı olarak ver (boşsa ya da okunamıyorsa boş string):
{chr(10).join(f'   - {k}: "{v}"' for k, v in RECORD_CRITERIA.items())}
3) signatures: şu öğelerin belgede GERÇEKTEN bulunup bulunmadığını true/false ver:
{chr(10).join(f'   - {k}: {v}' for k, v in RECORD_SIGNATURE_LABELS.items())}
   İmza alanı boş, sadece çizgi veya "imza" yazısı varsa false ver.
4) notes: Komisyonun bilmesi gereken görsel sorunlar (silinti/kazıntı, üzeri çizilip değiştirilmiş
   puan, farklı mürekkep, okunaksız bölüm vb.). Sorun yoksa boş liste.
Tarihleri GG.AA.YYYY biçiminde yaz."""

RECORD_READ_SCHEMA = {
    "type": "object",
    "properties": {
        "fields": {
            "type": "object",
            "properties": {k: {"type": "string"} for k in _RECORD_KEYS},
            "required": _RECORD_KEYS,
            "additionalProperties": False,
        },
        "signatures": {
            "type": "object",
            "properties": {k: {"type": "boolean"} for k in RECORD_SIGNATURE_LABELS},
            "required": list(RECORD_SIGNATURE_LABELS),
            "additionalProperties": False,
        },
        "notes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["fields", "signatures", "notes"],
    "additionalProperties": False,
}

LOGBOOK_PROMPT = """Sen bir bilgisayar mühendisliği staj komisyonu üyesinin asistanısın.
Aşağıda bir öğrencinin staj defterinin sayfa sayfa metni ve otomatik ölçümler var.
Komisyon üyesi 200 defteri tek tek okuyamadığı için senden şunları istiyor:
- overall: Öğrencinin stajda ne yaptığını anlatan 4-6 cümlelik Türkçe özet.
- technologies: Kullanılan teknoloji/araç listesi.
- pages: Her sayfa için 1 cümlelik özet ve varsa endişe ("concern"; yoksa boş string).
- concerns: Komisyonun dikkat etmesi gereken genel sorunlar (kopya/tekrar eden sayfa,
  çok kısa içerik, staj konusuyla ilgisiz faaliyet, tarih tutarsızlığı vb.).
- assessment: "uygun" | "incelenmeli" | "yetersiz" — tek kelime ön değerlendirme.
Yalnızca metinde yazanlara dayan; uydurma."""

LOGBOOK_SCHEMA = {
    "type": "object",
    "properties": {
        "overall": {"type": "string"},
        "technologies": {"type": "array", "items": {"type": "string"}},
        "pages": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"page": {"type": "integer"}, "summary": {"type": "string"}, "concern": {"type": "string"}},
                "required": ["page", "summary", "concern"],
                "additionalProperties": False,
            },
        },
        "concerns": {"type": "array", "items": {"type": "string"}},
        "assessment": {"type": "string", "enum": ["uygun", "incelenmeli", "yetersiz"]},
    },
    "required": ["overall", "technologies", "pages", "concerns", "assessment"],
    "additionalProperties": False,
}

CHAT_SYSTEM = """Sen bir üniversitenin bilgisayar mühendisliği bölümü STAJ SORU-CEVAP asistanısın.
Kurallar:
1. YALNIZCA staj ile ilgili sorulara cevap ver. Staj dışı bir soru gelirse (ders kaydı, İME,
   sınav notu, genel sohbet vb.) on_topic=false döndür.
2. YALNIZCA sana verilen KAYNAKLAR'a ve HESAPLANMIŞ TAKVİM BİLGİSİ'ne dayan. Kaynaklarda
   cevap yoksa answerable=false döndür; asla tahmin etme, tarih uydurma.
3. Tarih/gün hesabı gerekiyorsa sadece HESAPLANMIŞ TAKVİM BİLGİSİ'ndeki değerleri kullan.
4. Cevap kısa, net ve Türkçe olsun; öğrenciye "sen" diye değil "siz" diye hitap et.
5. Kullandığın kaynakların id'lerini used_source_ids içinde ver."""

CHAT_SCHEMA = {
    "type": "object",
    "properties": {
        "on_topic": {"type": "boolean"},
        "answerable": {"type": "boolean"},
        "answer": {"type": "string"},
        "used_source_ids": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["on_topic", "answerable", "answer", "used_source_ids"],
    "additionalProperties": False,
}


def build_chat_user_message(question: str, contexts: list[dict], facts: str | None) -> str:
    src = "\n\n".join(f"[id={c['id']}] ({c['kind']}) {c['title']}\n{c['content']}" for c in contexts) or "(kaynak bulunamadı)"
    parts = [f"KAYNAKLAR:\n{src}"]
    if facts:
        parts.append(f"HESAPLANMIŞ TAKVİM BİLGİSİ:\n{facts}")
    parts.append(f"ÖĞRENCİ SORUSU:\n{question}")
    return "\n\n".join(parts)


def build_logbook_message(pages: list[str], analysis: dict, max_chars_per_page: int = 3500) -> str:
    body = "\n\n".join(f"--- SAYFA {i + 1} ---\n{p[:max_chars_per_page]}" for i, p in enumerate(pages))
    flags = analysis.get("flags") or []
    return f"OTOMATİK ÖLÇÜMLER: {analysis.get('metrics')}\nİŞARETLER: {flags}\n\nDEFTER METNİ:\n{body}"
