"""Removes customer personal data from a conversation BEFORE it is stored.

Rule-based and deliberately aggressive: hiding a long number that was not personal data costs
little (QA judges what the agent did, not the number itself), while a stored card or phone
number is a real incident. What it does NOT catch: names and street addresses (that needs an
entity-recognition model) and short secrets such as a 4-digit PIN with no "PIN" word next to it.
"""

import re
from collections import Counter
from dataclasses import dataclass, field

# Bounded lengths (RFC limits) keep the regex linear: an unbounded "+" makes a 50,000-character
# line without spaces take seconds, and a file of them would tie up the server.
EMAIL = re.compile(
    r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){0,8}\.[A-Za-z]{2,24}"
)
SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
# 13-19 digits, optionally grouped with spaces or dashes ("4111 1111 1111 1111").
CARD_LIKE = re.compile(r"\b\d(?:[ -]?\d){12,18}\b")
PHONE = re.compile(
    r"(?<![\w+])(?:\+\d{1,3}[ .-]?)?(?:\(\d{2,4}\)[ .-]?|\d{2,4}[ .-])\d{3,4}[ .-]?\d{3,4}\b"
)
MIN_PHONE_DIGITS = 10  # shorter groups are usually amounts or references, not phones
SECRET = re.compile(
    r"\b(pin|cvv|cvc|security code|passcode|password)\b([^\d\n]{0,15}?)(\d{3,8})\b",
    re.IGNORECASE,
)
LONG_NUMBER = re.compile(r"\b\d{7,}\b")  # account, order or document numbers


@dataclass
class Redacted:
    text: str
    counts: Counter[str] = field(default_factory=Counter)


def luhn_ok(digits: str) -> bool:
    """Checksum every payment card number passes; tells a card apart from other long numbers."""
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 1:
            value = value * 2 - 9 if value > 4 else value * 2
        total += value
    return total % 10 == 0


def redact(text: str) -> Redacted:
    counts: Counter[str] = Counter()

    def tag(label: str) -> str:
        counts[label] += 1
        return f"[{label}]"

    def card(match: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", match.group(0))
        return tag("CARD" if luhn_ok(digits) else "NUMBER")

    def phone(match: re.Match[str]) -> str:
        if len(re.sub(r"\D", "", match.group(0))) < MIN_PHONE_DIGITS:
            return match.group(0)
        return tag("PHONE")

    def secret(match: re.Match[str]) -> str:
        return f"{match.group(1)}{match.group(2)}{tag('SECRET')}"

    # Order matters: the most specific patterns go first so a card is not taken for a phone.
    text = EMAIL.sub(lambda _: tag("EMAIL"), text)
    text = SSN.sub(lambda _: tag("SSN"), text)
    text = CARD_LIKE.sub(card, text)
    text = PHONE.sub(phone, text)
    text = SECRET.sub(secret, text)
    text = LONG_NUMBER.sub(lambda _: tag("NUMBER"), text)
    return Redacted(text, counts)
