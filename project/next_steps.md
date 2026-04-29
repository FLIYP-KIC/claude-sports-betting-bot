# Next Steps

Exact actions in priority order. Each step is self-contained — a new agent can pick this up and execute immediately.

---

## Step 1 — Add ANTHROPIC_API_KEY (5 minutes)

1. Go to console.anthropic.com → API Keys → Create Key
2. Open `.env` in the project root
3. Paste key on the line: `ANTHROPIC_API_KEY=sk-ant-...`
4. Save the file

**Verification:**
```bash
source .venv/bin/activate
python -c "from config import ANTHROPIC_API_KEY; print('Key set:', bool(ANTHROPIC_API_KEY))"
```

---

## Step 2 — Run First Dry Run (10 minutes)

After Step 1 is complete:

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot"
source .venv/bin/activate
python run_daily.py --dry-run
```

**What to expect:**
- NBA and MLB data fetches (may take 30–60s due to nba_api rate limiting)
- Claude sub-agents analyze each sport and return candidate picks
- Orchestrator selects 1–4 final picks with EV, odds, dollar amounts, and reasoning
- Picks are printed to terminal but NOT saved to the database

**If NBA data is slow:** `nba_api` calls stats.nba.com which can be slow. This is normal — the pipeline will still complete.

**If no picks are returned:** This is also valid — if no games meet the 4% EV minimum today, the bot correctly outputs "NO QUALIFYING PICKS TODAY."

---

## Step 3 — Run First Live Pick (2 minutes)

After verifying the dry run output looks reasonable:

```bash
python run_daily.py
```

This saves picks to `data/bets.db` and auto-generates `data/betting_tracker_YYYY-MM-DD.xlsx`.

---

## Step 4 — Open the Dashboard (2 minutes)

```bash
bash start_dashboard.sh
```

Browser opens at http://localhost:8501. You'll see:
- **Performance tab**: Bankroll chart (flat at $500 until first graded bet)
- **All Bets tab**: Today's picks listed as "PENDING"
- **Grade Bets tab**: Where you manually enter results after games finish

---

## Step 5 — Grade Yesterday's Bets (Daily, 5 minutes)

After games complete, open the dashboard and go to **Grade Bets**:
1. Expand each pending bet
2. Select "won", "lost", "push", or "void"
3. Optionally add the actual result (e.g., "Lakers won 112-108")
4. Click **Save Grade**

The bankroll chart and ROI metrics update immediately.

---

## Step 6 — Get Optic Odds API Key (unlocks UFC + Tennis + Soccer)

1. Go to opticodds.com → contact sales for a trial/subscription
2. When you get your key, add it to `.env`: `OPTIC_ODDS_API_KEY=your_key_here`
3. **Also ask them for the MCP Integration Guide** — this adds Optic Odds as a native Claude MCP server so you can query live odds inside any Claude conversation

After adding the key, the next `run_daily.py` run will automatically include UFC, Tennis, and Soccer picks.

---

## Step 7 — Start the Daily Scheduler (permanent automation)

Once you're satisfied with the pick quality, start the scheduler to run automatically every morning:

```bash
source .venv/bin/activate
python scheduler/cron_runner.py
```

Keep this running in a terminal window (or use `nohup` / a process manager to keep it alive in the background):

```bash
nohup python scheduler/cron_runner.py > logs/scheduler.log 2>&1 &
```

The scheduler fires `run_daily.py` at exactly 8:00 AM ET every day.

---

## Step 8 — Wire Slack Notifications (optional)

`SLACK_WEBHOOK_URL` is already in `.env` and `config.py`. To enable pick alerts in Slack:

1. Create a Slack Incoming Webhook at api.slack.com/apps
2. Paste the URL in `.env`: `SLACK_WEBHOOK_URL=https://hooks.slack.com/...`
3. In `run_daily.py`, add after `save_picks()`:

```python
if SLACK_WEBHOOK_URL and final_picks:
    import requests
    lines = [f"*Today's Picks — {date.today()}*"]
    for p in final_picks:
        lines.append(f"• [{p['sport'].upper()}] {p['selection']} @ {p['american_odds']} — ${p['recommended_dollars']:.2f} — EV: {float(p['ev']):.1%}")
    requests.post(SLACK_WEBHOOK_URL, json={"text": "\n".join(lines)})
```

---

## Step 9 — Auto-Grade Results (future enhancement)

Currently results must be manually graded. To automate this, add a `grade_settled_bets()` function to `run_daily.py` that:

1. Fetches yesterday's final scores from ESPN hidden API (`data_pipeline/espn.py:get_schedule()` with `status=Final`)
2. Matches them against pending bets in the tracker
3. Calls `database.update_bet_result()` automatically

This is a 1–2 hour build. The ESPN schedule endpoint already exists in the codebase.
