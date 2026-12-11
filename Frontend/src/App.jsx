// App.jsx — the main screen: chat on the left, action log on the right.
import { useEffect, useRef, useState } from "react";
import { sendMessage } from "./api";
import ChatMessage from "./components/ChatMessage";
import ActionLog from "./components/ActionLog";
import "./App.css";

// Example questions students can click to test the agent
const EXAMPLES = [
  "Do you have roses in stock?",
  "Order 12 roses for Priya, delivery to MG Road, Pune",
  "Which dentist slots are free tomorrow?",
  "Book a dentist appointment for Rahul tomorrow at 11 AM",
];

// A new id = a new conversation (the backend remembers chats by this id)
function newSessionId() {
  return "session-" + Date.now();
}

export default function App() {
  const [messages, setMessages] = useState([]); // chat bubbles shown on screen
  const [actions, setActions] = useState([]);   // every tool the agent has run
  const [input, setInput] = useState("");       // text inside the input box
  const [loading, setLoading] = useState(false);
  const [sessionId, setSessionId] = useState(newSessionId);

  // Auto-scroll: every time a new message (or "thinking…") appears,
  // scroll the chat box down to the bottom.
  const messagesBoxRef = useRef(null);
  useEffect(() => {
    const box = messagesBoxRef.current;
    box.scrollTo({ top: box.scrollHeight, behavior: "smooth" });
  }, [messages, loading]);

  async function handleSend(text) {
    const question = text.trim();
    if (!question || loading) return;

    // 1. show the user's message
    setMessages((old) => [...old, { role: "user", text: question }]);
    setInput("");
    setLoading(true);

    try {
      // 2. ask the backend agent
      const data = await sendMessage(question, sessionId);

      // 3. show the agent's reply + the actions it did
      setMessages((old) => [
        ...old,
        { role: "agent", text: data.reply, industry: data.industry, actions: data.actions },
      ]);
      const newActions = data.actions.map((action) => ({ ...action, industry: data.industry }));
      setActions((old) => [...old, ...newActions]);
    } catch (error) {
      setMessages((old) => [...old, { role: "agent", text: error.message, industry: "error", actions: [] }]);
    } finally {
      setLoading(false);
    }
  }

  function handleNewChat() {
    setMessages([]);
    setActions([]);
    setSessionId(newSessionId());
  }

  return (
    <div className="app">
      <header className="header">
        <div>
          <h1>🌸 Flower & 🏥 Clinic Agent</h1>
          <p>One agent decides which industry your request belongs to, then does the work.</p>
        </div>
        <button className="new-chat" onClick={handleNewChat}>+ New chat</button>
      </header>

      <main className="layout">
        {/* ---------- Chat section ---------- */}
        <section className="chat">
          <div className="messages" ref={messagesBoxRef}>
            {messages.length === 0 && (
              <div className="empty">
                <p>Try one of these:</p>
                {EXAMPLES.map((example) => (
                  <button key={example} className="example" onClick={() => handleSend(example)}>
                    {example}
                  </button>
                ))}
              </div>
            )}

            {messages.map((message, index) => (
              <ChatMessage key={index} message={message} />
            ))}

            {loading && <div className="thinking">Agent is thinking…</div>}
          </div>

          <form
            className="input-row"
            onSubmit={(event) => {
              event.preventDefault(); // stop the page from reloading
              handleSend(input);
            }}
          >
            <input
              value={input}
              onChange={(event) => setInput(event.target.value)}
              placeholder="Ask about flowers or clinic appointments…"
            />
            <button type="submit" disabled={loading || !input.trim()}>Send</button>
          </form>
        </section>

        {/* ---------- Action log section ---------- */}
        <ActionLog actions={actions} />
      </main>
    </div>
  );
}
