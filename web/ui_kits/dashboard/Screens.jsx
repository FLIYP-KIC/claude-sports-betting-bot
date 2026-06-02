// Screens — one per top-level nav.

// ============================================================
// Overview
// ============================================================
function OverviewScreen({ onNav }) {
  const kpi = window.KPI || {};
  const roi     = kpi.roi     ?? 0;
  const netPl   = kpi.net_pl  ?? 0;
  const winRate = kpi.win_rate ?? 0;
  const totalBets = kpi.total_bets ?? 0;
  const bankroll  = kpi.bankroll  ?? (kpi.starting_bankroll ?? 500);
  const roiSign  = roi  >= 0 ? "+" : "";
  const plSign   = netPl >= 0 ? "+" : "";

  return (
    <div style={screenStyle}>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 16 }}>
        <StatTile label="YTD ROI"    value={`${roiSign}${roi.toFixed(1)}%`}   tone={roi >= 0 ? "pos" : "neg"} sub={`${totalBets} bets · YTD`} />
        <StatTile label="NET P&L"    value={`${plSign}$${Math.abs(netPl).toFixed(0)}`} tone={netPl >= 0 ? "pos" : "neg"} sub={`bankroll $${bankroll.toFixed(0)}`} />
        <StatTile label="WIN RATE"   value={`${winRate.toFixed(1)}%`}          sub="all graded bets" />
        <StatTile label="PICKS TODAY" value={String(TONIGHT_PICKS.length)}     sub="model recommendations" />
      </div>

      <Card padding={24} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <div style={{ display: "flex", alignItems: "flex-end", justifyContent: "space-between" }}>
          <div>
            <Eyebrow>CUMULATIVE P&L · ALL TIME</Eyebrow>
            <div style={{ display: "flex", alignItems: "baseline", gap: 12, marginTop: 4 }}>
              <Stat size="xl" tone={netPl >= 0 ? "pos" : "neg"}>{plSign}${Math.abs(netPl).toFixed(2)}</Stat>
              <span style={{ fontFamily: "var(--font-mono)", fontSize: 14, color: roi >= 0 ? "var(--pos)" : "var(--neg)" }}>{roiSign}{roi.toFixed(1)}% ROI</span>
            </div>
          </div>
          <div style={{ display: "flex", gap: 6 }}>
            {["7D", "30D", "90D", "YTD", "ALL"].map((p, i) => (
              <button key={i} style={{
                height: 28, padding: "0 10px", borderRadius: "var(--r-md)",
                background: p === "30D" ? "var(--bg-elev-3)" : "transparent",
                border: `1px solid ${p === "30D" ? "var(--line-3)" : "var(--line-1)"}`,
                color: p === "30D" ? "var(--fg-1)" : "var(--fg-3)",
                fontFamily: "var(--font-mono)", fontSize: 11, cursor: "pointer",
              }}>{p}</button>
            ))}
          </div>
        </div>
        <EquityChart data={EQUITY_DATA} height={220} />
      </Card>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
        <Card padding={24}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
            <h3>By sport · YTD</h3>
            <button onClick={() => onNav("data")} style={linkStyle}>
              Explore data <Icon name="arrowRight" size={12} />
            </button>
          </div>
          <SportBreakdown rows={SPORT_BREAKDOWN} />
        </Card>

        <Card padding={24}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
            <h3>Tonight · top picks</h3>
            <button onClick={() => onNav("picks")} style={linkStyle}>
              See all 8 <Icon name="arrowRight" size={12} />
            </button>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {TONIGHT_PICKS.slice(0, 3).map((p, i) => (
              <MiniPick key={i} pick={p} />
            ))}
          </div>
        </Card>
      </div>

      <Card padding={0}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "20px 24px 14px" }}>
          <h3>Recent bets</h3>
          <button onClick={() => onNav("log")} style={linkStyle}>
            Open log <Icon name="arrowRight" size={12} />
          </button>
        </div>
        <BetLogTable bets={BET_LOG.slice(0, 5)} compact />
      </Card>
    </div>
  );
}

function SportBreakdown({ rows }) {
  const maxRoi = Math.max(...rows.map(r => Math.abs(r.roi)));
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      {rows.map((r, i) => (
        <div key={i} style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <Sport code={r.sport} />
          <span style={{ width: 56, fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>
            n={r.n}
          </span>
          <div style={{ flex: 1, height: 6, background: "var(--bg-elev-2)", borderRadius: 3, position: "relative" }}>
            <div style={{
              position: "absolute", top: 0, bottom: 0,
              left: r.roi >= 0 ? "50%" : `${50 - (Math.abs(r.roi) / maxRoi) * 50}%`,
              width: `${(Math.abs(r.roi) / maxRoi) * 50}%`,
              background: r.roi >= 0 ? "var(--pos)" : "var(--neg)",
              borderRadius: 3,
            }} />
            <div style={{
              position: "absolute", left: "50%", top: -2, bottom: -2, width: 1,
              background: "var(--line-3)",
            }} />
          </div>
          <span style={{
            width: 64, textAlign: "right", fontFamily: "var(--font-mono)", fontSize: 12,
            color: r.roi >= 0 ? "var(--pos)" : "var(--neg)",
          }}>
            {r.roi >= 0 ? "+" : ""}{r.roi.toFixed(1)}%
          </span>
          <span style={{ width: 56, textAlign: "right", fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>
            {r.units >= 0 ? "+" : ""}{r.units.toFixed(1)}u
          </span>
        </div>
      ))}
    </div>
  );
}

function MiniPick({ pick }) {
  return (
    <div style={{
      display: "flex", alignItems: "center", gap: 12, padding: "10px 12px",
      background: "var(--bg-elev-2)", borderRadius: "var(--r-md)",
      border: pick.bigEdge ? "1px solid var(--accent-ring)" : "1px solid var(--line-1)",
    }}>
      <Sport code={pick.sport} size="sm" />
      <div style={{ flex: 1, display: "flex", flexDirection: "column", lineHeight: 1.3 }}>
        <span style={{ color: "var(--fg-1)", fontSize: 13 }}>{pick.line}</span>
        <span style={{ color: "var(--fg-3)", fontFamily: "var(--font-mono)", fontSize: 10 }}>{pick.time} · {pick.odds}</span>
      </div>
      <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", lineHeight: 1.2 }}>
        <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--accent)" }}>+{pick.edge}% edge</span>
        <span style={{ fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--fg-3)" }}>{pick.stake}u</span>
      </div>
    </div>
  );
}

// ============================================================
// Picks
// ============================================================
function PicksScreen() {
  const [placed, setPlaced] = React.useState({});
  const [filter, setFilter] = React.useState("all");
  const sports = ["all", "NBA", "NFL", "NHL", "MLB", "EPL"];
  const filtered = filter === "all" ? TONIGHT_PICKS : TONIGHT_PICKS.filter(p => p.sport === filter);
  const remaining = filtered.filter(p => !placed[p.line]).length;

  return (
    <div style={screenStyle}>
      <Card padding={20} style={{ display: "flex", alignItems: "center", gap: 16 }}>
        <div style={{ display: "flex", flexDirection: "column", lineHeight: 1.3 }}>
          <Eyebrow>SLATE · {new Date().toLocaleDateString("en-US", { month: "short", day: "numeric" }).toUpperCase()}</Eyebrow>
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 14, color: "var(--fg-1)" }}>
            {remaining} of {filtered.length} picks remaining
          </span>
        </div>
        <div style={{ flex: 1, display: "flex", gap: 4 }}>
          {sports.map((s, i) => (
            <button key={i} onClick={() => setFilter(s)} style={{
              height: 28, padding: "0 10px", borderRadius: "var(--r-md)",
              background: filter === s ? "var(--bg-elev-3)" : "transparent",
              border: `1px solid ${filter === s ? "var(--line-3)" : "var(--line-1)"}`,
              color: filter === s ? "var(--fg-1)" : "var(--fg-3)",
              fontFamily: "var(--font-mono)", fontSize: 11, cursor: "pointer",
            }}>{s}</button>
          ))}
        </div>
        <Button variant="secondary" size="sm" iconLeft={<Icon name="filter" size={13} />}>Filters</Button>
        <Button variant="secondary" size="sm" iconLeft={<Icon name="refresh" size={13} />}>Sync lines</Button>
      </Card>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(2, 1fr)", gap: 16 }}>
        {filtered.map((p, i) => (
          <PickCard
            key={i} pick={p}
            placed={placed[p.line]}
            onPlace={() => setPlaced({ ...placed, [p.line]: true })}
            onSkip={() => setPlaced({ ...placed, [p.line]: "skipped" })}
          />
        ))}
      </div>
    </div>
  );
}

// ============================================================
// Bet log
// ============================================================
function LogScreen() {
  const kpi = window.KPI || {};
  const openBets = kpi.open_bets ?? 0;
  const todayPl  = kpi.today_pl  ?? 0;
  const todaySign = todayPl >= 0 ? "+" : "";
  const totalBets = kpi.total_bets ?? 0;

  return (
    <div style={screenStyle}>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 16 }}>
        <StatTile label="OPEN"       value={String(openBets)} sub="pending · in-play" />
        <StatTile label="TODAY"      value={`${todaySign}$${Math.abs(todayPl).toFixed(2)}`} tone={todayPl >= 0 ? "pos" : "neg"} sub="settled today" />
        <StatTile label="TOTAL BETS" value={String(totalBets)} sub="all time" />
        <StatTile label="WIN RATE"   value={`${(kpi.win_rate ?? 0).toFixed(1)}%`} sub="all graded" />
      </div>

      <Card padding={0}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "16px 20px" }}>
          <Eyebrow>BET LOG · {BET_LOG.length} bets</Eyebrow>
          <div style={{ flex: 1 }} />
          <Button variant="ghost" size="sm" iconLeft={<Icon name="filter" size={13} />}>Filter</Button>
          <Button variant="ghost" size="sm" iconLeft={<Icon name="download" size={13} />}>Export CSV</Button>
          <Button variant="primary" size="sm" iconLeft={<Icon name="plus" size={13} />}>Log manual bet</Button>
        </div>
        <BetLogTable bets={BET_LOG} />
      </Card>
    </div>
  );
}

// ============================================================
// Model studio
// ============================================================
function ModelScreen() {
  return (
    <div style={screenStyle}>
      <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr", gap: 16, alignItems: "stretch" }}>
        <Card padding={24}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 16, gap: 16 }}>
            <div style={{ flex: 1, minWidth: 0 }}>
              <Eyebrow>LIVE MODEL</Eyebrow>
              <div style={{ display: "flex", alignItems: "center", gap: 10, marginTop: 4, flexWrap: "wrap" }}>
                <h2 style={{ fontFamily: "var(--font-mono)", whiteSpace: "nowrap" }}>FLIYP · claude-opus-4-7</h2>
                <Pill tone="accent" dot style={{ flexShrink: 0, whiteSpace: "nowrap" }}>live</Pill>
              </div>
              <p style={{ color: "var(--fg-3)", fontSize: 13, marginTop: 6 }}>
                Opus orchestrator + Haiku per-sport agents · 25% fractional Kelly · {(window.KPI || {}).total_bets ?? 0} bets placed since inception.
              </p>
            </div>
            <Button variant="primary" iconLeft={<Icon name="play" size={14} />} style={{ flexShrink: 0 }}>Retrain</Button>
          </div>
          <h4 style={{ marginBottom: 12 }}>Top features</h4>
          <FeatureImportance features={FEATURES} />
        </Card>

        <Card padding={24}>
          <h3 style={{ marginBottom: 14 }}>Training runs</h3>
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {TRAINING_RUNS.map((r, i) => <TrainingRun key={i} run={r} latest={r.latest} />)}
          </div>
        </Card>
      </div>

      {(() => {
        const kpi = window.KPI || {};
        const roi = kpi.roi ?? 0;
        const wr  = kpi.win_rate ?? 0;
        return (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 16 }}>
            <StatTile label="WIN RATE"  value={`${wr.toFixed(1)}%`}                          sub="all graded bets" />
            <StatTile label="ROI"       value={`${roi >= 0 ? "+" : ""}${roi.toFixed(1)}%`}  tone={roi >= 0 ? "pos" : "neg"} sub="since inception" />
            <StatTile label="CLV · L30D" value="+0.0" tone="pos" sub="vs closing line" />
          </div>
        );
      })()}
    </div>
  );
}

// ============================================================
// Data explorer
// ============================================================
function DataScreen() {
  return (
    <div style={screenStyle}>
      <Card padding={20} style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <Eyebrow>TRAINING CORPUS</Eyebrow>
        <span style={{ fontFamily: "var(--font-mono)", fontSize: 14, color: "var(--fg-1)" }}>12,480 games · 5 leagues · 2018–2026</span>
        <div style={{ flex: 1 }} />
        <TextInput placeholder="Filter games, teams, players…" style={{ width: 280 }} />
        <Button variant="secondary" size="md" iconLeft={<Icon name="filter" size={14} />}>Filters</Button>
        <Button variant="secondary" size="md" iconLeft={<Icon name="download" size={14} />}>Export</Button>
      </Card>

      <DataTable games={HISTORICAL} />
    </div>
  );
}

// ============================================================
// Shared
// ============================================================
const screenStyle = {
  display: "flex", flexDirection: "column", gap: 16,
  padding: 24, maxWidth: 1440, margin: "0 auto", width: "100%",
};

const linkStyle = {
  background: "transparent", border: "none",
  color: "var(--fg-3)", fontFamily: "var(--font-mono)", fontSize: 11,
  cursor: "pointer", display: "inline-flex", alignItems: "center", gap: 4,
};

Object.assign(window, { OverviewScreen, PicksScreen, LogScreen, ModelScreen, DataScreen });
