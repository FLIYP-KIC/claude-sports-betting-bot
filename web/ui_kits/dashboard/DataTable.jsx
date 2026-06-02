// DataTable — historical games / training data view with a couple of filters.

function DataTable({ games }) {
  return (
    <div style={{
      background: "var(--bg-elev-1)", border: "1px solid var(--line-2)",
      borderRadius: "var(--r-lg)", overflow: "hidden",
    }}>
      <table style={{ width: "100%", borderCollapse: "collapse" }}>
        <thead>
          <tr>
            {[
              { l: "DATE",         a: "left",  w: 96 },
              { l: "SPORT",        a: "left",  w: 70 },
              { l: "MATCH",        a: "left" },
              { l: "OPEN",         a: "right", w: 70 },
              { l: "CLOSE",        a: "right", w: 70 },
              { l: "RESULT",       a: "right", w: 80 },
              { l: "MODEL CONF",   a: "right", w: 100 },
              { l: "HIT",          a: "right", w: 50 },
            ].map((h, i) => (
              <th key={i} style={{
                fontFamily: "var(--font-mono)", fontSize: 10, fontWeight: 500,
                textTransform: "uppercase", letterSpacing: "0.04em", color: "var(--fg-3)",
                textAlign: h.a, width: h.w ? `${h.w}px` : "auto",
                padding: "10px 14px", borderBottom: "1px solid var(--line-strong)",
              }}>{h.l}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {games.map((g, i) => (
            <tr key={i} style={{ borderBottom: "1px solid var(--line-1)" }}>
              <td style={dtCell}><span className="mono" style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-1)" }}>{g.date}</span></td>
              <td style={dtCell}><Sport code={g.sport} size="sm" /></td>
              <td style={dtCell}>
                <span style={{ color: "var(--fg-1)", fontSize: 13 }}>{g.match}</span>
              </td>
              <td style={{ ...dtCell, textAlign: "right", fontFamily: "var(--font-mono)", color: "var(--fg-2)" }}>{g.open}</td>
              <td style={{ ...dtCell, textAlign: "right", fontFamily: "var(--font-mono)", color: "var(--fg-2)" }}>{g.close}</td>
              <td style={{ ...dtCell, textAlign: "right", fontFamily: "var(--font-mono)", color: "var(--fg-1)" }}>{g.result}</td>
              <td style={{ ...dtCell, textAlign: "right", fontFamily: "var(--font-mono)" }}>
                <ConfBar v={g.conf} />
              </td>
              <td style={{ ...dtCell, textAlign: "right" }}>
                {g.hit === true ? <Icon name="check" size={14} className="" /> :
                 g.hit === false ? <Icon name="x" size={14} /> :
                 <span style={{ color: "var(--fg-4)" }}>—</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ConfBar({ v }) {
  const color = v >= 65 ? "var(--accent)" : v >= 55 ? "var(--fg-2)" : "var(--fg-4)";
  return (
    <div style={{ display: "inline-flex", alignItems: "center", gap: 8, justifyContent: "flex-end" }}>
      <span style={{ color, fontSize: 12 }}>{v}%</span>
      <div style={{ width: 60, height: 4, background: "var(--bg-elev-2)", borderRadius: 2 }}>
        <div style={{ width: `${v}%`, height: "100%", background: color, borderRadius: 2 }} />
      </div>
    </div>
  );
}

const dtCell = {
  padding: "10px 14px",
  fontSize: 13,
  color: "var(--fg-2)",
  verticalAlign: "middle",
};

Object.assign(window, { DataTable, ConfBar });
