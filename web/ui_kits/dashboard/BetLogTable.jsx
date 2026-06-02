// BetLogTable — sortable-looking table of placed bets.

function BetLogTable({ bets, compact }) {
  return (
    <div style={{
      background: "var(--bg-elev-1)", border: "1px solid var(--line-2)",
      borderRadius: "var(--r-lg)", overflow: "hidden",
    }}>
      <table style={{ width: "100%", borderCollapse: "collapse" }}>
        <thead>
          <tr>
            {["DATE", "SPORT", "MATCH · PICK", "ODDS", "STAKE", "STATUS", "P/L"].map((h, i) => (
              <th key={i} style={{
                fontFamily: "var(--font-mono)", fontSize: 10, fontWeight: 500,
                textTransform: "uppercase", letterSpacing: "0.04em", color: "var(--fg-3)",
                textAlign: i >= 3 ? "right" : "left",
                padding: "10px 14px", borderBottom: "1px solid var(--line-strong)",
                background: "var(--bg-elev-1)",
              }}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {bets.map((b, i) => (
            <BetRow key={i} bet={b} compact={compact} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function BetRow({ bet, compact }) {
  const [hover, setHover] = React.useState(false);
  const status = STATUS_PILL[bet.status] || STATUS_PILL.pending;
  return (
    <tr
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        background: hover ? "var(--bg-elev-3)" : "transparent",
        cursor: "pointer",
        boxShadow: hover ? "inset 2px 0 0 var(--accent)" : "none",
        transition: "background 120ms",
      }}
    >
      <td style={cellStyle(compact)}>
        <div style={{ display: "flex", flexDirection: "column", lineHeight: 1.2 }}>
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-1)" }}>{bet.date}</span>
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--fg-3)" }}>{bet.time}</span>
        </div>
      </td>
      <td style={cellStyle(compact)}><Sport code={bet.sport} size="sm" /></td>
      <td style={cellStyle(compact)}>
        <div style={{ display: "flex", flexDirection: "column", lineHeight: 1.3 }}>
          <span style={{ color: "var(--fg-1)", fontSize: 13 }}>{bet.line}</span>
          <span style={{ color: "var(--fg-3)", fontSize: 11 }}>{bet.match}</span>
        </div>
      </td>
      <td style={{ ...cellStyle(compact), textAlign: "right", fontFamily: "var(--font-mono)", color: "var(--fg-1)" }}>{bet.odds}</td>
      <td style={{ ...cellStyle(compact), textAlign: "right", fontFamily: "var(--font-mono)", color: "var(--fg-1)" }}>{bet.stake}u</td>
      <td style={{ ...cellStyle(compact), textAlign: "right" }}>
        <Pill tone={status.tone} dot={status.dot} glow={bet.status === "in-play"}>{status.label}</Pill>
      </td>
      <td style={{ ...cellStyle(compact), textAlign: "right", fontFamily: "var(--font-mono)",
                   color: bet.pl > 0 ? "var(--pos)" : bet.pl < 0 ? "var(--neg)" : "var(--fg-3)" }}>
        {bet.pl > 0 ? "+" : ""}{bet.pl == null ? "—" : `${bet.pl.toFixed(2)}u`}
      </td>
    </tr>
  );
}

const STATUS_PILL = {
  won:     { tone: "pos",  label: "won",     dot: true },
  lost:    { tone: "neg",  label: "lost",    dot: true },
  pending: { tone: "warn", label: "pending", dot: false },
  "in-play": { tone: "warn", label: "in-play", dot: true },
  push:    { tone: "info", label: "push",    dot: false },
};

function cellStyle(compact) {
  return {
    padding: compact ? "8px 14px" : "12px 14px",
    borderBottom: "1px solid var(--line-1)",
    fontSize: 13,
    color: "var(--fg-2)",
    verticalAlign: "middle",
  };
}

Object.assign(window, { BetLogTable, BetRow });
