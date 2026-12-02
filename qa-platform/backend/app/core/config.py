from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    cors_origins: str = "http://localhost:5173"  # separados por coma

    # IA: "mock" corre sin API key ni costo; "anthropic" usa el modelo real.
    ai_provider: str = "mock"
    ai_model: str = ""  # obligatorio si ai_provider = "anthropic"
    anthropic_api_key: str = ""
    ai_max_chars: int = 6000  # tope de texto enviado al modelo por interacción
    ai_max_evals_per_run: int = 50  # tope de evaluaciones por corrida (control de costo)

    @field_validator("jwt_secret")
    @classmethod
    def secret_must_be_strong(cls, value: str) -> str:
        if len(value) < 32 or value.startswith("REPLACE_ME"):
            raise ValueError("JWT_SECRET debe tener 32+ caracteres y no ser el valor de ejemplo")
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # los campos requeridos vienen del entorno
