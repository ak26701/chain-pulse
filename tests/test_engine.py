"""End-to-end: a real HTTP vendor, broken on purpose, through the whole pipeline."""

import pytest

import tools.mock_source as mock
from interlock.client import LocalGateClient
from interlock.contract import load_contract
from interlock.engine import SourceRunner, build_collector, history_window
from interlock.errors import ContractError, GateClosed


@pytest.fixture
def vendor():
    server, state = mock.serve(port=0)
    state.port = server.server_address[1]
    yield state
    server.shutdown()
    server.server_close()


@pytest.fixture
def live(store, vendor):
    """The demo contract, repointed at this test's ephemeral mock vendor."""
    base = load_contract("contracts/demo-mock-pricing.yaml")
    contract = type(base)(**{
        **base.__dict__,
        "source": {**base.source, "url": f"http://127.0.0.1:{vendor.port}/price"},
    })
    store.upsert_source(contract)
    return contract, SourceRunner(contract, store=store), LocalGateClient([contract], store=store)


def warm_up(runner, n=12):
    return [runner.cycle() for _ in range(n)]


def fired(result):
    return {r["assertion_id"] for r in result.flagged}


def test_healthy_feed_passes_and_is_committed(live, store):
    contract, runner, gate = live
    results = warm_up(runner)
    assert all(r.verdict == "ok" for r in results), [r.verdict for r in results]
    assert gate.allowed(contract.id)

    assert len(store.recent_observations(contract.id, limit=50)) == 12
    assert store.ledger_tip()["seq"] == 12
    assert store.verify_ledger().valid


@pytest.mark.parametrize("fault,expected_assertion", [
    ("error", "reachable"),
    ("schema_remove", "fields_present"),
    ("retype", "fields_present"),
    ("stale", "quote_fresh"),
    ("negative", "price_plausible"),
    ("jump", "price_no_jump"),
    ("desequence", "sequence_advances"),
])
def test_each_fault_fires_its_assertion_and_closes_the_gate(live, vendor, fault, expected_assertion):
    contract, runner, gate = live
    warm_up(runner)
    assert gate.allowed(contract.id)

    vendor.set_fault(fault)
    result = runner.cycle()

    assert expected_assertion in fired(result), (
        f"{fault} should have fired {expected_assertion}, fired {fired(result)}"
    )
    assert result.verdict == "crit"
    with pytest.raises(GateClosed):
        gate.require(contract.id)


def test_a_held_type_change_keeps_the_gate_shut(live, vendor):
    """schema_drift reports the transition once; required_fields must hold the line."""
    contract, runner, gate = live
    warm_up(runner)
    vendor.set_fault("retype")

    first = runner.cycle()
    assert {"fields_present", "shape_stable"} <= fired(first)
    for _ in range(3):
        held = runner.cycle()
        assert "shape_stable" not in fired(held), "drift is a transition detector, by design"
        assert "fields_present" in fired(held), "the type invariant must keep asserting"
        assert not gate.allowed(contract.id)


def test_recovery_reopens_the_gate(live, vendor):
    contract, runner, gate = live
    warm_up(runner)
    vendor.set_fault("negative")
    runner.cycle()
    assert not gate.allowed(contract.id)

    vendor.set_fault("none")
    for _ in range(4):
        runner.cycle()
    assert gate.allowed(contract.id), "a recovered feed must not stay blocked"


def test_an_outage_implicates_availability_alone(live, vendor):
    contract, runner, gate = live
    warm_up(runner)
    vendor.set_fault("error")
    result = runner.cycle()
    assert fired(result) == {"reachable"}
    assert not gate.allowed(contract.id)


def test_slow_responses_are_flagged_without_failing_the_poll(live, vendor):
    contract, runner, gate = live
    warm_up(runner)
    vendor.set_fault("slow")
    result = runner.cycle()
    assert "response_time" in fired(result)
    assert result.observation.success, "a slow response is still a response"
    # latency is not in this contract's gate list, so data keeps flowing
    assert gate.allowed(contract.id)


def test_the_ledger_records_every_cycle_including_the_bad_ones(live, vendor, store):
    contract, runner, _ = live
    warm_up(runner, 5)
    vendor.set_fault("negative")
    runner.cycle()
    vendor.set_fault("none")
    warm_up(runner, 2)

    entries = store.ledger_entries(limit=100, oldest_first=True)
    assert len(entries) == 8
    assert [e["verdict"] for e in entries].count("crit") >= 1
    assert store.verify_ledger().valid
    assert all(e["source_id"] == contract.id for e in entries)


def test_history_is_read_before_the_new_observation_is_written(live, vendor):
    """A rolling baseline must never include the point it is scoring."""
    contract, runner, _ = live
    warm_up(runner, 10)
    result = runner.cycle()
    zscore = next(r for r in result.results if r["assertion_id"] == "price_distribution_normal")
    assert "n=10" in zscore["message"], zscore["message"]


def test_history_window_covers_the_widest_rolling_assertion(live):
    contract, _, _ = live
    assert history_window(contract) >= max(
        int(a.params["window"]) for a in contract.assertions if "window" in a.params
    )


def test_unregistered_native_collector_is_a_contract_error(contract):
    native = type(contract)(**{**contract.__dict__, "source": {"type": "native:nonexistent"}})
    with pytest.raises(ContractError) as e:
        build_collector(native)
    assert "no native collector registered" in str(e.value)
