"""Volume anomaly check: z-score of transfer_count against a rolling baseline."""

import config
from checks.volume_anomaly import check_volume_anomaly


def history(counts, poll_factory):
    return [poll_factory(transfer_count=c) for c in counts]


def test_insufficient_baseline_stays_quiet(poll):
    """Fewer than VOLUME_MIN_SAMPLES points must not fire, however extreme the value."""
    result = check_volume_anomaly(poll(transfer_count=10_000), history([40, 41], poll))
    assert result["severity"] == "ok"
    assert "insufficient baseline data" in result["message"]
    assert result["value"] is None


def test_value_near_the_mean_is_ok(poll):
    result = check_volume_anomaly(poll(transfer_count=41), history([40, 41, 42, 39, 40, 41], poll))
    assert result["severity"] == "ok"
    assert abs(result["value"]) < config.VOLUME_Z_WARN


def test_moderate_outlier_warns(poll):
    baseline = [40, 41, 39, 40, 41, 39]
    result = check_volume_anomaly(poll(transfer_count=43), history(baseline, poll))
    assert result["severity"] == "warn"
    assert config.VOLUME_Z_WARN < abs(result["value"]) <= config.VOLUME_Z_CRIT


def test_extreme_outlier_crits(poll):
    baseline = [40, 41, 39, 40, 41, 39]
    result = check_volume_anomaly(poll(transfer_count=100), history(baseline, poll))
    assert result["severity"] == "crit"
    assert result["value"] > config.VOLUME_Z_CRIT


def test_drop_to_zero_crits(poll):
    """A feed going silent is as much a signal as a spike; z-scores are two-sided."""
    baseline = [40, 41, 39, 40, 41, 39]
    result = check_volume_anomaly(poll(transfer_count=0), history(baseline, poll))
    assert result["severity"] == "crit"
    assert result["value"] < 0


def test_flat_baseline_treats_any_change_as_crit(poll):
    """stdev == 0 makes the z-score undefined; any departure from a dead-flat
    baseline is the interesting event, so it is forced past the crit threshold."""
    flat = history([40, 40, 40, 40, 40, 40], poll)
    assert check_volume_anomaly(poll(transfer_count=40), flat)["severity"] == "ok"
    assert check_volume_anomaly(poll(transfer_count=41), flat)["severity"] == "crit"


def test_baseline_is_capped_at_the_window(poll):
    """Only the most recent VOLUME_BASELINE_WINDOW polls count, so an old regime
    shift ages out of the baseline instead of skewing it forever."""
    window = config.VOLUME_BASELINE_WINDOW
    recent = [500] * window
    ancient = [1] * 10
    result = check_volume_anomaly(poll(transfer_count=500), history(recent + ancient, poll))
    assert result["severity"] == "ok"
    assert f"n={window}" in result["message"]


def test_history_entries_without_a_count_are_skipped(poll):
    """A getLogs hiccup leaves transfer_count null; those polls must not enter the baseline."""
    mixed = history([40, 41, 39, 40, 41, 39], poll) + [poll(transfer_count=None)] * 5
    result = check_volume_anomaly(poll(transfer_count=41), mixed)
    assert "n=6" in result["message"]


def test_missing_current_count_warns(poll):
    result = check_volume_anomaly(poll(transfer_count=None), history([40] * 6, poll))
    assert result["severity"] == "warn"
    assert result["value"] is None


def test_failed_poll_is_crit(poll):
    result = check_volume_anomaly(poll(success=False, error="timeout", transfer_count=None), [])
    assert result["severity"] == "crit"
    assert "timeout" in result["message"]
