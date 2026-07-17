"""RunReport / SportReport — per-run funnel instrumentation (Phase 0).

Every `run_daily.py` execution builds one `RunReport` and threads it through
the pipeline -> sub-agents -> orchestrator stages, then always renders and
emits a digest at the end of the run (Telegram in live/cloud mode, stdout in
dry-run) — even when the run ends with zero picks. The whole point is that a
silent zero-picks run is a bug; a *narrated* zero-picks run is just Tuesday.

These are plain dataclasses with no I/O — `to_text()` only builds a string.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass
class SportReport:
    """Per-sport funnel counters for a single run."""

    sport: str
    games_found: int = 0
    odds_matched: int = 0
    candidates: int = 0
    dropped_zero_stake: int = 0
    dropped_odds_band: int = 0
    dropped_ev_floor: int = 0
    vetoed: int = 0
    final_picks: int = 0
    best_rejected_ev: float | None = None
    notes: list[str] = field(default_factory=list)

    def note(self, msg: str) -> None:
        """Append a free-text explanation line, rendered as an indented bullet."""
        self.notes.append(msg)


@dataclass
class RunReport:
    """Whole-run funnel report threaded through pipeline -> agents -> orchestrator."""

    run_date: date
    mode: str
    sports: dict[str, SportReport] = field(default_factory=dict)
    bankroll: float = 0.0
    credits_remaining: int | None = None
    final_picks_total: int = 0

    def sport(self, name: str) -> SportReport:
        """Get-or-create the SportReport for `name` (case-insensitive)."""
        key = name.lower()
        existing = self.sports.get(key)
        if existing is None:
            existing = SportReport(sport=key)
            self.sports[key] = existing
        return existing

    def to_text(self) -> str:
        """Render a compact digest that always states WHY a sport produced
        zero picks (counts + best rejected EV + notes). Pure — no I/O."""
        credits_str = (
            str(self.credits_remaining) if self.credits_remaining is not None else "unknown"
        )
        lines = [
            f"Run {self.run_date.isoformat()} | mode={self.mode} | "
            f"bankroll=${self.bankroll:.2f} | odds credits={credits_str}",
            "",
        ]

        if not self.sports:
            lines.append("(no sport data available)")
        else:
            for sr in self.sports.values():
                lines.append(_format_sport_line(sr))
                for note in sr.notes:
                    lines.append(f"    - {note}")

        lines.append("")
        lines.append(f"Total picks: {self.final_picks_total}")
        return "\n".join(lines)


def _format_sport_line(sr: SportReport) -> str:
    pick_word = "pick" if sr.final_picks == 1 else "picks"
    line = (
        f"{sr.sport.upper()}: {sr.games_found} games, {sr.odds_matched} odds, "
        f"{sr.candidates} candidates, {sr.dropped_ev_floor} dropped EV-floor, "
        f"{sr.dropped_zero_stake} dropped $0-stake, "
        f"{sr.dropped_odds_band} dropped band, {sr.final_picks} {pick_word}"
    )
    if sr.vetoed:
        line += f", {sr.vetoed} vetoed"
    if sr.best_rejected_ev is not None:
        line += f" (best rejected EV {sr.best_rejected_ev:+.1%})"
    return line
