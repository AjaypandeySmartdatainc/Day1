"""FastAPI application entrypoint and API endpoints."""

import logging
from pathlib import Path
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import FileResponse

from app.agents.course_agent import CourseRecommendationAgent
from app.config import Settings, configure_logging, get_settings
from app.database.db import DatabaseManager
from app.schemas.learner import (
    ChatRequest,
    ChatResponse,
    HealthResponse,
    LearnerCreate,
    LearnerResponse,
    RecommendationRequest,
    RecommendationResponse,
)
from app.services.recommendation_service import RecommendationService

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="AI Course Recommendation Agent powered by LangChain, LangGraph, and Claude.",
)

_db_manager = DatabaseManager(settings.database_url)
_agent = CourseRecommendationAgent(
    api_key=settings.anthropic_api_key,
    model=settings.anthropic_model,
)
_service = RecommendationService(db=_db_manager, agent=_agent)


def get_service() -> RecommendationService:
    """Dependency provider for RecommendationService."""
    return _service


@app.get("/", include_in_schema=False)
def serve_ui() -> FileResponse:
    """Serve the interactive web UI."""
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/api/health", response_model=HealthResponse, tags=["Health"])
def health_check(cfg: Settings = Depends(get_settings)) -> HealthResponse:
    """Check application health."""
    return HealthResponse(
        status="healthy",
        app_name=cfg.app_name,
        environment=cfg.app_env,
    )


@app.post(
    "/api/learner",
    response_model=LearnerResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Learner"],
)
def create_learner(
    payload: LearnerCreate,
    service: RecommendationService = Depends(get_service),
) -> LearnerResponse:
    """Accept and store learner information."""
    try:
        return service.register_learner(payload)
    except Exception as exc:
        logger.exception("Failed to create learner")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to save learner profile.",
        ) from exc


@app.post(
    "/api/recommendations",
    response_model=RecommendationResponse,
    tags=["Recommendations"],
)
def generate_recommendations(
    request: RecommendationRequest,
    service: RecommendationService = Depends(get_service),
) -> RecommendationResponse:
    """Generate personalized course recommendations and a learning roadmap."""
    try:
        return service.generate_recommendations(request)
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.exception("Recommendation generation failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate recommendations.",
        ) from exc


@app.post("/api/chat", response_model=ChatResponse, tags=["Chat"])
def chat_followup(
    request: ChatRequest,
    service: RecommendationService = Depends(get_service),
) -> ChatResponse:
    """Allow learners to ask follow-up questions using conversation context."""
    try:
        answer = service.chat(learner_id=request.learner_id, message=request.message)
        return ChatResponse(learner_id=request.learner_id, answer=answer)
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.exception("Chat endpoint failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process follow-up question.",
        ) from exc
