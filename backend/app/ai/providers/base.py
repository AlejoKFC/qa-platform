from typing import Protocol


class ProviderError(Exception):
    """Falla transitoria del proveedor (red, límite de uso). Se reintenta en la próxima corrida."""


class LLMProvider(Protocol):
    name: str

    def complete(self, system: str, user: str) -> str:
        """Devuelve el texto crudo de la respuesta del modelo."""
        ...
