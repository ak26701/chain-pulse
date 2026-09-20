import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
import store.db as db_module  # noqa: E402
from interlock.contract import parse_contract  # noqa: E402
from interlock.observe import Observation  # noqa: E402


@pytest.fixture
def store(tmp_path, monkeypatch):
    """A fresh SQLite store per test.

    store.db keeps one module-level connection, so the fixture closes it on
    both sides of the test - otherwise the second test in a session would
    silently reuse the first test's database file.
    """
    db_module.close()
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "test.db"))
    db_module.init_db()
    yield db_module
    db_module.close()


@pytest.fixture
def contract():
    return parse_contract({
        "apiVersion": "interlock/v1",
        "id": "test-source",
        "name": "Test source",
        "source": {"type": "http_json", "url": "http://example.invalid/data"},
        "poll": {"interval_sec": 10},
        "schema_scope": "$",
        "metrics": {
            "price": {"path": "$.price"},
            "seq": {"path": "$.seq"},
            "as_of": {"path": "$.as_of", "format": "epoch_s"},
        },
        "assertions": [
            {"id": "reachable", "type": "availability"},
            {"id": "response_time", "type": "latency", "warn_ms": 500, "crit_ms": 2000,
             "window": 10, "min_samples": 3},
            {"id": "fields", "type": "required_fields",
             "fields": {"price": ["int", "float"], "seq": "int"}},
            {"id": "shape", "type": "schema_drift"},
            {"id": "fresh", "type": "freshness", "metric": "as_of", "warn_sec": 60, "crit_sec": 180},
            {"id": "sane", "type": "range", "metric": "price", "min": 0, "max": 1000},
            {"id": "typical", "type": "zscore", "metric": "price", "window": 10,
             "min_samples": 4, "warn_z": 2.0, "crit_z": 3.0},
            {"id": "advances", "type": "monotonic", "metric": "seq"},
            {"id": "smooth", "type": "jump", "metric": "price", "warn_pct": 5, "crit_pct": 20},
        ],
        "gate": {
            "policy": "block_on_crit",
            "stale_after_sec": 60,
            "on_stale": "block",
            "assertions": ["reachable", "fields", "fresh", "sane", "advances"],
        },
    }, path="tests/fixture.yaml")


def make_observation(contract, ts=1_000_000.0, success=True, latency_ms=100.0,
                     metrics=None, schema=None, error=None):
    defaults = {"price": 100.0, "seq": 1.0, "as_of": ts}
    return Observation(
        source_id=contract.id,
        ts=ts,
        success=success,
        error=error,
        latency_ms=latency_ms,
        metrics={**defaults, **(metrics or {})} if success else {},
        schema=schema if schema is not None else (
            {"price": "float", "seq": "int", "as_of": "float"} if success else {}
        ),
        contract_hash=contract.content_hash,
    )


@pytest.fixture
def observation_factory(contract):
    def factory(**kwargs):
        return make_observation(contract, **kwargs)
    return factory
