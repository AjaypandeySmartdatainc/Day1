"""Automated tests for the AI Course Recommendation Agent."""

from unittest.mock import MagicMock
from fastapi.testclient import TestClient

from app.agents.course_agent import CourseRecommendationAgent
from app.database.db import DatabaseManager
from app.main import app, get_service
from app.services.recommendation_service import RecommendationService
from app.tools.course_search import search_courses
from app.tools.roadmap_generator import generate_learning_roadmap
from app.tools.skill_analyzer import analyze_learner_skills, identify_missing_skills


def _build_test_client(tmp_path, mock_llm=None) -> TestClient:
    """Create a FastAPI TestClient backed by a temporary SQLite DB and mock LLM."""
    db = DatabaseManager(f"sqlite:///{tmp_path / 'test.db'}")
    if mock_llm is None:
        mock_llm = MagicMock()
        mock_response = MagicMock()
        mock_response.content = "Mocked personalized summary for your learning path."
        mock_response.tool_calls = []
        mock_llm.invoke.return_value = mock_response

    agent = CourseRecommendationAgent(api_key="test-key", llm=mock_llm)
    service = RecommendationService(db=db, agent=agent)
    app.dependency_overrides[get_service] = lambda: service
    return TestClient(app)


def test_skill_analysis():
    """Skills >= 5 are strong; skills < 5 are weak."""
    result = analyze_learner_skills.invoke(
        {"current_skills": {"Python": 5, "SQL": 3, "Machine Learning": 2}}
    )
    assert result["strong_skills"] == ["Python"]
    assert set(result["weak_skills"]) == {"SQL", "Machine Learning"}


def test_identify_missing_skills():
    """Identify skills required for target role that are absent from profile."""
    result = identify_missing_skills.invoke(
        {
            "current_skills": {"Python": 4},
            "target_job_role": "AI Engineer",
        }
    )
    assert "LangChain" in result["missing_skills"]
    assert "Python" not in result["missing_skills"]


def test_course_recommendations():
    """Search courses returns matching courses for weak/missing skills."""
    courses = search_courses.invoke(
        {
            "target_skills": ["LangChain", "Machine Learning"],
            "target_job_role": "AI Engineer",
        }
    )
    assert len(courses) > 0
    titles = [c["title"] for c in courses]
    assert any("LangChain" in t for t in titles)


def test_roadmap_generation():
    """Roadmap divides recommended courses into sequential stages."""
    courses = search_courses.invoke(
        {
            "target_skills": ["Python", "LangChain", "Deep Learning"],
            "target_job_role": "AI Engineer",
        }
    )
    roadmap = generate_learning_roadmap.invoke(
        {
            "recommended_courses": courses,
            "weak_skills": ["Python"],
            "missing_skills": ["LangChain", "Deep Learning"],
        }
    )
    assert len(roadmap) >= 1
    assert roadmap[0]["stage"] == 1
    assert "courses" in roadmap[0]
    assert "estimated_duration" in roadmap[0]


def test_invalid_learner_input(tmp_path):
    """Invalid skill rating (>5) returns 422 Unprocessable Entity."""
    client = _build_test_client(tmp_path)
    response = client.post(
        "/api/learner",
        json={
            "name": "Alice",
            "current_skills": {"Python": 8},
            "target_job_role": "AI Engineer",
            "learning_interests": ["LLMs"],
        },
    )
    assert response.status_code == 422


def test_end_to_end_recommendations_and_chat(tmp_path):
    """Test /api/health, /api/learner, /api/recommendations, and /api/chat."""
    client = _build_test_client(tmp_path)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"

    learner_resp = client.post(
        "/api/learner",
        json={
            "name": "Alice",
            "current_skills": {"Python": 4, "SQL": 5},
            "target_job_role": "AI Engineer",
            "learning_interests": ["Agents", "LLMs"],
        },
    )
    assert learner_resp.status_code == 201
    learner_id = learner_resp.json()["learner_id"]

    rec_resp = client.post(
        "/api/recommendations",
        json={"learner_id": learner_id},
    )
    assert rec_resp.status_code == 200
    data = rec_resp.json()
    assert data["strong_skills"] == ["SQL"]
    assert "Python" in data["weak_skills"]
    assert "LangChain" in data["missing_skills"]
    assert len(data["recommended_courses"]) > 0
    assert len(data["learning_roadmap"]) > 0
    assert "Mocked personalized summary" in data["summary"]

    chat_resp = client.post(
        "/api/chat",
        json={"learner_id": learner_id, "message": "Which course should I start first?"},
    )
    assert chat_resp.status_code == 200
    assert "answer" in chat_resp.json()


def test_api_error_handling(tmp_path):
    """Unknown learner returns 404; LLM failure on chat returns 502."""
    failing_llm = MagicMock()
    failing_llm.invoke.side_effect = RuntimeError("Upstream API error")
    client = _build_test_client(tmp_path, mock_llm=failing_llm)

    not_found = client.post("/api/recommendations", json={"learner_id": 9999})
    assert not_found.status_code == 404

    learner_resp = client.post(
        "/api/learner",
        json={
            "name": "Bob",
            "current_skills": {"Python": 3},
            "target_job_role": "AI Engineer",
        },
    )
    learner_id = learner_resp.json()["learner_id"]

    chat_err = client.post(
        "/api/chat",
        json={"learner_id": learner_id, "message": "Hello?"},
    )
    assert chat_err.status_code == 502
