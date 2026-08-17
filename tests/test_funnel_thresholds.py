"""Tests for config funnel thresholds and per-sport odds bands."""
import config


def test_min_ev_threshold_is_zero():
    assert config.MIN_EV_THRESHOLD == 0.0


def test_max_daily_exposure_is_twenty_pct():
    assert config.MAX_DAILY_EXPOSURE_PCT == 0.20


def test_default_odds_band():
    assert config.ODDS_MIN_AMERICAN == -200
    assert config.ODDS_MAX_AMERICAN == 300


def test_pick_caps():
    assert config.MAX_PICKS_PER_SPORT == 5
    assert config.MAX_PICKS_PER_DAY == 12


def test_odds_band_for_default_sport():
    assert config.odds_band_for("nba") == (-200, 300)


def test_odds_band_for_mlb_uses_default():
    assert config.odds_band_for("mlb") == (-200, 300)


def test_odds_band_for_override(monkeypatch):
    """A configured sport gets its own band, not the default.

    Monkeypatched rather than asserted against live config: these tests cover
    the override MECHANISM, and pinning them to whichever sports happen to be
    configured makes an unrelated config edit fail them. That is exactly what
    happened when F1 — their original fixture — was retired.
    """
    monkeypatch.setattr(config, "SPORT_ODDS_OVERRIDES", {"widesport": (-200, 1000)})
    assert config.odds_band_for("widesport") == (-200, 1000)


def test_odds_band_for_is_case_insensitive(monkeypatch):
    monkeypatch.setattr(config, "SPORT_ODDS_OVERRIDES", {"widesport": (-200, 1000)})
    assert config.odds_band_for("WIDESPORT") == (-200, 1000)


def test_odds_band_for_unknown_sport_default():
    assert config.odds_band_for("cricket") == (-200, 300)
