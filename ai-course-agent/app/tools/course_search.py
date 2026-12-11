"""Course catalogue and search tool."""

from typing import Any, Dict, List
from langchain_core.tools import tool

COURSE_CATALOGUE: List[Dict[str, Any]] = [
    {
        "course_id": "PY-101",
        "title": "Python Mastery for AI & Backend Engineering",
        "provider": "DeepTech Academy",
        "target_skills": ["Python", "APIs"],
        "difficulty": "Intermediate",
        "estimated_hours": 18,
    },
    {
        "course_id": "LC-201",
        "title": "Building LLM Agents with LangChain & LangGraph",
        "provider": "AI Builders Hub",
        "target_skills": ["LangChain", "Prompt Engineering", "Python"],
        "difficulty": "Intermediate",
        "estimated_hours": 20,
    },
    {
        "course_id": "ML-102",
        "title": "Applied Machine Learning & Model Evaluation",
        "provider": "DataCraft",
        "target_skills": ["Machine Learning", "Statistics", "Pandas"],
        "difficulty": "Intermediate",
        "estimated_hours": 24,
    },
    {
        "course_id": "DL-301",
        "title": "Deep Learning & Neural Networks in Practice",
        "provider": "NeuralPath",
        "target_skills": ["Deep Learning", "Machine Learning"],
        "difficulty": "Advanced",
        "estimated_hours": 28,
    },
    {
        "course_id": "VDB-205",
        "title": "Vector Databases & Retrieval-Augmented Generation",
        "provider": "AI Builders Hub",
        "target_skills": ["Vector Databases", "LangChain"],
        "difficulty": "Intermediate",
        "estimated_hours": 12,
    },
    {
        "course_id": "FA-105",
        "title": "Production APIs with FastAPI & Pydantic",
        "provider": "CloudNative Labs",
        "target_skills": ["FastAPI", "APIs", "Python"],
        "difficulty": "Intermediate",
        "estimated_hours": 14,
    },
    {
        "course_id": "SQL-101",
        "title": "SQL & Data Modeling for Engineers",
        "provider": "DataCraft",
        "target_skills": ["SQL", "Data Visualization"],
        "difficulty": "Beginner",
        "estimated_hours": 12,
    },
    {
        "course_id": "MLOPS-302",
        "title": "MLOps, Docker & Model Deployment",
        "provider": "CloudNative Labs",
        "target_skills": ["MLOps", "Docker", "System Design"],
        "difficulty": "Advanced",
        "estimated_hours": 22,
    },
    {
        "course_id": "FE-201",
        "title": "Modern JavaScript & React for Full-Stack Apps",
        "provider": "WebForge",
        "target_skills": ["JavaScript", "React"],
        "difficulty": "Intermediate",
        "estimated_hours": 20,
    },
]


@tool
def search_courses(
    target_skills: List[str],
    target_job_role: str = "",
) -> List[Dict[str, Any]]:
    """Search the course catalogue for courses matching weak or missing skills."""
    skills_lower = {s.strip().lower() for s in target_skills if s.strip()}
    matched: List[Dict[str, Any]] = []

    for course in COURSE_CATALOGUE:
        course_skills_lower = {s.lower() for s in course["target_skills"]}
        overlap = skills_lower.intersection(course_skills_lower)
        if overlap:
            matched.append(
                {
                    **course,
                    "matched_skills": sorted(overlap),
                    "reason": (
                        f"Covers {', '.join(sorted(overlap))} needed for {target_job_role}."
                        if target_job_role
                        else f"Covers {', '.join(sorted(overlap))}."
                    ),
                }
            )

    # Sort by number of matched skills descending, then estimated hours ascending
    matched.sort(key=lambda c: (-len(c["matched_skills"]), c["estimated_hours"]))
    return matched
