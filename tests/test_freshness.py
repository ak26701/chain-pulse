"""Freshness check: age = poll_time - block_timestamp against per-chain thresholds."""

import config
from checks.freshness import check_freshness


def test_recent_block_is_ok(poll):
    result = check_freshness(poll(block_timestamp=1_699_999_990))  # 10s old
    assert result["check_name"] == "freshness"
    assert result["severity"] == "ok"
    assert result["value"] == 10.0


def test_age_past_warn_threshold_warns(poll):
    warn = config.FRESHNESS_WARN_SEC["ethereum"]
    result = check_freshness(poll(block_timestamp=1_700_000_000 - (warn + 1)))
    assert result["severity"] == "warn"
    assert result["threshold"] == warn


def test_age_past_crit_threshold_crits(poll):
    crit = config.FRESHNESS_CRIT_SEC["ethereum"]
    result = check_freshness(poll(block_timestamp=1_700_000_000 - (crit + 1)))
    assert result["severity"] == "crit"
    assert result["threshold"] == crit


def test_exactly_at_threshold_does_not_fire(poll):
    """Thresholds are exclusive: the rule reads 'must stay under', so == is still ok."""
    warn = config.FRESHNESS_WARN_SEC["ethereum"]
    result = check_freshness(poll(block_timestamp=1_700_000_000 - warn))
    assert result["severity"] == "ok"


def test_solana_uses_its_own_thresholds(poll):
    """A 45s-old block is fine for Ethereum but a warn for Solana."""
    age = 45
    ts = 1_700_000_000.0
    eth = check_freshness(poll(chain="ethereum", ts=ts, block_timestamp=ts - age))
    sol = check_freshness(poll(chain="solana", ts=ts, block_timestamp=ts - age))
    assert eth["severity"] == "ok"
    assert sol["severity"] == "warn"


def test_failed_poll_is_crit(poll):
    result = check_freshness(poll(success=False, error="connection reset", block_timestamp=None))
    assert result["severity"] == "crit"
    assert "connection reset" in result["message"]


def test_successful_poll_without_timestamp_is_crit(poll):
    """Solana's getBlock can return a block with blockTime == null."""
    result = check_freshness(poll(chain="solana", block_timestamp=None))
    assert result["severity"] == "crit"
