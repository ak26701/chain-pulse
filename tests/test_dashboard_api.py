"""Dashboard HTTP API, driven through Flask's test client against a temp store."""

import pytest

from collectors.base import PollResult
from dashboard.server import app


@pytest.fixture
def client(temp_db):
    app.config.update(TESTING=True)
    with app.test_client() as c:
        yield c


def seed(temp_db, chain, ts, block_number, checks):
    poll_id = temp_db.insert_poll(
        PollResult(
            chain=chain,
            ts=ts,
            success=True,
            latency_ms=250.0,
            block_number=block_number,
            block_timestamp=int(ts) - 10,
            transfer_count=40,
            schema_json={"number": "str"},
        ).to_row()
    )
    temp_db.insert_check_results(
        poll_id,
        chain,
        ts,
        [
            {
                "check_name": name,
                "severity": severity,
                "rule": f"{name} rule",
                "message": f"{name} message",
                "value": 1.0,
                "threshold": 2.0,
            }
            for name, severity in checks.items()
        ],
    )
    return poll_id


def test_index_serves_the_dashboard_page(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"<html" in resp.data.lower()


def test_health_is_empty_before_any_poll(client):
    assert client.get("/api/health").get_json() == {}


def test_health_reports_the_worst_check_as_the_overall_status(client, temp_db):
    seed(temp_db, "ethereum", 1000.0, 100, {"freshness": "ok", "latency": "warn", "completeness": "crit"})
    body = client.get("/api/health").get_json()

    assert body["ethereum"]["overall_severity"] == "crit"
    assert body["ethereum"]["overall_light"] == "red"
    assert set(body["ethereum"]["checks"]) == {"freshness", "latency", "completeness"}
    assert body["ethereum"]["checks"]["latency"]["message"] == "latency message"
    assert body["ethereum"]["last_block_number"] == 100


def test_health_maps_severities_to_light_colours(client, temp_db):
    seed(temp_db, "ethereum", 1000.0, 100, {"freshness": "ok"})
    seed(temp_db, "solana", 1000.0, 200, {"freshness": "warn"})
    body = client.get("/api/health").get_json()
    assert body["ethereum"]["overall_light"] == "green"
    assert body["solana"]["overall_light"] == "yellow"


def test_health_reflects_only_the_latest_evaluation(client, temp_db):
    """A resolved incident must clear the card rather than pinning it red forever."""
    seed(temp_db, "ethereum", 1000.0, 100, {"freshness": "crit"})
    seed(temp_db, "ethereum", 1001.0, 101, {"freshness": "ok"})
    body = client.get("/api/health").get_json()
    assert body["ethereum"]["overall_severity"] == "ok"


def test_incidents_returns_only_warn_and_crit_newest_first(client, temp_db):
    seed(temp_db, "ethereum", 1000.0, 100, {"freshness": "ok", "latency": "warn"})
    seed(temp_db, "ethereum", 1001.0, 101, {"freshness": "crit"})
    rows = client.get("/api/incidents").get_json()

    assert [r["check_name"] for r in rows] == ["freshness", "latency"]
    assert {r["severity"] for r in rows} == {"crit", "warn"}


def test_incidents_respects_the_limit_parameter(client, temp_db):
    for i in range(5):
        seed(temp_db, "ethereum", 1000.0 + i, 100 + i, {"latency": "warn"})
    assert len(client.get("/api/incidents?limit=2").get_json()) == 2


def test_timeseries_is_oldest_first_and_drops_the_schema_blob(client, temp_db):
    seed(temp_db, "ethereum", 1000.0, 100, {"freshness": "ok"})
    seed(temp_db, "ethereum", 1001.0, 101, {"freshness": "ok"})
    rows = client.get("/api/timeseries/ethereum").get_json()

    assert [r["block_number"] for r in rows] == [100, 101]
    assert all("schema_json" not in r for r in rows)
    assert rows[0]["latency_ms"] == 250.0


def test_timeseries_for_an_unknown_chain_is_empty(client):
    assert client.get("/api/timeseries/bitcoin").get_json() == []


def test_chains_lists_every_polled_chain(client, temp_db):
    seed(temp_db, "solana", 1000.0, 200, {"freshness": "ok"})
    seed(temp_db, "ethereum", 1001.0, 100, {"freshness": "ok"})
    assert client.get("/api/chains").get_json() == ["ethereum", "solana"]
