"""Schema drift check: top-level field/type snapshot vs. the previous successful poll."""

from checks.schema_drift import check_schema_drift


def test_identical_schema_is_ok(poll):
    result = check_schema_drift(poll(), previous=poll())
    assert result["severity"] == "ok"
    assert result["value"] == 0


def test_no_previous_poll_establishes_baseline(poll):
    result = check_schema_drift(poll(), previous=None)
    assert result["severity"] == "ok"
    assert "baseline established" in result["message"]


def test_new_field_warns(poll):
    current = poll(schema_json=dict(poll()["schema_json"], blobGasUsed="str"))
    result = check_schema_drift(current, previous=poll())
    assert result["severity"] == "warn"
    assert "blobGasUsed" in result["message"]
    assert result["value"] == 1


def test_removed_field_crits(poll):
    schema = poll()["schema_json"]
    del schema["gasLimit"]
    result = check_schema_drift(poll(schema_json=schema), previous=poll())
    assert result["severity"] == "crit"
    assert "removed" in result["message"]


def test_type_change_crits(poll):
    """A field going str -> int is the silent breakage this check exists for."""
    current = poll(schema_json=dict(poll()["schema_json"], number="int"))
    result = check_schema_drift(current, previous=poll())
    assert result["severity"] == "crit"
    assert "changed type" in result["message"]
    assert "number" in result["message"]


def test_removal_outranks_addition(poll):
    """A poll that both adds and removes a field is crit, not warn."""
    schema = poll()["schema_json"]
    del schema["gasLimit"]
    schema["blobGasUsed"] = "str"
    result = check_schema_drift(poll(schema_json=schema), previous=poll())
    assert result["severity"] == "crit"
    assert result["value"] == 2


def test_failed_poll_is_crit(poll):
    result = check_schema_drift(poll(success=False, error="502 Bad Gateway"), previous=poll())
    assert result["severity"] == "crit"
    assert "502 Bad Gateway" in result["message"]
