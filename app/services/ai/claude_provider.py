"""Anthropic Claude sağlayıcısı.

UYARI (KVKK): Bu sağlayıcı veriyi yurt dışındaki bir servise gönderir. Ders
projesinde / sahte belgelerle geliştirme ve kıyaslama (benchmark) amacıyla
kullanılır. Gerçek öğrenci verisiyle üretimde `ollama` (on-prem) tercih edilmelidir.
Metin gönderimlerinde T.C. no, telefon ve e-posta otomatik maskelenir.
"""
from __future__ import annotations

import base64
import json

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
from app.services.textutils import mask_pii


class AIRefusalError(RuntimeError):
    pass


class ClaudeProvider(AIProvider):
    name = "claude"
    can_read_documents = True
    has_vision = True
    is_external = True

    def __init__(self, client=None):
        import anthropic

        # Kimlik bilgisi ortamdan okunur (ANTHROPIC_API_KEY veya `ant auth login`)
        self.client = client or anthropic.Anthropic()
        self.model = get_settings().claude_model

    def _structured(self, content, schema: dict, *, system: str | None = None, effort: str = "medium", max_tokens: int = 16000) -> dict:
        kwargs = dict(
            model=self.model,
            max_tokens=max_tokens,
            # Güvenlik sınıflandırıcısı reddederse sunucu tarafında yedek modele düşer
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": content}],
        )
        if system:
            kwargs["system"] = system
        response = self.client.beta.messages.create(**kwargs)
        if response.stop_reason == "refusal":
            raise AIRefusalError("Model isteği reddetti")
        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            raise RuntimeError(f"Beklenmeyen yanıt (stop_reason={response.stop_reason})")
        return json.loads(text)

    def _read_pdf(self, pdf_bytes: bytes, prompt: str, schema: dict) -> dict:
        content = [
            {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                             "data": base64.standard_b64encode(pdf_bytes).decode()}},
            {"type": "text", "text": prompt},
        ]
        return self._structured(content, schema, effort="medium")

    def read_application_document(self, pdf_bytes: bytes, text: str) -> dict:
        return self._read_pdf(pdf_bytes, DOC_READ_PROMPT, DOC_READ_SCHEMA)

    def read_record_sheet(self, pdf_bytes: bytes, text: str) -> dict:
        return self._read_pdf(pdf_bytes, RECORD_READ_PROMPT, RECORD_READ_SCHEMA)

    def summarize_logbook(self, pages: list[str], analysis: dict) -> dict:
        msg = LOGBOOK_PROMPT + "\n\n" + mask_pii(build_logbook_message(pages, analysis))
        return self._structured(msg, LOGBOOK_SCHEMA, effort="medium")

    def answer_question(self, question: str, contexts: list[dict], facts: str | None) -> dict:
        msg = build_chat_user_message(mask_pii(question), contexts, facts)
        return self._structured(msg, CHAT_SCHEMA, system=CHAT_SYSTEM, effort="low", max_tokens=4000)
