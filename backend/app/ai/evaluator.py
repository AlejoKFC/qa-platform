import json
import re

from pydantic import ValidationError

from app.ai.prompts import build_prompt
from app.ai.providers.base import LLMProvider, OutputTruncated, ProviderError
from app.ai.schemas import Criterion, EvaluationResult, ModelOutput
from app.ai.scoring import compute_total, critical_alerts
from app.ai.topics import normalize_topic

MAX_ATTEMPTS = 2


class EvaluationError(Exception):
    """No se pudo obtener una evaluación válida. `transient` = vale la pena reintentar luego."""

    def __init__(self, message: str, transient: bool = False) -> None:
        super().__init__(message)
        self.transient = transient


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


MIN_QUOTE_CHARS = 8  # "ok" or "Thanks" would match (and highlight) half the conversation


def verify_quotes(output: ModelOutput, content: str) -> ModelOutput:
    """Descarta citas que NO están textualmente en una línea de la conversación, y las demasiado
    cortas para señalar un lugar concreto.

    Así la interfaz nunca resalta texto que el modelo inventó, parafraseó o que es genérico.
    """
    lines = [_normalize(line) for line in content.splitlines()]
    for result in output.criteria.values():
        result.quotes = [
            q
            for q in result.quotes
            if len(_normalize(q)) >= MIN_QUOTE_CHARS
            and any(_normalize(q) in line for line in lines)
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


OUTPUT_TOKENS_BASE = 400  # alerts and JSON structure
OUTPUT_TOKENS_PER_CRITERION = 220  # evidence + up to 3 short quotes (the demo uses ~75)


def output_budget(criteria_count: int, ceiling: int) -> int:
    """Output tokens to allow: grows with the rubric, so a long rubric is not cut off."""
    return min(OUTPUT_TOKENS_BASE + OUTPUT_TOKENS_PER_CRITERION * criteria_count, ceiling)


def omitted_marker(chars: int) -> str:
    return f"[... {chars} characters omitted from the middle of the conversation ...]"


def fit_content(content: str, max_chars: int) -> tuple[str, int | None]:
    """Keeps the beginning AND the end of a long conversation (greeting, resolution and closing
    usually live there) and drops the middle. Returns the text and how many characters of the
    original were sent, or None when nothing was cut."""
    if len(content) <= max_chars:
        return content, None
    head_len = int(max_chars * 0.6)
    tail_len = max_chars - head_len
    head, tail = content[:head_len], content[-tail_len:]
    # Cut on line breaks when possible so no line is sent half-way.
    if (cut := head.rfind("\n")) > head_len // 2:
        head = head[:cut]
    if 0 <= (cut := tail.find("\n")) < tail_len // 2:
        tail = tail[cut + 1 :]
    omitted = len(content) - len(head) - len(tail)
    return f"{head}\n{omitted_marker(omitted)}\n{tail}", len(head) + len(tail)


def evaluate(
    provider: LLMProvider,
    criteria: list[Criterion],
    channel: str,
    content: str,
    max_chars: int,
    max_output_tokens: int = 8000,
    topics: list[str] | None = None,
) -> EvaluationResult:
    sent, analyzed_chars = fit_content(content, max_chars)
    system, user = build_prompt(criteria, channel, sent, topics)
    budget = output_budget(len(criteria), max_output_tokens)
    last_error = ""
    for attempt in range(MAX_ATTEMPTS):
        prompt = (
            user
            if attempt == 0
            else f"{user}\n\nYour previous reply was invalid ({last_error}). Reply with JSON only."
        )
        try:
            raw = provider.complete(system, prompt, max_tokens=budget)
        except OutputTruncated:
            last_error = "it was cut off; keep evidence short"
            budget = min(budget * 2, max_output_tokens)
            continue
        except ProviderError as error:
            raise EvaluationError(f"AI provider unavailable: {error}", transient=True) from error
        try:
            # Quotes are checked against the FULL conversation, not the shortened copy.
            output = parse_output(raw, criteria, content)
        except ValueError as error:
            last_error = str(error)[:200]
            continue
        # La IA propone, el código decide: el total y las alertas críticas se calculan aquí.
        alerts = [*output.alerts, *critical_alerts(criteria, output.criteria)]
        return EvaluationResult(
            scores=output.criteria,
            alerts=alerts,
            total=compute_total(criteria, output.criteria),
            analyzed_chars=analyzed_chars,
            topic=normalize_topic(output.topic, topics) if topics else None,
        )
    raise EvaluationError(f"invalid AI output after {MAX_ATTEMPTS} attempts: {last_error}")
