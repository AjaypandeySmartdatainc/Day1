"""LangGraph StateGraph workflow for course recommendations."""

from typing import Any, Dict, List, TypedDict
from langgraph.graph import END, StateGraph

from app.agents.course_agent import CourseRecommendationAgent
from app.tools.course_search import search_courses
from app.tools.roadmap_generator import generate_learning_roadmap
from app.tools.skill_analyzer import analyze_learner_skills, identify_missing_skills


class AgentState(TypedDict):
    """Shared state passed between LangGraph nodes."""

    learner_id: int
    name: str
    current_skills: Dict[str, int]
    target_job_role: str
    learning_interests: List[str]
    strong_skills: List[str]
    weak_skills: List[str]
    missing_skills: List[str]
    recommended_courses: List[Dict[str, Any]]
    learning_roadmap: List[Dict[str, Any]]
    summary: str


def build_recommendation_graph(agent: CourseRecommendationAgent):
    """Build and compile the LangGraph StateGraph for course recommendations."""

    def collect_learner_info(state: AgentState) -> Dict[str, Any]:
        """Validate and normalize learner info in shared state."""
        return {
            "name": state["name"].strip(),
            "target_job_role": state["target_job_role"].strip(),
        }

    def analyze_skills(state: AgentState) -> Dict[str, Any]:
        """Identify strong (5/5) and weak (<5/5) skills."""
        result = analyze_learner_skills.invoke(
            {"current_skills": state["current_skills"]}
        )
        return {
            "strong_skills": result["strong_skills"],
            "weak_skills": result["weak_skills"],
        }

    def identify_skill_gaps(state: AgentState) -> Dict[str, Any]:
        """Identify skills missing for the target job role."""
        result = identify_missing_skills.invoke(
            {
                "current_skills": state["current_skills"],
                "target_job_role": state["target_job_role"],
            }
        )
        return {"missing_skills": result["missing_skills"]}

    def should_recommend_courses(state: AgentState) -> str:
        """Conditional edge: skip course search if no weak or missing skills exist."""
        if not state.get("weak_skills") and not state.get("missing_skills"):
            return "final_response"
        return "recommend_courses"

    def recommend_courses(state: AgentState) -> Dict[str, Any]:
        """Search course catalogue for weak and missing skills."""
        target_skills = list(
            set(state.get("weak_skills", []) + state.get("missing_skills", []))
        )
        courses = search_courses.invoke(
            {
                "target_skills": target_skills,
                "target_job_role": state["target_job_role"],
            }
        )
        return {"recommended_courses": courses}

    def generate_roadmap(state: AgentState) -> Dict[str, Any]:
        """Organize recommended courses into a multi-stage learning roadmap."""
        roadmap = generate_learning_roadmap.invoke(
            {
                "recommended_courses": state.get("recommended_courses", []),
                "weak_skills": state.get("weak_skills", []),
                "missing_skills": state.get("missing_skills", []),
            }
        )
        return {"learning_roadmap": roadmap}

    def final_response(state: AgentState) -> Dict[str, Any]:
        """Generate the final personalized summary."""
        summary = agent.generate_summary(
            learner_name=state["name"],
            target_job_role=state["target_job_role"],
            strong_skills=state.get("strong_skills", []),
            weak_skills=state.get("weak_skills", []),
            missing_skills=state.get("missing_skills", []),
            recommended_courses=state.get("recommended_courses", []),
        )
        return {"summary": summary}

    workflow = StateGraph(AgentState)
    workflow.add_node("collect_learner_info", collect_learner_info)
    workflow.add_node("analyze_skills", analyze_skills)
    workflow.add_node("identify_skill_gaps", identify_skill_gaps)
    workflow.add_node("recommend_courses", recommend_courses)
    workflow.add_node("generate_roadmap", generate_roadmap)
    workflow.add_node("final_response", final_response)

    workflow.set_entry_point("collect_learner_info")
    workflow.add_edge("collect_learner_info", "analyze_skills")
    workflow.add_edge("analyze_skills", "identify_skill_gaps")
    workflow.add_conditional_edges(
        "identify_skill_gaps",
        should_recommend_courses,
        {
            "recommend_courses": "recommend_courses",
            "final_response": "final_response",
        },
    )
    workflow.add_edge("recommend_courses", "generate_roadmap")
    workflow.add_edge("generate_roadmap", "final_response")
    workflow.add_edge("final_response", END)

    return workflow.compile()
