"""Simulador determinista para tests y demo SIN API key. No es un modelo: usa palabras clave."""

import json
import re

from app.ai.providers.base import DEFAULT_MAX_TOKENS

POSITIVE: dict[str, list[str]] = {
    "greeting_empathy": ["sorry", "thank", "hello", "hi!", "happy to help", "i can help"],
    "verifies_identity": ["verify", "verified", "confirm the email", "confirming your identity"],
    "identity_check": ["verify", "verified", "confirming your identity", "after verifying"],
    "returns_policy": ["30 days", "business days", "prepaid label", "returns are accepted"],
    "closing": ["anything else", "else i can help"],
    "clear_resolution": [
        "within",
        "business days",
        "effective",
        "issued",
        "dispute",
        "will arrive",
    ],
}
APPLIES_WHEN: dict[str, list[str]] = {"returns_policy": ["return", "refund"]}
NEGATIVE: dict[str, list[str]] = {
    "no_sensitive_data": ["full card number", "pin", "password"],
    "tone": ["whatever", "will be processed soon"],
}
SENSITIVE_REQUEST = re.compile(r"full card number|\bpin\b|password", re.I)


TOPIC_KEYWORDS: dict[str, list[str]] = {
    "order status": [
        "where is my order",
        "tracking",
        "never arrived",
        "hasn't arrived",
        "delivery",
    ],
    "returns and refunds": ["return", "refund", "exchange", "wrong size", "damaged"],
    "billing and payments": ["charge", "charged", "payment", "invoice", "billing", "card"],
    "account access": ["password", "log in", "login", "locked", "sign in", "access"],
    "product question": ["does it", "compatible", "size guide", "in stock", "how do i use"],
    "technical issue": ["error", "crash", "not working", "bug", "app"],
    "complaint": ["complaint", "unacceptable", "manager", "not helpful"],
    # Demo fintech campaign (custom list)
    "card issues": ["card is blocked", "blocked", "pin", "new card"],
    "disputed charges": ["don't recognize", "dispute", "unauthorized charge"],
    "transfers and payments": ["transfer", "payment", "pending"],
    "account updates": ["address", "update my", "phone number"],
    "fraud and security": ["fraud", "stolen", "suspicious", "scam"],
    "fees": ["fee", "overdraft", "interest"],
}


def _topic(conversation: str, topics: list[str]) -> str:
    """Topic whose keywords appear most often (custom topics: their own words)."""
    best, best_hits = "Other", 0
    for topic in topics:
        words = TOPIC_KEYWORDS.get(topic.lower(), [w for w in topic.lower().split() if len(w) > 3])
        hits = sum(conversation.count(word) for word in words)
        if hits > best_hits:
            best, best_hits = topic, hits
    return best


def _quote(conversation: str, needle: str) -> str:
    """Primera línea del AGENTE (texto original, sin el prefijo) que contiene la palabra clave."""
    for line in conversation.splitlines():
        if line.lower().startswith("agent:") and needle in line.lower():
            return line.split(":", 1)[1].strip()[:200]
    return ""


class MockProvider:
    name = "mock"

    def complete(self, system: str, user: str, max_tokens: int = DEFAULT_MAX_TOKENS) -> str:
        rubric = json.loads(_between(user, "<rubric>", "</rubric>"))
        conversation = _between(user, ">", "</interaction>", start_tag="<interaction")
        agent_text = " ".join(
            line for line in conversation.splitlines() if line.lower().startswith("agent:")
        ).lower()
        criteria = {
            c["id"]: self._score(c["id"], agent_text, conversation.lower(), conversation)
            for c in rubric
        }
        topics = json.loads(_between(user, "<topics>", "</topics>")) if "<topics>" in user else []
        return json.dumps(
            {
                "criteria": criteria,
                "alerts": self._alerts(agent_text, conversation),
                "topic": _topic(conversation.lower(), topics),
            }
        )

    @staticmethod
    def _score(
        criterion_id: str, agent_text: str, full_text: str, conversation: str
    ) -> dict[str, object]:
        triggers = APPLIES_WHEN.get(criterion_id)
        if triggers and not any(t in full_text for t in triggers):
            return {
                "score": 0,
                "evidence": "Not applicable to this conversation.",
                "applicable": False,
            }
        for word in NEGATIVE.get(criterion_id, []):
            if re.search(rf"\b{re.escape(word)}", agent_text):
                return {
                    "score": 0,
                    "evidence": f"The agent used a prohibited or dismissive phrase ('{word}').",
                    "quotes": [q] if (q := _quote(conversation, word)) else [],
                }
        if criterion_id in NEGATIVE:
            return {"score": 95, "evidence": "No issue found."}
        for word in POSITIVE.get(criterion_id, []):
            if word in agent_text:
                return {
                    "score": 90,
                    "evidence": "The agent shows this behavior.",
                    "quotes": [q] if (q := _quote(conversation, word)) else [],
                }
        if criterion_id in POSITIVE:
            return {"score": 25, "evidence": "No sign of this behavior from the agent."}
        return {"score": 70, "evidence": "No simulator rule for this criterion."}

    @staticmethod
    def _alerts(agent_text: str, conversation: str) -> list[dict[str, str]]:
        alerts: list[dict[str, str]] = []
        if SENSITIVE_REQUEST.search(agent_text):
            alerts.append(
                {
                    "type": "sensitive_data_request",
                    "severity": "high",
                    "evidence": "Agent asked for card or credential data.",
                }
            )
        if "whatever" in agent_text:
            alerts.append(
                {"type": "rude_tone", "severity": "medium", "evidence": "Dismissive wording."}
            )
        if "not helpful" in conversation.lower() or "??" in conversation:
            alerts.append(
                {
                    "type": "customer_frustration",
                    "severity": "low",
                    "evidence": "Customer sounds frustrated.",
                }
            )
        return alerts


def _between(text: str, start: str, end: str, start_tag: str | None = None) -> str:
    begin = text.index(start_tag) if start_tag else 0
    first = text.index(start, begin) + len(start)
    return text[first : text.index(end, first)].strip()
