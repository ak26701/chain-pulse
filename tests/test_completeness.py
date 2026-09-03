"""Completeness check: required fields present + block number not regressing."""

from checks.completeness import check_completeness


def test_all_fields_present_is_ok(poll):
    result = check_completeness(poll(), previous=None)
    assert result["severity"] == "ok"
    assert result["value"] == 0


def test_missing_required_field_is_crit(poll):
    schema = poll()["schema_json"]
    del schema["gasUsed"]
    result = check_completeness(poll(schema_json=schema), previous=None)
    assert result["severity"] == "crit"
    assert "gasUsed" in result["message"]
    assert result["value"] == 1


def test_null_typed_field_counts_as_missing(poll):
    """A field present but typed NoneType is as useless to a consumer as an absent one."""
    schema = dict(poll()["schema_json"], timestamp="NoneType")
    result = check_completeness(poll(schema_json=schema), previous=None)
    assert result["severity"] == "crit"
    assert "timestamp" in result["message"]


def test_block_number_regression_is_crit(poll):
    previous = poll(block_number=18_000_010)
    result = check_completeness(poll(block_number=18_000_000), previous=previous)
    assert result["severity"] == "crit"
    assert "regressed" in result["message"]
    assert "18000010 -> 18000000" in result["message"]


def test_same_block_number_is_not_a_regression(poll):
    """Polling faster than the chain produces blocks repeats a block; that is normal."""
    previous = poll(block_number=18_000_000)
    result = check_completeness(poll(block_number=18_000_000), previous=previous)
    assert result["severity"] == "ok"


def test_missing_field_and_regression_are_reported_together(poll):
    schema = poll()["schema_json"]
    del schema["gasLimit"]
    result = check_completeness(
        poll(block_number=17_999_999, schema_json=schema),
        previous=poll(block_number=18_000_000),
    )
    assert result["severity"] == "crit"
    assert "gasLimit" in result["message"]
    assert "regressed" in result["message"]


def test_failed_poll_is_crit(poll):
    result = check_completeness(poll(success=False, error="timeout"), previous=None)
    assert result["severity"] == "crit"
    assert "timeout" in result["message"]


def test_solana_required_fields(poll):
    sol_schema = {"blockHeight": "int", "blockTime": "int", "blockhash": "str", "signatures": "list"}
    assert check_completeness(poll(chain="solana", schema_json=sol_schema))["severity"] == "ok"
    del sol_schema["blockhash"]
    assert check_completeness(poll(chain="solana", schema_json=sol_schema))["severity"] == "crit"
