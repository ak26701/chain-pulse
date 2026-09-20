"""Each assertion, on its ok / warn / crit / unknown paths."""

import pytest

from interlock.assertions import UNKNOWN, evaluate, worst_severity
from tests.conftest import make_observation


def run(contract, observation, history=(), assertion_id=None):
    results = {r["assertion_id"]: r for r in evaluate(contract, observation, list(history))}
    return results[assertion_id] if assertion_id else results


def sev(contract, observation, history, assertion_id):
    return run(contract, observation, history, assertion_id)["severity"]


# --- severity aggregation ----------------------------------------------------

@pytest.mark.parametrize("given,expected", [
    (["ok", "ok"], "ok"),
    (["ok", "warn"], "warn"),
    (["warn", "crit", "ok"], "crit"),
    ([UNKNOWN, "ok"], "ok"),
    ([UNKNOWN, "warn"], "warn"),
    ([UNKNOWN], UNKNOWN),
    ([], UNKNOWN),
])
def test_worst_severity_ignores_unknown_but_reports_it_when_alone(given, expected):
    assert worst_severity(given) == expected


# --- a failed observation must implicate availability only -------------------

def test_a_failed_request_fires_exactly_one_assertion(contract):
    failed = make_observation(contract, success=False, error="ConnectionError: refused", latency_ms=None)
    results = run(contract, failed)
    assert results["reachable"]["severity"] == "crit"
    assert "refused" in results["reachable"]["message"]
    others = {k: v["severity"] for k, v in results.items() if k != "reachable"}
    assert set(others.values()) == {UNKNOWN}, (
        f"an outage must not be reported nine times over: {others}"
    )


# --- availability ------------------------------------------------------------

def test_availability_ok(contract, observation_factory):
    assert sev(contract, observation_factory(), [], "reachable") == "ok"


# --- latency -----------------------------------------------------------------

@pytest.mark.parametrize("latency,expected", [(100, "ok"), (900, "warn"), (5000, "crit")])
def test_latency_absolute_thresholds(contract, observation_factory, latency, expected):
    assert sev(contract, observation_factory(latency_ms=latency), [], "response_time") == expected


def test_latency_flags_relative_drift_below_the_absolute_floor(contract, observation_factory):
    history = [observation_factory(ts=1000 - i, latency_ms=20.0) for i in range(1, 8)]
    # 300ms is under the 500ms warn floor, but 15x this source's own 20ms baseline.
    result = run(contract, observation_factory(latency_ms=300.0), history, "response_time")
    assert result["severity"] == "crit"
    assert "baseline mean 20ms" in result["message"]


def test_latency_needs_a_baseline_before_going_relative(contract, observation_factory):
    history = [observation_factory(ts=999, latency_ms=20.0)]  # below min_samples=3
    assert sev(contract, observation_factory(latency_ms=300.0), history, "response_time") == "ok"


def test_latency_unknown_without_a_measurement(contract, observation_factory):
    assert sev(contract, observation_factory(latency_ms=None), [], "response_time") == UNKNOWN


# --- required_fields ---------------------------------------------------------

def test_required_fields_ok(contract, observation_factory):
    assert sev(contract, observation_factory(), [], "fields") == "ok"


def test_required_fields_absent(contract, observation_factory):
    obs = observation_factory(schema={"seq": "int"})
    result = run(contract, obs, [], "fields")
    assert result["severity"] == "crit" and "absent: price" in result["message"]


def test_required_fields_null(contract, observation_factory):
    obs = observation_factory(schema={"price": "NoneType", "seq": "int"})
    result = run(contract, obs, [], "fields")
    assert result["severity"] == "crit" and "present but null: price" in result["message"]


def test_required_fields_enforces_declared_types_durably(contract, observation_factory):
    obs = observation_factory(schema={"price": "str", "seq": "int"})
    result = run(contract, obs, [], "fields")
    assert result["severity"] == "crit"
    assert "price is str, expected int|float" in result["message"]


def test_required_fields_accepts_any_listed_type(contract, observation_factory):
    assert sev(contract, observation_factory(schema={"price": "int", "seq": "int"}), [], "fields") == "ok"


# --- schema_drift ------------------------------------------------------------

def test_schema_drift_baseline_on_first_observation(contract, observation_factory):
    assert sev(contract, observation_factory(), [], "shape") == "ok"


def test_schema_drift_unchanged(contract, observation_factory):
    prior = observation_factory(ts=999)
    assert sev(contract, observation_factory(), [prior], "shape") == "ok"


def test_schema_drift_new_field_warns(contract, observation_factory):
    prior = observation_factory(ts=999)
    obs = observation_factory(schema={**prior.schema, "hint": "str"})
    result = run(contract, obs, [prior], "shape")
    assert result["severity"] == "warn" and "added: hint" in result["message"]


def test_schema_drift_removed_field_is_critical(contract, observation_factory):
    prior = observation_factory(ts=999)
    obs = observation_factory(schema={"price": "float", "as_of": "float"})
    result = run(contract, obs, [prior], "shape")
    assert result["severity"] == "crit" and "removed: seq" in result["message"]


def test_schema_drift_reports_the_type_transition(contract, observation_factory):
    prior = observation_factory(ts=999)
    obs = observation_factory(schema={**prior.schema, "price": "str"})
    result = run(contract, obs, [prior], "shape")
    assert result["severity"] == "crit" and "price float->str" in result["message"]


def test_schema_drift_compares_against_the_last_success_not_the_last_attempt(contract, observation_factory):
    good = observation_factory(ts=990)
    failed = make_observation(contract, ts=995, success=False, error="timeout")
    obs = observation_factory(ts=1000)
    assert sev(contract, obs, [failed, good], "shape") == "ok"


# --- freshness ---------------------------------------------------------------

@pytest.mark.parametrize("age,expected", [(10, "ok"), (90, "warn"), (300, "crit")])
def test_freshness_thresholds(contract, observation_factory, age, expected):
    obs = observation_factory(ts=1_000_000.0, metrics={"as_of": 1_000_000.0 - age})
    assert sev(contract, obs, [], "fresh") == expected


def test_freshness_flags_a_future_timestamp(contract, observation_factory):
    obs = observation_factory(ts=1_000_000.0, metrics={"as_of": 1_000_500.0})
    result = run(contract, obs, [], "fresh")
    assert result["severity"] == "warn" and "in the future" in result["message"]


def test_freshness_is_critical_when_the_timestamp_is_unparseable(contract, observation_factory):
    result = run(contract, observation_factory(metrics={"as_of": None}), [], "fresh")
    assert result["severity"] == "crit" and "cannot be established" in result["message"]


# --- range -------------------------------------------------------------------

@pytest.mark.parametrize("price,expected", [(0, "ok"), (500, "ok"), (1000, "ok"), (-1, "crit"), (1001, "crit")])
def test_range_bounds_are_inclusive(contract, observation_factory, price, expected):
    assert sev(contract, observation_factory(metrics={"price": price}), [], "sane") == expected


def test_range_reports_a_missing_metric(contract, observation_factory):
    result = run(contract, observation_factory(metrics={"price": None}), [], "sane")
    assert result["severity"] == "crit" and "missing or unparseable" in result["message"]


# --- zscore ------------------------------------------------------------------

def test_zscore_waits_for_a_baseline(contract, observation_factory):
    history = [observation_factory(ts=1000 - i, metrics={"price": 100.0}) for i in range(1, 3)]
    result = run(contract, observation_factory(metrics={"price": 900.0}), history, "typical")
    assert result["severity"] == "ok" and "baseline still building" in result["message"]


def test_zscore_flags_an_outlier(contract, observation_factory):
    history = [
        observation_factory(ts=1000 - i, metrics={"price": p})
        for i, p in enumerate([100, 101, 99, 100, 102, 98], start=1)
    ]
    assert sev(contract, observation_factory(metrics={"price": 100.5}), history, "typical") == "ok"
    assert sev(contract, observation_factory(metrics={"price": 140.0}), history, "typical") == "crit"


def test_zscore_on_a_flat_baseline_says_so_instead_of_dividing_by_zero(contract, observation_factory):
    history = [observation_factory(ts=1000 - i, metrics={"price": 50.0}) for i in range(1, 7)]
    assert sev(contract, observation_factory(metrics={"price": 50.0}), history, "typical") == "ok"
    result = run(contract, observation_factory(metrics={"price": 51.0}), history, "typical")
    assert result["severity"] == "warn" and "no variance to score against" in result["message"]


def test_zscore_baseline_skips_nulls(contract, observation_factory):
    history = (
        [observation_factory(ts=1000 - i, metrics={"price": None}) for i in range(1, 4)]
        + [observation_factory(ts=990 - i, metrics={"price": 100.0 + i}) for i in range(1, 6)]
    )
    result = run(contract, observation_factory(metrics={"price": 103.0}), history, "typical")
    assert result["severity"] == "ok" and "n=5" in result["message"]


# --- monotonic ---------------------------------------------------------------

def test_monotonic_ok_and_equal_allowed_by_default(contract, observation_factory):
    prior = observation_factory(ts=999, metrics={"seq": 10})
    assert sev(contract, observation_factory(metrics={"seq": 11}), [prior], "advances") == "ok"
    assert sev(contract, observation_factory(metrics={"seq": 10}), [prior], "advances") == "ok"


def test_monotonic_catches_a_regression(contract, observation_factory):
    prior = observation_factory(ts=999, metrics={"seq": 10})
    result = run(contract, observation_factory(metrics={"seq": 4}), [prior], "advances")
    assert result["severity"] == "crit" and "went backwards: 10 -> 4" in result["message"]


def test_monotonic_has_nothing_to_say_on_the_first_observation(contract, observation_factory):
    assert sev(contract, observation_factory(metrics={"seq": 5}), [], "advances") == "ok"


# --- jump --------------------------------------------------------------------

@pytest.mark.parametrize("price,expected", [(101.0, "ok"), (107.0, "warn"), (130.0, "crit"), (70.0, "crit")])
def test_jump_thresholds_are_symmetric(contract, observation_factory, price, expected):
    prior = observation_factory(ts=999, metrics={"price": 100.0})
    assert sev(contract, observation_factory(metrics={"price": price}), [prior], "smooth") == expected


def test_jump_off_zero_reports_undefined_rather_than_a_fake_percentage(contract, observation_factory):
    prior = observation_factory(ts=999, metrics={"price": 0.0})
    result = run(contract, observation_factory(metrics={"price": 5.0}), [prior], "smooth")
    assert result["severity"] == "warn" and "undefined" in result["message"]
    assert result["value"] is None


# --- resilience --------------------------------------------------------------

def test_a_raising_assertion_is_reported_not_swallowed(contract, observation_factory, monkeypatch):
    import interlock.assertions as module

    def boom(*args, **kwargs):
        raise ZeroDivisionError("bad math")

    monkeypatch.setitem(module.EVALUATORS, "range", boom)
    results = run(contract, observation_factory())
    assert results["sane"]["severity"] == "crit"
    assert "ZeroDivisionError" in results["sane"]["message"]
    assert results["reachable"]["severity"] == "ok", "one broken rule must not stop the others"


def test_every_assertion_reports_its_rule(contract, observation_factory):
    for result in evaluate(contract, observation_factory(), []):
        assert result["rule"], f"{result['assertion_id']} produced no rule text"
        assert result["message"]
