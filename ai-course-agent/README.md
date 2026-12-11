# AI Course Recommendation Agent

An intelligent learning assistant built with **Python 3.12+**, **LangChain**, **LangGraph**, **Claude (Anthropic)**, **FastAPI**, **Pydantic**, and **SQLite**.

## Project Overview

The AI Course Recommendation Agent evaluates a learner's current skills (rated 1–5) and target job role, identifies strong, weak (<5/5), and missing skills, recommends relevant courses from a curated catalogue, and builds a personalized multi-stage learning roadmap with explanations. Learners can also ask follow-up questions using conversation context.

## Technologies Used

- **Python 3.11+**
- **LangChain & LangChain-Anthropic** (`ChatAnthropic` with tool binding)
- **LangGraph** (`StateGraph` with `TypedDict` state, nodes, and conditional edges)
- **FastAPI & Uvicorn** (REST API backend)
- **Pydantic & Pydantic-Settings** (request/response validation and `.env` configuration)
- **SQLite** (persistence for learner profiles, recommendations, and conversation history)
- **Pytest & HTTPX** (automated testing with mocked LLM responses)

## Installation

```bash
cd ai-course-agent
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Environment Variable Configuration

Copy `.env.example` to `.env` and add your Anthropic API key:

```bash
cp .env.example .env
```

Edit `.env`:

```env
ANTHROPIC_API_KEY=your_anthropic_api_key_here
ANTHROPIC_MODEL=claude-3-5-sonnet-latest
APP_NAME=AI Course Recommendation Agent
APP_ENV=development
LOG_LEVEL=INFO
DATABASE_URL=sqlite:///./ai_course_agent.db
```

## How to Run the Project

Start the FastAPI server:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Interactive API docs are available at `http://localhost:8000/docs`.

Run the automated test suite (uses mocked LLM responses—no API credits spent):

```bash
pytest -v
```

## API Endpoints & Examples

### 1. Health Check — `GET /api/health`

```bash
curl http://localhost:8000/api/health
```

### 2. Register Learner — `POST /api/learner`

```bash
curl -X POST http://localhost:8000/api/learner \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Alice",
    "current_skills": {"Python": 4, "SQL": 5},
    "target_job_role": "AI Engineer",
    "learning_interests": ["LLMs", "Agents"]
  }'
```

### 3. Generate Recommendations — `POST /api/recommendations`

```bash
curl -X POST http://localhost:8000/api/recommendations \
  -H "Content-Type: application/json" \
  -d '{"learner_id": 1}'
```

### 4. Follow-Up Chat — `POST /api/chat`

```bash
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{
    "learner_id": 1,
    "message": "Which course should I take first and why?"
  }'
```

## How LangChain Works in This Project

`CourseRecommendationAgent` (`app/agents/course_agent.py`) initializes `ChatAnthropic` and binds the four custom tools (`analyze_learner_skills`, `identify_missing_skills`, `search_courses`, `generate_learning_roadmap`). During recommendation generation, Claude produces a personalized summary. During follow-up chat (`/api/chat`), Claude uses the learner's profile, latest recommendation, and conversation history, and can dynamically invoke tools when needed.

## How LangGraph Controls the Agent Workflow

`build_recommendation_graph` (`app/agents/graph.py`) defines a `StateGraph` backed by `AgentState` (`TypedDict`) with six nodes:

1. `collect_learner_info` — normalizes learner profile data in shared state.
2. `analyze_skills` — classifies skills into strong (`5/5`) and weak (`<5/5`).
3. `identify_skill_gaps` — determines skills missing for the target job role.
4. `recommend_courses` — searches the course catalogue for weak and missing skills.
5. `generate_roadmap` — groups recommended courses into sequential learning stages.
6. `final_response` — generates the personalized summary.

A conditional edge after `identify_skill_gaps` routes directly to `final_response` if no weak or missing skills are found.

## How Custom Tools Work

- `analyze_learner_skills` (`app/tools/skill_analyzer.py`): Separates skills rated `5/5` (strong) from `<5/5` (weak).
- `identify_missing_skills` (`app/tools/skill_analyzer.py`): Compares current skills against role requirements.
- `search_courses` (`app/tools/course_search.py`): Matches weak and missing skills against `COURSE_CATALOGUE` and explains why each course fits.
- `generate_learning_roadmap` (`app/tools/roadmap_generator.py`): Orders courses by difficulty into staged milestones with estimated durations.
