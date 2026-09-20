import pytest

from interlock.errors import GateClosed
from interlock.gate import decide

NOW = 1_000_000.0


def state(**severities):
    """Build a latest_assertion_state map at NOW with the given severities."""
    return {
        a_id: {
            "assertion_id": a_id, "type": "range", "severity": severity,
            "message": f"{a_id} is {severity}", "rule": f"rule for {a_id}", "ts": NOW,
        }
        for a_id, severity in severities.items()
    }


GATED = ("reachable", "fields", "fresh", "sane", "advances")
ALL_OK = {a: "ok" for a in GATED}


def test_all_ok_allows(contract):
    decision = decide(contract, state(**ALL_OK), now=NOW)
    assert decision.allow and decision.severity == "ok" and decision.reasons == []


def test_crit_blocks_and_names_the_assertion(contract):
    decision = decide(contract, state(**{**ALL_OK, "sane": "crit"}), now=NOW)
    assert not decision.allow and decision.severity == "crit"
    assert any("sane" in r for r in decision.reasons)
    assert decision.failing[0]["assertion_id"] == "sane"


def test_warn_does_not_block_under_block_on_crit(contract):
    decision = decide(contract, state(**{**ALL_OK, "sane": "warn"}), now=NOW)
    assert decision.allow and decision.severity == "warn"


def test_block_on_warn_is_stricter(contract):
    strict = type(contract)(**{**contract.__dict__,
                               "gate": type(contract.gate)(**{**contract.gate.__dict__,
                                                              "policy": "block_on_warn"})})
    assert not decide(strict, state(**{**ALL_OK, "sane": "warn"}), now=NOW).allow


def test_advisory_never_blocks_but_still_reports(contract):
    advisory = type(contract)(**{**contract.__dict__,
                                 "gate": type(contract.gate)(**{**contract.gate.__dict__,
                                                                "policy": "advisory"})})
    decision = decide(advisory, state(**{**ALL_OK, "sane": "crit"}), now=NOW)
    assert decision.allow and decision.severity == "crit"
    assert decision.reasons, "advisory must still say what is wrong"


def test_ungated_assertions_do_not_block(contract):
    # `typical` (zscore) is deliberately outside this contract's gate list.
    decision = decide(contract, {**state(**ALL_OK), **state(typical="crit")}, now=NOW)
    assert decision.allow


def test_a_stale_verdict_fails_closed_by_default(contract):
    decision = decide(contract, state(**ALL_OK), now=NOW + 3600)
    assert not decision.allow and decision.stale
    assert "staleness limit" in decision.reasons[0]


def test_fail_open_is_available_but_must_be_asked_for(contract):
    lenient = type(contract)(**{**contract.__dict__,
                                "gate": type(contract.gate)(**{**contract.gate.__dict__,
                                                               "on_stale": "allow"})})
    decision = decide(lenient, state(**ALL_OK), now=NOW + 3600)
    assert decision.allow and decision.stale


def test_never_observed_blocks(contract):
    decision = decide(contract, {}, now=NOW)
    assert not decision.allow and decision.severity == "unknown" and decision.stale
    assert "no verdict has ever been recorded" in decision.reasons[0]


def test_partially_observed_source_names_what_is_missing(contract):
    decision = decide(contract, state(reachable="ok"), now=NOW)
    assert any("no recorded result yet" in r for r in decision.reasons)


def test_decision_serializes_for_the_api(contract):
    payload = decide(contract, state(**ALL_OK), now=NOW).to_dict()
    assert set(payload) >= {"source_id", "allow", "severity", "policy", "reasons", "stale"}


def test_local_client_raises_with_the_full_decision(contract, store):
    from interlock.client import LocalGateClient
    client = LocalGateClient([contract], store=store)
    with pytest.raises(GateClosed) as e:
        client.require(contract.id)  # nothing observed yet
    assert e.value.decision.source_id == contract.id
    assert not client.allowed(contract.id)


def test_local_client_rejects_an_unknown_source(contract, store):
    from interlock.client import LocalGateClient
    decision = LocalGateClient([contract], store=store).decision("not-a-source")
    assert not decision.allow and "no contract loaded" in decision.reasons[0]


def test_http_client_fails_closed_when_the_gate_is_unreachable():
    from interlock.client import InterlockClient
    client = InterlockClient(base_url="http://127.0.0.1:1", timeout=0.2)
    decision = client.decision("anything")
    assert not decision.allow and "failing closed" in decision.reasons[0]


def test_http_client_fail_open_is_opt_in():
    from interlock.client import InterlockClient
    client = InterlockClient(base_url="http://127.0.0.1:1", timeout=0.2, fail_open=True)
    assert client.decision("anything").allow
