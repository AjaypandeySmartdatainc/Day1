# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Customers of the two sample businesses: patients booking a clinic appointment and shoppers ordering flowers. They chat in their own words and expect a plain, trustworthy booking experience. The app is shown in smartData's Agentic AI training, but the screen is designed as the customer would see it.

## Product Purpose
A chat-based booking assistant for a clinic (doctor appointments) and a flower shop (bouquet orders). Success means a customer can book end to end, confirm the details, and leave with a confirmation number.

## Positioning
Booking by conversation: the assistant checks real availability and confirms every detail before it books, so the customer never fills in a form.

## Operating Context
- Run locally with `run.bat` (Python FastAPI backend on port 8010, Next.js UI on port 3010). Often shown on a projector or a shared screen.
- Model provider is Sarvam AI or Claude, depending on which key is in `backend/.env`.
- A separate animated explainer (`frontend/public/workflow.html`) shows the technical flow for the training; it is not linked from the customer UI.

## Capabilities and Constraints
- Two businesses, chosen on the landing page. Chat with example prompts, a confirmed-booking card, a "Your bookings" panel (this visitor's bookings only), new chat, stop, retry on error, and a can't-connect banner.
- Customer-facing: no tool names, JSON, model or provider names, backend errors or other technical details on screen.
- Data is in-memory sample data (three doctors, a small flower catalogue); bookings reset when the backend restarts.
- Customer terminology: "booking", "appointment", "order", "confirmation number". Technical terms ("tool", "agent loop", model names) stay out of the UI; the product name "Booking Agent" stays.
- No accounts, payments or real personal data.

## Brand Commitments
smartData (smartdatainc.com) brand, taken from the public site: Poppins typeface, smartData red (#D92029, darker #B71C22), ink #1A202C. No logo file in the repo yet; a text wordmark stands in until the user supplies one.

## Evidence on Hand
Only the in-memory sample data in `backend/agent.py`. No testimonials, metrics or imagery; do not invent any.

## Product Principles
- Speak the customer's language: nothing technical on screen.
- The booking is the payoff: a confirmed booking must be unmistakable.
- Confirm before committing: details are read back before anything is booked.
- Honest about state: can't-connect, checking, failed and empty states are always explicit.
- Private by default: a customer only ever sees their own bookings.

## Accessibility & Inclusion
WCAG 2.2 AA contrast and full keyboard use; respect reduced motion.
