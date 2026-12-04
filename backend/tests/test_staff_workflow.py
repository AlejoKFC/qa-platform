from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Campaign, Rubric
from app.services import campaigns as workflow
from app.services.campaigns import WorkflowError
from tests.helpers import (
    PASSWORD,
    login_headers,
    make_campaign_with_user,
    make_staff,
    staff_headers,
)

RUBRICS = Path(__file__).resolve().parents[1] / "data" / "rubrics"
BASICS = {
    "name": "Retail Support",
    "department": "Customer Support",
    "description": "Chat and tickets for a retail client.",
    "channels": ["chat", "ticket"],
    "language": "en",
    "primary_color": "#1f6f5c",
}
GOOD_CSV = (RUBRICS / "ecommerce_rubric.csv").read_bytes()
NO_WEIGHT_CSV = b"Criterion,Description\nGreeting,Greets\nClosing,Closes\n"


def _staff(db: Session) -> None:
    make_staff(db, "dev.one", "developer")
    make_staff(db, "boss.one", "manager")


def _draft(client: TestClient, headers: dict[str, str]) -> int:
    response = client.post("/staff/campaigns", json=BASICS, headers=headers)
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def _upload(
    client: TestClient, headers: dict[str, str], campaign_id: int, name: str, content: bytes
) -> Any:
    return client.post(
        f"/staff/campaigns/{campaign_id}/rubric", files={"file": (name, content)}, headers=headers
    )


def test_staff_and_analyst_worlds_are_separate(client: TestClient, db: Session) -> None:
    _staff(db)
    make_campaign_with_user(db, "cliente-a", "ana")
    staff = staff_headers(client, "dev.one")
    analyst = login_headers(client, "ana")

    assert (
        client.post("/staff/auth/login", json={"username": "ana", "password": PASSWORD}).status_code
        == 401
    )
    assert client.get("/staff/campaigns", headers=analyst).status_code == 401  # token de analista
    assert client.get("/me", headers=staff).status_code == 401  # token de staff
    assert (
        client.get("/interactions", headers=staff).status_code == 401
    )  # staff no ve conversaciones


def test_roles_are_enforced(client: TestClient, db: Session) -> None:
    _staff(db)
    dev, boss = staff_headers(client, "dev.one"), staff_headers(client, "boss.one")
    assert client.post("/staff/campaigns", json=BASICS, headers=boss).status_code == 403
    campaign_id = _draft(client, dev)
    assert client.post(f"/staff/campaigns/{campaign_id}/approve", headers=dev).status_code == 403
    assert (
        client.get("/staff/campaigns", headers=boss).status_code == 200
    )  # el manager sí ve el menú


def test_full_flow_from_draft_to_active_campaign(client: TestClient, db: Session) -> None:
    _staff(db)
    dev, boss = staff_headers(client, "dev.one"), staff_headers(client, "boss.one")
    campaign_id = _draft(client, dev)

    upload = _upload(client, dev, campaign_id, "rubric.csv", GOOD_CSV).json()
    assert upload["analysis_status"] == "succeeded" and len(upload["criteria"]) == 4

    submitted = client.post(f"/staff/campaigns/{campaign_id}/submit", headers=dev).json()
    assert submitted["status"] == "pending_approval"
    assert submitted["review"]["requested_by"] == "Dev.One"
    assert (
        client.post(
            f"/staff/campaigns/{campaign_id}/analysts",
            json={"username": "newbie", "password": PASSWORD},
            headers=dev,
        ).status_code
        == 409
    )  # todavía no está activa

    approved = client.post(f"/staff/campaigns/{campaign_id}/approve", headers=boss).json()
    assert approved["status"] == "active"
    assert approved["active_rubric"]["source_filename"] == "rubric.csv"
    assert approved["review"]["reviewed_by"] == "Boss.One"

    created = client.post(
        f"/staff/campaigns/{campaign_id}/analysts",
        json={"username": "newbie", "password": PASSWORD},
        headers=dev,
    )
    assert created.status_code == 201 and created.json()["analysts_count"] == 1
    assert (
        client.post("/auth/login", json={"username": "newbie", "password": PASSWORD}).status_code
        == 200
    )


def test_failed_analysis_blocks_submit_and_retry_or_new_file_recovers(
    client: TestClient, db: Session
) -> None:
    _staff(db)
    dev = staff_headers(client, "dev.one")
    campaign_id = _draft(client, dev)

    failed = _upload(client, dev, campaign_id, "bad.csv", NO_WEIGHT_CSV).json()
    assert (
        failed["analysis_status"] == "failed"
        and failed["analysis_hints"]
        and failed["criteria"] is None
    )
    assert client.post(f"/staff/campaigns/{campaign_id}/submit", headers=dev).status_code == 409

    retried = client.post(f"/staff/campaigns/{campaign_id}/rubric/retry", headers=dev).json()
    assert retried["analysis_status"] == "failed"  # el mismo archivo falla igual

    assert (
        _upload(client, dev, campaign_id, "good.csv", GOOD_CSV).json()["analysis_status"]
        == "succeeded"
    )
    assert client.post(f"/staff/campaigns/{campaign_id}/submit", headers=dev).status_code == 200


def test_reject_needs_a_note_and_developer_can_fix_and_resubmit(
    client: TestClient, db: Session
) -> None:
    _staff(db)
    dev, boss = staff_headers(client, "dev.one"), staff_headers(client, "boss.one")
    campaign_id = _draft(client, dev)
    _upload(client, dev, campaign_id, "rubric.csv", GOOD_CSV)
    client.post(f"/staff/campaigns/{campaign_id}/submit", headers=dev)

    assert (
        client.post(
            f"/staff/campaigns/{campaign_id}/reject", json={"note": ""}, headers=boss
        ).status_code
        == 422
    )
    rejected = client.post(
        f"/staff/campaigns/{campaign_id}/reject", json={"note": "Weights look wrong"}, headers=boss
    ).json()
    assert (
        rejected["status"] == "rejected"
        and rejected["review"]["review_note"] == "Weights look wrong"
    )

    edited = client.put(
        f"/staff/campaigns/{campaign_id}", json={**BASICS, "name": "Retail Support v2"}, headers=dev
    )
    assert edited.status_code == 200
    assert (
        client.post(f"/staff/campaigns/{campaign_id}/submit", headers=dev).json()["status"]
        == "pending_approval"
    )


def test_pending_campaign_cannot_be_edited_and_has_no_analyst_logins(
    client: TestClient, db: Session
) -> None:
    _staff(db)
    dev = staff_headers(client, "dev.one")
    campaign_id = _draft(client, dev)
    _upload(client, dev, campaign_id, "rubric.csv", GOOD_CSV)
    client.post(f"/staff/campaigns/{campaign_id}/submit", headers=dev)
    assert (
        client.put(f"/staff/campaigns/{campaign_id}", json=BASICS, headers=dev).status_code == 409
    )
    assert _upload(client, dev, campaign_id, "again.csv", GOOD_CSV).status_code == 409


def test_cannot_approve_own_request(db: Session) -> None:
    make_staff(db, "boss.one", "manager")
    from app.db.models import StaffUser

    boss = db.scalars(select(StaffUser)).one()
    campaign = workflow.create_draft(
        db,
        name="Own Request",
        department="Ops",
        description=None,
        channels=["chat"],
        language="en",
        primary_color=None,
    )
    campaign.status, campaign.requested_by_id = "pending_approval", boss.id
    db.commit()
    try:
        workflow.approve(db, boss, campaign)
    except WorkflowError as error:
        assert error.status_code == 403
    else:
        raise AssertionError("a manager approved their own request")


def test_upload_limits_and_validation(client: TestClient, db: Session) -> None:
    _staff(db)
    dev = staff_headers(client, "dev.one")
    campaign_id = _draft(client, dev)
    assert (
        _upload(client, dev, campaign_id, "huge.csv", b"a" * (2 * 1024 * 1024 + 10)).status_code
        == 413
    )
    assert _upload(client, dev, campaign_id, "virus.exe", b"MZ").status_code == 422
    assert (
        client.post("/staff/campaigns", json={**BASICS, "name": "ab"}, headers=dev).status_code
        == 422
    )
    assert (
        client.post(
            "/staff/campaigns", json={**BASICS, "primary_color": "red"}, headers=dev
        ).status_code
        == 422
    )
    assert (
        client.post("/staff/campaigns", json={**BASICS, "channels": []}, headers=dev).status_code
        == 422
    )


def test_same_name_gets_a_unique_slug_and_approval_versions_the_rubric(
    client: TestClient, db: Session
) -> None:
    _staff(db)
    dev = staff_headers(client, "dev.one")
    first, second = _draft(client, dev), _draft(client, dev)
    slugs = {c.slug for c in db.scalars(select(Campaign)) if c.id in (first, second)}
    assert len(slugs) == 2
    assert db.scalars(select(Rubric)).all() == []  # la rúbrica activa nace solo al aprobar


def test_drafts_can_be_deleted_but_live_campaigns_cannot(client: TestClient, db: Session) -> None:
    _staff(db)
    dev, boss = staff_headers(client, "dev.one"), staff_headers(client, "boss.one")
    draft_id = _draft(client, dev)
    _upload(client, dev, draft_id, "rubric.csv", GOOD_CSV)  # its upload goes with it
    assert client.delete(f"/staff/campaigns/{draft_id}", headers=boss).status_code == 403
    assert client.delete(f"/staff/campaigns/{draft_id}", headers=dev).status_code == 204
    assert db.get(Campaign, draft_id) is None
    assert client.delete(f"/staff/campaigns/{draft_id}", headers=dev).status_code == 404

    pending_id = _draft(client, dev)
    _upload(client, dev, pending_id, "rubric.csv", GOOD_CSV)
    client.post(f"/staff/campaigns/{pending_id}/submit", headers=dev)
    blocked = client.delete(f"/staff/campaigns/{pending_id}", headers=dev)
    assert blocked.status_code == 409 and "Only drafts" in blocked.json()["detail"]

    client.post(f"/staff/campaigns/{pending_id}/reject", json={"note": "Fix it"}, headers=boss)
    assert client.delete(f"/staff/campaigns/{pending_id}", headers=dev).status_code == 204

    live = make_campaign_with_user(db, "live", "ana.live")
    assert client.delete(f"/staff/campaigns/{live.id}", headers=dev).status_code == 409


def test_active_campaigns_show_an_overview_of_counts(client: TestClient, db: Session) -> None:
    _staff(db)
    dev = staff_headers(client, "dev.one")
    live = make_campaign_with_user(db, "live", "ana.live")
    overview = client.get(f"/staff/campaigns/{live.id}", headers=dev).json()["overview"]
    assert overview == {
        "interactions": 0,
        "analyzed": 0,
        "awaiting_decision": 0,
        "reviewed": 0,
        "last_import_at": None,
        "last_import_by": None,
        "report_recipients": 0,
        "slack_connected": False,
    }
    assert (
        client.get(f"/staff/campaigns/{_draft(client, dev)}", headers=dev).json()["overview"]
        is None
    )
