import pytest

from interlock.extract import exists, extract, parse_path, schema_snapshot

DOC = {
    "base": "USD",
    "rates": {"EUR": 0.92, "GBP": 0.79},
    "history": [{"d": "1"}, {"d": "2"}],
    "empty": None,
}


@pytest.mark.parametrize("path,expected", [
    ("$", DOC),
    ("$.base", "USD"),
    ("$.rates.EUR", 0.92),
    ("$.history[0].d", "1"),
    ("$.history[-1].d", "2"),
    ("$.empty", None),
])
def test_extract_resolves(path, expected):
    assert extract(DOC, path) == expected


@pytest.mark.parametrize("path", ["$.nope", "$.rates.CHF", "$.history[9].d", "$.base.deeper"])
def test_missing_paths_return_default_not_error(path):
    assert extract(DOC, path) is None
    assert extract(DOC, path, default="fallback") == "fallback"


def test_exists_distinguishes_null_from_absent():
    assert exists(DOC, "$.empty") is True
    assert exists(DOC, "$.absent") is False


@pytest.mark.parametrize("bad", ["", "   ", "rates.EUR", "$.rates[", "$.rates[x]", "$."])
def test_malformed_paths_raise_at_parse_time(bad):
    with pytest.raises(ValueError):
        parse_path(bad)


def test_schema_snapshot_is_shallow_and_scoped():
    assert schema_snapshot(DOC) == {
        "base": "str", "rates": "dict", "history": "list", "empty": "NoneType",
    }
    assert schema_snapshot(DOC, "$.rates") == {"EUR": "float", "GBP": "float"}


def test_schema_snapshot_of_a_non_object_is_empty():
    assert schema_snapshot(DOC, "$.base") == {}
    assert schema_snapshot([1, 2, 3]) == {}
