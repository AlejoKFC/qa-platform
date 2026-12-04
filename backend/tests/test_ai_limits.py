"""Long rubrics, long conversations and cut-off replies from the real provider."""

import json
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2
import pytest
from anthropic.types import TextBlock
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.ai.evaluator import EvaluationError, evaluate, fit_content, output_budget
from app.ai.providers.anthropic_provider import AnthropicProvider
from app.ai.providers.base import OutputTruncated, ProviderError
from app.ai.providers.mock import MockProvider
from app.ai.schemas import Criterion
from app.services.evaluation import evaluate_pending
from tests.helpers import add_interaction, login_headers, make_campaign_with_user, make_rubric

CRITERIA = [
    Criterion(id="verifies_identity", weight=60, critical=True, description="Verifies customer"),
    Criterion(id="closing", weight=40, critical=False, description="Closes politely"),
]
CLOSING_LINE = "Agent: Is there anything else I can help you with today?"
LONG = "\n".join(
    ["Agent: Hello, let me verify your account first."]
    + [f"Customer: message number {n} about the same problem" for n in range(400)]
    + [CLOSING_LINE]
)


def _reply(quote: str = "") -> str:
    return json.dumps(
        {
            "criteria": {
                "verifies_identity": {"score": 90, "evidence": "x"},
                "closing": {"score": 90, "evidence": "y", "quotes": [quote] if quote else []},
            },
            "alerts": [],
        }
    )


class ScriptedProvider:
    name = "scripted"

    def __init__(self, replies: list[str | Exception]) -> None:
        self.replies = replies
        self.budgets: list[int] = []
        self.prompts: list[str] = []

    def complete(self, system: str, user: str, max_tokens: int = 1024) -> str:
        self.budgets.append(max_tokens)
        self.prompts.append(user)
        reply = self.replies[min(len(self.budgets) - 1, len(self.replies) - 1)]
        if isinstance(reply, Exception):
            raise reply
        return reply


# ---------------------------------------------------------------- output budget


def test_output_budget_grows_with_the_rubric_and_has_a_ceiling() -> None:
    assert output_budget(4, 8000) < output_budget(20, 8000)
    assert output_budget(20, 8000) > 1000  # the old fixed limit cut long rubrics
    assert output_budget(50, 8000) == 8000


def test_cut_off_reply_is_retried_with_a_bigger_budget() -> None:
    provider = ScriptedProvider([OutputTruncated("cut"), _reply()])
    result = evaluate(provider, CRITERIA, "chat", "Agent: hi", 6000, 8000)
    assert result.total == 90.0
    assert provider.budgets[1] == 2 * provider.budgets[0]


def test_reply_cut_off_twice_goes_to_a_human_not_to_a_retry_later() -> None:
    with pytest.raises(EvaluationError) as error:
        evaluate(ScriptedProvider([OutputTruncated("cut")]), CRITERIA, "chat", "Agent: hi", 6000)
    assert not error.value.transient
    assert "cut off" in str(error.value)


# ---------------------------------------------------------------- long conversations


def test_long_conversation_keeps_the_beginning_and_the_end() -> None:
    sent, analyzed = fit_content(LONG, 2000)
    assert analyzed is not None and analyzed <= 2000
    assert sent.startswith("Agent: Hello, let me verify")
    assert sent.endswith(CLOSING_LINE)
    assert "characters omitted from the middle" in sent
    assert fit_content("short", 2000) == ("short", None)


def test_quotes_from_the_end_survive_and_the_marker_cannot_be_quoted() -> None:
    marker = "characters omitted from the middle of the conversation"
    provider = ScriptedProvider([_reply("anything else I can help you with today")])
    result = evaluate(provider, CRITERIA, "chat", LONG, 2000)
    assert result.scores["closing"].quotes == ["anything else I can help you with today"]
    assert result.analyzed_chars is not None

    fake = ScriptedProvider([_reply(marker)])
    assert evaluate(fake, CRITERIA, "chat", LONG, 2000).scores["closing"].quotes == []


def test_partial_analysis_is_stored_and_shown(db: Session, client: TestClient) -> None:
    campaign = make_campaign_with_user(db, "acme", "ana.acme")
    make_rubric(db, campaign)
    long_one = add_interaction(db, campaign, LONG * 3)
    short_one = add_interaction(db, campaign, "Agent: hi\nCustomer: thanks")
    evaluate_pending(db, campaign, MockProvider(), limit=10)

    headers = login_headers(client, "ana.acme")
    long_detail = client.get(f"/interactions/{long_one.id}", headers=headers).json()
    short_detail = client.get(f"/interactions/{short_one.id}", headers=headers).json()
    assert 0 < long_detail["evaluation"]["analyzed_chars"] < len(LONG * 3)
    assert short_detail["evaluation"]["analyzed_chars"] is None


# ---------------------------------------------------------------- Anthropic provider (fake client)


class FakeMessages:
    def __init__(self, stop_reason: str = "end_turn", error: Exception | None = None) -> None:
        self.stop_reason = stop_reason
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> SimpleNamespace:
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(
            stop_reason=self.stop_reason, content=[TextBlock(type="text", text='{"ok": 1}')]
        )


def _provider(messages: FakeMessages) -> AnthropicProvider:
    client = SimpleNamespace(messages=messages)
    return AnthropicProvider("", "test-model", client=client)  # type: ignore[arg-type]


def test_anthropic_provider_passes_the_budget_and_returns_text() -> None:
    messages = FakeMessages()
    assert _provider(messages).complete("sys", "user", max_tokens=1234) == '{"ok": 1}'
    assert messages.calls[0]["max_tokens"] == 1234


def test_anthropic_provider_detects_a_cut_off_reply() -> None:
    with pytest.raises(OutputTruncated):
        _provider(FakeMessages(stop_reason="max_tokens")).complete("sys", "user", max_tokens=10)


def test_anthropic_timeouts_are_transient_errors() -> None:
    timeout = anthropic.APITimeoutError(request=httpx2.Request("POST", "https://api.test"))
    with pytest.raises(ProviderError):
        _provider(FakeMessages(error=timeout)).complete("sys", "user")
