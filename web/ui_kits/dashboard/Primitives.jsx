// Primitives — Pill, Button, Field, Sport, KBD
// Shared via Object.assign(window, ...) at bottom.

function Pill({ tone = "neutral", children, dot, glow, style }) {
  const tones = {
    neutral: { bg: "var(--bg-elev-2)", color: "var(--fg-2)",  border: "var(--line-2)" },
    pos:     { bg: "var(--pos-soft)",  color: "var(--pos)",   border: "rgba(61,220,151,0.25)" },
    neg:     { bg: "var(--neg-soft)",  color: "var(--neg)",   border: "rgba(255,92,92,0.25)" },
    warn:    { bg: "var(--warn-soft)", color: "var(--warn)",  border: "rgba(255,177,61,0.25)" },
    info:    { bg: "var(--info-soft)", color: "var(--info)",  border: "rgba(90,184,255,0.25)" },
    accent:  { bg: "var(--accent-soft)", color: "var(--accent)", border: "var(--accent-ring)" },
  };
  const t = tones[tone] || tones.neutral;
  return (
    <span style={{
      display: "inline-flex", alignItems: "center", gap: 5,
      height: 22, padding: "0 8px",
      borderRadius: "var(--r-pill)",
      fontFamily: "var(--font-mono)", fontSize: 11,
      background: t.bg, color: t.color, border: `1px solid ${t.border}`,
      ...style,
    }}>
      {dot && <span style={{
        width: 6, height: 6, borderRadius: "50%", background: "currentColor",
        boxShadow: glow ? "0 0 6px currentColor" : "none",
      }} />}
      {children}
    </span>
  );
}

function Button({ variant = "primary", size = "md", iconLeft, iconRight, children, onClick, disabled, style }) {
  const variants = {
    primary:   { bg: "var(--accent)",   color: "var(--fg-on-accent)", border: "transparent",
                 hover: "var(--accent-hover)" },
    secondary: { bg: "var(--bg-elev-2)", color: "var(--fg-1)",         border: "var(--line-2)",
                 hover: "var(--bg-elev-3)" },
    ghost:     { bg: "transparent",      color: "var(--fg-2)",         border: "transparent",
                 hover: "var(--bg-elev-2)" },
    danger:    { bg: "var(--neg-soft)",  color: "var(--neg)",          border: "rgba(255,92,92,0.3)",
                 hover: "rgba(255,92,92,0.18)" },
  };
  const sizes = {
    sm: { h: 28, px: 10, fs: 13 },
    md: { h: 36, px: 16, fs: 14 },
    lg: { h: 42, px: 20, fs: 15 },
  };
  const v = variants[variant], s = sizes[size];
  const [hover, setHover] = React.useState(false);
  const [press, setPress] = React.useState(false);
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => { setHover(false); setPress(false); }}
      onMouseDown={() => setPress(true)}
      onMouseUp={() => setPress(false)}
      style={{
        height: s.h, padding: `0 ${s.px}px`, fontSize: s.fs,
        fontFamily: "var(--font-sans)", fontWeight: 500,
        background: hover && !disabled ? v.hover : v.bg,
        color: v.color, borderRadius: "var(--r-md)",
        border: `1px solid ${v.border}`,
        display: "inline-flex", alignItems: "center", gap: 6,
        cursor: disabled ? "not-allowed" : "pointer",
        opacity: disabled ? 0.4 : 1,
        transition: "all 120ms cubic-bezier(0.16, 1, 0.3, 1)",
        transform: press && !disabled ? "scale(0.98)" : "scale(1)",
        whiteSpace: "nowrap",
        ...style,
      }}
    >
      {iconLeft}
      {children}
      {iconRight}
    </button>
  );
}

function Field({ label, children, hint, error, style }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6, ...style }}>
      {label && <span style={{
        fontFamily: "var(--font-mono)", fontSize: 11,
        textTransform: "uppercase", letterSpacing: "0.04em",
        color: "var(--fg-3)", fontWeight: 500,
      }}>{label}</span>}
      {children}
      {error && <span style={{ fontSize: 12, color: "var(--neg)" }}>{error}</span>}
      {!error && hint && <span style={{ fontSize: 12, color: "var(--fg-3)" }}>{hint}</span>}
    </div>
  );
}

function TextInput({ value, onChange, placeholder, style, mono, prefix, suffix, focused, error }) {
  if (prefix || suffix) {
    return (
      <div style={{
        display: "flex", alignItems: "center", height: 36,
        background: "var(--bg-elev-1)",
        border: `1px solid ${error ? "var(--neg)" : focused ? "var(--accent)" : "var(--line-2)"}`,
        borderRadius: "var(--r-md)", padding: "0 12px", gap: 8,
        boxShadow: focused ? "0 0 0 3px var(--accent-ring)" : "none",
        ...style,
      }}>
        {prefix && <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-3)" }}>{prefix}</span>}
        <input
          value={value} onChange={(e) => onChange?.(e.target.value)} placeholder={placeholder}
          style={{
            flex: 1, background: "transparent", border: "none", outline: "none",
            color: "var(--fg-1)",
            fontFamily: mono ? "var(--font-mono)" : "var(--font-sans)", fontSize: 14,
          }}
        />
        {suffix && <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-3)" }}>{suffix}</span>}
      </div>
    );
  }
  return (
    <input
      value={value} onChange={(e) => onChange?.(e.target.value)} placeholder={placeholder}
      style={{
        height: 36, width: "100%", background: "var(--bg-elev-1)",
        border: `1px solid ${error ? "var(--neg)" : focused ? "var(--accent)" : "var(--line-2)"}`,
        borderRadius: "var(--r-md)", padding: "0 12px",
        color: "var(--fg-1)",
        fontFamily: mono ? "var(--font-mono)" : "var(--font-sans)", fontSize: 14,
        outline: "none",
        boxShadow: focused ? "0 0 0 3px var(--accent-ring)" : "none",
        ...style,
      }}
    />
  );
}

const SPORT_COLORS = {
  NBA:  { bg: "rgba(198,77,77,0.18)",  fg: "#FF8B8B" },
  NFL:  { bg: "rgba(90,140,255,0.18)", fg: "#8EB6FF" },
  MLB:  { bg: "rgba(255,170,80,0.18)", fg: "#FFC580" },
  NHL:  { bg: "rgba(180,140,255,0.18)", fg: "#C9B0FF" },
  EPL:  { bg: "rgba(80,200,140,0.18)", fg: "#94E5BB" },
  WNBA: { bg: "rgba(255,120,180,0.18)", fg: "#FFB1D2" },
  PGA:  { bg: "rgba(255,210,80,0.18)", fg: "#FFE19E" },
  UFC:  { bg: "rgba(200,200,200,0.16)", fg: "#D8D8D8" },
};
function Sport({ code, size = "md" }) {
  const c = SPORT_COLORS[code] || { bg: "var(--bg-elev-2)", fg: "var(--fg-2)" };
  const h = size === "sm" ? 18 : 22;
  return (
    <span style={{
      display: "inline-flex", alignItems: "center", justifyContent: "center",
      minWidth: 36, height: h, padding: "0 7px",
      borderRadius: "var(--r-sm)",
      fontFamily: "var(--font-mono)", fontWeight: 600, fontSize: 10,
      letterSpacing: "0.04em",
      background: c.bg, color: c.fg,
    }}>{code}</span>
  );
}

function Kbd({ children }) {
  return (
    <span style={{
      display: "inline-flex", alignItems: "center", justifyContent: "center",
      minWidth: 18, height: 18, padding: "0 5px",
      borderRadius: 4, fontFamily: "var(--font-mono)", fontSize: 10,
      background: "var(--bg-elev-2)", color: "var(--fg-3)",
      border: "1px solid var(--line-2)",
    }}>{children}</span>
  );
}

function Card({ children, padding = 20, hover, glow, style, onClick }) {
  const [h, setH] = React.useState(false);
  return (
    <div
      onClick={onClick}
      onMouseEnter={() => setH(true)}
      onMouseLeave={() => setH(false)}
      style={{
        background: "var(--bg-elev-1)",
        border: `1px solid ${(hover && h) ? "var(--line-3)" : glow ? "var(--accent-ring)" : "var(--line-2)"}`,
        borderRadius: "var(--r-lg)",
        padding,
        boxShadow: glow ? "var(--glow-accent)" : (hover && h) ? "var(--shadow-2)" : "none",
        cursor: onClick ? "pointer" : "default",
        transition: "all 120ms cubic-bezier(0.16, 1, 0.3, 1)",
        ...style,
      }}
    >
      {children}
    </div>
  );
}

function Eyebrow({ children, style }) {
  return <span style={{
    fontFamily: "var(--font-mono)", fontSize: 11,
    textTransform: "uppercase", letterSpacing: "0.04em",
    color: "var(--fg-3)", fontWeight: 500,
    ...style,
  }}>{children}</span>;
}

function Stat({ size = "md", tone, children, style }) {
  const sizes = { sm: 16, md: 20, lg: 32, xl: 48 };
  const colors = { pos: "var(--pos)", neg: "var(--neg)", warn: "var(--warn)" };
  return (
    <div style={{
      fontFamily: "var(--font-mono)", fontWeight: 500,
      fontSize: sizes[size], lineHeight: 1,
      letterSpacing: size === "xl" ? "-0.02em" : "-0.005em",
      fontFeatureSettings: "'tnum'",
      color: colors[tone] || "var(--fg-1)",
      ...style,
    }}>{children}</div>
  );
}

Object.assign(window, { Pill, Button, Field, TextInput, Sport, Kbd, Card, Eyebrow, Stat, SPORT_COLORS });
