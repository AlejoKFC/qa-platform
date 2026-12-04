from fastapi import APIRouter, HTTPException, Response, status

from app.api.interactions import evaluation_view
from app.core.deps import CurrentUser, DbSession
from app.schemas.interaction import EvaluationOut
from app.schemas.review import ReviewMetricsOut, ReviewRequest
from app.services.evaluation import rubric_by_id
from app.services.review import ReviewError, review_metrics, start_review, submit_review

router = APIRouter(tags=["review"])


@router.post("/interactions/{interaction_id}/review/start", status_code=status.HTTP_204_NO_CONTENT)
def start(interaction_id: int, user: CurrentUser, db: DbSession) -> Response:
    try:
        start_review(db, user, interaction_id)
    except ReviewError as error:
        raise HTTPException(error.status_code, error.message) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/interactions/{interaction_id}/review", response_model=EvaluationOut)
def submit(
    interaction_id: int, body: ReviewRequest, user: CurrentUser, db: DbSession
) -> EvaluationOut:
    try:
        evaluation = submit_review(
            db, user, interaction_id, body.action, body.scores, body.note, body.active_seconds
        )
    except ReviewError as error:
        raise HTTPException(error.status_code, error.message) from error
    rubric = rubric_by_id(db, user.campaign_id, evaluation.rubric_id)
    assert rubric is not None  # la evaluación apunta a una rúbrica de su misma campaña
    return evaluation_view(evaluation, rubric)


@router.get("/metrics/review", response_model=ReviewMetricsOut)
def metrics(user: CurrentUser, db: DbSession) -> ReviewMetricsOut:
    result = review_metrics(db, user.campaign)
    return ReviewMetricsOut(**result.__dict__)
