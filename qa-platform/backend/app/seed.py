"""Datos 100% sintéticos para la demo: dos campañas ficticias, sin información real de clientes."""

import os
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Campaign, Interaction, Rubric, User
from app.services.admin import create_campaign, create_user, get_campaign_by_slug

DEMO_CAMPAIGNS: list[dict[str, Any]] = [
    {
        "slug": "demo-ecommerce",
        "name": "Tienda Demo (e-commerce)",
        "branding": {"primary_color": "#0f766e"},
        "username": "analista.ecommerce",
        "rubric": [
            {
                "id": "greeting_empathy",
                "weight": 25,
                "critical": False,
                "description": "Greets the customer and acknowledges the issue with empathy",
            },
            {
                "id": "verifies_identity",
                "weight": 30,
                "critical": True,
                "description": "Verifies the customer before sharing order details",
            },
            {
                "id": "returns_policy",
                "weight": 25,
                "critical": False,
                "description": "Explains the returns policy accurately when it applies",
            },
            {
                "id": "closing",
                "weight": 20,
                "critical": False,
                "description": "Confirms resolution and closes politely",
            },
        ],
        "interactions": [
            (
                "chat",
                "Agente 01",
                "Agent: Hi! Thanks for contacting us. I'm sorry your order arrived late.\n"
                "Customer: Yes, order 1042 was supposed to be here Monday.\n"
                "Agent: Before I pull it up, can you confirm the email on the account?\n"
                "Customer: sam.demo@example.com\n"
                "Agent: Thanks. I see it was delayed at the carrier. I've issued a 10% credit.",
            ),
            (
                "chat",
                "Agente 02",
                "Agent: What's the order number?\n"
                "Customer: 1077, my package is damaged.\n"
                "Agent: It says delivered. Returns take 30 days, whatever.\n"
                "Customer: That's not helpful at all.",
            ),
            (
                "email",
                "Agente 03",
                "Subject: Return request\n"
                "Customer: I'd like to return the blue jacket, it doesn't fit.\n"
                "Agent: Hello, thank you for writing in. After verifying your account, "
                "I can confirm returns are accepted within 30 days with the original tags. "
                "I've attached the prepaid label. Is there anything else I can help with?",
            ),
            (
                "chat",
                "Agente 01",
                "Customer: Where is my refund??\n"
                "Agent: Refunds take 5-7 business days after we receive the item. "
                "Yours was received yesterday, so you should see it by next Tuesday. "
                "Anything else?\n"
                "Customer: No, thanks.",
            ),
            (
                "email",
                "Agente 02",
                "Subject: Wrong size sent\n"
                "Customer: You sent me a medium, I ordered a large.\n"
                "Agent: ok we will send another.",
            ),
        ],
    },
    {
        "slug": "demo-fintech",
        "name": "Fintech Demo",
        "branding": {"primary_color": "#c2410c"},
        "username": "analista.fintech",
        "rubric": [
            {
                "id": "identity_check",
                "weight": 35,
                "critical": True,
                "description": "Completes identity verification before discussing account data",
            },
            {
                "id": "no_sensitive_data",
                "weight": 25,
                "critical": True,
                "description": "Never asks for or repeats full card numbers or passwords",
            },
            {
                "id": "clear_resolution",
                "weight": 25,
                "critical": False,
                "description": "Gives a clear next step and a timeframe",
            },
            {
                "id": "tone",
                "weight": 15,
                "critical": False,
                "description": "Professional, calm tone",
            },
        ],
        "interactions": [
            (
                "chat",
                "Agente 07",
                "Customer: There's a charge I don't recognize for $48.\n"
                "Agent: I can help. First I need to verify you: last 4 of your SSN and zip code?\n"
                "Customer: 0000 and 00000 (demo)\n"
                "Agent: Verified. I'm opening a dispute; you'll get an update in 3 business days.",
            ),
            (
                "chat",
                "Agente 08",
                "Customer: My card is blocked.\n"
                "Agent: Can you send me the full card number and the PIN so I can check?\n"
                "Customer: Sure, one sec.",
            ),
            (
                "email",
                "Agente 07",
                "Subject: Update my address\n"
                "Customer: I moved, please update my mailing address.\n"
                "Agent: Hello, I've updated the address after confirming your identity by phone. "
                "The change is effective immediately and a confirmation letter will arrive within "
                "7 days.",
            ),
            (
                "email",
                "Agente 09",
                "Subject: Transfer pending\n"
                "Customer: My transfer has been pending for 4 days.\n"
                "Agent: It will be processed soon.",
            ),
        ],
    },
]


def seed_demo(db: Session) -> list[str]:
    """Crea (si faltan) las campañas, usuarios, rúbricas e interacciones de ejemplo."""
    password = os.environ.get("DEMO_PASSWORD", "demo-1234-only")
    log: list[str] = []
    base_time = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)

    for spec in DEMO_CAMPAIGNS:
        campaign = get_campaign_by_slug(db, spec["slug"])
        if campaign is None:
            campaign = create_campaign(db, spec["slug"], spec["name"], spec["branding"])
            log.append(f"campaña creada: {campaign.slug}")
        if db.scalar(select(User).where(User.username == spec["username"])) is None:
            create_user(db, spec["username"], password, campaign)
            log.append(f"usuario creado: {spec['username']} -> {campaign.slug}")
        _seed_rubric(db, campaign, spec["rubric"], log)
        _seed_interactions(db, campaign, spec["interactions"], base_time, log)
    return log


def _seed_rubric(
    db: Session, campaign: Campaign, criteria: list[dict[str, Any]], log: list[str]
) -> None:
    if db.scalar(select(Rubric).where(Rubric.campaign_id == campaign.id)) is None:
        db.add(Rubric(campaign_id=campaign.id, version=1, criteria=criteria, status="active"))
        db.commit()
        log.append(f"rúbrica v1 creada: {campaign.slug}")


def _seed_interactions(
    db: Session,
    campaign: Campaign,
    items: list[tuple[str, str, str]],
    base_time: datetime,
    log: list[str],
) -> None:
    if db.scalar(select(Interaction).where(Interaction.campaign_id == campaign.id)) is not None:
        return
    for index, (channel, agent, content) in enumerate(items):
        db.add(
            Interaction(
                campaign_id=campaign.id,
                channel=channel,
                agent_name=agent,
                content=content,
                occurred_at=base_time - timedelta(hours=index * 3),
            )
        )
    db.commit()
    log.append(f"{len(items)} interacciones sintéticas creadas: {campaign.slug}")
