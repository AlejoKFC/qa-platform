"""Two people (or a double click) deciding the same case, and how review time is measured."""

import threading
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Evaluation, Interaction, User
from app.db.session import SessionLocal
from app.services.admin import create_user
from app.services.review import ReviewError, submit_review
from tests.helpers import PASSWORD, login_headers, make_evaluated


def _evaluation(db: Session, interaction: Interaction) -> Evaluation:
    db.expire_all()
    return db.scalars(select(Evaluation).where(Evaluation.interaction_id == interaction.id)).one()


def _started(db: Session, interaction: Interaction, seconds_ago: int) -> None:
    evaluation = _evaluation(db, interaction)
    evaluation.review_started_at = datetime.now(UTC) - timedelta(seconds=seconds_ago)
    db.commit()


def test_concurrent_decisions_on_the_same_case_only_one_wins(db: Session) -> None:
    campaign, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    create_user(db, "beto", PASSWORD, campaign)
    users = {u.username: u.id for u in db.scalars(select(User))}
    barrier = threading.Barrier(2)
    outcomes: dict[str, str] = {}

    def decide(username: str, action: str, scores: dict[str, int] | None) -> None:
        with SessionLocal() as session:
            user = session.get(User, users[username])
            assert user is not None
            barrier.wait()
            try:
                submit_review(session, user, interaction.id, action, scores, None)
                outcomes[username] = "ok"
            except ReviewError as error:
                outcomes[username] = str(error.status_code)

    threads = [
        threading.Thread(target=decide, args=("ana", "approve", None)),
        threading.Thread(
            target=decide,
            args=("beto", "correct", {"verifies_identity": 10, "closing": 10}),
        ),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert sorted(outcomes.values()) == ["409", "ok"]
    winner = next(name for name, outcome in outcomes.items() if outcome == "ok")
    stored = _evaluation(db, interaction)
    assert stored.reviewed_by_id == users[winner]
    assert stored.status == ("approved" if winner == "ana" else "corrected")


def test_api_rejects_a_second_decision(client: TestClient, db: Session) -> None:
    _, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    headers = login_headers(client, "ana")
    url = f"/interactions/{interaction.id}/review"
    assert client.post(url, json={"action": "approve"}, headers=headers).status_code == 200
    second = client.post(url, json={"action": "approve"}, headers=headers)
    assert second.status_code == 409
    assert "already reviewed" in second.json()["detail"]


def test_review_time_uses_the_active_seconds_reported_by_the_browser(
    client: TestClient, db: Session
) -> None:
    # Opened 25 minutes ago, but only on screen and in use for 90 seconds.
    _, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    _started(db, interaction, 25 * 60)
    response = client.post(
        f"/interactions/{interaction.id}/review",
        json={"action": "approve", "active_seconds": 90},
        headers=login_headers(client, "ana"),
    )
    assert response.json()["review_seconds"] == 90


def test_active_seconds_can_never_exceed_the_real_elapsed_time(
    client: TestClient, db: Session
) -> None:
    _, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    _started(db, interaction, 40)
    response = client.post(
        f"/interactions/{interaction.id}/review",
        json={"action": "approve", "active_seconds": 5000},
        headers=login_headers(client, "ana"),
    )
    assert 40 <= response.json()["review_seconds"] < 45


def test_hold_then_approve_adds_only_active_time(client: TestClient, db: Session) -> None:
    _, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    headers = login_headers(client, "ana")
    url = f"/interactions/{interaction.id}/review"
    _started(db, interaction, 600)
    client.post(
        url, json={"action": "hold", "note": "Ask the lead", "active_seconds": 50}, headers=headers
    )
    client.post(f"/interactions/{interaction.id}/review/start", headers=headers)
    _started(db, interaction, 300)
    approved = client.post(url, json={"action": "approve", "active_seconds": 20}, headers=headers)
    assert approved.json()["review_seconds"] == 70


def test_negative_or_absurd_active_seconds_are_rejected(client: TestClient, db: Session) -> None:
    _, interaction = make_evaluated(db, "cliente-a", "ana", identity=80, closing=60)
    url = f"/interactions/{interaction.id}/review"
    headers = login_headers(client, "ana")
    for bad in (-1, 10**9):
        response = client.post(
            url, json={"action": "approve", "active_seconds": bad}, headers=headers
        )
        assert response.status_code == 422
