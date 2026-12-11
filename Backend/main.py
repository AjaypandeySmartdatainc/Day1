"""
main.py  🚀
-----------
FastAPI server. The React frontend talks to this file.

Run it with:
    uvicorn main:app --reload --port 8000

Then open http://localhost:8000/docs to test the API in the browser.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from agent import run_agent

app = FastAPI(title="Day 1 - Flower & Clinic Agent")

# CORS: allow the React app (a different port) to call this API.
# "*" = allow any website. OK for learning; in production put your real frontend URL here.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- Request / Response formats ----------
class ChatRequest(BaseModel):
    message: str                 # what the user typed
    session_id: str = "default"  # same session_id = agent remembers the conversation


class ChatResponse(BaseModel):
    industry: str        # "flower", "clinic" or "general"
    reply: str           # agent's answer
    actions: list[dict]  # tools the agent called in this turn


# ---------- Endpoints ----------
@app.get("/")
def home():
    return {"status": "Agent server is running ✅"}


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest):
    print(f"\n👤 USER ({request.session_id}): {request.message}")
    result = run_agent(request.message, request.session_id)
    print(f"🤖 AGENT ({result['industry']}): {result['reply']}")
    return result
