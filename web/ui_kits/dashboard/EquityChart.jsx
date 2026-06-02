// EquityChart — 30-day cumulative units line + area.

function EquityChart({ data, height = 220 }) {
  const w = 1000, h = height;
  const padL = 36, padR = 12, padT = 16, padB = 26;
  const innerW = w - padL - padR, innerH = h - padT - padB;
  const xs = data.map((_, i) => padL + (i * innerW) / (data.length - 1));
  const min = Math.min(0, ...data.map(d => d.v));
  const max = Math.max(0, ...data.map(d => d.v));
  const range = max - min || 1;
  const ys = data.map(d => padT + innerH - ((d.v - min) / range) * innerH);
  const zeroY = padT + innerH - ((0 - min) / range) * innerH;

  const linePath = data.map((d, i) => `${i === 0 ? "M" : "L"} ${xs[i]} ${ys[i]}`).join(" ");
  const areaPath = `${linePath} L ${xs[xs.length - 1]} ${zeroY} L ${xs[0]} ${zeroY} Z`;

  // y axis ticks
  const tickCount = 4;
  const ticks = Array.from({ length: tickCount + 1 }, (_, i) => {
    const v = min + (i * range) / tickCount;
    return { v, y: padT + innerH - ((v - min) / range) * innerH };
  });

  return (
    <svg viewBox={`0 0 ${w} ${h}`} width="100%" height={h} style={{ display: "block" }}>
      <defs>
        <linearGradient id="eq-grad" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="var(--accent)" stopOpacity="0.28" />
          <stop offset="1" stopColor="var(--accent)" stopOpacity="0" />
        </linearGradient>
      </defs>

      {/* Gridlines */}
      {ticks.map((t, i) => (
        <g key={i}>
          <line
            x1={padL} x2={w - padR} y1={t.y} y2={t.y}
            stroke="rgba(255,255,255,0.05)" strokeWidth="1"
            strokeDasharray={Math.abs(t.v) < 0.01 ? "" : "2 4"}
          />
          <text
            x={padL - 8} y={t.y + 4}
            textAnchor="end"
            style={{ fontFamily: "var(--font-mono)", fontSize: 10, fill: "var(--fg-3)" }}
          >{t.v >= 0 ? "+" : ""}{t.v.toFixed(1)}u</text>
        </g>
      ))}

      {/* Area + line */}
      <path d={areaPath} fill="url(#eq-grad)" />
      <path d={linePath} stroke="var(--accent)" strokeWidth="2" fill="none" strokeLinejoin="round" />

      {/* End marker */}
      <circle cx={xs[xs.length - 1]} cy={ys[ys.length - 1]} r="4" fill="var(--accent)" />
      <circle cx={xs[xs.length - 1]} cy={ys[ys.length - 1]} r="8" fill="var(--accent)" opacity="0.2" />

      {/* X labels (sparse) */}
      {data.map((d, i) => {
        if (i % Math.ceil(data.length / 6) !== 0 && i !== data.length - 1) return null;
        return (
          <text
            key={i} x={xs[i]} y={h - 6} textAnchor="middle"
            style={{ fontFamily: "var(--font-mono)", fontSize: 10, fill: "var(--fg-3)" }}
          >{d.label}</text>
        );
      })}
    </svg>
  );
}

Object.assign(window, { EquityChart });
