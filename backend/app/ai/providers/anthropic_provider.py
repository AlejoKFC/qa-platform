import anthropic

from app.ai.providers.base import ProviderError


class AnthropicProvider:
    """Proveedor real. SIN PROBAR en este repo: requiere una API key y un modelo válido."""

    name = "anthropic"

    def __init__(self, api_key: str, model: str) -> None:
        if not api_key or not model:
            raise ValueError("AI_PROVIDER=anthropic requiere ANTHROPIC_API_KEY y AI_MODEL")
        self._client = anthropic.Anthropic(api_key=api_key)
        self._model = model

    def complete(self, system: str, user: str) -> str:
        try:
            message = self._client.messages.create(
                model=self._model,
                max_tokens=1000,
                system=system,
                messages=[{"role": "user", "content": user}],
            )
        except anthropic.APIError as error:
            raise ProviderError(str(error)) from error
        return "".join(b.text for b in message.content if isinstance(b, anthropic.types.TextBlock))
