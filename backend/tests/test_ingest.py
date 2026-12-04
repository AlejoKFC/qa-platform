"""Interaction imports: anonymization, file format, row rules, idempotency and the staff API."""

import csv
import io
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.providers.mock import MockProvider
from app.db.models import Agent, Campaign, Evaluation, ImportBatch, Interaction
from app.ingest.csv_source import MAX_ROWS, FileError, parse_csv
from app.ingest.redact import luhn_ok, redact
from app.ingest.service import ImportSummary, ingest
from app.services.admin import create_campaign
from app.services.evaluation import evaluate_pending
from tests.helpers import (
    get_agent,
    login_headers,
    make_campaign_with_user,
    make_rubric,
    make_staff,
    staff_headers,
)

HEADER = ["external_id", "channel", "agent_name", "agent_id", "occurred_at", "transcript"]
NOW = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)
CHAT = "Customer: Where is my order?\nAgent: Hi! Can you confirm the email on the account?"
SAMPLES = Path(__file__).resolve().parents[2] / "data" / "imports"


def to_csv(*rows: tuple[str, ...], header: list[str] = HEADER) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode()


def row(external_id: str = "ZD-1", **fields: str) -> tuple[str, ...]:
    values = {
        "channel": "chat",
        "agent_name": "Ana Gómez",
        "agent_id": "",
        "occurred_at": "2026-12-03T10:00:00-05:00",
        "transcript": CHAT,
        **fields,
    }
    return (external_id, *(values[name] for name in HEADER[1:]))


def run(db: Session, campaign: Campaign, data: bytes, dry_run: bool = False) -> ImportSummary:
    return ingest(
        db,
        campaign,
        parse_csv(data),
        created_by="test",
        timezone="America/Bogota",
        raw=data,
        dry_run=dry_run,
        now=NOW,
    )


# ---------------------------------------------------------------- anonymization


@pytest.mark.parametrize(
    ("text", "expected", "label"),
    [
        ("mail sam.demo@example.com now", "mail [EMAIL] now", "EMAIL"),
        ("call +1 (555) 201-3344", "call [PHONE]", "PHONE"),
        ("call 555-201-3344", "call [PHONE]", "PHONE"),
        ("cel +57 300 123 4567", "cel [PHONE]", "PHONE"),
        ("card 4111 1111 1111 1111", "card [CARD]", "CARD"),
        ("card 4111-1111-1111-1112", "card [NUMBER]", "NUMBER"),  # fails the card checksum
        ("ssn 123-45-6789", "ssn [SSN]", "SSN"),
        ("my PIN is 0000", "my PIN is [SECRET]", "SECRET"),
        ("the cvv: 123", "the cvv: [SECRET]", "SECRET"),
        ("account 98765432", "account [NUMBER]", "NUMBER"),
    ],
)
def test_personal_data_is_removed(text: str, expected: str, label: str) -> None:
    result = redact(text)
    assert result.text == expected
    assert result.counts == {label: 1}


@pytest.mark.parametrize(
    "text",
    [
        "order 1077 placed on 2026-12-04 at 10:30",
        "it costs $1,250.00",
        "12.500.000 COP",  # 8 digits: an amount, not a phone
        "pinned 1234",
        "Agent: Hi! Thanks for contacting us.",
    ],
)
def test_ordinary_text_is_kept(text: str) -> None:
    assert redact(text).text == text


@pytest.mark.parametrize("filler", ["a", "1-", "a.", "a@"])
def test_redaction_stays_fast_on_hostile_text(filler: str) -> None:
    """A 50,000-character line without spaces took ~2 s with an unbounded email pattern."""
    text = "Agent: hi\n" + filler * (49_000 // len(filler))
    started = time.perf_counter()
    redact(text)
    assert time.perf_counter() - started < 0.5


def test_card_checksum() -> None:
    assert luhn_ok("4111111111111111") and not luhn_ok("4111111111111112")


# ---------------------------------------------------------------- file format


def test_excel_bom_and_column_names_are_tolerated() -> None:
    data = "﻿" + to_csv(row(), header=[h.upper() for h in HEADER]).decode()
    assert parse_csv(data.encode())[0].external_id == "ZD-1"


@pytest.mark.parametrize(
    ("data", "status", "message"),
    [
        (b"", 422, "empty"),
        (b"external_id,channel\nZD-1,chat\n", 422, "Missing columns: agent_name, occurred_at"),
        (to_csv(), 422, "no rows"),
        ("caf\xe9".encode("latin-1"), 422, "UTF-8"),
        (b"x" * (5 * 1024 * 1024 + 1), 413, "too large"),
    ],
)
def test_unusable_files_are_rejected(data: bytes, status: int, message: str) -> None:
    with pytest.raises(FileError) as error:
        parse_csv(data)
    assert error.value.status == status and message in str(error.value)


def test_row_limit() -> None:
    data = to_csv(*(row(f"ZD-{n}") for n in range(MAX_ROWS + 1)))
    with pytest.raises(FileError, match="Too many rows"):
        parse_csv(data)


# ---------------------------------------------------------------- rules and idempotency


@pytest.fixture
def campaign(db: Session) -> Campaign:
    return make_campaign_with_user(db, "acme", "ana.acme")


def test_import_saves_anonymized_rows_and_matches_agents(db: Session, campaign: Campaign) -> None:
    existing = get_agent(db, campaign, "Ana Gómez")
    data = to_csv(
        row("ZD-1", transcript=CHAT + "\nCustomer: ana.customer@example.com"),
        row("ZD-2", agent_name="  ANA   gómez ", agent_id="zd-7"),  # same person, other spelling
        row("ZD-3", agent_name="Bruno Díaz", channel="email"),  # email arrives as a ticket
        row("ZD-4", agent_name="Bruno Díaz", occurred_at="2026-12-03 08:00:00"),  # no offset
    )
    summary = run(db, campaign, data)
    assert (summary.imported, summary.skipped_existing, summary.errors) == (4, 0, 0)
    assert summary.new_agents == ["Bruno Díaz"]
    assert summary.redactions == {"EMAIL": 1}

    saved = {i.external_id: i for i in db.scalars(select(Interaction))}
    assert "@" not in saved["ZD-1"].content and "[EMAIL]" in saved["ZD-1"].content
    assert saved["ZD-1"].agent_id == saved["ZD-2"].agent_id == existing.id
    assert saved["ZD-3"].channel == "ticket"
    assert saved["ZD-4"].occurred_at == datetime(2026, 12, 3, 13, 0, tzinfo=UTC)  # Bogotá = -5
    db.refresh(existing)
    assert existing.external_id == "zd-7"  # learned from the file
    batch = db.scalars(select(ImportBatch)).one()
    assert (batch.imported, batch.created_by, batch.redactions) == (4, "test", {"EMAIL": 1})
    assert {i.import_batch_id for i in saved.values()} == {batch.id}


def test_importing_the_same_export_twice_changes_nothing(db: Session, campaign: Campaign) -> None:
    data = to_csv(row("ZD-1"), row("ZD-2"))
    run(db, campaign, data)
    again = run(db, campaign, data)
    assert (again.imported, again.skipped_existing) == (0, 2)
    assert len(db.scalars(select(Interaction)).all()) == 2


def test_agent_id_wins_over_the_name(db: Session, campaign: Campaign) -> None:
    run(db, campaign, to_csv(row("ZD-1", agent_name="Ana Gómez", agent_id="zd-7")))
    renamed = run(db, campaign, to_csv(row("ZD-2", agent_name="Ana G. Ruiz", agent_id="zd-7")))
    assert renamed.new_agents == []
    other = run(db, campaign, to_csv(row("ZD-3", agent_name="Ana Gómez", agent_id="zd-9")))
    assert other.new_agents == ["Ana Gómez"]  # same name, different person
    assert len(db.scalars(select(Agent)).all()) == 2


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"external_id": ""}, "external_id is empty"),
        ({"channel": "phone"}, "channel 'phone' is not enabled"),
        ({"agent_name": "  "}, "agent_name is empty"),
        ({"occurred_at": "yesterday"}, "is not a date"),
        ({"occurred_at": "2026-12-05T10:00:00+00:00"}, "in the future"),
        ({"transcript": ""}, "transcript is empty"),
        ({"transcript": "Customer: hello?"}, "no 'Agent:' lines"),
        ({"transcript": "Agent: hi\n" + "x" * 50_001}, "longer than 50,000"),
    ],
)
def test_bad_rows_are_reported_and_skipped(
    db: Session, campaign: Campaign, fields: dict[str, str], message: str
) -> None:
    external_id = fields.pop("external_id", "ZD-2")
    summary = run(db, campaign, to_csv(row("ZD-1"), row(external_id, **fields)))
    assert summary.imported == 1 and summary.errors == 1
    assert summary.error_messages[0].startswith("Row 3: ") and message in summary.error_messages[0]


def test_repeated_ids_inside_the_file_are_errors(db: Session, campaign: Campaign) -> None:
    summary = run(db, campaign, to_csv(row("ZD-1"), row("ZD-1")))
    assert summary.imported == 1
    assert summary.error_messages == ["Row 3: external_id repeats row 2 of this file"]


def test_channels_follow_the_campaign(db: Session) -> None:
    chat_only = create_campaign(db, "chat-only", "Chat only", {}, ["chat"])
    summary = run(db, chat_only, to_csv(row("ZD-1", channel="ticket")))
    assert summary.errors == 1 and "use chat" in summary.error_messages[0]


def test_dry_run_saves_nothing(db: Session, campaign: Campaign) -> None:
    summary = run(db, campaign, to_csv(row("ZD-1", agent_name="New Person")), dry_run=True)
    assert (summary.imported, summary.new_agents, summary.batch_id) == (1, ["New Person"], None)
    for model in (Interaction, Agent, ImportBatch):
        assert db.scalars(select(model)).all() == []


def test_imported_cases_are_evaluated_by_the_nightly_pipeline(
    db: Session, campaign: Campaign
) -> None:
    make_rubric(db, campaign)
    run(db, campaign, to_csv(row("ZD-1"), row("ZD-2")))
    assert evaluate_pending(db, campaign, MockProvider(), limit=10).evaluated == 2
    assert len(db.scalars(select(Evaluation)).all()) == 2


def test_sample_files_in_the_repo_work(db: Session) -> None:
    campaign = make_campaign_with_user(db, "demo-ecommerce", "ana.demo")
    good = (SAMPLES / "sample_interactions.csv").read_bytes()
    bad = (SAMPLES / "sample_interactions_with_errors.csv").read_bytes()
    first, second = run(db, campaign, good), run(db, campaign, bad)
    assert (first.imported, first.errors, len(first.new_agents)) == (6, 0, 4)  # "laura" matched
    assert (second.imported, second.errors) == (1, 5)


# ---------------------------------------------------------------- staff API


def _upload(
    client: TestClient,
    campaign_id: int,
    data: bytes,
    headers: dict[str, str],
    dry_run: bool = False,
) -> Any:  # the test client's response type depends on the installed httpx flavor
    return client.post(
        f"/staff/campaigns/{campaign_id}/imports",
        params={"dry_run": str(dry_run).lower()},
        files={"file": ("export.csv", data, "text/csv")},
        headers=headers,
    )


def test_developer_imports_and_the_response_has_no_conversation_text(
    db: Session, client: TestClient, campaign: Campaign
) -> None:
    make_staff(db, "dev.one", "developer")
    headers = staff_headers(client, "dev.one")
    secret = "Agent: hi\nCustomer: my email is private.person@example.com"
    data = to_csv(row("ZD-1", transcript=secret))

    checked = _upload(client, campaign.id, data, headers, dry_run=True)
    assert checked.status_code == 200 and checked.json()["dry_run"] is True
    assert db.scalars(select(Interaction)).all() == []

    response = _upload(client, campaign.id, data, headers)
    body = response.json()
    assert (body["imported"], body["redactions"]) == (1, {"EMAIL": 1})
    assert "private.person" not in response.text and "Customer:" not in response.text
    history = client.get(f"/staff/campaigns/{campaign.id}/imports", headers=headers).json()
    assert history[0]["filename"] == "export.csv" and history[0]["created_by"] == "dev.one"


def test_only_developers_import_and_only_into_active_campaigns(
    db: Session, client: TestClient, campaign: Campaign
) -> None:
    make_staff(db, "boss.one", "manager")
    make_staff(db, "dev.one", "developer")
    data = to_csv(row())
    assert _upload(client, campaign.id, data, staff_headers(client, "boss.one")).status_code == 403
    assert _upload(client, campaign.id, data, login_headers(client, "ana.acme")).status_code == 401
    draft = create_campaign(db, "draft-one", "Draft", {})
    draft.status = "draft"
    db.commit()
    blocked = _upload(client, draft.id, data, staff_headers(client, "dev.one"))
    assert blocked.status_code == 409
    assert _upload(client, 999, data, staff_headers(client, "dev.one")).status_code == 404


def test_rows_land_only_in_the_campaign_of_the_url(
    db: Session, client: TestClient, campaign: Campaign
) -> None:
    other = make_campaign_with_user(db, "other", "otto")
    make_staff(db, "dev.one", "developer")
    _upload(client, other.id, to_csv(row("ZD-1")), staff_headers(client, "dev.one"))
    assert [i.campaign_id for i in db.scalars(select(Interaction))] == [other.id]
    # The same external id in another campaign is a different case, not a duplicate.
    again = _upload(client, campaign.id, to_csv(row("ZD-1")), staff_headers(client, "dev.one"))
    assert again.json()["imported"] == 1


def test_unusable_file_returns_a_clear_error(
    db: Session, client: TestClient, campaign: Campaign
) -> None:
    make_staff(db, "dev.one", "developer")
    response = _upload(client, campaign.id, b"a,b\n1,2\n", staff_headers(client, "dev.one"))
    assert response.status_code == 422 and "Missing columns" in response.json()["detail"]
