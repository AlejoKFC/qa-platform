from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # env_ignore_empty: "SMTP_PORT=" vacío en el .env usa el valor por defecto en vez de fallar.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    database_url: str
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    max_session_hours: int = 12  # "Stay signed in" renews the token, but never beyond this
    cors_origins: str = "http://localhost:5173"  # separados por coma

    # Login: intentos fallidos permitidos en la ventana antes de bloquear (por usuario y por IP),
    # y cuántas contraseñas se verifican a la vez (argon2 usa ~64 MB de memoria por verificación).
    login_max_failures_per_user: int = 5
    login_max_failures_per_ip: int = 50
    login_lock_minutes: int = 15
    password_hash_concurrency: int = 4

    # IA: "mock" corre sin API key ni costo; "anthropic" usa el modelo real.
    ai_provider: str = "mock"
    ai_model: str = ""  # obligatorio si ai_provider = "anthropic"
    anthropic_api_key: str = ""
    ai_max_chars: int = 6000  # tope de texto enviado al modelo por interacción (inicio + final)
    ai_max_output_tokens: int = 8000  # techo de la respuesta; el tope real se calcula por criterios
    ai_timeout_seconds: int = 60  # tiempo límite por llamada al modelo
    ai_max_evals_per_run: int = 50  # tope de evaluaciones por corrida (control de costo)

    # Reporte diario por correo. Sin SMTP_HOST el envío falla con un mensaje claro.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = True  # Mailpit (desarrollo) no usa TLS: SMTP_STARTTLS=false
    smtp_timeout_seconds: int = 15
    report_from: str = "QA Platform <qa-reports@example.com>"
    report_timezone: str = "America/Bogota"  # zona en la que se define "ayer"
    report_send_time: str = "07:00"  # hora local de envío automático (HH:MM)
    # Job nocturno: evalúa con IA lo pendiente de cada campaña activa, antes del reporte.
    evaluation_time: str = "02:00"  # hora local (misma zona que el reporte)
    nightly_eval_limit: int = 500  # máximo de interacciones por campaña y noche (control de costo)
    app_base_url: str = "http://localhost:5173"  # enlace "Open the platform" del correo
    # Dominios permitidos para los destinatarios del reporte (coma). Vacío = cualquiera.
    report_allowed_domains: str = ""

    @field_validator("jwt_secret")
    @classmethod
    def secret_must_be_strong(cls, value: str) -> str:
        if len(value) < 32 or value.startswith("REPLACE_ME"):
            raise ValueError("JWT_SECRET debe tener 32+ caracteres y no ser el valor de ejemplo")
        return value

    @field_validator(
        "login_max_failures_per_user",
        "login_max_failures_per_ip",
        "login_lock_minutes",
        "password_hash_concurrency",
        "nightly_eval_limit",
        "max_session_hours",
    )
    @classmethod
    def must_be_positive(cls, value: int) -> int:
        if value < 1:
            raise ValueError("debe ser 1 o más")
        return value

    @field_validator("report_send_time", "evaluation_time")
    @classmethod
    def send_time_format(cls, value: str) -> str:
        hours, _, minutes = value.partition(":")
        if not (hours.isdigit() and minutes.isdigit() and int(hours) < 24 and int(minutes) < 60):
            raise ValueError("la hora debe tener formato HH:MM, ej. 07:00")
        return f"{int(hours):02d}:{int(minutes):02d}"

    @property
    def report_domain_list(self) -> list[str]:
        return [
            d.strip().lower().lstrip("@")
            for d in self.report_allowed_domains.split(",")
            if d.strip()
        ]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # los campos requeridos vienen del entorno
