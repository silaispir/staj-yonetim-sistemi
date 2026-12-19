"""Yapay zekâ sağlayıcı fabrikası.

Etkin sağlayıcı önce veritabanındaki ayardan (komisyon panelinden değiştirilebilir),
yoksa `AI_PROVIDER` ortam değişkeninden okunur.
"""
from __future__ import annotations

from app.config import get_settings
from app.services.ai.base import AIProvider
from app.services.ai.rule_provider import RuleProvider

PROVIDERS = {
    "rule": "Kural tabanlı (yerel, LLM yok)",
    "ollama": "Ollama — on-prem yerel LLM",
    "claude": "Claude API — bulut (yalnızca geliştirme/demo)",
}


def get_provider(name: str | None = None) -> AIProvider:
    name = name or get_settings().ai_provider
    if name == "claude":
        from app.services.ai.claude_provider import ClaudeProvider

        return ClaudeProvider()
    if name == "ollama":
        from app.services.ai.ollama_provider import OllamaProvider

        return OllamaProvider()
    return RuleProvider()


def call_with_fallback(method: str, provider: AIProvider, *args, **kwargs) -> tuple[dict, str, str | None]:
    """Sağlayıcıyı çağırır; hata olursa kural tabanlı sağlayıcıya düşer.
    Dönüş: (sonuç, kullanılan sağlayıcı adı, hata mesajı)"""
    try:
        return getattr(provider, method)(*args, **kwargs), provider.name, None
    except Exception as exc:
        if isinstance(provider, RuleProvider):
            raise
        fallback = RuleProvider()
        return getattr(fallback, method)(*args, **kwargs), fallback.name, f"{provider.name}: {type(exc).__name__}: {exc}"
