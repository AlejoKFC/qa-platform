import json
import re

from pydantic import ValidationError

from app.ai.prompts import build_prompt
from app.ai.providers.base import LLMProvider, ProviderError
from app.ai.schemas import Criterion, EvaluationResult, ModelOutput
from app.ai.scoring import compute_total, critical_alerts

MAX_ATTEMPTS = 2


class EvaluationError(Exception):
    """No se pudo obtener una evaluación válida. `transient` = vale la pena reintentar luego."""

    def __init__(self, message: str, transient: bool = False) -> None:
        super().__init__(message)
        self.transient = transient


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def verify_quotes(output: ModelOutput, content: str) -> ModelOutput:
    """Descarta citas que NO están textualmente en una línea de la conversación.

    Así la interfaz nunca resalta texto que el modelo inventó o parafraseó.
    """
    lines = [_normalize(line) for line in content.splitlines()]
    for result in output.criteria.values():
        result.quotes = [
            q
            for q in result.quotes
            if _normalize(q) and any(_normalize(q) in line for line in lines)
        ]
    return output


def validate_output(
    data: object, criteria: list[Criterion], content: str | None = None
) -> ModelOutput:
    """Valida la salida de CUALQUIER fuente (modelo, simulador o importación manual)."""
    try:
        output = ModelOutput.model_validate(data)
    except ValidationError as error:
        raise ValueError(f"reply is not in the expected format: {error}") from error
    expected = {c.id for c in criteria}
    if set(output.criteria) != expected:
        raise ValueError(
            f"criterios esperados {sorted(expected)}, recibidos {sorted(output.criteria)}"
        )
    return verify_quotes(output, content) if content is not None else output


def parse_output(raw: str, criteria: list[Criterion], content: str | None = None) -> ModelOutput:
    text = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"reply is not in the expected format: {error}") from error
    return validate_output(data, criteria, content)


def evaluate(
    provider: LLMProvider,
    criteria: list[Criterion],
    channel: str,
    content: str,
    max_chars: int,
) -> EvaluationResult:
    system, user = build_prompt(criteria, channel, content[:max_chars])
    last_error = ""
    for attempt in range(MAX_ATTEMPTS):
        prompt = (
            user
            if attempt == 0
            else f"{user}\n\nYour previous reply was invalid ({last_error}). Reply with JSON only."
        )
        try:
            raw = provider.complete(system, prompt)
        except ProviderError as error:
            raise EvaluationError(f"AI provider unavailable: {error}", transient=True) from error
        try:
            output = parse_output(raw, criteria, content[:max_chars])
        except ValueError as error:
            last_error = str(error)[:200]
            continue
        # La IA propone, el código decide: el total y las alertas críticas se calculan aquí.
        alerts = [*output.alerts, *critical_alerts(criteria, output.criteria)]
        return EvaluationResult(
            scores=output.criteria, alerts=alerts, total=compute_total(criteria, output.criteria)
        )
    raise EvaluationError(f"invalid AI output after {MAX_ATTEMPTS} attempts: {last_error}")
