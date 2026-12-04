import json
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Evaluation, Rubric
from app.seed import seed_demo
from app.services.admin import get_campaign_by_slug
from app.services.evaluation import import_evaluations
from tests.helpers import RUBRIC_CRITERIA, add_interaction, make_campaign_with_user

DATA = Path(__file__).resolve().parents[1] / "data" / "evaluations"


def _criteria(identity: int = 80, closing: int = 60) -> dict[str, object]:
    return {
        "verifies_identity": {"score": identity, "evidence": "x"},
        "closing": {"score": closing, "evidence": "y"},
    }


def _setup(db: Session, slug: str = "cliente-a", username: str = "ana"):  # type: ignore[no-untyped-def]
    campaign = make_campaign_with_user(db, slug, username)
    db.add(Rubric(campaign_id=campaign.id, version=1, criteria=RUBRIC_CRITERIA, status="active"))
    interaction = add_interaction(db, campaign, "Agent: hello")
    interaction.external_id = f"{slug}-001"
    db.commit()
    return campaign


def _payload(external_id: str, criteria: dict[str, object] | None = None, version: int = 1) -> dict:  # type: ignore[type-arg]
    return {
        "rubric_version": version,
        "evaluations": [{"external_id": external_id, "criteria": criteria or _criteria()}],
    }


def test_import_computes_total_and_marks_pending(db: Session) -> None:
    campaign = _setup(db)
    result = import_evaluations(db, campaign, _payload("cliente-a-001"), "claude-chat")
    evaluation = db.scalars(select(Evaluation)).one()
    assert result.imported == 1 and not result.errors
    assert evaluation.ai_total == 72.0  # lo calcula el código, no el archivo
    assert evaluation.status == "pending" and evaluation.provider == "claude-chat"


def test_import_is_idempotent(db: Session) -> None:
    campaign = _setup(db)
    import_evaluations(db, campaign, _payload("cliente-a-001"), "claude-chat")
    again = import_evaluations(db, campaign, _payload("cliente-a-001"), "claude-chat")
    assert again.imported == 0 and again.skipped_existing == 1


def test_import_rejects_invalid_entries(db: Session) -> None:
    campaign = _setup(db)
    bad_score = _payload("cliente-a-001", _criteria(identity=150))
    unknown = _payload("no-existe")
    assert import_evaluations(db, campaign, bad_score, "x").errors
    assert import_evaluations(db, campaign, unknown, "x").errors
    assert db.scalar(select(func.count()).select_from(Evaluation)) == 0


def test_import_rejects_wrong_rubric_version(db: Session) -> None:
    campaign = _setup(db)
    result = import_evaluations(db, campaign, _payload("cliente-a-001", version=2), "x")
    assert result.errors and result.imported == 0


def test_import_cannot_reach_interactions_of_another_campaign(db: Session) -> None:
    campaign_a = _setup(db, "cliente-a", "ana")
    _setup(db, "cliente-b", "beto")
    result = import_evaluations(db, campaign_a, _payload("cliente-b-001"), "x")
    assert result.imported == 0 and result.errors
    assert db.scalar(select(func.count()).select_from(Evaluation)) == 0


def test_shipped_evaluation_files_match_the_demo_seed(db: Session) -> None:
    """Si cambia el seed o la rúbrica, este test avisa que los archivos quedaron desfasados."""
    seed_demo(db)
    for slug, expected in (("demo-ecommerce", 5), ("demo-fintech", 4)):
        payload = json.loads((DATA / f"{slug}.claude-chat.json").read_text(encoding="utf-8"))
        campaign = get_campaign_by_slug(db, slug)
        assert campaign is not None
        result = import_evaluations(db, campaign, payload, payload["provider"])
        assert result.errors == [] and result.imported == expected
