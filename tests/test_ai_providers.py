"""YZ sağlayıcıları ağa çıkmadan (sahte istemcilerle) test edilir."""
import json
from types import SimpleNamespace

import pytest

from app.services import sample_docs as sd
from app.services.ai import call_with_fallback
from app.services.ai.base import CHAT_SCHEMA, DOC_READ_SCHEMA, RECORD_READ_PROMPT, RECORD_READ_SCHEMA
from app.services.ai.claude_provider import AIRefusalError, ClaudeProvider
from app.services.ai.ollama_provider import OllamaProvider
from app.services.ai.rule_provider import RuleProvider


class FakeMessages:
    def __init__(self, payload, stop_reason="end_turn"):
        self.payload, self.stop_reason, self.calls = payload, stop_reason, []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(stop_reason=self.stop_reason,
                               content=[SimpleNamespace(type="text", text=json.dumps(self.payload))])


def _claude(payload, stop_reason="end_turn"):
    msgs = FakeMessages(payload, stop_reason)
    client = SimpleNamespace(beta=SimpleNamespace(messages=msgs))
    return ClaudeProvider(client=client), msgs


def test_claude_belge_okuma_istegi():
    payload = {"fields": {}, "signatures": {"ogrenci_imza": True, "firma_imza": True, "firma_kase": False}, "notes": []}
    p, msgs = _claude(payload)
    out = p.read_application_document(sd.application_form_pdf(sd.default_fields()), "")
    assert out == payload
    call = msgs.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in call["betas"]
    assert call["output_config"]["format"]["schema"] == DOC_READ_SCHEMA
    assert call["messages"][0]["content"][0]["type"] == "document"


def test_claude_sicil_fisi_okuma_istegi():
    payload = {"fields": {}, "signatures": {"firma_imza": True, "firma_kase": True}, "notes": []}
    p, msgs = _claude(payload)
    assert p.read_record_sheet(sd.record_sheet_pdf(sd.default_record_fields(), scanned=True), "") == payload
    call = msgs.calls[0]
    assert call["output_config"]["format"]["schema"] == RECORD_READ_SCHEMA
    assert call["messages"][0]["content"][0]["type"] == "document"
    assert call["messages"][0]["content"][1]["text"] == RECORD_READ_PROMPT and "Genel Değerlendirme" in RECORD_READ_PROMPT


def test_claude_sohbette_kisisel_veri_maskelenir():
    p, msgs = _claude({"on_topic": True, "answerable": True, "answer": "ok", "used_source_ids": []})
    tc = sd.make_tc(5)
    p.answer_question(f"TC'm {tc}, stajım ne zaman?", [], None)
    sent = msgs.calls[0]["messages"][0]["content"]
    assert tc not in sent and "[TC_NO]" in sent
    assert msgs.calls[0]["output_config"]["format"]["schema"] == CHAT_SCHEMA


def test_claude_red_yaniti():
    p, _ = _claude({}, stop_reason="refusal")
    with pytest.raises(AIRefusalError):
        p.answer_question("soru", [], None)


def test_hata_durumunda_kural_tabanliya_duser():
    class Down:
        name = "ollama"

        def answer_question(self, *a):
            raise ConnectionError("sunucu kapalı")

    result, used, err = call_with_fallback("answer_question", Down(), "Ek-2?", [], "Hesaplanmış bilgi")
    assert used == "kural" and "sunucu kapalı" in err and result["answer"] == "Hesaplanmış bilgi"


def test_ollama_json_sema_ile_cagrilir(monkeypatch):
    captured = {}

    def fake_post(url, json=None, timeout=None):  # noqa: A002
        captured.update(url=url, body=json)
        content = '{"on_topic": true, "answerable": true, "answer": "Evet", "used_source_ids": [1]}'
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"message": {"content": content}})

    monkeypatch.setattr("app.services.ai.ollama_provider.httpx.post", fake_post)
    out = OllamaProvider().answer_question("soru", [{"id": 1, "kind": "sss", "title": "t", "content": "c"}], None)
    assert out["answer"] == "Evet"
    assert captured["url"].endswith("/api/chat")
    assert captured["body"]["format"] == CHAT_SCHEMA and captured["body"]["stream"] is False
