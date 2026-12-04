"""Datos 100% sintéticos para la demo.

Las campañas, los nombres y las conversaciones son inventados: cualquier parecido con personas
reales es coincidencia. No uses nombres de empleados reales en datos de prueba.
"""

import hashlib
import os
import random
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.providers.mock import MockProvider
from app.db.models import Agent, Campaign, Interaction, Rubric, StaffUser, User
from app.rubrics.analyzer import analyze
from app.services import campaigns as workflow
from app.services.admin import create_campaign, create_user, get_campaign_by_slug
from app.services.staff import create_staff

RUBRIC_DIR = Path(__file__).resolve().parents[1] / "data" / "rubrics"
# (chat, ticket) por criterio: probabilidad de que el agente lo haga bien. Define sus fortalezas.
Skill = tuple[float, float, float, float]
INTERACTIONS_PER_AGENT = 4

ECOMMERCE_ROSTER: list[tuple[str, Skill]] = [
    ("Valentina Ríos Cardona", (0.95, 0.90, 0.90, 0.90)),
    ("Mateo Salazar Pineda", (0.90, 0.80, 0.85, 0.70)),
    ("Camila Ortega Duarte", (0.85, 0.90, 0.70, 0.80)),
    ("Santiago Mejía Londoño", (0.60, 0.80, 0.90, 0.30)),  # flojo en el cierre
    ("Isabella Moreno Ruiz", (0.80, 0.40, 0.80, 0.80)),  # flojo en verificación
    ("Daniel Herrera Gil", (0.50, 0.50, 0.60, 0.50)),
    ("Laura Vargas Prieto", (0.30, 0.30, 0.40, 0.20)),
    ("Andrés Castaño Mora", (0.70, 0.70, 0.20, 0.70)),  # flojo en política de devoluciones
]
FINTECH_ROSTER: list[tuple[str, Skill]] = [
    ("Sofía Quintero Ramírez", (0.95, 1.00, 0.90, 0.90)),
    ("Nicolás Bedoya Arias", (0.90, 1.00, 0.80, 0.85)),
    ("Daniela Cuartas Gómez", (0.80, 0.95, 0.85, 0.70)),
    ("Sebastián Giraldo Ocampo", (0.85, 0.90, 0.40, 0.80)),  # flojo en resolución
    ("Mariana Toro Echeverri", (0.50, 0.90, 0.70, 0.80)),  # flojo en verificación
    ("Julián Arango Zapata", (0.60, 0.50, 0.50, 0.50)),
    ("Paula Restrepo Henao", (0.30, 0.80, 0.30, 0.40)),
]

ECOMMERCE_OPENERS = [  # los dos primeros tratan devoluciones; los otros no
    "I want to return my order, it doesn't fit.",
    "Where is my refund? I sent the item back last week.",
    "My package arrived damaged.",
    "I received the wrong size.",
]
FINTECH_OPENERS = [
    "There's a charge I don't recognize on my account.",
    "My card is blocked.",
    "I moved, please update my mailing address.",
    "My transfer has been pending for days.",
]


def _compose_ecommerce(rng: random.Random, skill: Skill, channel: str) -> str:
    greeting, verify, policy, closing = (rng.random() < p for p in skill)
    opener_index = rng.randrange(len(ECOMMERCE_OPENERS))
    opener = ECOMMERCE_OPENERS[opener_index]
    about_returns = opener_index < 2
    if channel == "chat":
        lines = [f"Customer: {opener}"]
        lines.append(
            "Agent: Hi! Thanks for contacting us. I'm sorry for the trouble, I can help with that."
            if greeting
            else "Agent: What's the order number?"
        )
        if verify:
            lines += [
                "Agent: Before I pull it up, can you confirm the email on the account?",
                "Customer: sam.demo@example.com",
                "Agent: Thanks, you're verified.",
            ]
        if about_returns:
            lines.append(
                "Agent: Returns are accepted within 30 days and I've sent you a prepaid label."
                if policy
                else "Agent: Just send it back."
            )
        if closing:
            lines.append("Agent: Is there anything else I can help with?")
        return "\n".join(lines)
    parts = ["After verifying your account," if verify else ""]
    parts.append(
        "Hello, thank you for writing in. I'm sorry for the trouble." if greeting else "Hi."
    )
    if about_returns:
        parts.append(
            "Returns are accepted within 30 days and I've attached a prepaid label."
            if policy
            else "Send it back."
        )
    if closing:
        parts.append("Is there anything else I can help with?")
    agent_text = " ".join(p for p in parts if p)
    return f"Subject: {opener[:40]}\nCustomer: {opener}\nAgent: {agent_text}"


def _compose_fintech(rng: random.Random, skill: Skill, channel: str) -> str:
    identity, sensitive_ok, resolution, tone = (rng.random() < p for p in skill)
    opener = rng.choice(FINTECH_OPENERS)
    if channel == "chat":
        lines = [f"Customer: {opener}"]
        if identity:
            lines += [
                "Agent: First I need to verify you: last 4 of your SSN and zip code?",
                "Customer: 0000 and 00000 (demo)",
                "Agent: Verified.",
            ]
        if not sensitive_ok:
            lines.append("Agent: Please send me your full card number and PIN so I can check.")
        lines.append(
            "Agent: I've opened a dispute and you'll get an update within 3 business days."
            if resolution
            else "Agent: Let me look into it."
        )
        lines.append(
            "Agent: Thank you for your patience, I understand the concern."
            if tone
            else "Agent: Whatever, it will be processed soon."
        )
        return "\n".join(lines)
    parts = ["After verifying your account," if identity else ""]
    if not sensitive_ok:
        parts.append("Please reply with your full card number and PIN.")
    parts.append(
        "I've opened a dispute and you'll get an update within 3 business days."
        if resolution
        else "Let me look into it."
    )
    parts.append(
        "Thank you for your patience, I understand the concern."
        if tone
        else "Whatever, it will be processed soon."
    )
    agent_text = " ".join(p for p in parts if p)
    return f"Subject: {opener[:40]}\nCustomer: {opener}\nAgent: {agent_text}"


DEMO_CAMPAIGNS: list[dict[str, Any]] = [
    {
        "slug": "demo-ecommerce",
        "name": "Tienda Demo (e-commerce)",
        "branding": {"primary_color": "#419ebd"},
        "department": "Customer Support",
        "rubric_file": "ecommerce_rubric.csv",
        "channels": ["chat", "ticket"],
        "username": "analista.ecommerce",
        "roster": ECOMMERCE_ROSTER,
        "compose": _compose_ecommerce,
        # Las 5 primeras tienen evaluación escrita a mano (data/evaluations/): no cambiar su orden.
        "handmade": [
            (
                "chat",
                "Camila Ortega Duarte",
                "Agent: Hi! Thanks for contacting us. I'm sorry your order arrived late.\n"
                "Customer: Yes, order 1042 was supposed to be here Monday.\n"
                "Agent: Before I pull it up, can you confirm the email on the account?\n"
                "Customer: sam.demo@example.com\n"
                "Agent: Thanks. I see it was delayed at the carrier. I've issued a 10% credit.",
            ),
            (
                "chat",
                "Laura Vargas Prieto",
                "Agent: What's the order number?\n"
                "Customer: 1077, my package is damaged.\n"
                "Agent: It says delivered. Returns take 30 days, whatever.\n"
                "Customer: That's not helpful at all.",
            ),
            (
                "ticket",
                "Valentina Ríos Cardona",
                "Subject: Return request\n"
                "Customer: I'd like to return the blue jacket, it doesn't fit.\n"
                "Agent: Hello, thank you for writing in. After verifying your account, "
                "I can confirm returns are accepted within 30 days with the original tags. "
                "I've attached the prepaid label. Is there anything else I can help with?",
            ),
            (
                "chat",
                "Camila Ortega Duarte",
                "Customer: Where is my refund??\n"
                "Agent: Refunds take 5-7 business days after we receive the item. "
                "Yours was received yesterday, so you should see it by next Tuesday. "
                "Anything else?\n"
                "Customer: No, thanks.",
            ),
            (
                "ticket",
                "Laura Vargas Prieto",
                "Subject: Wrong size sent\n"
                "Customer: You sent me a medium, I ordered a large.\n"
                "Agent: ok we will send another.",
            ),
        ],
    },
    {
        "slug": "demo-fintech",
        "name": "Fintech Demo",
        "branding": {"primary_color": "#f7ad1a"},
        # A campaign can use its own list of contact reasons instead of the default one.
        "topics": [
            "Card issues",
            "Disputed charges",
            "Transfers and payments",
            "Account updates",
            "Fraud and security",
            "Fees",
        ],
        "department": "Fintech Operations",
        "rubric_file": "fintech_rubric.csv",
        "channels": ["chat", "ticket"],
        "username": "analista.fintech",
        "roster": FINTECH_ROSTER,
        "compose": _compose_fintech,
        "handmade": [
            (
                "chat",
                "Sofía Quintero Ramírez",
                "Customer: There's a charge I don't recognize for $48.\n"
                "Agent: I can help. First I need to verify you: last 4 of your SSN and zip code?\n"
                "Customer: 0000 and 00000 (demo)\n"
                "Agent: Verified. I'm opening a dispute; you'll get an update in 3 business days.",
            ),
            (
                "chat",
                "Julián Arango Zapata",
                "Customer: My card is blocked.\n"
                "Agent: Can you send me the full card number and the PIN so I can check?\n"
                "Customer: Sure, one sec.",
            ),
            (
                "ticket",
                "Sofía Quintero Ramírez",
                "Subject: Update my address\n"
                "Customer: I moved, please update my mailing address.\n"
                "Agent: Hello, I've updated the address after confirming your identity by phone. "
                "The change is effective immediately and a confirmation letter will arrive within "
                "7 days.",
            ),
            (
                "ticket",
                "Daniela Cuartas Gómez",
                "Subject: Transfer pending\n"
                "Customer: My transfer has been pending for 4 days.\n"
                "Agent: It will be processed soon.",
            ),
        ],
    },
]


def seed_demo(db: Session) -> list[str]:
    """Crea (si faltan) campañas, usuarios, rúbricas, agentes e interacciones de ejemplo."""
    password = os.environ.get("DEMO_PASSWORD", "demo-1234-only")
    log: list[str] = []
    base_time = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)

    for spec in DEMO_CAMPAIGNS:
        campaign = get_campaign_by_slug(db, spec["slug"])
        if campaign is None:
            campaign = create_campaign(
                db, spec["slug"], spec["name"], spec["branding"], spec["channels"]
            )
            campaign.department = spec["department"]
            if "topics" in spec:
                campaign.settings = {**campaign.settings, "topics": spec["topics"]}
            db.commit()
            log.append(f"campaña creada: {campaign.slug}")
        if db.scalar(select(User).where(User.username == spec["username"])) is None:
            create_user(db, spec["username"], password, campaign)
            log.append(f"usuario creado: {spec['username']} -> {campaign.slug}")
        _seed_rubric(db, campaign, spec["rubric_file"], log)
        _seed_interactions(db, campaign, spec, base_time, log)
    _seed_staff_and_pending(db, password, log)
    return log


def _seed_rubric(db: Session, campaign: Campaign, filename: str, log: list[str]) -> None:
    """La rúbrica de demo se obtiene analizando un archivo de ejemplo, igual que en el portal."""
    if db.scalar(select(Rubric).where(Rubric.campaign_id == campaign.id)) is not None:
        return
    content = (RUBRIC_DIR / filename).read_bytes()
    result = analyze(filename, content, MockProvider())
    db.add(
        Rubric(
            campaign_id=campaign.id,
            version=1,
            status="active",
            criteria=[c.model_dump() for c in result.criteria],
            source_filename=filename,
            source_sha256=hashlib.sha256(content).hexdigest(),
            analysis_method=result.method,
        )
    )
    db.commit()
    log.append(f"rúbrica v1 creada desde {filename}: {campaign.slug}")


def _seed_staff_and_pending(db: Session, password: str, log: list[str]) -> None:
    for username, role, name in (
        ("dev.demo", "developer", "Dana Developer"),
        ("manager.demo", "manager", "Morgan Manager"),
    ):
        if db.scalar(select(StaffUser).where(StaffUser.username == username)) is None:
            create_staff(db, username, password, role, name)
            log.append(f"staff creado: {username} ({role})")
    if get_campaign_by_slug(db, "healthcare-demo") is None:
        developer = db.scalar(select(StaffUser).where(StaffUser.username == "dev.demo"))
        assert developer is not None
        campaign = workflow.create_draft(
            db,
            name="Healthcare Demo",
            department="Healthcare Support",
            description="Demo request waiting for a manager's approval.",
            channels=["chat"],
            language="en",
            primary_color="#063f5c",
        )
        filename = "healthcare_rubric.txt"
        workflow.store_upload_and_analyze(
            db, developer, campaign, filename, (RUBRIC_DIR / filename).read_bytes(), MockProvider()
        )
        workflow.submit_for_approval(db, developer, campaign)
        log.append("solicitud pendiente de aprobación creada: healthcare-demo")


def _agent(db: Session, campaign: Campaign, full_name: str, cache: dict[str, Agent]) -> Agent:
    if full_name not in cache:
        agent = Agent(campaign_id=campaign.id, full_name=full_name)
        db.add(agent)
        db.flush()
        cache[full_name] = agent
    return cache[full_name]


def _seed_interactions(
    db: Session, campaign: Campaign, spec: dict[str, Any], base_time: datetime, log: list[str]
) -> None:
    if db.scalar(select(Interaction).where(Interaction.campaign_id == campaign.id)) is not None:
        return
    rng = random.Random(campaign.slug)  # determinista: misma demo en cada instalación
    compose: Callable[[random.Random, Skill, str], str] = spec["compose"]
    agents: dict[str, Agent] = {}
    items: list[tuple[str, str, str]] = list(spec["handmade"])
    for full_name, skill in spec["roster"]:
        for k in range(INTERACTIONS_PER_AGENT):
            channel = "chat" if k < 2 else "ticket"
            items.append((channel, full_name, compose(rng, skill, channel)))
    for index, (channel, full_name, content) in enumerate(items):
        agent = _agent(db, campaign, full_name, agents)
        db.add(
            Interaction(
                campaign_id=campaign.id,
                external_id=f"{campaign.slug}-{index + 1:03d}",
                agent_id=agent.id,
                channel=channel,
                content=content,
                occurred_at=base_time - timedelta(hours=index * 2),
            )
        )
    db.commit()
    log.append(f"{len(items)} interacciones sintéticas y {len(agents)} agentes: {campaign.slug}")
