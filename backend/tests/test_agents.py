import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Interaction
from tests.helpers import (
    add_evaluated,
    add_interaction,
    get_agent,
    login_headers,
    make_campaign_with_user,
    make_rubric,
)


def _campaign_with_agents(db: Session, slug: str, username: str, scores: dict[str, list[int]]):  # type: ignore[no-untyped-def]
    """Cada agente recibe una interacción por puntaje (identidad = cierre = puntaje)."""
    campaign = make_campaign_with_user(db, slug, username)
    rubric = make_rubric(db, campaign)
    for name, values in scores.items():
        for value in values:
            add_evaluated(db, campaign, rubric, name, value, value)
    return campaign


def test_search_is_scoped_case_insensitive_and_partial(client: TestClient, db: Session) -> None:
    _campaign_with_agents(
        db, "cliente-a", "ana", {"Valentina Ríos Cardona": [90], "Mateo Salazar": [80]}
    )
    _campaign_with_agents(db, "cliente-b", "beto", {"Valentina Otra Campaña": [70]})
    headers = login_headers(client, "ana")

    found = client.get("/agents", params={"search": "valentina ríos"}, headers=headers).json()
    everyone = client.get("/agents", headers=headers).json()

    assert [a["full_name"] for a in found] == ["Valentina Ríos Cardona"]
    assert {a["full_name"] for a in everyone} == {"Valentina Ríos Cardona", "Mateo Salazar"}


def test_search_treats_wildcards_as_plain_text(client: TestClient, db: Session) -> None:
    _campaign_with_agents(db, "cliente-a", "ana", {"Valentina Ríos": [90]})
    response = client.get("/agents", params={"search": "%"}, headers=login_headers(client, "ana"))
    assert response.json() == []


def test_ranking_shows_only_top_five_with_enough_samples(client: TestClient, db: Session) -> None:
    scores = {
        f"Agente {letter}": [base] * 3
        for letter, base in zip("ABCDEFG", [95, 90, 85, 80, 75, 70, 65], strict=True)
    }
    scores["Agente Nuevo"] = [100]  # muy buen puntaje pero muestra insuficiente
    _campaign_with_agents(db, "cliente-a", "ana", scores)

    body = client.get("/agents/ranking", headers=login_headers(client, "ana")).json()

    names = [e["full_name"] for e in body["entries"]]
    assert names == ["Agente A", "Agente B", "Agente C", "Agente D", "Agente E"]
    assert [e["rank"] for e in body["entries"]] == [1, 2, 3, 4, 5]
    assert "Agente Nuevo" not in names and "Agente G" not in names


def test_ranking_never_includes_agents_of_another_campaign(client: TestClient, db: Session) -> None:
    _campaign_with_agents(db, "cliente-a", "ana", {"Agente A": [80] * 3})
    _campaign_with_agents(db, "cliente-b", "beto", {"Agente B": [99] * 3})
    body = client.get("/agents/ranking", headers=login_headers(client, "ana")).json()
    assert [e["full_name"] for e in body["entries"]] == ["Agente A"]


def test_profile_has_strengths_improvements_and_history(client: TestClient, db: Session) -> None:
    campaign = make_campaign_with_user(db, "cliente-a", "ana")
    rubric = make_rubric(db, campaign)
    for _ in range(3):
        add_evaluated(db, campaign, rubric, "Camila Ortega", identity=95, closing=40)
    agent = get_agent(db, campaign, "Camila Ortega")

    body = client.get(f"/agents/{agent.id}", headers=login_headers(client, "ana")).json()

    assert body["qa_avg"] == 73.0  # (60*95 + 40*40) / 100
    assert [s["id"] for s in body["strengths"]] == ["verifies_identity"]
    assert [i["id"] for i in body["improvements"]] == ["closing"]
    assert len(body["history"]) == 3 and body["small_sample"] is False


def test_profile_uses_analyst_scores_once_reviewed(client: TestClient, db: Session) -> None:
    campaign = make_campaign_with_user(db, "cliente-a", "ana")
    rubric = make_rubric(db, campaign)
    interaction = add_evaluated(db, campaign, rubric, "Camila Ortega", 90, 90)
    headers = login_headers(client, "ana")
    client.post(
        f"/interactions/{interaction.id}/review",
        json={"action": "correct", "scores": {"verifies_identity": 20, "closing": 20}},
        headers=headers,
    )
    agent = get_agent(db, campaign, "Camila Ortega")
    body = client.get(f"/agents/{agent.id}", headers=headers).json()
    assert body["qa_avg"] == 20.0 and body["reviewed"] == 1 and body["small_sample"] is True


def test_cannot_open_profile_of_another_campaigns_agent(client: TestClient, db: Session) -> None:
    _campaign_with_agents(db, "cliente-a", "ana", {"Agente A": [80]})
    campaign_b = _campaign_with_agents(db, "cliente-b", "beto", {"Agente B": [80]})
    foreign = get_agent(db, campaign_b, "Agente B")
    response = client.get(f"/agents/{foreign.id}", headers=login_headers(client, "ana"))
    assert response.status_code == 404


def test_interactions_can_be_filtered_by_channel_and_agent(client: TestClient, db: Session) -> None:
    campaign = make_campaign_with_user(db, "cliente-a", "ana")
    add_interaction(db, campaign, "chat de Ana", "Ana Gómez", "chat")
    add_interaction(db, campaign, "ticket de Ana", "Ana Gómez", "ticket")
    add_interaction(db, campaign, "chat de Luis", "Luis Pérez", "chat")
    headers = login_headers(client, "ana")
    ana = get_agent(db, campaign, "Ana Gómez")

    def items(**params: str | int) -> list[dict[str, object]]:
        body: dict[str, list[dict[str, object]]] = client.get(
            "/interactions", params=params, headers=headers
        ).json()
        return body["items"]

    chats, tickets, only_ana = (
        items(channel="chat"),
        items(channel="ticket"),
        items(agent_id=ana.id),
    )

    assert {i["agent_name"] for i in chats} == {"Ana Gómez", "Luis Pérez"} and len(chats) == 2
    assert [i["preview"] for i in tickets] == ["ticket de Ana"]
    assert {i["preview"] for i in only_ana} == {"chat de Ana", "ticket de Ana"}
    assert (
        client.get("/interactions", params={"channel": "voz"}, headers=headers).status_code == 422
    )


def test_me_lists_enabled_channels(client: TestClient, db: Session) -> None:
    from app.services.admin import create_campaign, create_user

    campaign = create_campaign(db, "solo-chat", "Solo chat", channels=["chat"])
    create_user(db, "ana", "clave-segura-123", campaign)
    body = client.get("/me", headers=login_headers(client, "ana")).json()
    assert body["campaign"]["channels"] == ["chat"]


def test_database_rejects_interaction_with_agent_of_another_campaign(db: Session) -> None:
    campaign_a = make_campaign_with_user(db, "cliente-a", "ana")
    campaign_b = make_campaign_with_user(db, "cliente-b", "beto")
    foreign_agent = get_agent(db, campaign_b, "Agente B")
    db.add(
        Interaction(
            campaign_id=campaign_a.id,
            agent_id=foreign_agent.id,
            channel="chat",
            content="x",
            occurred_at=__import__("datetime").datetime.now(__import__("datetime").UTC),
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
