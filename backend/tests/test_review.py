from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Campaign, Evaluation, Interaction
from app.services.review import REVIEW_TIME_CAP_SECONDS
from tests.helpers import login_headers, make_evaluated


def _url(interaction: Interaction, suffix: str = "review") -> str:
    return f"/interactions/{interaction.id}/{suffix}"


def _evaluation(db: Session, interaction: Interaction) -> Evaluation:
    db.expire_all()
    return db.scalars(select(Evaluation).where(Evaluation.interaction_id == interaction.id)).one()


def test_approve_keeps_ai_scores_and_records_review_time(client: TestClient, db: Session) -> None:
    _, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    headers = login_headers(client, "ana")

    assert client.post(_url(interaction, "review/start"), headers=headers).status_code == 204
    response = client.post(_url(interaction), json={"action": "approve"}, headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "approved"
    assert body["final_total"] == body["ai_total"] == 72.0
    assert body["review_seconds"] is not None


def test_correct_with_changes_marks_corrected_and_recomputes_total(
    client: TestClient, db: Session
) -> None:
    _, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    headers = login_headers(client, "ana")

    response = client.post(
        _url(interaction),
        json={"action": "correct", "scores": {"verifies_identity": 40, "closing": 60}, "note": "x"},
        headers=headers,
    )

    body = response.json()
    assert body["status"] == "corrected"
    assert body["final_total"] == 48.0  # (60*40 + 40*60) / 100
    assert body["review_note"] == "x"


def test_correct_without_changes_counts_as_approved(client: TestClient, db: Session) -> None:
    _, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    response = client.post(
        _url(interaction),
        json={"action": "correct", "scores": {"verifies_identity": 80, "closing": 60}},
        headers=login_headers(client, "ana"),
    )
    assert response.json()["status"] == "approved"


def test_cannot_review_twice(client: TestClient, db: Session) -> None:
    _, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    headers = login_headers(client, "ana")
    client.post(_url(interaction), json={"action": "approve"}, headers=headers)
    again = client.post(_url(interaction), json={"action": "approve"}, headers=headers)
    assert again.status_code == 409


def test_cannot_review_another_campaigns_interaction(client: TestClient, db: Session) -> None:
    make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    _, foreign = make_evaluated(db, "cliente-b", "beto", identity=80, closing=60)
    response = client.post(
        _url(foreign), json={"action": "approve"}, headers=login_headers(client, "ana")
    )
    assert response.status_code == 404
    assert _evaluation(db, foreign).status == "pending"


def test_invalid_corrections_are_rejected(client: TestClient, db: Session) -> None:
    _, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    headers = login_headers(client, "ana")
    missing = {"action": "correct", "scores": {"closing": 60}}
    out_of_range = {"action": "correct", "scores": {"verifies_identity": 150, "closing": 60}}
    assert client.post(_url(interaction), json=missing, headers=headers).status_code == 422
    assert client.post(_url(interaction), json=out_of_range, headers=headers).status_code == 422
    assert _evaluation(db, interaction).status == "pending"


def test_cannot_approve_when_the_ai_gave_no_scores(client: TestClient, db: Session) -> None:
    _, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    evaluation = _evaluation(db, interaction)
    evaluation.ai_scores, evaluation.ai_total = {}, None
    db.commit()
    headers = login_headers(client, "ana")

    assert (
        client.post(_url(interaction), json={"action": "approve"}, headers=headers).status_code
        == 422
    )
    manual = {"action": "correct", "scores": {"verifies_identity": 70, "closing": 70}}
    assert (
        client.post(_url(interaction), json=manual, headers=headers).json()["status"] == "corrected"
    )


def test_review_time_is_capped(client: TestClient, db: Session) -> None:
    _, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    evaluation = _evaluation(db, interaction)
    evaluation.review_started_at = datetime.now(UTC) - timedelta(hours=3)
    db.commit()
    response = client.post(
        _url(interaction), json={"action": "approve"}, headers=login_headers(client, "ana")
    )
    assert response.json()["review_seconds"] == REVIEW_TIME_CAP_SECONDS


def test_metrics_concordance_and_time_saved(client: TestClient, db: Session) -> None:
    campaign, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    headers = login_headers(client, "ana")
    client.post(_url(interaction, "review/start"), headers=headers)
    client.post(
        _url(interaction),
        json={"action": "correct", "scores": {"verifies_identity": 75, "closing": 20}},
        headers=headers,
    )
    stored = db.get(Campaign, campaign.id)
    assert stored is not None
    stored.settings = {"manual_review_seconds": 300}
    db.commit()  # antes de expire_all(), que descartaría el cambio pendiente
    evaluation = _evaluation(db, interaction)
    evaluation.review_seconds = 60
    db.commit()

    metrics = client.get("/metrics/review", headers=headers).json()

    assert metrics["reviewed"] == 1 and metrics["corrected"] == 1
    assert metrics["concordance"] == 50.0  # identity 80->75 concuerda; closing 60->20 no
    assert metrics["avg_review_seconds"] == 60.0
    assert metrics["estimated_seconds_saved"] == 240  # (300 - 60) * 1
    assert metrics["providers"] == ["test"]
