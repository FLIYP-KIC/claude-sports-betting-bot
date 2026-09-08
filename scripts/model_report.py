"""Read the per-game evaluation capture and say what it does — and does not —
support yet.

    .venv/bin/python scripts/model_report.py

`model_evaluations` records every MLB game the engine PRICED, bet or not
(run_daily.build_mlb_candidates writes it before the gate, capture_closing.py
attaches the closing anchor, auto_grade.py attaches the outcome). Until this
script existed the table was write-only.

THREE QUESTIONS, IN ASCENDING ORDER OF HOW LONG THEY TAKE TO ANSWER:

  1. COVERAGE — how much of the slate does the model actually price, and how
     much of it gets closed and graded? Answerable immediately, and it checks
     the pipeline rather than the model. The production abstention rate has
     been ASSUMED to be the historical 58% and never once measured live.

  2. CLOSING-LINE AGREEMENT — when we disagree with the morning market, does
     the market then move our way? This is the sample-efficient question: it
     is one observation per GAME, where anything outcome-based is effectively
     one observation per SEASON. It is the only question here with a chance of
     answering before the 2026 MLB season ends.

  3. SKILL AND CALIBRATION — is p_final calibrated, and does it beat the
     closing line on Brier? Needs graded games and a lot of them.

WHAT THIS SCRIPT WILL NOT DO. It reports no statistic without its sample size
and a 95% interval, and it returns INSUFFICIENT rather than a verdict whenever
that interval spans the null. A number quoted without the conditions that
produced it is not a measurement — this repo has been burned by that three
separate times, and a report that reads confidently off nine rows would be the
fourth. Fitting w from this data is thousands of games away; see
docs/superpowers/plans/2026-08-15-blend-weight-joint-fit.md §2.

REPORT-ONLY, like every other analysis script here: it reads the database and
writes a markdown file. It never edits a constant, never promotes itself, and
never touches the betting path.
"""
from __future__ import annotations

import math
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

REPORT_DIR = Path(__file__).resolve().parent.parent / "docs" / "backtests"

# Below this the sign test cannot separate anything from a coin flip no matter
# how the rows fall, so a verdict is refused before the interval is even read.
MIN_N_AGREEMENT = 30
MIN_N_BRIER = 100

Z_95 = 1.959963984540054


def wilson_interval(successes: int, n: int, z: float = Z_95) -> tuple[float, float]:
    """95% Wilson score interval for a binomial proportion.

    Wilson rather than normal-approximation because the samples here are small
    and the proportions near 0.5-but-not-quite, exactly where the normal
    interval misbehaves and can leave [0, 1] entirely.

    No clamp: Wilson bounds are self-limiting on [0, 1] for every 0 <= k <= n,
    which the invariant test verifies directly. A max()/min() here was removed
    after a mutation sweep showed nothing could reach it — an unreachable
    guard reads as protection that is not there.
    """
    if n <= 0:
        return (0.0, 1.0)
    p = successes / n
    denom = 1.0 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = (z / denom) * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - half, centre + half)


def summarize_coverage(rows: list[dict]) -> dict:
    """Pipeline health: how much of the slate is priced, closed, graded."""
    n = len(rows)
    abstained = sum(1 for r in rows if r.get("alpha_raw_home") is None)
    priced = n - abstained
    return {
        "n": n,
        "abstained": abstained,
        "priced": priced,
        "priced_pct": (priced / n) if n else None,
        "closed": sum(1 for r in rows if r.get("closing_anchor_home") is not None),
        "graded": sum(1 for r in rows if r.get("home_win") is not None),
        "dates": sorted({r["game_date"] for r in rows}) if rows else [],
    }


def closing_line_agreement(rows: list[dict], eps: float = 1e-9) -> dict:
    """Does the market move toward our number when we disagree with it?

    For each game with a morning anchor `a`, our published price `p` and a
    closing anchor `c`:

        our opinion   d_model  = p - a
        market's move d_market = c - a

    A row counts only when we HAD an opinion and the market DID move; an
    abstaining alpha makes p == a, so those rows drop out on their own rather
    than being counted as coin flips. Agreement is sign(d_model) ==
    sign(d_market), against a null of 50%.

    `mean_move_toward_us` is the effect size the sign test throws away: the
    market's move re-signed into our direction, averaged. A hit rate near 50%
    with a positive mean move is a different (and more interesting) world than
    one with a mean move of zero.
    """
    agreed = 0
    moves: list[float] = []
    for r in rows:
        close = r.get("closing_anchor_home")
        if close is None:
            continue
        anchor = r.get("anchor_home")
        p_final = r.get("p_final_home")
        if anchor is None or p_final is None:
            continue
        d_model = p_final - anchor
        d_market = close - anchor
        if abs(d_model) <= eps or abs(d_market) <= eps:
            continue
        if (d_model > 0) == (d_market > 0):
            agreed += 1
        moves.append(d_market if d_model > 0 else -d_market)

    n = len(moves)
    ci = wilson_interval(agreed, n)
    return {
        "n": n,
        "agreed": agreed,
        "hit_rate": (agreed / n) if n else None,
        "ci": ci,
        "mean_move_toward_us": (sum(moves) / n) if n else None,
        "verdict": _verdict(n, MIN_N_AGREEMENT, ci),
    }


def calibration_buckets(rows: list[dict], n_buckets: int = 10) -> list[dict]:
    """Predicted probability vs realised rate, bucketed. Graded rows only."""
    buckets: list[dict] = [
        {"lo": i / n_buckets, "hi": (i + 1) / n_buckets,
         "n": 0, "sum_predicted": 0.0, "wins": 0}
        for i in range(n_buckets)
    ]
    for r in rows:
        outcome = r.get("home_win")
        p = r.get("p_final_home")
        if outcome is None or p is None:
            continue
        idx = min(int(p * n_buckets), n_buckets - 1)
        b = buckets[idx]
        b["n"] += 1
        b["sum_predicted"] += p
        b["wins"] += int(outcome)
    for b in buckets:
        b["mean_predicted"] = (b["sum_predicted"] / b["n"]) if b["n"] else None
        b["realised"] = (b["wins"] / b["n"]) if b["n"] else None
        b["ci"] = wilson_interval(b["wins"], b["n"]) if b["n"] else (0.0, 1.0)
    return buckets


def brier_vs_market(rows: list[dict]) -> dict:
    """Our price against the CLOSING price, scored on the same games.

    `edge` is market_brier - model_brier, so POSITIVE means the model scored
    better than the close. The closing line is the sharpest number available,
    so beating it is the strong form of "we have an edge" — and losing to it
    by a little is the expected result for a blend that is mostly the market.
    """
    model_sq: list[float] = []
    market_sq: list[float] = []
    for r in rows:
        outcome = r.get("home_win")
        close = r.get("closing_anchor_home")
        p = r.get("p_final_home")
        if outcome is None or close is None or p is None:
            continue
        model_sq.append((p - outcome) ** 2)
        market_sq.append((close - outcome) ** 2)

    n = len(model_sq)
    model_brier = (sum(model_sq) / n) if n else None
    market_brier = (sum(market_sq) / n) if n else None
    return {
        "n": n,
        "model_brier": model_brier,
        "market_brier": market_brier,
        "edge": (market_brier - model_brier) if n else None,
        "verdict": "INSUFFICIENT" if n < MIN_N_BRIER else (
            "MODEL BEATS CLOSE" if model_brier < market_brier else "CLOSE BEATS MODEL"
        ),
    }


def _verdict(n: int, min_n: int, ci: tuple[float, float]) -> str:
    """SIGNAL only when the sample is big enough AND the interval clears 50%."""
    if n < min_n:
        return "INSUFFICIENT"
    if ci[0] > 0.5:
        return "SIGNAL"
    if ci[1] < 0.5:
        return "SIGNAL (against us)"
    return "INSUFFICIENT"


def _pct(x: float | None) -> str:
    return "—" if x is None else f"{x:.1%}"


def _config_line(rows: list[dict]) -> str:
    """Name the configuration the rows were captured under.

    Pooling rows priced under different blend weights would average two
    different models and report the result as one, so a mixed sample is
    called out rather than quietly summarised.
    """
    weights = sorted({r.get("blend_weight") for r in rows if r.get("blend_weight") is not None})
    methods = sorted({r.get("calibration_method") or "none" for r in rows})
    slopes = sorted({r.get("calibration_a") for r in rows if r.get("calibration_a") is not None})
    w_txt = f"{weights[0]}" if len(weights) == 1 else f"**MIXED** {weights}"
    m_txt = methods[0] if len(methods) == 1 else f"**MIXED** {methods}"
    a_txt = f"{slopes[0]:.4f}" if len(slopes) == 1 else (
        f"**MIXED** {slopes}" if slopes else "—")
    return f"- Captured under: `w={w_txt}` · calibration `{m_txt}` · `a={a_txt}`"


def _num(x: float | None, fmt: str) -> str:
    """Format a number, or an em dash when there is none."""
    return "—" if x is None else format(x, fmt)


def _withheld(verdict: str) -> bool:
    """A statistic the sample cannot support is not printed as a figure.

    Printing "100.0%" off two rows is how a report becomes evidence for
    something it does not show. When the verdict is INSUFFICIENT the rate is
    replaced by the raw counts, which cannot be mistaken for a finding.
    """
    return verdict == "INSUFFICIENT"


def render_report(rows: list[dict], as_of: date) -> str:
    """The markdown report. Pure — takes rows, returns text."""
    lines = [
        f"# MLB model evaluation report — {as_of.isoformat()}",
        "",
        "Generated by `scripts/model_report.py` from the `model_evaluations`",
        "capture: every game the engine priced, bet or not. Report-only.",
        "",
    ]
    if not rows:
        return "\n".join(lines + [
            "## No captured evaluations",
            "",
            "The table is empty. Capture begins at the next `run_daily.py` run",
            "(picks-morning, 07:00 local); closing anchors are attached by",
            "`capture_closing.py` and outcomes by `auto_grade.py`.",
            "",
        ])

    cov = summarize_coverage(rows)
    agree = closing_line_agreement(rows)
    brier = brier_vs_market(rows)

    lines += [
        "## Coverage",
        "",
        _config_line(rows),
        f"- Dates: {cov['dates'][0]} → {cov['dates'][-1]} ({len(cov['dates'])} day(s))",
        f"- Games captured: **n={cov['n']}**",
        f"- Priced by the model: {cov['priced']} ({_pct(cov['priced_pct'])}) — "
        f"{cov['abstained']} abstained",
        f"- With a closing anchor: {cov['closed']}",
        f"- Graded: {cov['graded']}",
        "",
        "The abstention rate assumed elsewhere in this repo is 58% (so ~42%",
        "priced). This is the first live measurement of it.",
        "",
        "## Closing-line agreement",
        "",
        "When the model disagrees with the morning market, does the market then",
        "move toward it? One observation per game — the only question here that",
        "can resolve inside a single season.",
        "",
        f"- Usable rows (we had an opinion AND the market moved): **n={agree['n']}**",
    ]

    if _withheld(agree["verdict"]):
        lines.append(
            f"- Market moved our way in {agree['agreed']} of {agree['n']} "
            "— too few to quote as a rate"
        )
    else:
        lines.append(
            f"- Market moved our way: {agree['agreed']}/{agree['n']} "
            f"({_pct(agree['hit_rate'])}), 95% CI "
            f"[{agree['ci'][0]:.1%}, {agree['ci'][1]:.1%}] vs a 50% null"
        )
        lines.append(
            f"- Mean move toward us: "
            f"{_num(agree['mean_move_toward_us'], '+.4f')} probability points"
        )
    lines += [
        f"- **Verdict: {agree['verdict']}**" + (
            f" — needs n≥{MIN_N_AGREEMENT}, have n={agree['n']}"
            if _withheld(agree["verdict"]) else ""
        ),
        "",
        "## Skill against the closing line",
        "",
        f"- Games with both a close and an outcome: **n={brier['n']}**",
    ]
    if _withheld(brier["verdict"]):
        lines.append("- Brier scores withheld — the sample cannot separate them")
    else:
        lines += [
            f"- Model Brier: {_num(brier['model_brier'], '.4f')}",
            f"- Close Brier: {_num(brier['market_brier'], '.4f')}",
            f"- Edge (close − model; positive = model better): "
            f"{_num(brier['edge'], '+.4f')}",
        ]
    lines += [
        f"- **Verdict: {brier['verdict']}**" + (
            f" — needs n≥{MIN_N_BRIER}, have n={brier['n']}"
            if _withheld(brier["verdict"]) else ""
        ),
        "",
        "## Calibration",
        "",
    ]
    graded_buckets = [b for b in calibration_buckets(rows) if b["n"]]
    if not graded_buckets:
        lines.append("No graded games yet — nothing to calibrate against.")
    else:
        lines += [
            "| predicted | n | mean predicted | realised | 95% CI |",
            "|---|---|---|---|---|",
        ]
        for b in graded_buckets:
            lines.append(
                f"| {b['lo']:.0%}–{b['hi']:.0%} | {b['n']} | "
                f"{_pct(b['mean_predicted'])} | {_pct(b['realised'])} | "
                f"[{b['ci'][0]:.1%}, {b['ci'][1]:.1%}] |"
            )
    lines += [
        "",
        "---",
        "",
        "Fitting `BLEND_WEIGHTS` from this data needs thousands of graded games",
        "— see `docs/superpowers/plans/2026-08-15-blend-weight-joint-fit.md` §2.",
        "Nothing in this report bears on `w` yet.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    from tracker.database import get_model_evaluations, init_db

    init_db()
    rows = get_model_evaluations()
    text = render_report(rows, as_of=date.today())
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    out = REPORT_DIR / f"model-report-{date.today().isoformat()}.md"
    out.write_text(text)
    print(text)
    print(f"\n[model-report] wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
