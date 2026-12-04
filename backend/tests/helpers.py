from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Agent, Campaign, Evaluation, Interaction, Rubric, User
from app.services.admin import create_campaign, create_user

PASSWORD = "clave-segura-123"


def make_campaign_with_user(db: Session, slug: str, username: str) -> Campaign:
    campaign = create_campaign(db, slug, f"Campaña {slug}", {"primary_color": "#123456"})
    create_user(db, username, PASSWORD, campaign)
    return campaign


def get_agent(db: Session, campaign: Campaign, full_name: str) -> Agent:
    agent = db.scalar(
        select(Agent).where(Agent.campaign_id == campaign.id, Agent.full_name == full_name)
    )
    if agent is None:
        agent = Agent(campaign_id=campaign.id, full_name=full_name)
        db.add(agent)
        db.commit()
    return agent


def add_interaction(
    db: Session,
    campaign: Campaign,
    content: str,
    agent_name: str = "Agente de Prueba",
    channel: str = "chat",
) -> Interaction:
    interaction = Interaction(
        campaign_id=campaign.id,
        agent_id=get_agent(db, campaign, agent_name).id,
        channel=channel,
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


RUBRIC_CRITERIA = [
    {"id": "verifies_identity", "weight": 60, "critical": True, "description": "Verifies customer"},
    {"id": "closing", "weight": 40, "critical": False, "description": "Closes politely"},
]


def make_evaluated(
    db: Session, slug: str, username: str, identity: int, closing: int
) -> tuple[Campaign, Interaction]:
    """Campaña con rúbrica activa y una interacción ya evaluada por la IA, sin revisar."""
    campaign = make_campaign_with_user(db, slug, username)
    rubric = Rubric(campaign_id=campaign.id, version=1, criteria=RUBRIC_CRITERIA, status="active")
    db.add(rubric)
    db.commit()
    interaction = add_interaction(db, campaign, "Agent: hello")
    db.add(
        Evaluation(
            campaign_id=campaign.id,
            interaction_id=interaction.id,
            rubric_id=rubric.id,
            ai_scores={
                "verifies_identity": {"score": identity, "evidence": "x", "applicable": True},
                "closing": {"score": closing, "evidence": "y", "applicable": True},
            },
            ai_total=round((60 * identity + 40 * closing) / 100, 1),
            alerts=[],
            status="pending",
            provider="test",
        )
    )
    db.commit()
    return campaign, interaction


def make_rubric(db: Session, campaign: Campaign) -> Rubric:
    rubric = Rubric(campaign_id=campaign.id, version=1, criteria=RUBRIC_CRITERIA, status="active")
    db.add(rubric)
    db.commit()
    return rubric


def add_evaluated(
    db: Session,
    campaign: Campaign,
    rubric: Rubric,
    agent_name: str,
    identity: int,
    closing: int,
    channel: str = "chat",
) -> Interaction:
    """Interacción de un agente ya evaluada por la IA (sin revisar)."""
    interaction = add_interaction(db, campaign, "Agent: hello", agent_name, channel)
    db.add(
        Evaluation(
            campaign_id=campaign.id,
            interaction_id=interaction.id,
            rubric_id=rubric.id,
            ai_scores={
                "verifies_identity": {"score": identity, "evidence": "x", "applicable": True},
                "closing": {"score": closing, "evidence": "y", "applicable": True},
            },
            ai_total=round((60 * identity + 40 * closing) / 100, 1),
            alerts=[],
            status="pending",
            provider="test",
        )
    )
    db.commit()
    return interaction


def make_staff(db: Session, username: str, role: str) -> None:
    from app.services.staff import create_staff

    create_staff(db, username, PASSWORD, role, username.title())


def staff_headers(client: TestClient, username: str) -> dict[str, str]:
    response = client.post("/staff/auth/login", json={"username": username, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
