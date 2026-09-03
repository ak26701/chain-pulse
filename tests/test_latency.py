"""Latency check: absolute floor OR'd with an adaptive multiple of the rolling mean."""

import config
from checks.latency import check_latency


def history(latencies, poll_factory):
    return [poll_factory(latency_ms=v) for v in latencies]


def test_fast_response_is_ok(poll):
    result = check_latency(poll(latency_ms=200.0), history([200.0] * 6, poll))
    assert result["severity"] == "ok"
    assert result["value"] == 200.0


def test_absolute_warn_fires_without_a_baseline(poll):
    """The absolute floor is the safety net for a cold start with no history."""
    result = check_latency(poll(latency_ms=config.LATENCY_ABS_WARN_MS + 1), [])
    assert result["severity"] == "warn"
    assert "baseline not yet established" in result["message"]


def test_absolute_crit_fires_without_a_baseline(poll):
    result = check_latency(poll(latency_ms=config.LATENCY_ABS_CRIT_MS + 1), [])
    assert result["severity"] == "crit"


def test_relative_warn_fires_below_the_absolute_floor(poll):
    """A source that normally answers in 200ms taking 800ms is a real signal even
    though 800ms is nowhere near the 2000ms absolute floor."""
    result = check_latency(poll(latency_ms=800.0), history([200.0] * 6, poll))
    assert result["severity"] == "warn"
    assert result["value"] < config.LATENCY_ABS_WARN_MS


def test_relative_crit_fires_below_the_absolute_floor(poll):
    result = check_latency(poll(latency_ms=1500.0), history([200.0] * 6, poll))
    assert result["severity"] == "crit"
    assert result["value"] < config.LATENCY_ABS_WARN_MS


def test_worst_of_the_two_rules_wins(poll):
    """Absolute says crit, relative says ok (a chronically slow source): crit wins."""
    slow_baseline = history([config.LATENCY_ABS_CRIT_MS] * 6, poll)
    result = check_latency(poll(latency_ms=config.LATENCY_ABS_CRIT_MS + 1), slow_baseline)
    assert result["severity"] == "crit"


def test_short_history_disables_only_the_relative_rule(poll):
    """Under LATENCY_MIN_SAMPLES the adaptive rule stays off, but the floor still applies."""
    thin = history([200.0] * 2, poll)
    assert check_latency(poll(latency_ms=800.0), thin)["severity"] == "ok"
    assert check_latency(poll(latency_ms=7000.0), thin)["severity"] == "crit"


def test_baseline_is_capped_at_the_window(poll):
    window = config.LATENCY_BASELINE_WINDOW
    result = check_latency(poll(latency_ms=200.0), history([200.0] * (window + 15), poll))
    assert f"n={window}" in result["message"]


def test_missing_latency_is_crit(poll):
    result = check_latency(poll(latency_ms=None, success=False, error="DNS failure"), [])
    assert result["severity"] == "crit"
    assert "DNS failure" in result["message"]
    assert result["value"] is None
