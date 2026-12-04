import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Evaluation, Rubric
from tests.helpers import add_interaction, login_headers, make_campaign_with_user


def test_user_only_lists_interactions_of_own_campaign(client: TestClient, db: Session) -> None:
    campaign_a = make_campaign_with_user(db, "cliente-a", "ana")
    campaign_b = make_campaign_with_user(db, "cliente-b", "beto")
    add_interaction(db, campaign_a, "conversación de A")
    add_interaction(db, campaign_b, "conversación de B")

    response = client.get("/interactions", headers=login_headers(client, "ana"))

    assert response.status_code == 200
    previews = [item["preview"] for item in response.json()["items"]]
    assert previews == ["conversación de A"]


def test_user_cannot_read_interaction_of_another_campaign(client: TestClient, db: Session) -> None:
    campaign_a = make_campaign_with_user(db, "cliente-a", "ana")
    campaign_b = make_campaign_with_user(db, "cliente-b", "beto")
    own = add_interaction(db, campaign_a, "mía")
    foreign = add_interaction(db, campaign_b, "ajena")
    headers = login_headers(client, "ana")

    assert client.get(f"/interactions/{own.id}", headers=headers).status_code == 200
    # 404, no 403: la API no confirma que ese id existe en otra campaña.
    assert client.get(f"/interactions/{foreign.id}", headers=headers).status_code == 404


def test_database_rejects_evaluation_that_mixes_campaigns(db: Session) -> None:
    """Defensa en profundidad: aunque el código falle, la BD impide mezclar campañas."""
    campaign_a = make_campaign_with_user(db, "cliente-a", "ana")
    campaign_b = make_campaign_with_user(db, "cliente-b", "beto")
    rubric_a = Rubric(campaign_id=campaign_a.id, version=1, criteria=[], status="active")
    db.add(rubric_a)
    interaction_b = add_interaction(db, campaign_b, "ajena")
    db.commit()

    db.add(
        Evaluation(
            campaign_id=campaign_a.id,
            interaction_id=interaction_b.id,  # interacción de B con campaña A
            rubric_id=rubric_a.id,
            ai_scores={},
            ai_total=0.0,
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
