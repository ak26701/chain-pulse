"""SQLite store: round-tripping polls and check results, and the read helpers
the checks and dashboard depend on."""

import pytest

from collectors.base import PollResult, schema_snapshot


def make_poll(db, chain="ethereum", ts=1000.0, **overrides):
    row = PollResult(chain=chain, ts=ts, success=True, **overrides).to_row()
    return db.insert_poll(row), row


def test_poll_round_trips_including_schema_json(temp_db):
    _, row = make_poll(
        temp_db,
        latency_ms=123.4,
        block_number=18_000_000,
        schema_json={"number": "str", "transactions": "list"},
    )
    stored = temp_db.last_successful_poll("ethereum")
    assert stored["block_number"] == 18_000_000
    assert stored["latency_ms"] == pytest.approx(123.4)
    assert stored["schema_json"] == row["schema_json"]


def test_recent_polls_are_newest_first(temp_db):
    for i, ts in enumerate([1000.0, 1001.0, 1002.0]):
        make_poll(temp_db, ts=ts, block_number=100 + i)
    rows = temp_db.recent_polls("ethereum", limit=10)
    assert [r["block_number"] for r in rows] == [102, 101, 100]


def test_recent_polls_respects_the_limit(temp_db):
    for i in range(10):
        make_poll(temp_db, ts=1000.0 + i)
    assert len(temp_db.recent_polls("ethereum", limit=3)) == 3


def test_recent_polls_can_exclude_failures(temp_db):
    make_poll(temp_db, ts=1000.0, block_number=100)
    temp_db.insert_poll(
        PollResult(chain="ethereum", ts=1001.0, success=False, error="timeout").to_row()
    )
    assert len(temp_db.recent_polls("ethereum", successful_only=True)) == 1
    assert len(temp_db.recent_polls("ethereum", successful_only=False)) == 2


def test_polls_are_scoped_per_chain(temp_db):
    make_poll(temp_db, chain="ethereum", ts=1000.0, block_number=100)
    make_poll(temp_db, chain="solana", ts=1001.0, block_number=200)
    assert temp_db.last_successful_poll("ethereum")["block_number"] == 100
    assert temp_db.last_successful_poll("solana")["block_number"] == 200
    assert temp_db.distinct_chains() == ["ethereum", "solana"]


def test_last_successful_poll_is_none_on_an_empty_store(temp_db):
    assert temp_db.last_successful_poll("ethereum") is None


def test_malformed_schema_json_degrades_to_an_empty_dict(temp_db):
    """A corrupt row must not take down the checks that read it."""
    poll_id, _ = make_poll(temp_db)
    temp_db.get_conn().execute(
        "UPDATE polls SET schema_json = 'not json' WHERE id = ?", (poll_id,)
    )
    assert temp_db.last_successful_poll("ethereum")["schema_json"] == {}


def check_result(name="freshness", severity="ok", value=1.0):
    return {
        "check_name": name,
        "severity": severity,
        "rule": "a rule",
        "message": "a message",
        "value": value,
        "threshold": 2.0,
    }


def test_check_results_round_trip(temp_db):
    poll_id, _ = make_poll(temp_db)
    temp_db.insert_check_results(poll_id, "ethereum", 1000.0, [check_result(), check_result("latency")])
    rows = temp_db.recent_check_results()
    assert {r["check_name"] for r in rows} == {"freshness", "latency"}
    assert all(r["poll_id"] == poll_id for r in rows)


def test_inserting_an_empty_result_list_is_a_no_op(temp_db):
    poll_id, _ = make_poll(temp_db)
    temp_db.insert_check_results(poll_id, "ethereum", 1000.0, [])
    assert temp_db.recent_check_results() == []


def test_recent_check_results_filters_by_severity(temp_db):
    poll_id, _ = make_poll(temp_db)
    temp_db.insert_check_results(
        poll_id,
        "ethereum",
        1000.0,
        [
            check_result("freshness", "ok"),
            check_result("latency", "warn"),
            check_result("volume_anomaly", "crit"),
        ],
    )
    incidents = temp_db.recent_check_results(severity_in=["warn", "crit"])
    assert {r["check_name"] for r in incidents} == {"latency", "volume_anomaly"}


def test_recent_check_results_filters_by_chain(temp_db):
    eth_id, _ = make_poll(temp_db, chain="ethereum", ts=1000.0)
    sol_id, _ = make_poll(temp_db, chain="solana", ts=1001.0)
    temp_db.insert_check_results(eth_id, "ethereum", 1000.0, [check_result()])
    temp_db.insert_check_results(sol_id, "solana", 1001.0, [check_result()])
    rows = temp_db.recent_check_results(chain="solana")
    assert len(rows) == 1 and rows[0]["chain"] == "solana"


def test_latest_check_per_name_keeps_only_the_newest(temp_db):
    """The health card reads one row per check, so older evaluations must not survive."""
    for ts, severity in [(1000.0, "crit"), (1001.0, "ok")]:
        poll_id, _ = make_poll(temp_db, ts=ts)
        temp_db.insert_check_results(poll_id, "ethereum", ts, [check_result("freshness", severity)])
    latest = temp_db.latest_check_per_name("ethereum")
    assert set(latest) == {"freshness"}
    assert latest["freshness"]["severity"] == "ok"


def test_latest_check_per_name_ignores_other_chains(temp_db):
    poll_id, _ = make_poll(temp_db, chain="solana", ts=1000.0)
    temp_db.insert_check_results(poll_id, "solana", 1000.0, [check_result()])
    assert temp_db.latest_check_per_name("ethereum") == {}


def test_poll_history_for_chart_is_oldest_first_and_includes_failures(temp_db):
    make_poll(temp_db, ts=1000.0, block_number=100)
    temp_db.insert_poll(PollResult(chain="ethereum", ts=1001.0, success=False, error="x").to_row())
    make_poll(temp_db, ts=1002.0, block_number=101)
    rows = temp_db.poll_history_for_chart("ethereum")
    assert [r["ts"] for r in rows] == [1000.0, 1001.0, 1002.0]


def test_schema_snapshot_maps_field_names_to_type_names():
    snapshot = schema_snapshot({"number": "0x1", "transactions": [], "size": 3, "extra": None})
    assert snapshot == {"number": "str", "transactions": "list", "size": "int", "extra": "NoneType"}
