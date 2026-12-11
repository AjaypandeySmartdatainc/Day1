"""Web API for the booking agent. Run: python -m uvicorn api:app --port 8010"""
import anthropic
import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from agent import BUSINESSES, Session, provider

app = FastAPI(title="Booking Agent API")
# ponytail: sessions live in memory and are never evicted; fine for a local demo server
sessions: dict[str, Session] = {}


class ChatIn(BaseModel):
    session_id: str = Field(min_length=8, max_length=64)
    business: str
    message: str = Field(min_length=1, max_length=2000)


@app.get("/health")
def health():
    return {"ok": True, "provider": provider()}


@app.get("/businesses")
def businesses():
    return [{"id": k, **{f: b[f] for f in ("title", "tagline", "icon", "examples")}}
            for k, b in BUSINESSES.items()]


@app.get("/bookings/{business}")
def bookings(business: str):
    if business not in BUSINESSES:
        raise HTTPException(404, "Unknown business")
    return BUSINESSES[business]["bookings"]


@app.post("/chat")
def chat(body: ChatIn):  # sync def: FastAPI runs it in a thread pool
    if body.business not in BUSINESSES:
        raise HTTPException(404, "Unknown business")
    session = sessions.get(body.session_id)
    if session is None or session.business != body.business:
        session = sessions[body.session_id] = Session(body.business)
    try:
        return session.send(body.message.strip())
    except anthropic.AuthenticationError:
        raise HTTPException(502, "Anthropic rejected the API key. Check backend/.env.")
    except httpx.HTTPStatusError as e:
        msg = "Sarvam rejected the API key. Check backend/.env." if e.response.status_code == 403 \
            else f"Sarvam API error {e.response.status_code}."
        raise HTTPException(502, msg)
    except (anthropic.APIError, httpx.HTTPError) as e:
        raise HTTPException(502, f"Model API error: {e}")
