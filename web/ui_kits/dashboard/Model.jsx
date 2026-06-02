// FeatureImportance — horizontal bar list of model features.

function FeatureImportance({ features }) {
  const max = Math.max(...features.map(f => f.weight));
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      {features.map((f, i) => (
        <div key={i} style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <div style={{ width: 160, display: "flex", flexDirection: "column", lineHeight: 1.2 }}>
            <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-1)" }}>{f.name}</span>
            <span style={{ fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--fg-3)" }}>{f.group}</span>
          </div>
          <div style={{ flex: 1, height: 8, background: "var(--bg-elev-2)", borderRadius: 4, position: "relative" }}>
            <div style={{
              position: "absolute", left: 0, top: 0, bottom: 0,
              width: `${(f.weight / max) * 100}%`,
              background: f.delta > 0 ? "var(--pos)" : f.delta < 0 ? "var(--neg)" : "var(--accent)",
              borderRadius: 4,
            }} />
          </div>
          <span style={{ width: 56, textAlign: "right", fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-1)" }}>
            {f.weight.toFixed(3)}
          </span>
          <span style={{ width: 48, textAlign: "right", fontFamily: "var(--font-mono)", fontSize: 11,
                         color: f.delta > 0 ? "var(--pos)" : f.delta < 0 ? "var(--neg)" : "var(--fg-3)" }}>
            {f.delta > 0 ? "+" : ""}{f.delta.toFixed(2)}
          </span>
        </div>
      ))}
    </div>
  );
}

function TrainingRun({ run, latest }) {
  return (
    <div style={{
      display: "flex", alignItems: "center", gap: 12, padding: "10px 12px",
      background: latest ? "var(--bg-elev-2)" : "transparent",
      border: `1px solid ${latest ? "var(--accent-ring)" : "var(--line-1)"}`,
      borderRadius: "var(--r-md)",
    }}>
      <div style={{ display: "flex", flexDirection: "column", lineHeight: 1.2 }}>
        <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-1)" }}>{run.version}</span>
        <span style={{ fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--fg-3)" }}>{run.date}</span>
      </div>
      <div style={{ flex: 1, display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 8 }}>
        <Metric label="ACC" v={`${run.acc}%`} />
        <Metric label="ROI" v={`+${run.roi}%`} tone="pos" />
        <Metric label="LL"  v={run.ll.toFixed(3)} />
        <Metric label="N"   v={run.n.toLocaleString()} />
      </div>
      {latest && <Pill tone="accent">live</Pill>}
    </div>
  );
}

function Metric({ label, v, tone }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", lineHeight: 1.2 }}>
      <Eyebrow style={{ fontSize: 9 }}>{label}</Eyebrow>
      <span style={{
        fontFamily: "var(--font-mono)", fontSize: 12,
        color: tone === "pos" ? "var(--pos)" : "var(--fg-1)",
      }}>{v}</span>
    </div>
  );
}

Object.assign(window, { FeatureImportance, TrainingRun });
