// Topbar — page title + global search + live status + account chip.

function Topbar({ title, subtitle, right }) {
  const [searchOpen, setSearchOpen] = React.useState(false);
  return (
    <header style={{
      height: 56, flexShrink: 0,
      borderBottom: "1px solid var(--line-2)",
      background: "var(--bg-elev-1)",
      display: "flex", alignItems: "center",
      padding: "0 24px", gap: 24,
    }}>
      <div style={{ display: "flex", flexDirection: "column", lineHeight: 1.2 }}>
        <span style={{
          fontFamily: "var(--font-display)", fontSize: 16, fontWeight: 600,
          color: "var(--fg-1)", letterSpacing: "-0.01em",
        }}>{title}</span>
        {subtitle && <span style={{
          fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)",
        }}>{subtitle}</span>}
      </div>

      <div style={{ flex: 1 }} />

      {/* Live status */}
      <div style={{
        display: "flex", alignItems: "center", gap: 6, padding: "0 10px",
        height: 28, borderRadius: "var(--r-pill)",
        background: "var(--bg-elev-2)", border: "1px solid var(--line-2)",
      }}>
        <span style={{
          width: 6, height: 6, borderRadius: "50%",
          background: "var(--pos)", boxShadow: "0 0 6px var(--pos)",
        }} />
        <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-2)", whiteSpace: "nowrap" }}>
          live · 3 games in-play
        </span>
      </div>

      {/* Search */}
      <button
        onClick={() => setSearchOpen(!searchOpen)}
        style={{
          display: "flex", alignItems: "center", gap: 8, height: 32, padding: "0 12px",
          background: "var(--bg-elev-2)", border: "1px solid var(--line-2)",
          borderRadius: "var(--r-md)", color: "var(--fg-3)",
          fontFamily: "var(--font-sans)", fontSize: 13, cursor: "pointer",
          minWidth: 220,
        }}
      >
        <Icon name="search" size={14} />
        <span>Find game, prop, bet…</span>
        <span style={{ marginLeft: "auto", display: "flex", gap: 2 }}>
          <Kbd>⌘</Kbd><Kbd>K</Kbd>
        </span>
      </button>

      {/* Right slot or default actions */}
      {right || (
        <div style={{ display: "flex", gap: 6 }}>
          <button style={iconBtnStyle}><Icon name="bell" size={16} /></button>
          <button style={iconBtnStyle}><Icon name="refresh" size={16} /></button>
        </div>
      )}
    </header>
  );
}

const iconBtnStyle = {
  width: 32, height: 32, borderRadius: "var(--r-md)",
  background: "var(--bg-elev-2)", border: "1px solid var(--line-2)",
  color: "var(--fg-2)", display: "inline-flex", alignItems: "center", justifyContent: "center",
  cursor: "pointer", padding: 0,
};

Object.assign(window, { Topbar });
