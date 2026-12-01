from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Campaign, Interaction, User
from app.services.admin import create_campaign, create_user

PASSWORD = "clave-segura-123"


def make_campaign_with_user(db: Session, slug: str, username: str) -> Campaign:
    campaign = create_campaign(db, slug, f"Campaña {slug}", {"primary_color": "#123456"})
    create_user(db, username, PASSWORD, campaign)
    return campaign


def add_interaction(db: Session, campaign: Campaign, content: str) -> Interaction:
    interaction = Interaction(
        campaign_id=campaign.id,
        channel="chat",
        agent_name="Agente 01",
        content=content,
        occurred_at=datetime.now(UTC),
    )
    db.add(interaction)
    db.commit()
    return interaction


def login_headers(client: TestClient, username: str) -> dict[str, str]:
    response = client.post("/auth/login", json={"username": username, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def get_user(db: Session, username: str) -> User:
    return db.scalars(select(User).where(User.username == username)).one()
