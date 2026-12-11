"use client";

import { useEffect, useRef, useState } from "react";

type Business = { id: string; title: string; tagline: string; icon: string; examples: string[] };
type ToolEvent = { name: string; args: Record<string, unknown>; result: unknown; is_error: boolean };
type Booking = Record<string, string | number>;
type Message =
  | { role: "user"; text: string }
  | { role: "agent"; text: string; tools: ToolEvent[] }
  | { role: "error"; text: string; retry: string };

const TOOL_LABELS: Record<string, string> = {
  list_doctors: "Looked up doctors",
  get_available_slots: "Checked free slots",
  book_appointment: "Booked the appointment",
  list_products: "Checked flowers & stock",
  place_order: "Placed the order",
};
const BOOKING_TOOLS = new Set(["book_appointment", "place_order"]);

async function api<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api/${path}`, body === undefined ? undefined : {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Request failed (${res.status})`);
  return data as T;
}

export default function Home() {
  const [businesses, setBusinesses] = useState<Business[]>([]);
  const [provider, setProvider] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const [active, setActive] = useState<Business | null>(null);

  useEffect(() => {
    api<{ provider: string }>("health")
      .then((h) => setProvider(h.provider))
      .then(() => api<Business[]>("businesses"))
      .then(setBusinesses)
      .catch(() => setOffline(true));
  }, []);

  return (
    <div className="app">
      <header className="topbar">
        <button className="brand" onClick={() => setActive(null)} aria-label="Home">
          <span className="brand-mark" aria-hidden>✦</span>
          Booking Agent
        </button>
        <a className="how-link" href="/workflow.html">How it works ↗</a>
        <span className={`status ${offline ? "down" : provider ? "up" : ""}`}>
          <span className="dot" aria-hidden />
          {offline ? "Backend offline" : provider ? `Agent online · ${provider === "sarvam" ? "Sarvam AI" : "Claude"}` : "Connecting…"}
        </span>
      </header>

      {offline && (
        <div className="banner" role="alert">
          Can&apos;t reach the Python agent backend. Start everything with <code>run.bat</code>, then refresh this page.
        </div>
      )}

      {active ? (
        <Chat key={active.id} business={active} onBack={() => setActive(null)} />
      ) : (
        <main className="landing">
          <p className="eyebrow">Day 1 · Agentic AI</p>
          <h1>Book anything, just by chatting.</h1>
          <p className="lead">
            An AI agent that checks real availability, confirms the details with you and makes the booking, using
            tools.
          </p>
          <div className="cards">
            {businesses.map((b) => (
              <button key={b.id} className={`card theme-${b.id}`} onClick={() => setActive(b)}>
                <span className="card-icon" aria-hidden>{b.icon}</span>
                <span className="card-title">{b.title}</span>
                <span className="card-tagline">{b.tagline}</span>
                <span className="card-cta">Start chatting →</span>
              </button>
            ))}
            {!businesses.length && !offline && [0, 1].map((i) => <div key={i} className="card skeleton" />)}
          </div>
          <ol className="how">
            <li><b>You ask</b> in plain language.</li>
            <li><b>The agent calls tools</b> to check doctors, slots or stock.</li>
            <li><b>It confirms with you</b>, then books and gives you an ID.</li>
          </ol>
        </main>
      )}
    </div>
  );
}

function Chat({ business, onBack }: { business: Business; onBack: () => void }) {
  const [sessionId, setSessionId] = useState(() => crypto.randomUUID());
  const [messages, setMessages] = useState<Message[]>([]);
  const [bookings, setBookings] = useState<Booking[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const loadBookings = () => api<Booking[]>(`bookings/${business.id}`).then(setBookings).catch(() => {});
  useEffect(() => { loadBookings(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, busy]);

  async function send(text: string) {
    text = text.trim();
    if (!text || busy) return;
    setInput("");
    setMessages((m) => [...m.filter((x) => x.role !== "error"), { role: "user", text }]);
    setBusy(true);
    try {
      const out = await api<{ reply: string; tools: ToolEvent[] }>("chat", {
        session_id: sessionId, business: business.id, message: text,
      });
      setMessages((m) => [...m, { role: "agent", text: out.reply, tools: out.tools }]);
      if (out.tools.some((t) => BOOKING_TOOLS.has(t.name) && !t.is_error)) loadBookings();
    } catch (e) {
      setMessages((m) => [...m.slice(0, -1), { role: "error", text: (e as Error).message, retry: text }]);
    } finally {
      setBusy(false);
      inputRef.current?.focus();
    }
  }

  function newChat() {
    setSessionId(crypto.randomUUID());
    setMessages([]);
    inputRef.current?.focus();
  }

  return (
    <main className={`chat-layout theme-${business.id}`}>
      <section className="chat">
        <div className="chat-head">
          <button className="ghost" onClick={onBack} aria-label="Back to businesses">←</button>
          <span className="head-icon" aria-hidden>{business.icon}</span>
          <div className="head-text">
            <strong>{business.title}</strong>
            <span>{business.tagline}</span>
          </div>
          <button className="ghost pill" onClick={newChat} disabled={busy}>New chat</button>
        </div>

        <div className="messages" aria-live="polite">
          {!messages.length && (
            <div className="empty">
              <span className="empty-icon" aria-hidden>{business.icon}</span>
              <h2>How can I help you today?</h2>
              <p>Try one of these, or type your own request.</p>
              <div className="chips">
                {business.examples.map((ex) => (
                  <button key={ex} className="chip" onClick={() => send(ex)}>{ex}</button>
                ))}
              </div>
            </div>
          )}

          {messages.map((m, i) =>
            m.role === "user" ? (
              <div key={i} className="row user"><div className="bubble">{m.text}</div></div>
            ) : m.role === "error" ? (
              <div key={i} className="row agent">
                <div className="bubble error">
                  <p>{m.text}</p>
                  <button className="link" onClick={() => send(m.retry)}>Try again</button>
                </div>
              </div>
            ) : (
              <div key={i} className="row agent">
                <span className="avatar" aria-hidden>{business.icon}</span>
                <div className="agent-body">
                  {m.tools.length > 0 && <ToolSteps tools={m.tools} />}
                  {m.tools.filter((t) => BOOKING_TOOLS.has(t.name) && !t.is_error).map((t, j) => (
                    <BookingCard key={j} booking={t.result as Booking} confirmed />
                  ))}
                  {m.text && <div className="bubble"><RichText text={m.text} /></div>}
                </div>
              </div>
            ),
          )}

          {busy && (
            <div className="row agent">
              <span className="avatar" aria-hidden>{business.icon}</span>
              <div className="bubble typing" aria-label="Agent is working">
                <span /><span /><span />
                <em>Agent is thinking and using tools…</em>
              </div>
            </div>
          )}
          <div ref={endRef} />
        </div>

        <form className="composer" onSubmit={(e) => { e.preventDefault(); send(input); }}>
          <textarea
            ref={inputRef}
            value={input}
            rows={1}
            maxLength={2000}
            placeholder={`Message ${business.title}…`}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input); }
            }}
            autoFocus
          />
          <button type="submit" className="send" disabled={busy || !input.trim()} aria-label="Send">
            <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden>
              <path d="M3.4 20.4 21 12 3.4 3.6 3.4 10l12.6 2-12.6 2z" fill="currentColor" />
            </svg>
          </button>
        </form>
        <p className="hint">Enter to send · Shift + Enter for a new line</p>
      </section>

      <aside className="side">
        <h3>Bookings <span className="count">{bookings.length}</span></h3>
        {bookings.length ? (
          [...bookings].reverse().map((b) => <BookingCard key={String(b.id)} booking={b} />)
        ) : (
          <p className="muted">Confirmed bookings appear here.</p>
        )}
        <div className="explain">
          <h4>What&apos;s happening?</h4>
          <p>
            Each reply runs an <b>agent loop</b>: the model decides which tool to call, the Python backend runs it,
            and the result goes back to the model until it can answer you. Open a step to see the exact input and
            output.
          </p>
        </div>
      </aside>
    </main>
  );
}

function ToolSteps({ tools }: { tools: ToolEvent[] }) {
  return (
    <div className="steps">
      {tools.map((t, i) => (
        <details key={i} className={`step ${t.is_error ? "fail" : "ok"}`}>
          <summary>
            <span className="step-mark" aria-hidden>{t.is_error ? "!" : "✓"}</span>
            <span>{TOOL_LABELS[t.name] ?? t.name}</span>
            <code>{t.name}</code>
          </summary>
          <div className="step-body">
            <span>Input</span>
            <pre>{JSON.stringify(t.args, null, 2)}</pre>
            <span>{t.is_error ? "Error" : "Output"}</span>
            <pre>{typeof t.result === "string" ? t.result : JSON.stringify(t.result, null, 2)}</pre>
          </div>
        </details>
      ))}
    </div>
  );
}

function BookingCard({ booking: b, confirmed }: { booking: Booking; confirmed?: boolean }) {
  const lines = b.doctor
    ? [String(b.doctor), `${fmtDate(b.date)} · ${b.time}`, `Patient: ${b.patient_name}`]
    : [`${b.quantity} × ${b.product}`, `Delivery ${fmtDate(b.delivery_date)}`, `₹${Number(b.total_inr).toLocaleString("en-IN")} · ${b.customer_name}`];
  return (
    <div className={`booking ${confirmed ? "confirmed" : ""}`}>
      {confirmed && <span className="booking-flag">Booking confirmed</span>}
      <strong>{lines[0]}</strong>
      <span>{lines[1]}</span>
      <span className="muted">{lines[2]}</span>
      <code className="booking-id">{String(b.id)}</code>
    </div>
  );
}

function fmtDate(v: unknown) {
  const d = new Date(`${v}T00:00:00`);
  return isNaN(+d) ? String(v) : d.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
}

/** Tiny markdown: **bold**, "- " / "1. " lists and paragraphs. Renders text nodes only (no HTML injection). */
function RichText({ text }: { text: string }) {
  const blocks: React.ReactNode[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  const flush = () => {
    if (!list) return;
    const items = list.items.map((it, i) => <li key={i}>{bold(it)}</li>);
    blocks.push(list.ordered ? <ol key={blocks.length}>{items}</ol> : <ul key={blocks.length}>{items}</ul>);
    list = null;
  };
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    const m = line.match(/^([-*•]|\d+[.)])\s+(.*)$/);
    if (m) {
      const ordered = /\d/.test(m[1]);
      if (!list || list.ordered !== ordered) { flush(); list = { ordered, items: [] }; }
      list.items.push(m[2]);
    } else {
      flush();
      if (line) blocks.push(<p key={blocks.length}>{bold(line)}</p>);
    }
  }
  flush();
  return <>{blocks}</>;
}

function bold(s: string) {
  return s.split(/\*\*(.+?)\*\*/g).map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part));
}
