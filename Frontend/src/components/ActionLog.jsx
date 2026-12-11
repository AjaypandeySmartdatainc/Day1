// ActionLog.jsx — right side panel: every tool the agent ran, with its inputs and result.

export default function ActionLog({ actions }) {
  return (
    <aside className="action-log">
      <h2>Action Log</h2>

      {actions.length === 0 && <p className="muted">No actions yet. Tools the agent runs will appear here.</p>}

      {/* newest action on top */}
      {[...actions].reverse().map((action, index) => (
        <div key={index} className={`log-card ${action.industry}`}>
          <div className="log-title">
            {action.industry === "flower" ? "🌸" : "🏥"} {action.tool}
          </div>

          <ul>
            {Object.entries(action.args).map(([key, value]) => (
              <li key={key}>
                <b>{key}:</b> {String(value)}
              </li>
            ))}
          </ul>

          <div className="log-result">{action.result}</div>
        </div>
      ))}
    </aside>
  );
}
