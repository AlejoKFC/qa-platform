from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Evaluation, Interaction
from tests.helpers import login_headers, make_evaluated


def _url(interaction: Interaction, suffix: str = "review") -> str:
    return f"/interactions/{interaction.id}/{suffix}"


def _evaluation(db: Session, interaction: Interaction) -> Evaluation:
    db.expire_all()
    return db.scalars(select(Evaluation).where(Evaluation.interaction_id == interaction.id)).one()


def test_hold_requires_a_note_and_keeps_the_analysis_open(client: TestClient, db: Session) -> None:
    _, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    headers = login_headers(client, "ana")
    assert (
        client.post(_url(interaction), json={"action": "hold"}, headers=headers).status_code == 422
    )

    held = client.post(
        _url(interaction), json={"action": "hold", "note": "Need a second opinion"}, headers=headers
    )
    assert held.status_code == 200 and held.json()["status"] == "on_hold"
    assert client.get("/interactions", headers=headers).json()["items"][0]["status"] == "on_hold"
    assert client.get("/metrics/review", headers=headers).json()["on_hold"] == 1


def test_held_analysis_can_be_approved_later_and_time_accumulates(
    client: TestClient, db: Session
) -> None:
    _, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    headers = login_headers(client, "ana")
    evaluation = _evaluation(db, interaction)
    evaluation.review_started_at = datetime.now(UTC) - timedelta(seconds=120)
    db.commit()
    client.post(
        _url(interaction),
        json={"action": "hold", "note": "Waiting for client policy"},
        headers=headers,
    )
    paused = _evaluation(db, interaction).review_seconds
    assert paused is not None and paused >= 120  # lo trabajado antes de pausar

    client.post(_url(interaction, "review/start"), headers=headers)  # retoma
    evaluation = _evaluation(db, interaction)
    evaluation.review_started_at = datetime.now(UTC) - timedelta(seconds=60)
    db.commit()
    approved = client.post(_url(interaction), json={"action": "approve"}, headers=headers).json()

    assert approved["status"] == "approved"
    assert 180 <= approved["review_seconds"] < 200  # 120 + 60, sin contar el tiempo en espera


def test_held_analysis_does_not_count_as_reviewed(client: TestClient, db: Session) -> None:
    _, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    headers = login_headers(client, "ana")
    client.post(_url(interaction), json={"action": "hold", "note": "x" * 5}, headers=headers)
    metrics = client.get("/metrics/review", headers=headers).json()
    assert metrics["reviewed"] == 0 and metrics["on_hold"] == 1


def test_final_decisions_cannot_be_held_or_changed(client: TestClient, db: Session) -> None:
    _, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    headers = login_headers(client, "ana")
    client.post(_url(interaction), json={"action": "approve"}, headers=headers)
    again = client.post(
        _url(interaction), json={"action": "hold", "note": "too late"}, headers=headers
    )
    assert again.status_code == 409
