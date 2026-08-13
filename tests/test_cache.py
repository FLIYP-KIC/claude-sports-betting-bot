"""pipeline/cache.py — disk TTL cache.

The contract that matters most here is "a cache must never take the pipeline
down": every failure mode degrades to a live call. The tests below pin that,
plus the two policy decisions that protect correctness — transient upstream
errors and empty results are never cached.
"""
from __future__ import annotations

import json

import pytest

import pipeline.cache as cache


@pytest.fixture(autouse=True)
def tmp_cache_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path / "cache")


def test_miss_then_hit_roundtrip():
    assert cache.get("k") == (False, None)

    cache.put("k", {"a": 1}, ttl=60)

    assert cache.get("k") == (True, {"a": 1})


def test_expired_entry_is_a_miss(monkeypatch):
    cache.put("k", "v", ttl=60)
    # Advance from the real clock — expires_at is an absolute epoch timestamp,
    # so a stub returning a small number would read as far in the past.
    real_time = cache.time.time
    monkeypatch.setattr(cache.time, "time", lambda: real_time() + 61)

    assert cache.get("k") == (False, None)


def test_cached_call_invokes_producer_once():
    calls = {"n": 0}

    def producer():
        calls["n"] += 1
        return ["data"]

    assert cache.cached_call("k", 60, producer) == ["data"]
    assert cache.cached_call("k", 60, producer) == ["data"]
    assert calls["n"] == 1, "second call must be served from cache"


def test_producer_exception_propagates_and_is_not_cached():
    def boom():
        raise RuntimeError("upstream down")

    with pytest.raises(RuntimeError):
        cache.cached_call("k", 60, boom)

    # Nothing pinned — a later good call must reach the producer.
    assert cache.cached_call("k", 60, lambda: ["fresh"]) == ["fresh"]


@pytest.mark.parametrize("empty", [[], {}, None, ""])
def test_empty_results_are_not_cached(empty):
    """An empty standings/schedule read is nearly always an upstream hiccup;
    caching it would suppress real fetches for the whole TTL."""
    assert cache.cached_call("k", 60, lambda: empty) == empty
    assert cache.get("k") == (False, None)


def test_corrupt_entry_degrades_to_miss():
    cache.put("k", "v", ttl=60)
    path = cache._path_for("k")
    path.write_text("{not json")

    assert cache.get("k") == (False, None)


def test_unwritable_cache_dir_does_not_raise(monkeypatch):
    def boom(*a, **k):
        raise OSError("read-only filesystem")

    monkeypatch.setattr(cache.Path, "mkdir", boom)

    cache.put("k", "v", ttl=60)  # must not raise
    assert cache.get("k") == (False, None)


def test_unserializable_value_does_not_raise():
    cache.put("k", {"fn": lambda: 1}, ttl=60)  # must not raise
    assert cache.get("k") == (False, None)


def test_keys_do_not_collide():
    cache.put("a", 1, ttl=60)
    cache.put("b", 2, ttl=60)

    assert cache.get("a") == (True, 1)
    assert cache.get("b") == (True, 2)


def test_clear_removes_entries():
    cache.put("a", 1, ttl=60)
    cache.put("b", 2, ttl=60)

    assert cache.clear() == 2
    assert cache.get("a") == (False, None)


def test_sweep_drops_only_expired(monkeypatch):
    cache.put("fresh", 1, ttl=10_000)
    cache.put("stale", 2, ttl=1)
    real_time = cache.time.time
    monkeypatch.setattr(cache.time, "time", lambda: real_time() + 5)

    cache._sweep()

    assert cache.get("fresh") == (True, 1)
    assert not cache._path_for("stale").exists()


def test_write_is_atomic_no_tmp_left_behind():
    cache.put("k", {"big": "value"}, ttl=60)

    leftovers = list(cache.CACHE_DIR.glob("*.tmp"))
    assert leftovers == [], "temp files must be renamed, not left behind"
    # And the stored file is valid JSON with the expected envelope.
    entry = json.loads(cache._path_for("k").read_text())
    assert "expires_at" in entry and entry["value"] == {"big": "value"}


def test_dataframe_like_value_does_not_crash_cached_call():
    """A pandas DataFrame raises on bool(), so a bare `if value:` in
    cached_call crashed the caller instead of declining to cache. Caught by
    live-testing the bullpen fetch, not by the earlier unit tests."""
    class Unboolable:
        def __bool__(self):
            raise ValueError("The truth value of a DataFrame is ambiguous.")
        def __len__(self):
            return 3

    value = Unboolable()

    assert cache.cached_call("k", 60, lambda: value) is value


def test_value_that_refuses_both_len_and_bool_is_treated_as_nonempty():
    class Hostile:
        def __bool__(self):
            raise ValueError("no")
        def __len__(self):
            raise TypeError("no")

    v = Hostile()
    assert cache.cached_call("k", 60, lambda: v) is v
