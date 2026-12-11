"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import SplitText from "@/components/SplitText";
import { Icon, businessIcon } from "./icons";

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
  list_products: "Checked flowers and stock",
  place_order: "Placed the order",
};
const TOOL_CHAIN: Record<string, string[]> = {
  clinic: ["list_doctors", "get_available_slots", "book_appointment"],
  flower: ["list_products", "place_order"],
};
const BOOKING_TOOLS = new Set(["book_appointment", "place_order"]);
const TITLE = "Book a doctor or order flowers, just by chatting.";
let introShown = false;
const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

async function api<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const res = await fetch(`/api/${path}`, body === undefined ? { signal } : {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
    signal,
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

  const connect = useCallback(() => {
    setOffline(false);
    api<{ provider: string }>("health")
      .then((h) => setProvider(h.provider))
      .then(() => api<Business[]>("businesses"))
      .then(setBusinesses)
      .catch(() => setOffline(true));
  }, []);
  useEffect(connect, [connect]);

  return (
    <div className={`app theme-${active?.id ?? "brand"}`}>
      <a className="skip-link" href="#main">Skip to content</a>
      <header className="topbar">
        <button className="brand" onClick={() => setActive(null)}>
          <span className="wordmark" translate="no">smartData</span>
          <span className="brand-name">Booking Agent</span>
        </button>
        <span className="session-note">Agentic AI training · Day&nbsp;1</span>
        <a className="how-link" href="/workflow.html" target="_blank" rel="noopener">
          How it works <Icon name="external" size={16} />
          <span className="sr-only">(opens in a new tab)</span>
        </a>
        <span className={`status ${offline ? "down" : provider ? "up" : ""}`} role="status">
          <span className="dot" aria-hidden="true" />
          <span className="status-text">
            {offline ? "Backend offline" : provider ? `Online · ${provider === "sarvam" ? "Sarvam AI" : "Claude"}` : "Connecting…"}
          </span>
        </span>
      </header>

      {offline && (
        <div className="banner" role="alert">
          <Icon name="alert" />
          <p>Can&apos;t reach the Python agent backend. Start everything with <code>run.bat</code>, then try again.</p>
          <button className="btn" onClick={connect}><Icon name="retry" size={18} /> Retry connection</button>
        </div>
      )}

      {active ? (
        <Chat key={active.id} business={active} onBack={() => setActive(null)} />
      ) : (
        <main className="landing" id="main">
          {/* Reveal once per page load (not on every return); SplitText itself skips it under reduced motion. */}
          {introShown ? (
            <h1 className="landing-title">{TITLE}</h1>
          ) : (
            <SplitText
              tag="h1" className="landing-title" text={TITLE} onLetterAnimationComplete={() => { introShown = true; }}
              splitType="words" effect="rise" mask trigger="load" textAlign="left" delay={40} duration={0.6}
            />
          )}
          <p className="lead">
            An AI agent checks real availability, confirms the details with you, then makes the booking. Every tool it
            calls is shown with its exact input and output.
          </p>

          <div className="choices">
            {businesses.map((b) => (
              <button key={b.id} className={`choice theme-${b.id}`} onClick={() => setActive(b)}>
                <span className="choice-head">
                  <span className="choice-icon"><Icon name={businessIcon(b.id)} size={24} /></span>
                  <span className="choice-title">{b.title}</span>
                </span>
                <span className="choice-tagline">{b.tagline}</span>
                <span className="choice-tools">
                  <span className="sr-only">Tools:</span>
                  {(TOOL_CHAIN[b.id] ?? []).map((t) => <code key={t} translate="no">{t}</code>)}
                </span>
                <span className="choice-cta">Start chatting <Icon name="arrow" size={18} /></span>
              </button>
            ))}
            {!businesses.length && !offline &&
              [0, 1].map((i) => <div key={i} className="choice skeleton" aria-hidden="true" />)}
            {offline && <p className="choices-empty">The two sample businesses load once the backend is running.</p>}
          </div>

          <ol className="how">
            <li><b>You ask</b> in plain language.</li>
            <li><b>The agent calls tools</b> to check doctors, slots or&nbsp;stock.</li>
            <li><b>It confirms with you</b>, then books and gives you an&nbsp;ID.</li>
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
  const [bookingsError, setBookingsError] = useState(false);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [announce, setAnnounce] = useState("");
  const listRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  const loadBookings = useCallback(() => {
    setBookingsError(false);
    api<Booking[]>(`bookings/${business.id}`).then(setBookings).catch(() => setBookingsError(true));
  }, [business.id]);
  useEffect(loadBookings, [loadBookings]);
  // Focus the composer on desktop only; on phones it would pop the keyboard over the empty state.
  useEffect(() => { if (matchMedia("(pointer: fine)").matches) inputRef.current?.focus(); }, []);
  useEffect(() => () => abortRef.current?.abort(), []);
  useEffect(() => {
    const el = listRef.current;
    el?.scrollTo({ top: el.scrollHeight, behavior: reducedMotion() ? "auto" : "smooth" });
  }, [messages, busy]);

  async function send(raw: string, isRetry = false) {
    const text = raw.trim();
    if (!text || busy) return;
    if (!isRetry) setInput("");
    setMessages((m) => [...m.filter((x) => x.role !== "error"), ...(isRetry ? [] : [{ role: "user" as const, text }])]);
    setBusy(true);
    setAnnounce("Agent is working…");
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      const out = await api<{ reply: string; tools: ToolEvent[] }>("chat", {
        session_id: sessionId, business: business.id, message: text,
      }, ctrl.signal);
      setMessages((m) => [...m, { role: "agent", text: out.reply, tools: out.tools }]);
      setAnnounce(out.reply.replace(/\*\*/g, ""));
      if (out.tools.some((t) => BOOKING_TOOLS.has(t.name) && !t.is_error)) loadBookings();
    } catch (e) {
      if (ctrl.signal.aborted) {
        setAnnounce("Stopped.");
      } else {
        const msg = `The agent couldn't answer. ${(e as Error).message}`;
        setMessages((m) => [...m, { role: "error", text: msg, retry: text }]);
        setAnnounce(msg);
      }
    } finally {
      if (abortRef.current === ctrl) abortRef.current = null;
      setBusy(false);
      inputRef.current?.focus();
    }
  }

  const stop = () => abortRef.current?.abort();

  function newChat() {
    stop();
    setSessionId(crypto.randomUUID());
    setMessages([]);
    setInput("");
    inputRef.current?.focus();
  }

  const lastAgent = messages.findLastIndex((m) => m.role === "agent");

  return (
    <main className={`chat-layout theme-${business.id}`} id="main">
      <section className="chat" aria-labelledby="chat-title">
        <div className="chat-head">
          <button className="icon-btn" onClick={onBack} aria-label="Back to businesses">
            <Icon name="back" />
          </button>
          <span className="head-icon"><Icon name={businessIcon(business.id)} size={22} /></span>
          <div className="head-text">
            <h1 id="chat-title">{business.title}</h1>
            <span>{business.tagline}</span>
          </div>
          <a className="btn ghost bookings-jump" href="#bookings">Bookings ({bookings.length})</a>
          <button className="btn ghost" onClick={newChat}><Icon name="plus" size={18} /> <span className="btn-label">New chat</span></button>
        </div>

        <div className="messages" ref={listRef}>
          {!messages.length && (
            <div className="empty">
              <span className="empty-icon"><Icon name={businessIcon(business.id)} size={32} /></span>
              <h2>Ask for {business.id === "flower" ? "a bouquet" : "an appointment"}</h2>
              <p>You&apos;ll see every tool the agent calls. Try one of these, or type your own.</p>
              <div className="chips">
                {business.examples.map((ex) => (
                  <button key={ex} className="chip" onClick={() => send(ex)} disabled={busy}>{ex}</button>
                ))}
              </div>
            </div>
          )}

          {messages.map((m, i) =>
            m.role === "user" ? (
              <div key={i} className="row user"><div className="bubble">{m.text}</div></div>
            ) : m.role === "error" ? (
              <div key={i} className="row agent">
                <div className="error-block">
                  <Icon name="alert" />
                  <p>{m.text}</p>
                  <button className="btn" onClick={() => send(m.retry, true)}><Icon name="retry" size={18} /> Try again</button>
                </div>
              </div>
            ) : (
              <div key={i} className="row agent">
                <span className="avatar"><Icon name={businessIcon(business.id)} size={18} /></span>
                <div className="agent-body">
                  {m.tools.length > 0 && <ToolSteps tools={m.tools} defaultOpen={i === lastAgent} />}
                  {m.tools.filter((t) => BOOKING_TOOLS.has(t.name) && !t.is_error).map((t, j) => (
                    <Confirmation key={j} booking={t.result as Booking} />
                  ))}
                  {m.text && <div className="bubble"><RichText text={m.text} /></div>}
                </div>
              </div>
            ),
          )}

          {busy && (
            <div className="row agent">
              <span className="avatar"><Icon name={businessIcon(business.id)} size={18} /></span>
              <div className="bubble typing">
                <span className="dots" aria-hidden="true"><i /><i /><i /></span>
                Working: the agent is choosing and calling tools…
              </div>
            </div>
          )}
        </div>
        <p className="sr-only" role="status" aria-live="polite">{announce}</p>

        <form className="composer" onSubmit={(e) => { e.preventDefault(); send(input); }}>
          <label htmlFor="message" className="sr-only">Message {business.title}</label>
          <textarea
            id="message"
            name="message"
            ref={inputRef}
            value={input}
            rows={1}
            maxLength={2000}
            autoComplete="off"
            placeholder={`Message ${business.title}…`}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input); }
            }}
          />
          {busy ? (
            <button type="button" className="send stop" onClick={stop} aria-label="Stop the agent">
              <Icon name="stop" />
            </button>
          ) : (
            <button type="submit" className="send" disabled={!input.trim()} aria-label="Send message">
              <Icon name="send" />
            </button>
          )}
        </form>
        <p className="hint">Enter to send · Shift&nbsp;+&nbsp;Enter for a new line</p>
      </section>

      <aside className="side" id="bookings" aria-labelledby="bookings-title">
        <h2 id="bookings-title">Bookings <span className="count">{bookings.length}</span></h2>
        {bookingsError ? (
          <div className="side-empty">
            <p>Couldn&apos;t load bookings.</p>
            <button className="btn" onClick={loadBookings}><Icon name="retry" size={18} /> Retry</button>
          </div>
        ) : bookings.length ? (
          <ul className="booking-list">
            {[...bookings].reverse().map((b) => <li key={String(b.id)}><BookingItem booking={b} /></li>)}
          </ul>
        ) : (
          <p className="side-empty">Confirmed bookings appear here.</p>
        )}
        <div className="explain">
          <p>
            <strong className="explain-lead">What&apos;s happening?</strong> Each reply runs an <b>agent loop</b>: the model picks a tool, the Python backend runs it, and the result goes
            back to the model until it can answer you. Open a step to see the exact input and output.
          </p>
        </div>
      </aside>
    </main>
  );
}

function ToolSteps({ tools, defaultOpen }: { tools: ToolEvent[]; defaultOpen: boolean }) {
  return (
    <div className="steps">
      <p className="steps-title">{tools.length} tool {tools.length === 1 ? "call" : "calls"}</p>
      {tools.map((t, i) => (
        <details key={i} className={`step ${t.is_error ? "fail" : "ok"}`} open={defaultOpen}>
          <summary>
            <span className="step-mark"><Icon name={t.is_error ? "alert" : "check"} size={14} /></span>
            <span className="step-label">{TOOL_LABELS[t.name] ?? t.name}</span>
            <code translate="no">{t.name}</code>
            <span className="chev"><Icon name="chevron" size={18} /></span>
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

function bookingLines(b: Booking) {
  return b.doctor
    ? [String(b.doctor), `${fmtDate(b.date)} · ${b.time}`, `Patient: ${b.patient_name}`]
    : [`${b.quantity} × ${b.product}`, `Delivery ${fmtDate(b.delivery_date)}`, `${inr(b.total_inr)} · ${b.customer_name}`];
}

function Confirmation({ booking: b }: { booking: Booking }) {
  const [what, when, who] = bookingLines(b);
  return (
    <div className="confirm">
      <Icon name="checkCircle" size={28} />
      <div>
        <p className="confirm-title">{b.doctor ? "Appointment booked" : "Order placed"}</p>
        <p>{what} · {when}</p>
        <p>{who}</p>
      </div>
      <code className="confirm-id" translate="no">{String(b.id)}</code>
    </div>
  );
}

function BookingItem({ booking: b }: { booking: Booking }) {
  const [what, when, who] = bookingLines(b);
  return (
    <div className="booking">
      <div className="booking-top">
        <strong>{what}</strong>
        <code translate="no">{String(b.id)}</code>
      </div>
      <span>{when}</span>
      <span className="booking-who">{who}</span>
    </div>
  );
}

const inr = (v: unknown) =>
  new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(Number(v));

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
