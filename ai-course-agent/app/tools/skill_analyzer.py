"""Skill analysis and gap identification tools."""

from typing import Dict, List
from langchain_core.tools import tool

# Role-to-required-skills mapping for common tech career paths.
ROLE_SKILL_REQUIREMENTS: Dict[str, List[str]] = {
    "ai engineer": [
        "Python",
        "Machine Learning",
        "Deep Learning",
        "LangChain",
        "Prompt Engineering",
        "APIs",
        "Vector Databases",
    ],
    "machine learning engineer": [
        "Python",
        "Machine Learning",
        "Deep Learning",
        "Statistics",
        "MLOps",
        "SQL",
    ],
    "data scientist": [
        "Python",
        "Statistics",
        "SQL",
        "Machine Learning",
        "Data Visualization",
        "Pandas",
    ],
    "backend developer": [
        "Python",
        "APIs",
        "FastAPI",
        "SQL",
        "Docker",
        "System Design",
    ],
    "full stack developer": [
        "Python",
        "JavaScript",
        "React",
        "APIs",
        "SQL",
        "Docker",
    ],
}


@tool
def analyze_learner_skills(current_skills: Dict[str, int]) -> Dict[str, List[str]]:
    """Analyze learner's current skills and classify them as strong (5/5) or weak (<5/5).

    Skills rated below 5/5 are treated as requiring further training.
    """
    strong_skills: List[str] = []
    weak_skills: List[str] = []

    for skill, rating in current_skills.items():
        if rating >= 5:
            strong_skills.append(skill)
        else:
            weak_skills.append(skill)

    return {
        "strong_skills": strong_skills,
        "weak_skills": weak_skills,
    }


@tool
def identify_missing_skills(
    current_skills: Dict[str, int],
    target_job_role: str,
) -> Dict[str, List[str]]:
    """Identify skills required for the target job role that are missing from the learner's profile."""
    normalized_role = target_job_role.strip().lower()
    required = ROLE_SKILL_REQUIREMENTS.get(
        normalized_role,
        ["Python", "APIs", "SQL", "System Design", "Machine Learning"],
    )

    existing_lower = {skill.strip().lower() for skill in current_skills.keys()}
    missing_skills = [
        req for req in required if req.lower() not in existing_lower
    ]

    return {
        "required_skills": required,
        "missing_skills": missing_skills,
    }
