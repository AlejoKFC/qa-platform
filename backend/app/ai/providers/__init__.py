from app.ai.providers.base import LLMProvider
from app.core.config import Settings


def get_provider(settings: Settings) -> LLMProvider:
    """Elige el proveedor por configuración; cambiar de modelo no toca el resto del código."""
    if settings.ai_provider == "mock":
        from app.ai.providers.mock import MockProvider

        return MockProvider()
    if settings.ai_provider == "anthropic":
        from app.ai.providers.anthropic_provider import AnthropicProvider

        return AnthropicProvider(
            settings.anthropic_api_key, settings.ai_model, settings.ai_timeout_seconds
        )
    raise ValueError(f"AI_PROVIDER desconocido: {settings.ai_provider!r}")
