import anthropic

from app.ai.providers.base import DEFAULT_MAX_TOKENS, OutputTruncated, ProviderError


class AnthropicProvider:
    """Proveedor real. SIN PROBAR contra la API en este repo: requiere una API key y un modelo.

    Lo que sí está cubierto por tests con un cliente falso: respuesta cortada por el tope de
    tokens, errores de la API y el tiempo límite.
    """

    name = "anthropic"

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout_seconds: float = 60,
        client: anthropic.Anthropic | None = None,
    ) -> None:
        if not model or (client is None and not api_key):
            raise ValueError("AI_PROVIDER=anthropic requiere ANTHROPIC_API_KEY y AI_MODEL")
        # Tiempo límite por llamada y pocos reintentos: una corrida nocturna no se queda colgada.
        self._client = client or anthropic.Anthropic(
            api_key=api_key, timeout=timeout_seconds, max_retries=2
        )
        self._model = model

    def complete(self, system: str, user: str, max_tokens: int = DEFAULT_MAX_TOKENS) -> str:
        try:
            message = self._client.messages.create(
                model=self._model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
            )
        except anthropic.APIError as error:  # incluye tiempo límite y errores de conexión
            raise ProviderError(str(error)) from error
        if message.stop_reason == "max_tokens":
            raise OutputTruncated(f"reply cut off at {max_tokens} output tokens")
        return "".join(b.text for b in message.content if isinstance(b, anthropic.types.TextBlock))
