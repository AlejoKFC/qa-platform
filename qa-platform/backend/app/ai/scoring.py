from app.ai.schemas import CRITICAL_FAIL_BELOW, Alert, Criterion, CriterionResult


def compute_total(criteria: list[Criterion], scores: dict[str, CriterionResult]) -> float:
    """Promedio ponderado por el peso de cada criterio, de 0 a 100."""
    total_weight = sum(c.weight for c in criteria)
    weighted = sum(c.weight * scores[c.id].score for c in criteria)
    return round(weighted / total_weight, 1)


def critical_alerts(criteria: list[Criterion], scores: dict[str, CriterionResult]) -> list[Alert]:
    """Los criterios críticos no se promedian: si fallan, se marcan aparte."""
    return [
        Alert(
            type="critical_criterion_failed",
            severity="high",
            evidence=f"{c.id}: {scores[c.id].evidence}"[:500],
        )
        for c in criteria
        if c.critical and scores[c.id].score < CRITICAL_FAIL_BELOW
    ]
