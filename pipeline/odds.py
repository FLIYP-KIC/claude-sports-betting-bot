from __future__ import annotations

import inspect
import statistics
from dataclasses import dataclass, field
from datetime import date as _date
from datetime import datetime, timezone
from pathlib import Path as _Path
from typing import Optional

import requests

from analysis import budget, budget_state
from analysis.budget import PHASE_FUTURES, PHASE_PICKS
from analysis.edge import consensus_probs, implied_prob_from_american, novig_power
from config import (
    EXECUTABLE_BOOKS,
    ODDS_API_KEY,
    ODDS_BOOKMAKERS,
    ODDS_CREDITS_PER_CALL,
    ODDS_FUTURES_DAILY_CALLS,
    ODDS_MARKETS,
    ODDS_REGIONS,
    SHARP_BOOKS,
    sport_for_key,
)

BASE_URL = "https://api.the-odds-api.com/v4"

# Sanity gates for the ingestion layer (Phase 1 — Anchor). These are
# data-integrity constants for parsing raw odds, not betting-strategy knobs,
# so they live here rather than in config.py.
MAX_ABS_ODDS = 1000
MIN_BOOKS = 2


@dataclass(frozen=True)
class BookQuote:
    """A single bookmaker's coherent two-way h2h price.

    Coherence rule: home_odds and away_odds always come from the SAME
    bookmaker entry — never mixed across books. That is what makes this a
    market any book actually offers, unlike the old best-of-both-books logic.
    """

    book: str
    home_odds: int
    away_odds: int


@dataclass(frozen=True)
class TotalsQuote:
    """A single bookmaker's coherent totals price.

    Coherence rule: over_odds and under_odds always come from the SAME
    bookmaker entry AND the SAME point — never mixed across books or points.
    """

    book: str
    point: float
    over_odds: int
    under_odds: int


@dataclass(frozen=True)
class SpreadQuote:
    """A single bookmaker's home-side point-spread price."""

    book: str
    point: float
    home_odds: int


@dataclass(frozen=True)
class OddsGame:
    game_id: str
    sport_key: str
    commence_time: datetime
    home_team: str
    away_team: str
    h2h: list[BookQuote] = field(default_factory=list)
    totals: list[TotalsQuote] = field(default_factory=list)
    spreads: list[SpreadQuote] = field(default_factory=list)

    # ── Best executable price per side ──────────────────────────────────────
    # Phase 2 should read these directly instead of the legacy fields below —
    # they make explicit that the best home price and best away price can
    # come from different books.

    def _executable_quotes(self) -> list["BookQuote"]:
        """h2h quotes from books a US bettor can actually place at.

        Sharp books (Pinnacle et al.) price the anchor but do not serve US
        retail, so they must never supply the quoted price — otherwise the
        pipeline recommends a number that cannot be taken. If only sharp books
        priced this game there is no executable price, and callers get None
        rather than an unplaceable one.

        This is a denylist, not an allowlist: we already control exactly which
        books are requested (config.ODDS_BOOKMAKERS), so anything returned
        that is not explicitly sharp is assumed placeable. An allowlist would
        silently drop a book's prices the moment it was added to the fetch
        list but forgotten here.
        """
        return [q for q in self.h2h if q.book not in SHARP_BOOKS]

    @property
    def best_home(self) -> Optional[tuple[str, int]]:
        """(book, odds) with the numerically largest home price, among books
        that can actually be bet.

        American odds compare correctly as plain numbers for "best for the
        bettor": -105 > -110, and any positive price beats any negative one
        (e.g. +100 > -110), and +150 > +120.
        """
        quotes = self._executable_quotes()
        if not quotes:
            return None
        q = max(quotes, key=lambda bq: bq.home_odds)
        return (q.book, q.home_odds)

    @property
    def best_away(self) -> Optional[tuple[str, int]]:
        """(book, odds) with the numerically largest away price, among books
        that can actually be bet."""
        quotes = self._executable_quotes()
        if not quotes:
            return None
        q = max(quotes, key=lambda bq: bq.away_odds)
        return (q.book, q.away_odds)

    # ── Consensus no-vig probabilities ──────────────────────────────────────

    def _anchor_quotes(self) -> list["BookQuote"]:
        """Quotes that price the anchor: sharp books alone when any are
        present, otherwise every coherent book.

        A retail-only median measures our edge against the soft line and
        measures CLV against a soft close. When Pinnacle (or another sharp
        book) has priced the game its number IS the market estimate, so
        averaging it back into retail noise would throw away the signal we
        added it for.
        """
        sharp = [q for q in self.h2h if q.book in SHARP_BOOKS]
        return sharp or self.h2h

    def _consensus_pair(self) -> Optional[tuple[float, float]]:
        pairs = [
            novig_power(
                implied_prob_from_american(q.home_odds),
                implied_prob_from_american(q.away_odds),
            )
            for q in self._anchor_quotes()
        ]
        return consensus_probs(pairs)

    @property
    def consensus_home_prob(self) -> Optional[float]:
        """Median power-devigged home win probability across the anchor books
        (sharp when available, else all), renormalized to sum to 1.0 with
        consensus_away_prob. None when there are no h2h quotes."""
        pair = self._consensus_pair()
        return pair[0] if pair else None

    @property
    def consensus_away_prob(self) -> Optional[float]:
        pair = self._consensus_pair()
        return pair[1] if pair else None

    # ── Totals: single coherent (never-mixed-points) quote ───────────────────

    def _totals_at_consensus_point(self) -> list[TotalsQuote]:
        if not self.totals:
            return []
        # median_low (not median) so the chosen point always matches an
        # actual quote — plain statistics.median can interpolate between the
        # two middle values on an even-sized list, which could land on a
        # point nobody actually quoted.
        median_point = statistics.median_low(q.point for q in self.totals)
        return [q for q in self.totals if q.point == median_point]

    @property
    def best_total(self) -> Optional[float]:
        quotes = self._totals_at_consensus_point()
        return quotes[0].point if quotes else None

    @property
    def best_over_odds(self) -> Optional[int]:
        quotes = self._totals_at_consensus_point()
        return max((q.over_odds for q in quotes), default=None)

    @property
    def best_under_odds(self) -> Optional[int]:
        quotes = self._totals_at_consensus_point()
        return max((q.under_odds for q in quotes), default=None)

    # ── Spreads: single coherent (never-mixed-points) quote ──────────────────

    def _spreads_at_consensus_point(self) -> list[SpreadQuote]:
        if not self.spreads:
            return []
        median_point = statistics.median_low(q.point for q in self.spreads)
        return [q for q in self.spreads if q.point == median_point]

    @property
    def best_spread(self) -> Optional[float]:
        quotes = self._spreads_at_consensus_point()
        return quotes[0].point if quotes else None

    @property
    def best_spread_odds(self) -> Optional[int]:
        quotes = self._spreads_at_consensus_point()
        return max((q.home_odds for q in quotes), default=None)

    # ── Legacy back-compat facade ─────────────────────────────────────────────
    # run_daily.py, monitor/line_monitor.py, and agents/chat_agent.py consume
    # these directly today. They are kept working unchanged this phase; Phase
    # 2 rewires those call sites onto best_home/best_away/consensus_home_prob/
    # consensus_away_prob instead (see docs/superpowers/plans/
    # 2026-07-12-anchor-alpha-gate-rebuild.md, Phase 2).

    @property
    def best_home_odds(self) -> Optional[int]:
        best = self.best_home
        return best[1] if best else None

    @property
    def best_away_odds(self) -> Optional[int]:
        best = self.best_away
        return best[1] if best else None

    @property
    def sportsbook(self) -> str:
        """Book offering the best home price.

        NOTE: the best home price and best away price can legitimately come
        from DIFFERENT books — that is the entire point of shopping the best
        executable price across a coherent per-book market. This field only
        ever reports the home-side book, and exists purely for legacy
        display/back-compat. New code should read best_home / best_away
        directly rather than assume a single sportsbook covers both sides.
        """
        best = self.best_home
        return best[0] if best else ""


class OddsClient:
    def __init__(self, api_key: str = ODDS_API_KEY):
        self.api_key = api_key
        self.session = requests.Session()
        # Why the LAST get_odds() returned [] for budget reasons, or None.
        # Read by run_daily so a blocked fetch reaches the run digest
        # instead of only stdout — the digest is what actually gets read.
        self.last_block_reason: Optional[str] = None

    def get_outrights(self, sport_key: str, sport: str = "nfl") -> list[dict]:
        """Fetch outright (futures) quotes for ``sport_key``, under a fixed cap.

        Guarded HERE rather than in the caller, for the same reason get_odds()
        is: a guard a caller can skip is not a guard.

        The cap is a FIXED daily count (config.ODDS_FUTURES_DAILY_CALLS), not a
        share of the apportioned pool. Apportionment divides a scarce variable
        budget across game slates; this is one call a day whatever the slate,
        so treating it as a line item keeps it clear of the picks/close reserve
        that protects the CLV capture.

        Deliberately does NOT consult ENABLED_SPORTS. That set gates
        pick-MAKING, and NFL futures must be capturable before an NFL model
        exists — the preseason board is perishable and unrecoverable, while a
        pick nobody can price is worthless.

        Returns [] without touching the network when the cap is spent.
        """
        if not self.api_key:
            return []

        today = _date.today()
        self.last_block_reason = None
        spent = budget_state.calls_today(sport, today, PHASE_FUTURES)
        if spent >= ODDS_FUTURES_DAILY_CALLS:
            self.last_block_reason = (
                f"futures fetch skipped: {sport} already spent "
                f"{spent}/{ODDS_FUTURES_DAILY_CALLS} futures call(s) today"
            )
            print(f"[odds] {self.last_block_reason}")
            return []

        try:
            resp = self.session.get(
                f"{BASE_URL}/sports/{sport_key}/odds/",
                params={
                    "apiKey": self.api_key,
                    "regions": "us",
                    "markets": "outrights",
                    "oddsFormat": "decimal",
                },
                timeout=30,
            )
            resp.raise_for_status()
            payload = resp.json()
        except (requests.RequestException, ValueError) as e:
            # One dead source must not kill a run — but say WHY, because a
            # fetch failure and a budget block both return [] and reporting
            # them identically is how a broken job goes unnoticed.
            self.last_block_reason = f"futures fetch failed ({type(e).__name__}: {e})"
            print(f"[odds] {self.last_block_reason}")
            return []

        budget_state.record_call(sport, today, PHASE_FUTURES)
        return payload

    def get_odds(self, sport_key: str, phase: str = "picks") -> list[OddsGame]:
        """Fetch coherent per-book odds for one sport, under the credit budget.

        ``phase`` is what the fetch is FOR: "picks" (pricing today's slate) or
        "close" (the CLV closing capture). Each draws on its own reservation —
        see analysis.budget.phase_allowance — so the 07:00 picks run cannot
        consume the call the 15:45 close capture needs. It defaults to "picks",
        leaving every pre-existing caller unchanged.

        The budget check lives HERE rather than in a caller-side helper because
        run_daily._fetch_odds() was previously the only guarded path, while
        scripts/capture_closing.py and monitor/line_monitor.py called this
        method directly and spent credits under no guard at all. A guard a
        caller can skip is not a guard.

        Returns [] without touching the network when the sport has no
        allocation, the phase is unrecognised, or the phase has already spent
        its allowance for today.
        """
        if not self.api_key:
            return []

        # Normalized once, here. The allowance math and the state key both
        # lowercase internally, so an odd-cased phase was correctly blocked
        # but skipped the WARNING below — silently reproducing the exact
        # failure the warning exists to announce.
        phase = str(phase or "").strip().lower()

        sport = sport_for_key(sport_key)
        today = _date.today()
        self.last_block_reason = None
        remaining = self.get_remaining_credits()
        allowed, total = self._budget_allowance(sport, remaining, today, phase)
        spent = budget_state.calls_today(sport, today, phase) if sport else 0
        blocked = allowed is not None and spent >= allowed

        if blocked:
            # Surfaced on the client so callers can put it in the RUN DIGEST,
            # not just stdout. A budget-blocked fetch renders as "0 odds, 0
            # picks" — byte-identical to an API outage or a parse regression.
            # This repo has already lost five days to a failure whose only
            # signal was a log file nobody reads.
            self.last_block_reason = (
                f"odds fetch skipped: {sport or sport_key} {phase} budget spent "
                f"({spent}/{allowed} today, "
                f"{remaining if remaining is not None else '?'} credits left)"
            )

        # A starved picks phase is a budget too tight to serve both legs. Say
        # so loudly: the reviewed version failed silently here, which is how
        # the close capture went a month without anyone noticing.
        if blocked and phase == PHASE_PICKS and allowed == 0 and total:
            print(
                f"  [odds] WARNING: {sport or sport_key} can afford only {total} "
                f"call/day, all of it reserved for the CLV close capture — no "
                f"picks fetch today. Remedy: add Odds API credits."
            )

        # Logged AFTER the decision so it reports what happened rather than
        # what was about to. Caller attribution stays: 421 credits went in 16
        # days at a measured 2 credits/call against only three known scheduled
        # calls a day, and this line is what settles where the rest came from.
        print(
            f"  [odds] {sport_key} phase={phase} <- {_caller()} | "
            f"spent {spent}/{allowed if allowed is not None else 'unbudgeted'} today | "
            f"{remaining if remaining is not None else '?'} credits left | "
            f"{'BLOCKED' if blocked else 'fetching'}"
        )

        if blocked:
            return []

        # Recorded in `finally`, not after a successful response. The API bills
        # for a call regardless of status code AND regardless of whether we
        # survive to read it — a ReadTimeout at the 15s mark still reached the
        # server and still cost credits. Recording inside the try let a slow
        # API be retried indefinitely against a counter that never moved,
        # which is the same "spends credits invisibly" hole one layer out.
        try:
            resp = self.session.get(
                f"{BASE_URL}/sports/{sport_key}/odds/",
                params={
                    "apiKey": self.api_key,
                    "regions": ODDS_REGIONS,
                    "markets": ODDS_MARKETS,
                    "bookmakers": ODDS_BOOKMAKERS,
                    "oddsFormat": "american",
                },
                timeout=15,
            )
            if resp.status_code != 200:
                return []
            games = [self._parse_game(g) for g in resp.json()]
            return [g for g in games if _game_is_valid(g)]
        except requests.RequestException:
            return []
        finally:
            if sport:
                budget_state.record_call(sport, today, phase)

    def _budget_allowance(
        self, sport: str, remaining: int | None, today: "_date", phase: str
    ) -> tuple[int | None, int | None]:
        """(calls allowed in ``phase``, calls allowed across all phases).

        The total is returned alongside so the caller can tell the two ways a
        phase allowance of 0 arises apart: no budget at all, versus a budget
        entirely consumed by the close reservation. Only the second is worth
        warning about.

        Returns (0, 0) for an unrecognised/unallocated sport — the safe
        direction. Returns (None, None), meaning "unbudgeted, proceed", on an
        unreadable credit count: None means the header was unavailable, not
        that we are broke, and refusing to fetch on a transient hiccup is
        strictly worse than one unbudgeted call.
        """
        if not sport:
            return 0, 0
        if remaining is None or remaining < 0:
            return None, None
        total = budget.sport_call_allowance(
            sport, remaining, today, ODDS_CREDITS_PER_CALL
        )
        allowed = budget.phase_allowance(
            sport, remaining, today, ODDS_CREDITS_PER_CALL, phase
        )
        return allowed, total

    def get_remaining_credits(self) -> Optional[int]:
        try:
            resp = self.session.get(
                f"{BASE_URL}/sports/",
                params={"apiKey": self.api_key},
                timeout=10,
            )
            return int(resp.headers.get("x-requests-remaining", -1))
        except Exception:
            return None

    def _parse_game(self, raw: dict) -> OddsGame:
        """Parse one raw API game into an OddsGame with per-book COHERENT quotes.

        An h2h BookQuote is only created when both the home and away prices
        come from the same bookmaker entry. A TotalsQuote is only created
        when a book's Over and Under outcomes share the same point. A
        SpreadQuote is only created when the home side has a usable price.
        Quotes failing the sanity gates (missing side, |odds| > MAX_ABS_ODDS,
        or odds == 0) are dropped individually — one bad book never corrupts
        the others, and no filtering of the game itself happens here (that is
        get_odds()'s job via _game_is_valid, so this stays a pure, directly
        testable parser).
        """
        home_team = raw["home_team"]
        away_team = raw["away_team"]

        h2h: list[BookQuote] = []
        totals: list[TotalsQuote] = []
        spreads: list[SpreadQuote] = []

        for bm in raw.get("bookmakers", []):
            book = bm.get("key", "")
            for market in bm.get("markets", []):
                outcomes = market.get("outcomes", [])
                market_key = market.get("key")
                if market_key == "h2h":
                    quote = _build_h2h_quote(book, outcomes, home_team, away_team)
                    if quote:
                        h2h.append(quote)
                elif market_key == "totals":
                    quote = _build_totals_quote(book, outcomes)
                    if quote:
                        totals.append(quote)
                elif market_key == "spreads":
                    quote = _build_spread_quote(book, outcomes, home_team)
                    if quote:
                        spreads.append(quote)

        return OddsGame(
            game_id=raw["id"],
            sport_key=raw["sport_key"],
            commence_time=datetime.fromisoformat(raw["commence_time"].replace("Z", "+00:00")),
            home_team=home_team,
            away_team=away_team,
            h2h=h2h,
            totals=totals,
            spreads=spreads,
        )


# ── Pure parsing helpers (no I/O — directly unit-testable) ───────────────────

def _caller() -> str:
    """Identify the calling module and line, for credit-burn attribution.

    Walks past this helper and get_odds() to the real caller. Returns
    "unknown" rather than raising if the stack cannot be read — an
    observability aid must never be able to break a fetch.
    """
    try:
        for frame in inspect.stack()[1:]:
            name = _Path(frame.filename).name
            if name != "odds.py":
                return f"{name}:{frame.lineno}"
        return "unknown"
    except Exception:
        return "unknown"


def _valid_price(price: object) -> bool:
    """Sanity gate: reject missing, zero, or absurd (|odds| > MAX_ABS_ODDS) prices."""
    if price is None:
        return False
    try:
        price_int = int(price)
    except (TypeError, ValueError):
        return False
    if price_int == 0:
        return False
    return abs(price_int) <= MAX_ABS_ODDS


def _build_h2h_quote(
    book: str, outcomes: list[dict], home_team: str, away_team: str
) -> Optional[BookQuote]:
    home_price = None
    away_price = None
    for o in outcomes:
        if o.get("name") == home_team:
            home_price = o.get("price")
        elif o.get("name") == away_team:
            away_price = o.get("price")
    if not _valid_price(home_price) or not _valid_price(away_price):
        return None
    return BookQuote(book=book, home_odds=int(home_price), away_odds=int(away_price))


def _build_totals_quote(book: str, outcomes: list[dict]) -> Optional[TotalsQuote]:
    over_o = next((o for o in outcomes if o.get("name") == "Over"), None)
    under_o = next((o for o in outcomes if o.get("name") == "Under"), None)
    if not over_o or not under_o:
        return None

    over_point = over_o.get("point")
    under_point = under_o.get("point")
    if over_point is None or under_point is None or over_point != under_point:
        return None

    over_price = over_o.get("price")
    under_price = under_o.get("price")
    if not _valid_price(over_price) or not _valid_price(under_price):
        return None

    return TotalsQuote(
        book=book,
        point=float(over_point),
        over_odds=int(over_price),
        under_odds=int(under_price),
    )


def _build_spread_quote(
    book: str, outcomes: list[dict], home_team: str
) -> Optional[SpreadQuote]:
    home_o = next((o for o in outcomes if o.get("name") == home_team), None)
    if not home_o:
        return None
    point = home_o.get("point")
    price = home_o.get("price")
    if point is None or not _valid_price(price):
        return None
    return SpreadQuote(book=book, point=float(point), home_odds=int(price))


def _game_is_valid(game: OddsGame) -> bool:
    """Exclusion gate applied in get_odds(): needs >= MIN_BOOKS coherent h2h
    quotes and must not have already started."""
    if len(game.h2h) < MIN_BOOKS:
        return False
    commence = game.commence_time
    if commence.tzinfo is None:
        commence = commence.replace(tzinfo=timezone.utc)
    return commence > datetime.now(timezone.utc)
