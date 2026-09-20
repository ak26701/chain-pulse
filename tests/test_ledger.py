import pytest

from interlock.ledger import (
    GENESIS_HASH, build_payload, canonical_json, hash_entry, schema_fingerprint, verify_chain,
)


def chain(n, start_seq=1):
    entries, prev = [], GENESIS_HASH
    for i in range(n):
        payload = canonical_json({"seq": start_seq + i, "v": i * 1.5})
        entry_hash = hash_entry(prev, payload)
        entries.append({
            "seq": start_seq + i, "prev_hash": prev,
            "entry_hash": entry_hash, "payload_json": payload,
        })
        prev = entry_hash
    return entries


def test_canonical_json_is_order_independent():
    assert canonical_json({"b": 1, "a": 2}) == canonical_json({"a": 2, "b": 1})


def test_intact_chain_verifies_from_genesis():
    result = verify_chain(chain(20))
    assert result and result.from_genesis and result.entries_checked == 20
    assert "from genesis" in result.claim


def test_empty_ledger_is_vacuously_valid():
    result = verify_chain([])
    assert result.valid and result.tip_hash == GENESIS_HASH


def test_edited_payload_is_detected():
    entries = chain(10)
    entries[4] = {**entries[4], "payload_json": canonical_json({"seq": 5, "v": 99999})}
    result = verify_chain(entries)
    assert not result and result.broken_at_seq == 5
    assert "does not match its hash" in result.reason


def test_deleted_entry_is_detected_as_a_gap():
    entries = [e for e in chain(10) if e["seq"] != 6]
    result = verify_chain(entries)
    assert not result and result.broken_at_seq == 7


def test_reordered_entries_are_detected():
    entries = chain(10)
    entries[3], entries[4] = entries[4], entries[3]
    assert not verify_chain(entries)


def test_appended_forgery_breaks_the_link():
    entries = chain(5)
    payload = canonical_json({"seq": 6, "v": "forged"})
    entries.append({
        "seq": 6, "prev_hash": GENESIS_HASH,
        "entry_hash": hash_entry(GENESIS_HASH, payload), "payload_json": payload,
    })
    result = verify_chain(entries)
    assert not result and result.broken_at_seq == 6


def test_a_suffix_needs_its_anchor_and_says_the_claim_is_weaker():
    entries = chain(10)
    unanchored = verify_chain(entries[5:])
    assert not unanchored, "a suffix must not verify against genesis"

    anchored = verify_chain(entries[5:], expected_prev=entries[4]["entry_hash"])
    assert anchored and not anchored.from_genesis
    assert "taken on trust" in anchored.claim


def test_schema_fingerprint_is_stable_and_sensitive():
    assert schema_fingerprint({"a": "int", "b": "str"}) == schema_fingerprint({"b": "str", "a": "int"})
    assert schema_fingerprint({"a": "int"}) != schema_fingerprint({"a": "str"})


def test_payload_commits_to_the_contract_and_the_verdict(contract, observation_factory):
    from interlock.assertions import evaluate
    observation = observation_factory()
    results = evaluate(contract, observation, [])
    payload = build_payload(observation, results, "ok")

    assert payload["contract_hash"] == contract.content_hash
    assert payload["verdict"] == "ok"
    assert payload["source_id"] == contract.id
    assert [a["id"] for a in payload["assertions"]] == sorted(a.id for a in contract.assertions)
    assert payload["schema_fingerprint"] == schema_fingerprint(observation.schema)


def test_payload_is_deterministic_regardless_of_assertion_order(contract, observation_factory):
    from interlock.assertions import evaluate
    observation = observation_factory()
    results = evaluate(contract, observation, [])
    forward = canonical_json(build_payload(observation, results, "ok"))
    reversed_ = canonical_json(build_payload(observation, list(reversed(results)), "ok"))
    assert forward == reversed_
