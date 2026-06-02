// Sidebar — fixed left nav (240px).

function Sidebar({ active, onNavigate }) {
  const items = [
    { id: "overview", label: "Overview", icon: "home" },
    { id: "picks",    label: "Picks",    icon: "zap",      count: 8 },
    { id: "log",      label: "Bet log",  icon: "list" },
    { id: "model",    label: "Model",    icon: "cpu" },
    { id: "data",     label: "Data",     icon: "database" },
  ];
  return (
    <aside style={{
      width: 240, flexShrink: 0,
      background: "var(--bg-elev-1)",
      borderRight: "1px solid var(--line-2)",
      display: "flex", flexDirection: "column",
      height: "100%",
    }}>
      {/* Brand */}
      <div style={{
        height: 56, padding: "0 20px",
        display: "flex", alignItems: "center", gap: 10,
        borderBottom: "1px solid var(--line-2)",
      }}>
        <img src="../../assets/fliyp-mark.svg" width="22" height="22" alt="" />
        <span style={{
          fontFamily: "var(--font-display)", fontSize: 16, fontWeight: 600,
          letterSpacing: "-0.01em", color: "var(--fg-1)",
        }}>FLIYP</span>
        <span style={{
          marginLeft: "auto",
          fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--fg-3)",
          background: "var(--bg-elev-2)", padding: "2px 6px", borderRadius: 4,
          border: "1px solid var(--line-2)",
        }}>v0.14.2</span>
      </div>

      {/* Bankroll */}
      <div style={{ padding: "16px 20px", borderBottom: "1px solid var(--line-2)" }}>
        <Eyebrow>BANKROLL</Eyebrow>
        <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", marginTop: 4 }}>
          <Stat size="lg">$12,480</Stat>
          <span style={{
            fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--pos)",
          }}>+24.8u</span>
        </div>
      </div>

      {/* Nav */}
      <nav style={{ flex: 1, padding: 8, display: "flex", flexDirection: "column", gap: 2 }}>
        {items.map((it) => {
          const isActive = active === it.id;
          return (
            <button
              key={it.id}
              onClick={() => onNavigate(it.id)}
              style={{
                display: "flex", alignItems: "center", gap: 10,
                height: 36, padding: "0 12px",
                border: "none", background: isActive ? "var(--bg-elev-3)" : "transparent",
                color: isActive ? "var(--fg-1)" : "var(--fg-2)",
                fontFamily: "var(--font-sans)", fontSize: 13, fontWeight: 500,
                borderRadius: "var(--r-md)",
                cursor: "pointer", textAlign: "left",
                position: "relative", whiteSpace: "nowrap",
                transition: "all 120ms cubic-bezier(0.16, 1, 0.3, 1)",
              }}
              onMouseEnter={(e) => { if (!isActive) e.currentTarget.style.background = "var(--bg-elev-2)"; }}
              onMouseLeave={(e) => { if (!isActive) e.currentTarget.style.background = "transparent"; }}
            >
              {isActive && <span style={{
                position: "absolute", left: 0, top: 8, bottom: 8, width: 2,
                background: "var(--accent)", borderRadius: 2,
              }} />}
              <Icon name={it.icon} size={16} />
              <span>{it.label}</span>
              {it.count != null && (
                <span style={{
                  marginLeft: "auto",
                  fontFamily: "var(--font-mono)", fontSize: 11,
                  color: isActive ? "var(--accent)" : "var(--fg-3)",
                  background: isActive ? "var(--accent-soft)" : "var(--bg-elev-2)",
                  padding: "1px 6px", borderRadius: 4,
                  border: isActive ? "1px solid var(--accent-ring)" : "1px solid var(--line-1)",
                }}>{it.count}</span>
              )}
            </button>
          );
        })}
      </nav>

      {/* Footer */}
      <div style={{
        padding: 12, borderTop: "1px solid var(--line-2)",
        display: "flex", flexDirection: "column", gap: 4,
      }}>
        <button style={{
          display: "flex", alignItems: "center", gap: 10, height: 36, padding: "0 12px",
          border: "none", background: "transparent", color: "var(--fg-2)",
          fontFamily: "var(--font-sans)", fontSize: 13, borderRadius: "var(--r-md)",
          cursor: "pointer", textAlign: "left",
        }}>
          <Icon name="settings" size={16} /> Settings
        </button>
        <div style={{
          display: "flex", alignItems: "center", gap: 10, padding: "8px 12px",
          background: "var(--bg-elev-2)", border: "1px solid var(--line-2)",
          borderRadius: "var(--r-md)",
        }}>
          <div style={{
            width: 24, height: 24, borderRadius: "50%",
            background: "linear-gradient(135deg, #C6F24E, #3DDC97)",
            display: "flex", alignItems: "center", justifyContent: "center",
            fontFamily: "var(--font-mono)", fontSize: 11, fontWeight: 600,
            color: "var(--fg-on-accent)",
          }}>BR</div>
          <div style={{ display: "flex", flexDirection: "column", lineHeight: 1.2 }}>
            <span style={{ fontSize: 12, color: "var(--fg-1)" }}>Brett</span>
            <span style={{ fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--fg-3)" }}>solo · me</span>
          </div>
        </div>
      </div>
    </aside>
  );
}

Object.assign(window, { Sidebar });
