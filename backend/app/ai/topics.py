"""Contact reasons ("topics"): a closed list per campaign so they can be counted reliably.

Free-text labels from a model fragment ("refund", "refund request", "money back"); a closed list
does not. Each campaign can define its own list in the staff portal; "Other" is always included.
"""

from typing import Any

DEFAULT_TOPICS = [
    "Order status",
    "Returns and refunds",
    "Billing and payments",
    "Account access",
    "Product question",
    "Technical issue",
    "Complaint",
]
OTHER = "Other"
MAX_TOPICS = 20
MAX_TOPIC_LENGTH = 60


def campaign_topics(settings: dict[str, Any]) -> list[str]:
    """The campaign's topics (or the defaults), always ending with "Other"."""
    topics = [t for t in settings.get("topics", DEFAULT_TOPICS) if t.lower() != OTHER.lower()]
    return [*topics, OTHER]


def normalize_topic(value: str | None, topics: list[str]) -> str | None:
    """Maps the model's answer onto the list (case-insensitive); unknown answers become Other."""
    if value is None:
        return None
    wanted = value.strip().lower()
    for topic in topics:
        if topic.lower() == wanted:
            return topic
    return OTHER


def clean_topics(raw: list[str]) -> list[str]:
    """Validates a list typed by staff. Raises ValueError with an English message."""
    cleaned: list[str] = []
    for value in raw:
        topic = " ".join(value.split())
        if not topic or topic.lower() == OTHER.lower():
            continue
        if len(topic) > MAX_TOPIC_LENGTH:
            raise ValueError(f"'{topic[:20]}…' is longer than {MAX_TOPIC_LENGTH} characters")
        if topic.lower() not in {t.lower() for t in cleaned}:
            cleaned.append(topic)
    if len(cleaned) < 2:
        raise ValueError("Add at least 2 topics")
    if len(cleaned) > MAX_TOPICS:
        raise ValueError(f"Use at most {MAX_TOPICS} topics")
    return cleaned
