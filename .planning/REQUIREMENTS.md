# Requirements

## Phase 2 — Fix Daily Picks Execution

| ID | Requirement |
|----|------------|
| REQ-B-01 | Supabase `bets` table receives at least 1 row after a real (non-dry-run) picks run |
| REQ-B-02 | NBA sub-agent runs on days with NBA games (nba_api date filter bug fixed) |
| REQ-B-03 | A unified all-sports Trigger.dev task runs daily at a consistent time |
| REQ-B-04 | Telegram message confirms number of picks saved and total exposure |

## Phase 3 — Data Source Health

| ID | Requirement |
|----|------------|
| REQ-C-01 | Odds API credits not consumed more than once per sport per calendar day |
| REQ-C-02 | Optic Odds integrated for UFC/Tennis/Soccer when key is available |
| REQ-C-03 | Low-credits Telegram alert fires when Odds API credits drop below 100 |

## Phase 4 — Strategy + Model Tuning

| ID | Requirement |
|----|------------|
| REQ-D-01 | Calibration runs after 20+ graded NBA/MLB bets and values are reviewed before commit |
| REQ-D-02 | Dashboard Bet Log shows CLV column populated from Supabase `clv_points` field |
