"""On-prem (yerel) LLM sağlayıcısı — Ollama.

Veriler kurum sunucusundan dışarı çıkmaz; KVKK açısından önerilen üretim
senaryosudur. Metin modeli (örn. qwen2.5) özet ve chatbot için; isteğe bağlı bir
görsel model (örn. qwen2.5vl) taranmış belge okuma ve imza/kaşe tespiti için kullanılır.
"""
from __future__ import annotations

import base64
import io
import json

import httpx

from app.config import get_settings
from app.services.ai.base import (
    CHAT_SCHEMA,
    CHAT_SYSTEM,
    DOC_READ_PROMPT,
    DOC_READ_SCHEMA,
    LOGBOOK_PROMPT,
    LOGBOOK_SCHEMA,
    RECORD_READ_PROMPT,
    RECORD_READ_SCHEMA,
    AIProvider,
    build_chat_user_message,
    build_logbook_message,
)


def pdf_to_png_b64(pdf_bytes: bytes, max_pages: int = 2, scale: float = 2.0) -> list[str]:
    import pypdfium2 as pdfium  # isteğe bağlı bağımlılık

    pdf = pdfium.PdfDocument(pdf_bytes)
    images = []
    for i in range(min(len(pdf), max_pages)):
        pil = pdf[i].render(scale=scale).to_pil()
        buf = io.BytesIO()
        pil.save(buf, format="PNG")
        images.append(base64.b64encode(buf.getvalue()).decode())
    return images


class OllamaProvider(AIProvider):
    name = "ollama"

    def __init__(self):
        s = get_settings()
        self.url = s.ollama_url.rstrip("/")
        self.model = s.ollama_model
        self.vision_model = s.ollama_vision_model
        self.has_vision = bool(self.vision_model)
        self.can_read_documents = bool(self.vision_model)

    def _chat(self, messages: list[dict], schema: dict, model: str | None = None, timeout: float = 300) -> dict:
        payload = {"model": model or self.model, "messages": messages, "stream": False,
                   "format": schema, "options": {"temperature": 0}}
        r = httpx.post(f"{self.url}/api/chat", json=payload, timeout=timeout)
        r.raise_for_status()
        return json.loads(r.json()["message"]["content"])

    def _read_pdf(self, pdf_bytes: bytes, prompt: str, schema: dict) -> dict:
        if not self.vision_model:
            return {}
        images = pdf_to_png_b64(pdf_bytes)
        return self._chat([{"role": "user", "content": prompt, "images": images}], schema, model=self.vision_model)

    def read_application_document(self, pdf_bytes: bytes, text: str) -> dict:
        return self._read_pdf(pdf_bytes, DOC_READ_PROMPT, DOC_READ_SCHEMA)

    def read_record_sheet(self, pdf_bytes: bytes, text: str) -> dict:
        return self._read_pdf(pdf_bytes, RECORD_READ_PROMPT, RECORD_READ_SCHEMA)

    def summarize_logbook(self, pages: list[str], analysis: dict) -> dict:
        msg = build_logbook_message(pages, analysis, max_chars_per_page=1500)
        return self._chat([{"role": "system", "content": LOGBOOK_PROMPT}, {"role": "user", "content": msg}], LOGBOOK_SCHEMA)

    def answer_question(self, question: str, contexts: list[dict], facts: str | None) -> dict:
        msg = build_chat_user_message(question, contexts, facts)
        return self._chat([{"role": "system", "content": CHAT_SYSTEM}, {"role": "user", "content": msg}], CHAT_SCHEMA, timeout=120)
