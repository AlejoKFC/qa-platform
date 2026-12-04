from typing import Protocol

DEFAULT_MAX_TOKENS = 1024


class ProviderError(Exception):
    """Falla transitoria del proveedor (red, límite de uso). Se reintenta en la próxima corrida."""


class OutputTruncated(Exception):
    """El modelo llegó al tope de tokens de salida: la respuesta quedó cortada."""


class LLMProvider(Protocol):
    name: str

    def complete(self, system: str, user: str, max_tokens: int = DEFAULT_MAX_TOKENS) -> str:
        """Devuelve el texto crudo de la respuesta del modelo.

        Lanza OutputTruncated si la respuesta se cortó por `max_tokens`.
        """
        ...
