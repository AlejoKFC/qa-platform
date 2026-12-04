from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    agents,
    auth,
    campaign_settings,
    imports,
    interactions,
    me,
    reports,
    reviews,
    staff,
    topics,
)
from app.core.config import get_settings

app = FastAPI(title="QA Platform", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(auth.router)
app.include_router(me.router)
app.include_router(interactions.router)
app.include_router(reviews.router)
app.include_router(agents.router)
app.include_router(staff.router)
app.include_router(reports.router)
app.include_router(topics.router)
app.include_router(campaign_settings.router)
app.include_router(imports.router)


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}
