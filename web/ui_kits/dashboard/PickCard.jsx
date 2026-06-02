// PickCard — model recommendation tile.

function PickCard({ pick, onPlace, onSkip, placed }) {
  return (
    <Card padding={20} glow={pick.bigEdge && !placed} hover style={{
      display: "flex", flexDirection: "column", gap: 14,
      opacity: placed ? 0.5 : 1,
    }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
        <Sport code={pick.sport} />
        {pick.bigEdge && <Pill tone="accent">★ BIG EDGE</Pill>}
        <span style={{ marginLeft: "auto", display: "flex", alignItems: "center", gap: 6, fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>
          <Icon name="clock" size={11} /> {pick.time}
        </span>
      </div>

      <div>
        <div style={{ fontSize: 18, fontWeight: 600, color: "var(--fg-1)", letterSpacing: "-0.01em" }}>
          {pick.line}
        </div>
        <div style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-3)", marginTop: 2 }}>
          {pick.match}
        </div>
      </div>

      {/* Metrics grid */}
      <div style={{
        display: "grid", gridTemplateColumns: "repeat(4, 1fr)",
        gap: 1, background: "var(--line-1)",
        borderRadius: "var(--r-md)", overflow: "hidden",
      }}>
        {[
          { l: "CONF",   v: `${pick.confidence}%`, tone: null },
          { l: "EDGE",   v: `+${pick.edge}%`,      tone: "pos" },
          { l: "ODDS",   v: pick.odds,             tone: null },
          { l: "STAKE",  v: `${pick.stake}u`,      tone: "accent" },
        ].map((m, i) => (
          <div key={i} style={{
            background: "var(--bg-elev-1)", padding: "8px 10px",
            display: "flex", flexDirection: "column", gap: 2,
          }}>
            <Eyebrow style={{ fontSize: 9 }}>{m.l}</Eyebrow>
            <span style={{
              fontFamily: "var(--font-mono)", fontSize: 14, fontWeight: 500,
              color: m.tone === "pos" ? "var(--pos)" :
                     m.tone === "accent" ? "var(--accent)" : "var(--fg-1)",
            }}>{m.v}</span>
          </div>
        ))}
      </div>

      {/* Action row */}
      <div style={{ display: "flex", gap: 8 }}>
        {placed ? (
          <Pill tone="pos" dot style={{ height: 36, padding: "0 12px", fontSize: 12 }}>
            placed · logged at {pick.time}
          </Pill>
        ) : (
          <>
            <Button variant="primary" onClick={onPlace} iconLeft={<Icon name="check" size={14} />} style={{ flex: 1 }}>
              Place · {pick.stake}u
            </Button>
            <Button variant="ghost" onClick={onSkip} iconLeft={<Icon name="x" size={14} />}>
              Skip
            </Button>
          </>
        )}
      </div>
    </Card>
  );
}

Object.assign(window, { PickCard });
