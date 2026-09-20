import json

import pytest

from interlock.assertions import evaluate
from store.db import SchemaVersionError


def test_roundtrip_observation_and_assertions(store, contract, observation_factory):
    store.upsert_source(contract)
    observation = observation_factory()
    results = evaluate(contract, observation, [])

    store.insert_observation(observation)
    assert observation.id is not None
    store.insert_assertion_results(observation.id, contract.id, observation.ts, results)

    loaded = store.recent_observations(contract.id)
    assert len(loaded) == 1
    assert loaded[0].metrics == observation.metrics
    assert loaded[0].schema == observation.schema
    assert loaded[0].success is True

    latest = store.latest_assertion_state(contract.id)
    assert set(latest) == {a.id for a in contract.assertions}


def test_latest_assertion_state_takes_the_newest_row(store, contract, observation_factory):
    store.upsert_source(contract)
    for ts, severity in ((1000.0, "crit"), (2000.0, "ok")):
        observation = observation_factory(ts=ts)
        store.insert_observation(observation)
        store.insert_assertion_results(observation.id, contract.id, ts, [{
            "assertion_id": "sane", "type": "range", "severity": severity,
            "rule": "r", "message": f"at {ts}", "value": 1.0, "threshold": 2.0,
        }])
    assert store.latest_assertion_state(contract.id)["sane"]["severity"] == "ok"


def test_recent_observations_is_newest_first_and_can_filter_failures(store, contract, observation_factory):
    store.upsert_source(contract)
    for ts in (1000.0, 2000.0, 3000.0):
        store.insert_observation(observation_factory(ts=ts))
    from tests.conftest import make_observation
    store.insert_observation(make_observation(contract, ts=4000.0, success=False, error="down"))

    everything = store.recent_observations(contract.id, limit=10)
    assert [o.ts for o in everything] == [4000.0, 3000.0, 2000.0, 1000.0]
    successes = store.recent_observations(contract.id, limit=10, successful_only=True)
    assert [o.ts for o in successes] == [3000.0, 2000.0, 1000.0]


def test_observation_series_is_oldest_first_with_metrics_inlined(store, contract, observation_factory):
    store.upsert_source(contract)
    for ts in (3000.0, 1000.0, 2000.0):
        store.insert_observation(observation_factory(ts=ts, metrics={"price": ts / 10}))
    series = store.observation_series(contract.id)
    assert [row["ts"] for row in series] == [1000.0, 2000.0, 3000.0]
    assert series[0]["price"] == 100.0 and "latency_ms" in series[0]


def test_upsert_source_records_a_contract_hash_change(store, contract):
    store.upsert_source(contract)
    assert store.known_sources()[0]["contract_hash"] == contract.content_hash

    changed = type(contract)(**{**contract.__dict__, "content_hash": "deadbeef", "tier": "standard"})
    store.upsert_source(changed)
    sources = store.known_sources()
    assert len(sources) == 1 and sources[0]["contract_hash"] == "deadbeef"


def test_ledger_appends_link_and_verify(store, contract, observation_factory):
    store.upsert_source(contract)
    for ts in range(1000, 1010):
        observation = observation_factory(ts=float(ts))
        results = evaluate(contract, observation, [])
        store.insert_observation(observation)
        store.append_ledger_entry(observation, results, "ok")

    entries = store.ledger_entries(limit=100, oldest_first=True)
    assert [e["seq"] for e in entries] == list(range(1, 11))
    assert all(entries[i]["prev_hash"] == entries[i - 1]["entry_hash"] for i in range(1, 10))
    assert store.verify_ledger().valid
    assert store.ledger_tip()["seq"] == 10


def test_verify_ledger_catches_an_edit_to_history(store, contract, observation_factory):
    store.upsert_source(contract)
    for ts in range(1000, 1006):
        observation = observation_factory(ts=float(ts))
        store.insert_observation(observation)
        store.append_ledger_entry(observation, evaluate(contract, observation, []), "ok")

    conn = store.get_conn()
    row = conn.execute("SELECT payload_json FROM ledger WHERE seq = 3").fetchone()
    doctored = json.loads(row["payload_json"])
    doctored["verdict"] = "ok-honest"
    conn.execute("UPDATE ledger SET payload_json = ? WHERE seq = 3",
                 (json.dumps(doctored, sort_keys=True, separators=(",", ":")),))
    conn.commit()

    result = store.verify_ledger()
    assert not result.valid and result.broken_at_seq == 3


def test_partial_verification_is_anchored_and_marked_as_such(store, contract, observation_factory):
    store.upsert_source(contract)
    for ts in range(1000, 1020):
        observation = observation_factory(ts=float(ts))
        store.insert_observation(observation)
        store.append_ledger_entry(observation, evaluate(contract, observation, []), "ok")

    partial = store.verify_ledger(limit=5)
    assert partial.valid and not partial.from_genesis and partial.entries_checked == 5
    assert store.verify_ledger().from_genesis


def test_incompatible_schema_version_refuses_to_open(store, contract, monkeypatch):
    conn = store.get_conn()
    conn.execute("UPDATE meta SET value = '99' WHERE key = 'schema_version'")
    conn.commit()
    with pytest.raises(SchemaVersionError):
        store.init_db()
