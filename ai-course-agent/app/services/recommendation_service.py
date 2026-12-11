"""Service layer coordinating database, LangGraph workflow, and LangChain agent."""

import logging
from typing import Any, Dict

from app.agents.course_agent import CourseRecommendationAgent
from app.agents.graph import build_recommendation_graph
from app.database.db import DatabaseManager
from app.schemas.learner import (
    LearnerCreate,
    LearnerResponse,
    RecommendationRequest,
    RecommendationResponse,
)

logger = logging.getLogger(__name__)


class RecommendationService:
    """Orchestrates learner profiles, recommendations, and follow-up chat."""

    def __init__(
        self,
        db: DatabaseManager,
        agent: CourseRecommendationAgent,
    ) -> None:
        self.db = db
        self.agent = agent
        self.graph = build_recommendation_graph(agent)

    def register_learner(self, payload: LearnerCreate) -> LearnerResponse:
        """Persist a new learner profile and return its public representation."""
        learner_id = self.db.create_learner(
            name=payload.name,
            current_skills=payload.current_skills,
            target_job_role=payload.target_job_role,
            learning_interests=payload.learning_interests,
        )
        return LearnerResponse(
            learner_id=learner_id,
            name=payload.name,
            current_skills=payload.current_skills,
            target_job_role=payload.target_job_role,
            learning_interests=payload.learning_interests,
        )

    def generate_recommendations(
        self, request: RecommendationRequest
    ) -> RecommendationResponse:
        """Run the LangGraph workflow to produce course recommendations and a roadmap."""
        if request.learner_id is not None:
            learner_data = self.db.get_learner(request.learner_id)
            if learner_data is None:
                raise LookupError(f"Learner with id {request.learner_id} not found.")
        elif request.learner is not None:
            created = self.register_learner(request.learner)
            learner_data = created.model_dump()
        else:
            raise ValueError("Either 'learner_id' or 'learner' must be provided.")

        initial_state: Dict[str, Any] = {
            "learner_id": learner_data["learner_id"],
            "name": learner_data["name"],
            "current_skills": learner_data["current_skills"],
            "target_job_role": learner_data["target_job_role"],
            "learning_interests": learner_data["learning_interests"],
            "strong_skills": [],
            "weak_skills": [],
            "missing_skills": [],
            "recommended_courses": [],
            "learning_roadmap": [],
            "summary": "",
        }

        final_state = self.graph.invoke(initial_state)

        response_payload = {
            "learner_id": learner_data["learner_id"],
            "learner_name": final_state["name"],
            "target_job_role": final_state["target_job_role"],
            "strong_skills": final_state.get("strong_skills", []),
            "weak_skills": final_state.get("weak_skills", []),
            "missing_skills": final_state.get("missing_skills", []),
            "recommended_courses": final_state.get("recommended_courses", []),
            "learning_roadmap": final_state.get("learning_roadmap", []),
            "summary": final_state.get("summary", ""),
        }

        self.db.save_recommendation(learner_data["learner_id"], response_payload)
        return RecommendationResponse(**response_payload)

    def chat(self, learner_id: int, message: str) -> str:
        """Handle a follow-up question using stored learner and conversation context."""
        learner_data = self.db.get_learner(learner_id)
        if learner_data is None:
            raise LookupError(f"Learner with id {learner_id} not found.")

        latest_rec = self.db.get_latest_recommendation(learner_id)
        history = self.db.get_conversation_history(learner_id)

        answer = self.agent.answer_followup(
            learner_profile=learner_data,
            latest_recommendation=latest_rec,
            history=history,
            question=message,
        )

        self.db.add_message(learner_id, "user", message)
        self.db.add_message(learner_id, "assistant", answer)
        return answer
