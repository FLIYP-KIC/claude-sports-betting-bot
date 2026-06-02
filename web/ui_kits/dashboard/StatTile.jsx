// StatTile — KPI readout with optional delta, sparkline, or trend.

function StatTile({ label, value, tone, delta, deltaTone, sub, sparkline, style }) {
  return (
    <Card padding={20} style={{ display: "flex", flexDirection: "column", gap: 8, ...style }}>
      <Eyebrow>{label}</Eyebrow>
      <Stat size="lg" tone={tone}>{value}</Stat>
      {sparkline && <Sparkline points={sparkline} tone={tone} />}
      {(delta != null || sub) && (
        <div style={{
          display: "flex", alignItems: "center", gap: 6,
          fontFamily: "var(--font-mono)", fontSize: 11,
          color: deltaTone === "pos" ? "var(--pos)" : deltaTone === "neg" ? "var(--neg)" : "var(--fg-3)",
        }}>
          {delta != null && (
            <>
              <Icon name={deltaTone === "pos" ? "arrowUp" : deltaTone === "neg" ? "arrowDown" : "arrowRight"} size={11} />
              <span>{delta}</span>
              {sub && <span style={{ color: "var(--fg-3)" }}>· {sub}</span>}
            </>
          )}
          {delta == null && sub && <span>{sub}</span>}
        </div>
      )}
    </Card>
  );
}

function Sparkline({ points = [], tone, width = 200, height = 32 }) {
  if (!points.length) return null;
  const min = Math.min(...points), max = Math.max(...points);
  const range = max - min || 1;
  const step = width / (points.length - 1 || 1);
  const d = points
    .map((v, i) => `${i === 0 ? "M" : "L"} ${i * step} ${height - ((v - min) / range) * height}`)
    .join(" ");
  const fillD = `${d} L ${width} ${height} L 0 ${height} Z`;
  const color = tone === "pos" ? "var(--pos)" : tone === "neg" ? "var(--neg)" : "var(--accent)";
  const gid = `sg-${Math.random().toString(36).slice(2, 7)}`;
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} style={{ display: "block" }}>
      <defs>
        <linearGradient id={gid} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor={color} stopOpacity="0.25" />
          <stop offset="1" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={fillD} fill={`url(#${gid})`} />
      <path d={d} fill="none" stroke={color} strokeWidth="1.5" />
    </svg>
  );
}

Object.assign(window, { StatTile, Sparkline });
