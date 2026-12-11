// ChatMessage.jsx — shows ONE chat bubble (user or agent).

// Label shown on top of each agent reply, based on the router's decision
const INDUSTRY_LABELS = {
  flower: "🌸 Flower Agent",
  clinic: "🏥 Clinic Agent",
  general: "💬 General Agent",
  error: "⚠️ Error",
};

export default function ChatMessage({ message }) {
  // User bubble: just the text
  if (message.role === "user") {
    return <div className="bubble user">{message.text}</div>;
  }

  // Agent bubble: industry label + reply + tools used
  return (
    <div className={`bubble agent ${message.industry}`}>
      <span className="badge">{INDUSTRY_LABELS[message.industry]}</span>
      <p>{message.text}</p>

      {message.actions.length > 0 && (
        <div className="used-tools">
          {message.actions.map((action, index) => (
            <span key={index} className="tool-chip">⚙️ {action.tool}</span>
          ))}
        </div>
      )}
    </div>
  );
}
