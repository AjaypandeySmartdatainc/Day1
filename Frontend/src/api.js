// api.js
// All communication with the FastAPI backend lives in this one file.

const API_URL = "http://localhost:8000";

// Send the user's message to the agent and get back: { industry, reply, actions }
export async function sendMessage(message, sessionId) {
  let response;

  try {
    response = await fetch(`${API_URL}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: message, session_id: sessionId }),
    });
  } catch {
    throw new Error("Cannot reach the backend. Is FastAPI running on port 8000?");
  }

  if (!response.ok) {
    throw new Error(`Backend error (status ${response.status}). Check the backend terminal.`);
  }

  return response.json();
}
