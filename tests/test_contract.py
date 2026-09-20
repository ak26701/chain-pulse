import pytest

from interlock.contract import load_contracts, parse_contract
from interlock.errors import ContractError

BASE = {
    "apiVersion": "interlock/v1",
    "id": "s",
    "source": {"type": "http_json", "url": "http://x.invalid"},
    "poll": {"interval_sec": 5},
    "metrics": {"m": "$.m"},
    "assertions": [{"id": "a", "type": "range", "metric": "m", "max": 10}],
}


def with_(**overrides):
    return {**BASE, **overrides}


def test_minimal_contract_parses():
    c = parse_contract(BASE)
    assert c.id == "s" and c.gate.policy == "block_on_crit" and c.content_hash


def test_content_hash_tracks_changes():
    a = parse_contract(BASE).content_hash
    b = parse_contract(with_(assertions=[{"id": "a", "type": "range", "metric": "m", "max": 11}])).content_hash
    assert a != b, "a loosened threshold must change the contract hash"


@pytest.mark.parametrize("raw,fragment", [
    (with_(apiVersion="interlock/v2"), "apiVersion"),
    (with_(id=""), "'id' is required"),
    (with_(tier="vital"), "tier must be one of"),
    (with_(poll={"interval_sec": 0}), "positive number"),
    (with_(source={"type": "http_json"}), "needs a 'url'"),
    (with_(source={"type": "ftp"}), "unsupported source.type"),
    (with_(source={"type": "native:"}), "collector name"),
    (with_(source={"type": "http_json", "url": "u", "method": "DELETE"}), "must be GET or POST"),
    (with_(metrics={"m": "not-a-path"}), "must start with '$'"),
    (with_(metrics={"m": {"path": "$.m", "format": "roman"}}), "format must be one of"),
    (with_(assertions=[{"type": "vibes"}]), "unknown assertion type"),
    (with_(assertions=[{"type": "range", "metric": "ghost", "max": 1}]), "not declared in 'metrics'"),
    (with_(assertions=[{"type": "range", "metric": "m"}]), "at least one of 'min' / 'max'"),
    (with_(assertions=[{"type": "zscore"}]), "missing required parameter 'metric'"),
    (with_(assertions=[{"type": "range", "metric": "m", "max": 1, "typo": 2}]), "unknown parameter"),
    (with_(assertions=[{"id": "d", "type": "availability"}, {"id": "d", "type": "latency"}]), "duplicate assertion id"),
    (with_(assertions=[{"type": "required_fields", "fields": []}]), "non-empty list"),
    (with_(assertions=[{"type": "required_fields", "fields": {"f": "int64"}}]), "unknown type"),
    (with_(assertions=[{"type": "availability", "severity": "bad"}]), "severity must be one of"),
    (with_(gate={"policy": "block_on_vibes"}), "gate.policy must be one of"),
    (with_(gate={"on_stale": "shrug"}), "gate.on_stale must be one of"),
    (with_(gate={"stale_after_sec": -1}), "positive number"),
    (with_(gate={"assertions": ["ghost"]}), "unknown assertion"),
    (with_(assertions=[]), "non-empty list"),
])
def test_invalid_contracts_are_rejected_at_load(raw, fragment):
    with pytest.raises(ContractError) as e:
        parse_contract(raw)
    assert fragment in str(e.value), f"expected {fragment!r} in {e.value}"


def test_required_fields_accepts_both_forms():
    listed = parse_contract(with_(assertions=[{"type": "required_fields", "fields": ["a", "b"]}]))
    assert listed.assertions[0].params["fields"] == {"a": None, "b": None}
    typed = parse_contract(with_(assertions=[
        {"type": "required_fields", "fields": {"a": "str", "b": ["int", "float"]}}
    ]))
    assert typed.assertions[0].params["fields"] == {"a": ("str",), "b": ("int", "float")}


def test_gate_defaults_to_every_assertion():
    c = parse_contract(with_(assertions=[
        {"id": "x", "type": "availability"}, {"id": "y", "type": "latency"},
    ]))
    assert c.gated_assertion_ids() == ("x", "y")


def test_shipped_contracts_all_load():
    contracts = load_contracts("contracts")
    assert {c.id for c in contracts} >= {
        "ethereum-mainnet-usdc", "solana-mainnet-usdc",
        "ecb-fx-reference-rates", "demo-mock-pricing",
    }
    for c in contracts:
        assert c.assertions and c.gated_assertion_ids()
        assert any(a.type == "availability" for a in c.assertions), \
            f"{c.id} has no availability assertion"


def test_duplicate_ids_across_files_are_rejected(tmp_path):
    body = (
        "apiVersion: interlock/v1\nid: dupe\n"
        "source: {type: http_json, url: 'http://x.invalid'}\n"
        "poll: {interval_sec: 5}\nassertions: [{type: availability}]\n"
    )
    (tmp_path / "a.yaml").write_text(body)
    (tmp_path / "b.yaml").write_text(body)
    with pytest.raises(ContractError) as e:
        load_contracts(str(tmp_path))
    assert "duplicate contract id" in str(e.value)


def test_missing_directory_is_an_error():
    with pytest.raises(ContractError):
        load_contracts("contracts/does-not-exist")
