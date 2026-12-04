from app.ai.schemas import CRITICAL_FAIL_BELOW, Alert, Criterion, CriterionResult


def compute_total(criteria: list[Criterion], scores: dict[str, CriterionResult]) -> float | None:
    """Promedio ponderado de 0 a 100. Los criterios que no aplican no pesan en el total."""
    applicable = [c for c in criteria if scores[c.id].applicable]
    total_weight = sum(c.weight for c in applicable)
    if total_weight == 0:
        return None
    return round(sum(c.weight * scores[c.id].score for c in applicable) / total_weight, 1)


def critical_alerts(criteria: list[Criterion], scores: dict[str, CriterionResult]) -> list[Alert]:
    """Los criterios críticos no se promedian: si fallan, se marcan aparte."""
    return [
        Alert(
            type="critical_criterion_failed",
            severity="high",
            evidence=f"{c.id}: {scores[c.id].evidence}"[:500],
        )
        for c in criteria
        if c.critical and scores[c.id].applicable and scores[c.id].score < CRITICAL_FAIL_BELOW
    ]
