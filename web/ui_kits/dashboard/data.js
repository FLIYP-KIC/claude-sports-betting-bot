// Mock data for the dashboard prototype.

const EQUITY_DATA = (() => {
  // 30 days, mostly upward random walk
  const days = 30;
  let v = 0;
  const out = [];
  const deltas = [0.4,-0.2,0.8,1.1,-0.5,0.2,1.4,-0.3,0.6,0.9,-0.8,1.5,0.3,-0.4,1.2,0.5,-0.6,1.8,0.7,-0.2,0.9,1.6,-1.1,2.0,0.8,1.4,-0.5,2.2,0.6,2.4];
  for (let i = 0; i < days; i++) {
    v += deltas[i];
    const d = new Date(2026, 3, 14 + i);
    out.push({ v: parseFloat(v.toFixed(2)), label: `${d.getMonth() + 1}/${d.getDate()}` });
  }
  return out;
})();

const TONIGHT_PICKS = [
  {
    sport: "NBA", line: "Lakers -3.5", match: "LAL vs PHX · tip 19:30 ET",
    time: "19:30", confidence: 71.4, edge: 8.2, odds: "-110", stake: 2.0, bigEdge: true,
  },
  {
    sport: "NBA", line: "Heat / Magic — OVER 218.5", match: "MIA @ ORL · tip 19:00 ET",
    time: "19:00", confidence: 66.8, edge: 5.1, odds: "+105", stake: 1.4, bigEdge: false,
  },
  {
    sport: "NHL", line: "Oilers ML", match: "EDM @ COL · puck 21:30 ET",
    time: "21:30", confidence: 62.1, edge: 3.8, odds: "+135", stake: 1.0, bigEdge: false,
  },
  {
    sport: "NBA", line: "Celtics -7.5", match: "BOS vs WAS · tip 19:30 ET",
    time: "19:30", confidence: 64.5, edge: 4.4, odds: "-115", stake: 1.2, bigEdge: false,
  },
  {
    sport: "NFL", line: "Cowboys ML", match: "DAL @ NYG · kick 20:15 ET",
    time: "20:15", confidence: 68.9, edge: 6.1, odds: "-145", stake: 1.6, bigEdge: false,
  },
  {
    sport: "EPL", line: "Arsenal -1.5 AH", match: "ARS vs BHA · 15:00 GMT",
    time: "10:00", confidence: 59.3, edge: 2.7, odds: "+108", stake: 0.8, bigEdge: false,
  },
  {
    sport: "NBA", line: "Wembanyama OVER 24.5 pts", match: "SAS @ HOU · prop",
    time: "20:00", confidence: 73.2, edge: 9.1, odds: "-110", stake: 2.2, bigEdge: true,
  },
  {
    sport: "MLB", line: "Dodgers F5 -0.5", match: "LAD @ SD · first 5",
    time: "22:10", confidence: 61.7, edge: 3.2, odds: "-118", stake: 0.9, bigEdge: false,
  },
];

const BET_LOG = [
  { date: "May 13", time: "today",   sport: "NBA", line: "LAL -3.5",            match: "LAL vs PHX",       odds: "-110", stake: 1.0,  status: "pending", pl: null  },
  { date: "May 13", time: "today",   sport: "NFL", line: "KC ML",                match: "KC @ BUF",         odds: "+135", stake: 1.5,  status: "in-play", pl: null  },
  { date: "May 12", time: "11:42pm", sport: "NBA", line: "MIN +6.5",             match: "MIN @ DEN",        odds: "-108", stake: 1.2,  status: "won",     pl:  1.11 },
  { date: "May 12", time: "10:18pm", sport: "NHL", line: "EDM OVER 6.5",         match: "EDM vs DAL",       odds: "+105", stake: 0.5,  status: "lost",    pl: -0.50 },
  { date: "May 12", time: "08:00pm", sport: "NBA", line: "Tatum OVER 28.5 pts",  match: "BOS @ NYK · prop", odds: "-115", stake: 1.4,  status: "won",     pl:  1.22 },
  { date: "May 11", time: "09:30pm", sport: "MLB", line: "NYY ML",               match: "NYY @ TB",         odds: "-140", stake: 1.0,  status: "won",     pl:  0.71 },
  { date: "May 11", time: "08:10pm", sport: "EPL", line: "Liverpool -1.0 AH",    match: "LIV vs FUL",       odds: "-105", stake: 0.8,  status: "push",    pl:  0.00 },
  { date: "May 11", time: "07:30pm", sport: "NBA", line: "OKC -5.5",             match: "OKC @ MEM",        odds: "-110", stake: 1.0,  status: "lost",    pl: -1.00 },
  { date: "May 10", time: "10:55pm", sport: "NHL", line: "FLA ML",               match: "FLA @ TOR",        odds: "+118", stake: 0.6,  status: "won",     pl:  0.71 },
  { date: "May 10", time: "08:00pm", sport: "NBA", line: "Heat UNDER 215.5",     match: "MIA @ ORL",        odds: "-110", stake: 1.0,  status: "won",     pl:  0.91 },
];

const SPORT_BREAKDOWN = [
  { sport: "NBA", n: 142, roi: 18.4, units: 12.8, tone: "pos" },
  { sport: "NFL", n: 47,  roi: 22.1, units: 6.4,  tone: "pos" },
  { sport: "MLB", n: 64,  roi: 8.2,  units: 3.1,  tone: "pos" },
  { sport: "NHL", n: 38,  roi: -2.4, units: -0.8, tone: "neg" },
  { sport: "EPL", n: 21,  roi: 14.6, units: 2.4,  tone: "pos" },
];

const FEATURES = [
  { name: "rest_diff",      group: "schedule",    weight: 0.184, delta:  0.012 },
  { name: "off_eff_l10",    group: "team form",   weight: 0.172, delta:  0.008 },
  { name: "pace_z",         group: "team form",   weight: 0.148, delta: -0.004 },
  { name: "line_movement",  group: "market",      weight: 0.131, delta:  0.022 },
  { name: "starter_minutes",group: "lineups",     weight: 0.118, delta:  0.001 },
  { name: "elo_diff",       group: "team form",   weight: 0.094, delta: -0.006 },
  { name: "travel_miles",   group: "schedule",    weight: 0.063, delta:  0.003 },
  { name: "ref_total_avg",  group: "officiating", weight: 0.051, delta:  0.000 },
];

const TRAINING_RUNS = [
  { version: "v0.14.2", date: "2026-05-13 09:14", acc: 64.2, roi: 14.2, ll: 0.612, n: 12480, latest: true },
  { version: "v0.14.1", date: "2026-05-10 22:01", acc: 63.8, roi: 13.4, ll: 0.618, n: 12321 },
  { version: "v0.14.0", date: "2026-05-04 18:42", acc: 62.9, roi: 11.8, ll: 0.624, n: 12104 },
  { version: "v0.13.6", date: "2026-04-28 11:30", acc: 62.1, roi: 10.9, ll: 0.631, n: 11862 },
];

const HISTORICAL = [
  { date: "2026-05-12", sport: "NBA", match: "MIN +6.5 @ DEN",     open: "+7.0",  close: "+6.5",  result: "MIN +9", conf: 68, hit: true  },
  { date: "2026-05-12", sport: "NBA", match: "BOS @ NYK · O 216",  open: "215.5", close: "216.0", result: "224",    conf: 71, hit: true  },
  { date: "2026-05-12", sport: "NHL", match: "EDM vs DAL · O 6.5", open: "6.0",   close: "6.5",   result: "5",      conf: 58, hit: false },
  { date: "2026-05-11", sport: "MLB", match: "NYY ML @ TB",        open: "-130",  close: "-140",  result: "W 7-2",  conf: 65, hit: true  },
  { date: "2026-05-11", sport: "EPL", match: "LIV -1.0 AH vs FUL", open: "-115",  close: "-105",  result: "2-1",    conf: 54, hit: null  },
  { date: "2026-05-11", sport: "NBA", match: "OKC -5.5 @ MEM",     open: "-6.0",  close: "-5.5",  result: "OKC +3", conf: 61, hit: false },
  { date: "2026-05-10", sport: "NHL", match: "FLA ML @ TOR",       open: "+125",  close: "+118",  result: "W 4-2",  conf: 56, hit: true  },
  { date: "2026-05-10", sport: "NBA", match: "MIA @ ORL · U 215.5",open: "216.5", close: "215.5", result: "211",    conf: 64, hit: true  },
];

Object.assign(window, {
  EQUITY_DATA, TONIGHT_PICKS, BET_LOG, SPORT_BREAKDOWN, FEATURES, TRAINING_RUNS, HISTORICAL
});
