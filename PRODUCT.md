# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Colleagues attending smartData's Agentic AI training session (Day 1). They open the app on a laptop, usually while the presenter drives it on a projector or while following along on their own machine after cloning the branch. Their job: see an AI agent take a plain-language request, call tools, confirm details and complete a booking, and understand what happened at each step.

## Product Purpose
A teaching demo of a tool-using booking agent for two sample businesses: a clinic (doctor appointments) and a flower shop (bouquet orders). Success means a viewer can book something end to end and point at each tool call the agent made, with its input and output, without reading the code.

## Positioning
The agent's work is visible: every reply shows the tools it called and the exact data that went in and out, next to the booking it produced. A generic chatbot demo hides this.

## Operating Context
- Run locally with `run.bat` (Python FastAPI backend on port 8010, Next.js UI on port 3010). Often shown on a projector or a shared screen.
- Model provider is Sarvam AI or Claude, depending on which key is in `backend/.env`.
- A separate animated explainer (`frontend/public/workflow.html`) walks through the request flow; it is out of scope for UI changes.

## Capabilities and Constraints
- Two businesses, chosen on the landing page. Chat with example prompts, tool-step disclosure, a confirmed-booking card, a bookings sidebar, new chat, retry on error, and a backend-offline banner.
- Data is in-memory sample data (three doctors, a small flower catalogue); bookings reset when the backend restarts.
- Terminology: "agent", "tool", "agent loop", "booking", "order".
- No accounts, payments or real personal data.

## Brand Commitments
smartData (smartdatainc.com) brand, taken from the public site: Poppins typeface, smartData red (#D92029, darker #B71C22), ink #1A202C. No logo file in the repo yet; a text wordmark stands in until the user supplies one.

## Evidence on Hand
Only the in-memory sample data in `backend/agent.py`. No testimonials, metrics or imagery; do not invent any.

## Product Principles
- Show the agent's work: tool calls and their data are first-class content, not debug output.
- The booking is the payoff: a confirmed booking must be unmistakable.
- Readable from the back of a room: generous type, strong contrast.
- Honest about state: offline, thinking, failed and empty states are always explicit.

## Accessibility & Inclusion
WCAG 2.2 AA contrast and full keyboard use; respect reduced motion.
