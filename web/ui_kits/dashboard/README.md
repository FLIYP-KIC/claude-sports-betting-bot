# FLIYP Dashboard UI kit

A click-through, high-fidelity recreation of the FLIYP dashboard. Five screens, all using the shared components and tokens.

## Screens
1. **Overview** — KPI tiles, 30-day equity curve, sport breakdown, recent picks + recent bets
2. **Picks** — tonight's model picks with confidence, edge, suggested stake; place / skip flow
3. **Bet log** — every bet logged, filterable
4. **Model studio** — feature importance, training runs, retrain control
5. **Data explorer** — historical games table

Open `index.html`.

## Components
- `Sidebar.jsx` — fixed left nav with brand, sections, account
- `Topbar.jsx` — page title, global search, account chip
- `StatTile.jsx` — KPI tile (label, big number, delta or sparkline)
- `EquityChart.jsx` — SVG line chart with grid + area fill
- `PickCard.jsx` — model recommendation card with confidence + suggested stake
- `BetLogTable.jsx` — bets table with sport monogram, status pill, ROI
- `FeatureImportance.jsx` — horizontal bar list of model features
- `DataTable.jsx` — historical games table
- `Pill.jsx`, `Button.jsx`, `Field.jsx` — primitives
- `Icon.jsx` — Lucide-style inline SVG icons (no CDN dependency at render time)

Components share scope via `Object.assign(window, …)` at the end of each file.

## Pixel notes
- Sidebar 240px, topbar 56px, content max-width 1440px.
- Chart series follow `--series-1..6`.
- Numbers are always Geist Mono with `tnum`. Don't put `font-family: var(--font-sans)` on a number.
