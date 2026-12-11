"""Learning roadmap generation tool."""

from typing import Any, Dict, List
from langchain_core.tools import tool


@tool
def generate_learning_roadmap(
    recommended_courses: List[Dict[str, Any]],
    weak_skills: List[str],
    missing_skills: List[str],
) -> List[Dict[str, Any]]:
    """Organize recommended courses into sequential learning stages."""
    if not recommended_courses:
        return []

    difficulty_order = {"Beginner": 1, "Intermediate": 2, "Advanced": 3}
    sorted_courses = sorted(
        recommended_courses,
        key=lambda c: difficulty_order.get(c.get("difficulty", "Intermediate"), 2),
    )

    stages: List[Dict[str, Any]] = []
    # Group into up to 3 stages: Foundations, Core Specialization, Advanced/Production
    stage_names = [
        "Stage 1: Foundations & Core Skills",
        "Stage 2: Role Specialization",
        "Stage 3: Advanced & Production Readiness",
    ]
    chunk_size = max(1, (len(sorted_courses) + 2) // 3)

    for idx in range(0, len(sorted_courses), chunk_size):
        chunk = sorted_courses[idx : idx + chunk_size]
        stage_num = len(stages) + 1
        title = stage_names[min(stage_num - 1, len(stage_names) - 1)]
        total_hours = sum(c.get("estimated_hours", 10) for c in chunk)
        skills_covered = sorted(
            {
                skill
                for c in chunk
                for skill in c.get("target_skills", [])
                if skill in weak_skills or skill in missing_skills
            }
        )
        if not skills_covered:
            skills_covered = sorted(
                {skill for c in chunk for skill in c.get("target_skills", [])}
            )

        stages.append(
            {
                "stage": stage_num,
                "stage_title": title,
                "courses": [c["title"] for c in chunk],
                "skills_to_improve": skills_covered,
                "estimated_duration": f"{total_hours} hours",
                "reason": (
                    f"Builds {', '.join(skills_covered)} through "
                    f"{len(chunk)} targeted course(s)."
                ),
            }
        )

    return stages
