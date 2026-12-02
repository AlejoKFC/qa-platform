from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app.core.deps import CurrentUser, DbSession
from app.schemas.agent import AgentProfile, AgentSummary, RankingOut
from app.services import agents as agent_service

router = APIRouter(prefix="/agents", tags=["agents"])


@router.get("", response_model=list[AgentSummary])
def search_agents(
    user: CurrentUser,
    db: DbSession,
    search: Annotated[str, Query(max_length=80)] = "",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[AgentSummary]:
    return agent_service.search_agents(db, user.campaign_id, search, limit)


# Debe ir antes de "/{agent_id}" para que "ranking" no se interprete como un id.
@router.get("/ranking", response_model=RankingOut)
def ranking(user: CurrentUser, db: DbSession) -> RankingOut:
    return agent_service.ranking(db, user.campaign_id)


@router.get("/{agent_id}", response_model=AgentProfile)
def profile(agent_id: int, user: CurrentUser, db: DbSession) -> AgentProfile:
    result = agent_service.agent_profile(db, user.campaign_id, agent_id)
    if result is None:
        raise HTTPException(404, "Agente no encontrado")  # también si es de otra campaña
    return result
