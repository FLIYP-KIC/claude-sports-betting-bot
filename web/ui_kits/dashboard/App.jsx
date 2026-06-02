// App — main shell. Renders immediately with mock data, then fetches live data
// from /api/data via useEffect and re-renders screens with real Supabase values.

function App() {
  const [screen, setScreen] = React.useState("overview");
  const [, forceUpdate] = React.useState(0);

  React.useEffect(() => {
    fetch('/api/data')
      .then(r => r.ok ? r.json() : null)
      .then(live => {
        if (!live) return;
        if (live.EQUITY_DATA)     window.EQUITY_DATA     = live.EQUITY_DATA;
        if (live.TONIGHT_PICKS)   window.TONIGHT_PICKS   = live.TONIGHT_PICKS;
        if (live.BET_LOG)         window.BET_LOG         = live.BET_LOG;
        if (live.SPORT_BREAKDOWN) window.SPORT_BREAKDOWN = live.SPORT_BREAKDOWN;
        if (live.FEATURES)        window.FEATURES        = live.FEATURES;
        if (live.TRAINING_RUNS)   window.TRAINING_RUNS   = live.TRAINING_RUNS;
        if (live.HISTORICAL)      window.HISTORICAL      = live.HISTORICAL;
        if (live.KPI)             window.KPI             = live.KPI;
        forceUpdate(n => n + 1);
      })
      .catch(() => {});
  }, []);

  const kpi = window.KPI || {};
  const titles = {
    overview: { title: "Overview",       subtitle: "personal dashboard · all sports" },
    picks:    { title: "Picks",          subtitle: `today · ${TONIGHT_PICKS.length} candidates` },
    log:      { title: "Bet log",        subtitle: `${kpi.total_bets ?? BET_LOG.length} bets · YTD` },
    model:    { title: "Model studio",   subtitle: "claude-opus-4-7 · live" },
    data:     { title: "Data explorer",  subtitle: `${HISTORICAL.length} historical results` },
  };

  const screens = {
    overview: <OverviewScreen onNav={setScreen} />,
    picks:    <PicksScreen />,
    log:      <LogScreen />,
    model:    <ModelScreen />,
    data:     <DataScreen />,
  };

  return (
    <div style={{ display: "flex", height: "100vh", background: "var(--bg-base)" }}>
      <Sidebar active={screen} onNavigate={setScreen} />
      <main style={{ flex: 1, display: "flex", flexDirection: "column", overflow: "hidden" }}>
        <Topbar title={titles[screen].title} subtitle={titles[screen].subtitle} />
        <div style={{ flex: 1, overflow: "auto" }}>
          {screens[screen]}
        </div>
      </main>
    </div>
  );
}

const root = ReactDOM.createRoot(document.getElementById("root"));
root.render(<App />);
