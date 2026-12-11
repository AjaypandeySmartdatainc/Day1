"""Pydantic models for learner profiles, skill analysis, recommendations, and chat."""

from typing import Dict, List, Optional
from pydantic import BaseModel, Field, field_validator


class LearnerCreate(BaseModel):
    """Input schema for creating or updating a learner profile."""

    name: str = Field(..., min_length=1, max_length=120, description="Learner's full name")
    current_skills: Dict[str, int] = Field(
        ...,
        min_length=1,
        description="Mapping of skill name to proficiency rating (1 to 5)",
    )
    target_job_role: str = Field(
        ..., min_length=2, max_length=120, description="Target career or job role"
    )
    learning_interests: List[str] = Field(
        default_factory=list,
        description="Topics or areas the learner is interested in",
    )

    @field_validator("name", "target_job_role")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be empty or whitespace only.")
        return cleaned

    @field_validator("current_skills")
    @classmethod
    def validate_skill_ratings(cls, skills: Dict[str, int]) -> Dict[str, int]:
        if not skills:
            raise ValueError("At least one skill must be provided.")
        validated: Dict[str, int] = {}
        for skill, rating in skills.items():
            skill_name = skill.strip()
            if not skill_name:
                raise ValueError("Skill names must not be empty.")
            if not isinstance(rating, int) or rating < 1 or rating > 5:
                raise ValueError(
                    f"Proficiency for '{skill_name}' must be an integer between 1 and 5."
                )
            validated[skill_name] = rating
        return validated


class LearnerResponse(BaseModel):
    """Response schema for a stored learner profile (excludes sensitive internals)."""

    learner_id: int
    name: str
    current_skills: Dict[str, int]
    target_job_role: str
    learning_interests: List[str]


class RecommendationRequest(BaseModel):
    """Request schema for generating course recommendations."""

    learner_id: Optional[int] = Field(
        default=None,
        description="Existing learner ID from /api/learner",
    )
    learner: Optional[LearnerCreate] = Field(
        default=None,
        description="Inline learner profile if learner_id is not provided",
    )


class CourseRecommendation(BaseModel):
    """Structured course recommendation."""

    course_id: str
    title: str
    provider: str
    target_skills: List[str]
    difficulty: str
    estimated_hours: int
    reason: str


class RoadmapStage(BaseModel):
    """A single stage in the personalized learning roadmap."""

    stage: int
    stage_title: str
    courses: List[str]
    skills_to_improve: List[str]
    estimated_duration: str
    reason: str


class RecommendationResponse(BaseModel):
    """Response schema for personalized course recommendations and roadmap."""

    learner_id: int
    learner_name: str
    target_job_role: str
    strong_skills: List[str]
    weak_skills: List[str]
    missing_skills: List[str]
    recommended_courses: List[CourseRecommendation]
    learning_roadmap: List[RoadmapStage]
    summary: str


class ChatRequest(BaseModel):
    """Request schema for follow-up questions."""

    learner_id: int = Field(..., gt=0, description="Learner ID for conversation context")
    message: str = Field(..., min_length=1, max_length=2000, description="Follow-up question")

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message must not be empty.")
        return cleaned


class ChatResponse(BaseModel):
    """Response schema for follow-up chat."""

    learner_id: int
    answer: str


class HealthResponse(BaseModel):
    """Health check response."""

    status: str
    app_name: str
    environment: str
