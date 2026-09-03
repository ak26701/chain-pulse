"""Runs all observability checks against a freshly-collected poll and persists results.

Called once per poll from main.py. Each check is independent and failures in
one don't block the others.
"""

import store.db as db
from checks.completeness import check_completeness
from checks.freshness import check_freshness
from checks.latency import check_latency
from checks.schema_drift import check_schema_drift
from checks.volume_anomaly import check_volume_anomaly

_BASELINE_WINDOW = 30


def run_checks(poll_row: dict, poll_id: int) -> list:
    chain = poll_row["chain"]

    # history excludes the poll just inserted; used for baselines / regression checks
    history = db.recent_polls(chain, limit=_BASELINE_WINDOW, successful_only=True)
    history = [p for p in history if p["id"] != poll_id]
    previous = history[0] if history else None

    results = [
        check_freshness(poll_row),
        check_completeness(poll_row, previous),
        check_schema_drift(poll_row, previous),
        check_volume_anomaly(poll_row, history),
        check_latency(poll_row, history),
    ]

    db.insert_check_results(poll_id, chain, poll_row["ts"], results)
    return results
