"""Check runner: evaluates all five checks against a poll and persists the results."""

from checks.runner import run_checks
from collectors.base import PollResult

EXPECTED_CHECKS = {"freshness", "completeness", "schema_drift", "volume_anomaly", "latency"}


def test_all_five_checks_run_and_persist(temp_db, poll):
    poll_row = poll()
    poll_id = temp_db.insert_poll(poll_row)
    results = run_checks(poll_row, poll_id)

    assert {r["check_name"] for r in results} == EXPECTED_CHECKS
    stored = temp_db.recent_check_results()
    assert {r["check_name"] for r in stored} == EXPECTED_CHECKS
    assert all(r["poll_id"] == poll_id for r in stored)


def test_the_poll_under_test_is_excluded_from_its_own_baseline(temp_db, poll):
    """Otherwise a poll would be compared against itself and schema drift could never fire."""
    poll_row = poll()
    poll_id = temp_db.insert_poll(poll_row)
    results = {r["check_name"]: r for r in run_checks(poll_row, poll_id)}
    assert "baseline established" in results["schema_drift"]["message"]


def test_schema_drift_is_detected_against_the_previous_stored_poll(temp_db, poll):
    baseline = poll(ts=1000.0)
    temp_db.insert_poll(baseline)

    drifted_schema = dict(baseline["schema_json"])
    del drifted_schema["gasLimit"]
    current = poll(ts=1001.0, schema_json=drifted_schema)
    poll_id = temp_db.insert_poll(current)

    results = {r["check_name"]: r for r in run_checks(current, poll_id)}
    assert results["schema_drift"]["severity"] == "crit"
    assert "gasLimit" in results["schema_drift"]["message"]


def test_failed_polls_are_not_used_as_baseline(temp_db, poll):
    """A failed poll has no schema, so treating it as the previous poll would
    report every field as removed."""
    temp_db.insert_poll(poll(ts=1000.0))
    temp_db.insert_poll(
        PollResult(chain="ethereum", ts=1001.0, success=False, error="timeout").to_row()
    )
    current = poll(ts=1002.0)
    poll_id = temp_db.insert_poll(current)

    results = {r["check_name"]: r for r in run_checks(current, poll_id)}
    assert results["schema_drift"]["severity"] == "ok"


def test_a_failed_poll_still_produces_a_full_result_set(temp_db):
    """Every check has to report on a failed poll; silence would read as healthy."""
    row = PollResult(
        chain="ethereum", ts=1000.0, success=False, error="connection reset"
    ).to_row()
    poll_id = temp_db.insert_poll(row)
    results = run_checks(row, poll_id)
    assert {r["check_name"] for r in results} == EXPECTED_CHECKS
    assert all(r["severity"] == "crit" for r in results)
