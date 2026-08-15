# Production-Grade Multi-Sport Sports Prediction Platform

## Executive summary

A sports-prediction model is best understood as a system that maps information available **before a bet or event** into a probability distribution over outcomes, scores, player stats, or tournament finishes. In production, the strongest systems do not rely on one model family alone. They combine **latent-strength models** such as Elo, Glicko, Bradley-Terry, Poisson, or dynamic Bayesian models; **tabular machine learning** such as gradient boosting; **simulation engines** that convert component forecasts into prices for spreads, totals, props, and futures; and **market models** that ingest bookmaker odds as both benchmark and feature. The consensus of the forecasting and sports-betting literature is that accuracy alone is not enough: for decision systems tied to wagering, **probability calibration, leakage-free evaluation, and realistic backtesting** are often more important than raw classification accuracy. citeturn8view1turn8view2turn31academia1turn34view0turn49academia0

For your stated goal, the most defensible architecture is a **hub-and-spoke platform**: one main orchestrator agent that owns shared standards, data contracts, experiment policy, deployment, and evaluation; plus **sport-specific subagents** that own feature engineering, model selection, simulations, and market mappings for each sport. That pattern fits both the structure of sports data and the way the current coding agents are documented: Anthropic positions Claude Fable 5 for long-running, multi-stage autonomous work, sub-agent delegation, self-testing, and vision-based output checking, while OpenAI positions Codex as a multi-agent coding environment with worktrees, cloud environments, parallel execution, testing, and review-centric workflows. citeturn47view0turn47view1turn45view1

If the objective is to build a platform that can eventually cover all major sports and betting markets, the right starting point is **not** “all sports at once.” The right starting point is a narrow MVP with one or two sports and one or two pregame markets, built on a shared probability and pricing core. The cleanest initial wedge is usually **MLB moneyline plus totals** or **NBA moneyline plus spreads**, because the labeling is clean, the markets are liquid, pregame data is plentiful, and calibration can be measured daily over long seasons. Soccer and tennis are also excellent for early research because strong classical baselines exist; UFC, golf, and esports are more data-fragile and should usually come after the core platform is stable. citeturn13view0turn37view0turn41view0turn41view1turn17view0turn47view1

The recommended build philosophy is therefore:

| Priority | Recommendation | Why it matters |
|---|---|---|
| Highest | Standardize on **probability-first outputs** | Every betting market can be priced from a coherent probability layer. Calibration becomes measurable. citeturn4view2turn4view3turn31academia1 |
| Highest | Use **walk-forward / time-aware validation only** | Ordinary random CV leaks future information and inflates results on sports time series. citeturn34view0turn34view2 |
| Highest | Treat **market odds as a benchmark and optional feature**, not as the sole answer | Markets are strong summaries, but hybrid systems can still add signal. citeturn14view2turn25view0turn31academia0 |
| High | Start with **hybrid models** rather than pure deep learning | In most tabular sports problems, structured priors plus GBMs usually reach a strong baseline faster. citeturn6view0turn6view1turn29view1 |
| High | Separate **prediction quality** from **betting quality** | A model can be accurate but unprofitable, or profitable in backtest but badly calibrated. citeturn31academia1turn49academia1 |
| High | Require **agent-generated tests, human review, and least-privilege execution** | Current coding agents are powerful enough to move quickly; that raises the value of audits, tests, and controlled environments. citeturn45view1turn47view0turn48view0 |

## Foundations of sports prediction models

A prediction model in this context is not merely a classifier that says “Team A wins.” A production-grade sports model estimates one or more of the following:

- a probability of each discrete outcome, such as win/loss/draw;
- a distribution for a numeric outcome, such as total points, goals, or strikeouts;
- a latent strength state, such as team attack, team defense, lineup quality, or player form;
- a market price derived from those probabilities, such as a fair moneyline, spread, total, prop, or futures number;
- a decision rule, such as whether the model’s fair price exceeds the offered market price by enough to overcome vig, uncertainty, and bankroll policy. citeturn8view1turn8view2turn4view2turn4view3

That is why sports-prediction platforms are usually better designed as **two-layer systems**. The first layer estimates the world. The second layer prices the markets. For example, in soccer, a Poisson or Dixon-Coles-style model estimates expected goals for each side, then derives win/draw/loss probabilities and total-goal prices from the score distribution. In tennis, a serve-return model estimates point and game win rates, then simulates the match structure. In MLB, pitcher, lineup, bullpen, park, and weather features feed run-expectation models, which then map to moneyline and totals. citeturn10search0turn10search2turn37view0turn41view0turn41view1

At a formula level, the target should almost always be a **distribution**, not a point estimate. Key transformations are standard:

\[
p_{\text{implied}}=
\begin{cases}
\frac{|o|}{|o|+100}, & o<0 \\
\frac{100}{o+100}, & o>0
\end{cases}
\]

where \(o\) is American odds. For a two-way market with bookmaker implied probabilities \(q_1,q_2\), a simple no-vig estimate is:

\[
\tilde p_i = \frac{q_i}{q_1+q_2}
\]

Expected value on decimal odds \(d\) with model probability \(p\) is:

\[
EV = p(d-1) - (1-p)
\]

For a binary Kelly fraction with net odds \(b=d-1\):

\[
f^* = \frac{bp - (1-p)}{b}
\]

In practice, most production systems use **fractional Kelly** or tighter risk caps because full Kelly is highly variance-sensitive. The math is straightforward; the hard part is getting the probabilities calibrated and robust. citeturn4view3turn31academia3turn49search6

The most important conceptual distinction is between **prediction quality** and **betting quality**. Prediction quality asks whether your probabilities or numeric forecasts are statistically good. Betting quality asks whether those probabilities, after accounting for price, vig, uncertainty, and stake sizing, create positive economic value. The recent NBA betting study by Walsh and Joshi is especially relevant to your platform design: it found that **calibration-based model selection outperformed accuracy-based selection** for sports betting. citeturn31academia1turn49academia1

An illustrative metric view looks like this:

```mermaid
xychart-beta
    title "Illustrative calibration curve"
    x-axis ["0.1","0.3","0.5","0.7","0.9"]
    y-axis "Observed win rate" 0 --> 1
    line "Ideal" [0.1,0.3,0.5,0.7,0.9]
    line "Example model" [0.18,0.35,0.52,0.67,0.81]
```

If your 70% predictions win only 67% of the time, the model may still rank games well but price them badly. For a sports-prediction platform, that difference is decisive.

## Model families and where they fit

No single model class dominates every sport or every market. The most effective platforms maintain a **portfolio of model families**, each used where its assumptions match the sport.

### Model-class comparison

| Model class | What it estimates | Strengths | Weak points | Best-fit markets | Best-fit sports |
|---|---|---|---|---|---|
| Rating systems | Relative team/player strength | Fast, interpretable, handles sparse data well | Limited feature richness unless extended | Moneyline, match winner, some futures | NFL, college football, tennis, UFC, esports citeturn8view1turn8view2 |
| Statistical count/score models | Goals, runs, points, shot or event counts | Excellent when sport structure matches count processes | Can underfit rich lineup/context interactions | Moneyline, totals, exact scores, team totals | Soccer, NHL, MLB, lower-scoring sports citeturn10search0turn10search2 |
| Classical regression / GLMs | Win probs or continuous stats | Transparent, strong baselines, easy calibration | Misses nonlinear interactions | All pregame markets as baseline | Every sport citeturn29view1turn30view0 |
| Gradient-boosted trees | Nonlinear tabular signal | Usually the fastest path to strong performance on structured sports data | Can be poorly calibrated without post-processing | Moneyline, spread, totals, props | NFL, NBA, MLB, NHL, college sports, tennis citeturn6view0turn6view1 |
| Deep sequence / representation models | Temporal patterns, player interactions, tracking data | Best for very rich play-by-play or tracking inputs | Harder to debug, more data hungry | In-play, player props, possession models | NBA, NFL tracking, soccer tracking, esports citeturn22view0 |
| Bayesian hierarchical / state-space | Evolving latent skills with shrinkage | Strong uncertainty estimates, great for sparse entities | More complex to implement and tune | Moneyline, futures, player-season projections | Tennis, golf, UFC, college sports, cross-sport meta-layers citeturn29view1turn30view0 |
| Simulation / Monte Carlo | Market prices from component forecasts | Essential for props and futures correlation | Garbage in, garbage out | Props, same-game combos, season futures | All sports when market dependencies matter |
| Market-implied models | Fair probabilities from odds | Strong baseline, low latency | Can anchor too closely to the market | All listed markets | All sports with liquid books citeturn25view0turn25view3turn14view2 |
| Hybrid ensembles | Blend of prior, ML, and market | Usually strongest in production | More orchestration and monitoring | All major markets | All sports |

The classical lineage matters because it supplies stable priors. Bradley-Terry-style paired-comparison models, Elo, Glicko, and TrueSkill all solve versions of the same problem: infer latent skill from noisy competition outcomes. Glicko adds ratings uncertainty; TrueSkill generalizes neatly to team settings and multi-player environments. Those properties make rating systems especially useful for sparse-sample sports such as NFL, college football, tennis, UFC, and esports. citeturn8view1turn8view2

For low-scoring sports, Poisson-family models remain foundational. Maher-style and Dixon-Coles-style soccer models are durable because goals are relatively rare and informative score distributions can be built directly from attack and defense strengths. The same pattern extends, with sport-specific changes, to hockey and baseball runs/goals. citeturn10search0turn10search2

For broad multi-sport platform coverage, the practical default should be **GBM-first, Bayesian-second, simulation-always, market-aware hybridization**. XGBoost and LightGBM are still among the most efficient official tools for structured tabular problems, while Stan and PyMC are strong choices for hierarchical and dynamic priors. PyTorch becomes most valuable when you move into tracking, sequence, graph, or multimodal models. citeturn6view0turn6view1turn29view1turn30view0turn22view0

### Recommended model family by market

| Market | Primary modeling target | Best starter approach | Upgrade path |
|---|---|---|---|
| Moneyline | Win probability | Rating system + GBM hybrid | Add Bayesian dynamics and market features |
| Spread | Margin distribution | Regression / count model + simulation | Quantile models, possession-level simulation |
| Totals | Score total distribution | Poisson/negative binomial or pace-efficiency model | Correlated team-score simulation |
| Player props | Player stat distribution | Hierarchical regression with minutes/usage/opportunity | Event-level simulation, lineup-aware deep models |
| Futures | Season/postseason outcome distribution | Team-strength model + full-season simulation | Injury and transaction scenario simulation |
| In-play | State transition / hazard model | Possession/state model | Tracking-driven sequence or reinforcement models |

## Sport-specific design and data sources

The reason to use sport-specific subagents is simple: the data-generating process is different in every sport. A single global model can standardize infrastructure, but **sport logic must remain specialized**.

### Sport-by-sport recommendations

| Sport | Core modeling approach | High-value features | Best early markets | Special cautions |
|---|---|---|---|---|
| NFL | Dynamic team ratings + drive/play efficiency GBM | QB status, injuries, line strength, early-down EPA, pace, weather, rest | Moneyline, spread, totals | Small season sample; injury/news shocks dominate. NFL also has official Next Gen Stats tracking and advanced metrics. citeturn35search0turn27search7 |
| NBA | Team + lineup strength, possession-based features, player availability | Lineups, minutes, injury status, rest, travel, 3PA rate, rim and transition shares | Moneyline, spread, player props | Lineup news moves markets quickly; pregame cutoff discipline is critical. Official NBA stats and combine data are available on NBA.com. citeturn37view2turn38view0 |
| MLB | Pitcher/lineup/bullpen/park/weather model + run simulation | SP quality, bullpen freshness, handedness splits, park factors, weather, catcher framing | Moneyline, totals, pitcher props | Starting pitcher changes can invalidate prices; Statcast gives unusually rich public signal. citeturn37view0turn38view3 |
| NHL | Goal-rate model with goalie adjustment | Starting goalie, shot quality, rest, back-to-back, special teams, travel | Moneyline, puck line, totals | Low-scoring variance is high; goalie confirmation timing matters. Sportradar documents NHL coverage. citeturn14view2turn14view0 |
| College football | Team ratings with opponent-adjusted efficiency and recruiting priors | Returning production, recruiting, scheme continuity, QB changes, tempo | Moneyline, spread, totals | Roster churn and schedule imbalance are severe; official NCAA championship data licensing has betting-related restrictions, and NCAA has pushed sportsbooks away from risky bet types. citeturn14view2turn36news0turn39view0 |
| College basketball | Possession-efficiency model + roster continuity | Shot selection, turnover rate, offensive rebounds, 3P variance, travel | Moneyline, spread, totals | Home-court and travel matter; player-prop exposure carries reputational and integrity concerns in college sports. citeturn14view2turn36news0turn39view0 |
| Soccer | Poisson/Dixon-Coles + xG and lineup model | xG, possession territory, set pieces, rest, travel, squad rotation | 1X2, totals, BTTS, Asian handicap | Draw modeling matters; low scores favor explicit score-distribution models. StatsBomb open data is a strong research entry point. citeturn10search0turn13view0turn14view2 |
| Tennis | Surface-specific player-skill and serve/return model | Surface, hold/break rates, fatigue, travel, retirement risk | Match winner, sets, games, player props | Surface segmentation is mandatory; player-level hierarchical shrinkage works well. Official ATP and WTA stats hubs provide serve/return and ranking data. citeturn41view0turn41view1 |
| Golf | Strokes-gained decomposition + tournament simulation | Off-the-tee, approach, around-the-green, putting, course fit, weather | Outrights, top-10/20, H2H | Heavy-tail outcomes; full-field simulation is essential. PGA TOUR official stats are available publicly and ShotLink underpins many official products. citeturn44view0turn43search0 |
| UFC / MMA | Fighter latent-skill model + matchup style features | Age, reach, stance, striking/wrestling splits, layoff, damage history | Moneyline, method of victory, rounds | Sample sizes are tiny and judging variance is material; uncertainty intervals should be wide. citeturn14view1turn42search0 |
| Esports | Team and player skill graphs + patch-aware temporal features | Patch version, role, draft, map side, recent roster change, region strength | Match winner, maps, kills/objectives | Patch shocks create nonstationarity; manufacturer/game-level APIs matter. Riot offers official developer APIs, and recent research shows rating systems need individual-performance adjustments in esports. citeturn17view0turn16academia0 |

### Data requirements and source landscape

The source strategy should explicitly distinguish **free/open**, **official/public**, and **commercial/licensed** feeds.

| Tier | Source | Coverage / value | Notes |
|---|---|---|---|
| Free / open | StatsBomb Open Data | Soccer competitions, matches, events, lineups, selected 360 data | Excellent for model research and prototyping; clearly documented JSON structure. citeturn13view0 |
| Official / public | NBA Stats | Official NBA stats pages, player and team metrics, combine data | Good public surface for research; scraping stability should be assessed operationally. citeturn37view2turn38view0 |
| Official / public | Baseball Savant / Statcast | Pitch, batted-ball, fielding, running, park, expected-statistics surfaces | One of the richest public sports data ecosystems. citeturn37view0turn38view3 |
| Official / public | NCAA Statistics / Live box scores | Scoreboards, live box scores, rankings | Useful for college models, though betting-linked contracts and integrity restrictions must be tracked. citeturn39view0turn36news0 |
| Official / public | ATP Stats / WTA Stats | Serve, return, rankings, H2H, yearly player stats | Strong for tennis baselines and matchup features. citeturn41view0turn41view1 |
| Official / public | Riot Developer Portal | Match history, competitive game data for Riot titles | Strong option for esports. citeturn17view0 |
| Commercial | Sportradar | Broad multi-sport APIs, odds, props, futures, probabilities, widgets | Especially attractive for a multi-sport platform because of breadth and league coverage. citeturn13view1turn14view2 |
| Commercial | The Odds API | Multi-book pregame/live odds, historical odds, props support for selected markets | Good for benchmark/feature layers and odds archives. citeturn25view0turn25view3 |
| Commercial / official vendor ecosystems | Stats Perform / Opta and comparable league partners | Broad event and tracking depth in many sports | Valuable but licensing must be negotiated; public docs are less accessible than competitor docs in this research snapshot. |
| Official tour/league sites | PGA TOUR, ATP, WTA, league stats portals | Public stats and leaderboards | Good for baseline research, less ideal than official APIs for industrial ETL. citeturn44view0turn41view0turn41view1 |

### Feature-engineering framework

Across sports, your subagents should follow the same feature taxonomy:

| Feature family | Examples |
|---|---|
| Entity strength | Team ratings, player ratings, offense/defense splits, coach effects |
| Availability | Injuries, suspensions, lineups, probable starters, minutes expectations |
| Form and recency | Exponentially weighted rolling features, last-N game windows, fatigue |
| Context | Home/away, altitude, park, arena, weather, travel, rest days |
| Interaction | Handedness, matchup style, scheme fit, defender assignment, surface |
| Market | Open odds, current odds, bookmaker consensus, odds movement |
| Meta | Competition level, season phase, playoff pressure, motivation proxies |

The core rule is simple: **only include information that would have been available at prediction time**. For sports, leakage often enters through final injury designations, unofficial lineup timing, stat revisions, or opening/closing odds mismatches.

## Evaluation, backtesting, calibration, and an end-to-end example

A platform like this needs a formal scorecard. Statistical forecasting metrics and betting metrics should be tracked separately and then reviewed together.

### Evaluation metrics that matter

| Target type | Recommended metrics | Why |
|---|---|---|
| Binary/multiclass probabilities | Log loss, Brier score, calibration curve / ECE, AUC as secondary | Proper scoring rules reward honest probabilities; calibration is crucial for pricing. citeturn4view2turn4view3turn31academia1 |
| Numeric totals / margins / props | MAE, RMSE, pinball loss, coverage of prediction intervals | Different metrics emphasize different error shapes. citeturn4view3turn32search8 |
| Ranking use cases | NDCG / top-k hit rate / Spearman | Useful when selecting only best bets or top futures |
| Betting outcomes | ROI, yield, average edge, hit rate vs break-even, drawdown, Sharpe-like return/stability metrics | Needed to measure economic performance, not just predictive skill. citeturn31academia3turn49academia2 |
| Market tracking | CLV, line-move attribution, book-specific edge decay | Useful operationally, though not a substitute for full realized evaluation |
| Reliability | Drift rate, calibration drift, coverage drift | Required for production monitoring |

Key formulas:

\[
\text{LogLoss} = -\frac{1}{N}\sum_{i=1}^N \left[y_i\log p_i + (1-y_i)\log(1-p_i)\right]
\]

\[
\text{Brier} = \frac{1}{N}\sum_{i=1}^N (p_i-y_i)^2
\]

\[
\text{MAE} = \frac{1}{N}\sum_{i=1}^N |\hat y_i-y_i|
\qquad
\text{RMSE}=\sqrt{\frac{1}{N}\sum_{i=1}^N(\hat y_i-y_i)^2}
\]

\[
\text{ROI} = \frac{\text{net profit}}{\text{amount staked}}
\]

These formulas are basic, but the important design insight is this: **a platform should optimize models by market-specific objective**, not by one global metric. A spread model chosen by MAE may not produce the best betting decisions; a moneyline model with slightly worse AUC but better calibration may win. citeturn4view3turn31academia1turn49academia1

### Backtesting best practices

Time-aware validation is non-negotiable. Scikit-learn’s `TimeSeriesSplit` documentation is explicit that ordinary CV is inappropriate for time-ordered data because it trains on future data and evaluates on the past; it also emphasizes expanding training windows and equal time spacing if you want comparable fold metrics. citeturn34view0turn34view2

For sports markets, a robust backtest should include:

| Requirement | Practical rule |
|---|---|
| Walk-forward validation | Train on past seasons, validate on later contiguous windows |
| Embargo / gap | Leave a time gap when labels overlap with feature windows or markets move close to start time |
| Price timestamp discipline | Use the exact market snapshot you would have had at decision time |
| Lineup / injury freeze | Lock prediction inputs at a declared cutoff, such as 60 or 30 minutes pregame |
| Book realism | Apply real vig, stale-line rules, max limits, and missing-market cases |
| Missing-data realism | Never fill from future records or postgame corrected feeds |
| Reproducibility | Persist full datasets, feature manifests, odds snapshots, and code commit hashes |

That rigor is not academic nitpicking. The recent tennis sportsbook correction study showed how a single outlier price and data-cleaning issues could materially change profitability conclusions, and that apparent inefficiencies may disappear in later periods. Replication and cleaned datasets are therefore part of model governance, not merely research hygiene. citeturn49academia0

### Calibration workflow

Calibration should be an explicit stage in every binary or multiclass market model:

1. Train the base model on the training fold.
2. Predict probabilities on a validation fold.
3. Fit a calibrator on those validation predictions.
4. Score on a later holdout only.

In tabular sports models, **Platt scaling** and **isotonic regression** are the usual starting points. Scikit-learn’s calibration module documents calibration curves and the Brier score, and the sports-betting evidence indicates that calibration can be more valuable than pure accuracy for downstream profitability. citeturn4view2turn4view3turn31academia1turn49academia1

### Example end-to-end model

For illustration, here is an **MLB moneyline** pipeline, chosen because it is realistic for an MVP and has rich public feature support via Statcast.

#### Target

Predict home-team win probability \(P(\text{home win})\) at a fixed pregame cutoff, such as 90 minutes before first pitch.

#### Inputs

Use a small but production-friendly feature set:

- starting pitcher rolling metrics, handedness, pitch arsenal quality;
- projected lineup strength by handedness;
- bullpen freshness and last-3-day usage;
- park factors and weather;
- catcher framing / battery interaction if available;
- market open and consensus odds as optional features or benchmarks;
- injury / rest and travel context. citeturn37view0turn38view3turn25view0

#### Model stack

| Layer | Choice |
|---|---|
| Baseline | Logistic regression with team/pitcher features |
| Strong tabular model | LightGBM or XGBoost classifier |
| Optional prior layer | Bayesian pitcher/team strength prior |
| Calibration | Isotonic on walk-forward validation fold |
| Decision layer | EV filter plus fractional Kelly |

#### Python sketch

```python
from __future__ import annotations

import math
from dataclasses import dataclass

def american_to_prob(odds: int) -> float:
    if odds == 0:
        raise ValueError("Odds cannot be zero.")
    if odds < 0:
        return abs(odds) / (abs(odds) + 100.0)
    return 100.0 / (odds + 100.0)

def no_vig_two_way(prob_a: float, prob_b: float) -> tuple[float, float]:
    total = prob_a + prob_b
    if total <= 0:
        raise ValueError("Total implied probability must be > 0.")
    return prob_a / total, prob_b / total

def expected_value_decimal(model_p: float, decimal_odds: float) -> float:
    if not 0 <= model_p <= 1:
        raise ValueError("Probability out of range.")
    if decimal_odds <= 1:
        raise ValueError("Decimal odds must be > 1.")
    return model_p * (decimal_odds - 1.0) - (1.0 - model_p)

def kelly_fraction(model_p: float, decimal_odds: float, fraction: float = 0.25) -> float:
    b = decimal_odds - 1.0
    q = 1.0 - model_p
    raw = (b * model_p - q) / b
    return max(0.0, raw) * fraction
```

```python
def test_odds_math() -> None:
    # -110 should imply ~52.38%
    assert abs(american_to_prob(-110) - 0.5238) < 1e-3

    # +150 should imply 40%
    assert abs(american_to_prob(150) - 0.4) < 1e-9

    a, b = no_vig_two_way(0.5238, 0.5238)
    assert abs(a - 0.5) < 1e-3 and abs(b - 0.5) < 1e-3

    # Positive EV case
    ev = expected_value_decimal(model_p=0.56, decimal_odds=1.95)
    assert ev > 0

    # Fractional Kelly should never be negative
    stake = kelly_fraction(model_p=0.49, decimal_odds=1.90, fraction=0.25)
    assert stake == 0.0
```

#### Walk-forward training logic

```python
from sklearn.model_selection import TimeSeriesSplit
from sklearn.isotonic import IsotonicRegression
from lightgbm import LGBMClassifier

def train_walk_forward(X, y, dates):
    model_scores = []
    splitter = TimeSeriesSplit(n_splits=5, test_size=500, gap=50)

    for train_idx, test_idx in splitter.split(X):
        X_train, y_train = X.iloc[train_idx], y.iloc[train_idx]
        X_test, y_test = X.iloc[test_idx], y.iloc[test_idx]

        model = LGBMClassifier(
            n_estimators=400,
            learning_rate=0.03,
            num_leaves=63,
            subsample=0.8,
            colsample_bytree=0.8,
            random_state=42,
        )
        model.fit(X_train, y_train)

        raw_p = model.predict_proba(X_test)[:, 1]
        calibrator = IsotonicRegression(out_of_bounds="clip")
        cal_p = calibrator.fit_transform(raw_p, y_test)

        model_scores.append({
            "log_loss": float(-(y_test * np.log(cal_p) + (1 - y_test) * np.log(1 - cal_p)).mean()),
            "brier": float(((cal_p - y_test) ** 2).mean())
        })

    return model_scores
```

This pattern aligns with time-series validation guidance from scikit-learn and with the sports-betting calibration literature. citeturn34view0turn34view2turn31academia1

## Platform architecture, AI-assisted development, and MLOps

The cleanest architecture for your platform is a shared core with specialized sport modules.

### Target architecture

```mermaid
flowchart TB
    A[Main orchestrator agent] --> B[Shared data contracts]
    A --> C[Shared feature store]
    A --> D[Experiment registry]
    A --> E[Model registry]
    A --> F[Deployment controller]
    A --> G[Monitoring and alerting]

    A --> H[NFL subagent]
    A --> I[NBA subagent]
    A --> J[MLB subagent]
    A --> K[NHL subagent]
    A --> L[College sports subagent]
    A --> M[Soccer subagent]
    A --> N[Tennis and golf subagent]
    A --> O[UFC and esports subagent]

    H --> P[Sport-specific features and simulations]
    I --> P
    J --> P
    K --> P
    L --> P
    M --> P
    N --> P
    O --> P

    F --> Q[Prediction API]
    F --> R[Internal dashboard]
    G --> S[Drift, calibration, ROI, latency, data freshness]
    Q --> T[Human review and release gates]
```

The orchestrator should own the cross-sport interfaces:

| Shared service | Responsibility |
|---|---|
| Data contracts | Canonical schemas for games, teams, players, odds, injuries, lineups |
| Feature store | Shared rolling-aggregation logic, windowing rules, cutoff rules |
| Experiment registry | Feature versions, hyperparameters, split definitions, metrics |
| Model registry | Promotion states, champion/challenger metadata, approvals |
| Simulation service | Generic Monte Carlo interfaces plus sport-specific adapters |
| Pricing service | Odds transforms, no-vig normalization, EV, stake sizing, line comparison |
| Monitoring | Data freshness, score drift, calibration drift, economic drift, latency, coverage |

### Recommended tech stack

Because you specified no hard cloud or budget constraint, the pragmatic stack is:

| Layer | Recommended default | Rationale |
|---|---|---|
| OLTP / serving metadata | PostgreSQL | Mature, transactional, strong indexing, replication, and monitoring story. citeturn21view0 |
| Analytics / local research | DuckDB | Excellent for ad hoc analytical workloads over files and parquet. citeturn20view3 |
| Orchestration | Dagster | Built for data assets, observability, testing, backfills, and lineage. citeturn18view0 |
| API layer | FastAPI | Strong Python typing, validation, and API ergonomics. citeturn20view2 |
| Model tracking | MLflow | Supports experiment tracking, model packaging, registry, and now LLM/agent tracing. citeturn20view0 |
| Classical ML | scikit-learn + LightGBM/XGBoost | Strong baselines and tabular performance. citeturn4view2turn6view0turn6view1 |
| Bayesian | Stan or PyMC | Good for hierarchical and dynamic uncertainty-aware models. citeturn29view1turn30view0 |
| Deep learning | PyTorch | Best when you reach tracking, sequence, or graph workloads. citeturn22view0 |
| Front end / dashboards | Streamlit, Superset, or a React UI over FastAPI | Depends on whether this is internal-only or product-facing |

### Dashboards you should build

A serious prediction platform should expose at least four dashboards.

| Dashboard | Core questions |
|---|---|
| Data operations | Are all feeds fresh, complete, and on time? |
| Model quality | How are log loss, Brier, MAE, calibration bins, and coverage evolving? |
| Trading / betting | What are ROI, drawdown, edge decay, line-move attribution, and book coverage? |
| Release / governance | Which model is live, who approved it, what data and code versions are attached? |

### Safe AI-assisted development

Your choice of Claude Fable 5 and Codex is coherent, but they should be used differently.

Anthropic documents Claude Fable 5 as suited to ambitious, long-running projects, multi-stage planning, sub-agent delegation, self-checking, writing tests, large migrations, and vision-assisted checking. OpenAI documents Codex as a coding agent with multi-agent workflows, worktrees, cloud environments, parallel execution, testing, code review, and ongoing automation. That suggests this split of work: use **Claude Fable 5 for architecture and difficult cross-cutting tasks**, and **Codex for parallel implementation tickets and review-heavy execution**. citeturn47view0turn47view1turn45view1

#### Work split recommendation

| Agent | Best use in your platform |
|---|---|
| Claude Fable 5 | System architecture, migration planning, cross-sport abstractions, long research threads, simulation design, writing high-level specs, adversarial review |
| OpenAI Codex | Parallel ticket execution, API endpoints, ETL jobs, tests, code review passes, refactors within bounded modules, PR scaffolding |

#### Operating policy

These are the controls I would treat as mandatory:

| Control | Policy |
|---|---|
| Sandboxing | Agents only work in isolated branches, worktrees, or ephemeral environments |
| Secrets | No production secrets in prompts or notebooks; use least-privilege credentials |
| Human approval | No automatic production deployment from agent-generated code |
| Test gates | Unit tests, data-contract tests, and backtest-regression checks must pass before merge |
| Auditability | Persist prompts, outputs, commit IDs, model versions, and deployment approvals |
| Data handling | Respect provider licenses, retention obligations, and privacy/security controls |
| Unsafe domains | Block or route away requests that touch prohibited or risky security/biological domains; Anthropic explicitly ships extra safeguards on Fable 5, and OpenAI documents enterprise security, data controls, and audit features. citeturn47view0turn47view1turn48view0 |

### Implementation prompts for Claude and Codex

#### Claude Fable 5 prompt for architecture

```text
You are the principal architect for a multi-sport sports-prediction platform.

Goal:
Design a production-grade system with one orchestrator agent and sport-specific subagents for NFL, NBA, MLB, NHL, college football/basketball, soccer, tennis, golf, UFC, and esports.

Output:
1. Canonical domain model for games, teams, players, odds, markets, injuries, lineups, and predictions
2. Data contracts and versioning policy
3. Shared services: feature store, experiment tracking, model registry, simulation engine, pricing engine, monitoring
4. Sport-subagent interfaces and responsibilities
5. Deployment topology for batch training, real-time inference, and dashboarding
6. Risk register covering leakage, stale odds, data licensing, calibration drift, and unsafe agent actions

Constraints:
- Probability-first platform
- Walk-forward validation only
- Human approval required for model promotion
- Produce Mermaid architecture diagrams and API schemas
- Include migration path from MVP to full multi-sport coverage
```

#### Claude Fable 5 prompt for modeling research

```text
Act as lead quantitative researcher for the MLB moneyline subagent.

Deliver:
- Baseline statistical model
- Gradient-boosted tabular model
- Calibration design
- Simulation design for moneyline and totals
- Feature list with data-cutoff rules
- Backtest plan with walk-forward folds and embargo
- Acceptance thresholds for promotion

Use:
- Only pregame information available by cutoff time
- Explicit leakage checks
- Clear formulas and pseudocode
- A champion/challenger evaluation table
```

#### Codex prompt for implementation

```text
You are implementing the first production slice of a sports prediction platform.

Task:
Create a Python monorepo with:
- FastAPI service
- Dagster assets/jobs
- PostgreSQL models
- DuckDB research layer
- MLflow integration
- LightGBM training pipeline
- Isotonic calibration stage
- Unit tests, integration tests, and data-contract tests

Requirements:
- Use typed Python
- Separate packages for common, mlb, infra, api, and dashboards
- Add pre-commit, Ruff, mypy, pytest, and CI
- Generate example fixtures for games, odds, lineups, and predictions
- Do not deploy; stop at tested PR-ready code
```

#### Codex prompt for code review and hardening

```text
Review this PR as if you are the platform reliability owner.

Check for:
- time leakage
- target leakage
- bad joins on odds timestamps
- schema drift risks
- missing null handling
- inconsistent market keys
- weak test coverage
- hidden assumptions in feature windows
- unbounded retries / bad observability / missing metrics
- unsafe secret handling

Return:
1. blocking issues
2. suggested fixes
3. additional tests
4. migration or rollback concerns
5. release risk score
```

## MVP roadmap, readiness checklist, glossary, and next build steps

### Prioritized MVP build plan

The MVP should be deliberately narrow.

| Phase | Scope | Deliverable |
|---|---|---|
| Foundation | Shared schemas, odds math, experiment registry, CI/CD, dashboards | Platform skeleton |
| MVP sport | MLB **or** NBA, pregame only | Moneyline + one adjacent market |
| Model v1 | Baseline rating/statistical model + GBM + calibrator | First champion/challenger |
| Operations | Daily retraining, monitoring, approval workflow | Production internal beta |
| Expansion | Add second sport and reuse shared interfaces | Proof that orchestrator/subagent design scales |
| Advanced markets | Props and futures via simulation | Higher-margin but more complex layer |
| Full platform | Add remaining sport subagents in descending data quality order | Multi-sport coverage |

A realistic build order is:

1. **MLB moneyline + totals**
2. **NBA moneyline + spread**
3. **Soccer 1X2 + totals**
4. **Tennis match winner**
5. **NFL moneyline + spread**
6. **NHL moneyline + totals**
7. **College football/basketball**
8. **Golf outrights / H2H**
9. **UFC**
10. **Esports**

That order balances data richness, feedback frequency, and architectural reuse.

### Readiness checklist

| Category | Ready when |
|---|---|
| Data | Feed freshness SLA defined, schema tests green, cutoff timestamps enforced |
| Modeling | Baseline and candidate models both available; holdout metrics stable |
| Calibration | Reliability plots reviewed; Brier/log-loss not degrading materially |
| Backtesting | Walk-forward backtest reproducible from raw snapshots |
| Economics | Positive edge after vig on sufficient sample, with acceptable drawdown profile |
| Ops | Prediction latency, failure alerts, and fallback behavior defined |
| Governance | Model card, approval log, rollback procedure, licensing review complete |
| AI-dev safety | Agent prompts versioned, test gates required, secrets segregated, human release approval enforced |

### Mermaid roadmap

```mermaid
gantt
    title Multi-sport platform roadmap
    dateFormat  YYYY-MM-DD
    section Foundation
    Canonical schemas and contracts     :done, a1, 2026-07-08, 21d
    CI, tracking, registry, monitoring  :done, a2, 2026-07-15, 21d
    section MVP
    MLB or NBA data pipelines           :active, b1, 2026-08-01, 21d
    Baseline plus GBM plus calibration  :b2, 2026-08-15, 21d
    Internal dashboard and review gate  :b3, 2026-09-01, 14d
    section Expansion
    Second sport subagent               :c1, 2026-09-15, 21d
    Simulation layer for props/futures  :c2, 2026-10-01, 28d
    section Scale
    Additional sports and live services :d1, 2026-11-01, 56d
```

### Glossary

| Term | Meaning |
|---|---|
| Calibration | Agreement between predicted probabilities and realized frequencies |
| Brier score | Mean squared error on probabilities |
| Log loss | Proper scoring rule that heavily penalizes overconfident wrong predictions |
| EV | Expected value of a bet given model probability and offered odds |
| Vig | Bookmaker margin embedded in listed odds |
| No-vig odds | Odds normalized to remove bookmaker overround |
| CLV | Closing line value; comparison of your price to a later market price |
| Walk-forward validation | Evaluation using only historical data available before each test window |
| Embargo / gap | Buffer period inserted to reduce time leakage |
| Feature store | Shared layer that computes and serves model features consistently |
| Champion / challenger | Live production model vs tested replacement candidate |
| Subagent | Sport-specific modeling module operating under shared platform governance |

### Next Build Steps

The highest-leverage next actions are concrete:

| Step | Action |
|---|---|
| First | Choose the first sport: I recommend **MLB moneyline** if you want fast daily feedback and rich public features, or **NBA moneyline/spread** if you want stronger later path to props. |
| Second | Freeze the canonical schema for `game`, `team`, `player`, `market`, `odds_snapshot`, `lineup_snapshot`, `prediction`, and `bet_recommendation`. |
| Third | Build the odds math, no-vig layer, and evaluation library before any sport-specific model. |
| Fourth | Implement one end-to-end data path from raw ingest to dashboarded backtest. |
| Fifth | Train three models only for v1: baseline logistic/GLM, rating/statistical prior model, and one GBM. |
| Sixth | Add calibration and compare models by log loss, Brier, calibration bins, and realized EV/ROI. |
| Seventh | Stand up the orchestrator agent and a single sport subagent; do **not** add more sports until the interfaces are stable. |
| Eighth | Add human promotion gates, rollback, and model cards before any public- or trading-facing usage. |

### Open questions and limitations

Some source coverage is stronger than others. This report is strongest on official documentation for the coding agents, general ML tooling, and several public or commercial data ecosystems such as StatsBomb, Sportradar, MLB Statcast, ATP/WTA, NCAA stats, and The Odds API. Coverage is weaker for fully official public developer surfaces in some areas, especially UFC/MMA and some league-specific proprietary feeds, where commercial licensing or public-facing stats pages exist but formal developer docs were not clearly available in this research pass. Where that is the case, I have either flagged the limitation directly or recommended commercial multi-sport vendors instead of implying access that was not verified. citeturn13view1turn13view0turn37view0turn41view0turn41view1turn39view0turn25view0

The single most important concluding point is this: the best multi-sport platform is not the one with the fanciest model. It is the one that enforces **time-correct data, calibration-aware model selection, simulation-based market pricing, disciplined governance, and modular sport specialization**. If you build those correctly, adding sports becomes an engineering problem. If you do not, every added sport multiplies hidden error. citeturn34view0turn31academia1turn49academia0turn47view0turn45view1