"""Shared fixtures.

The store is a module-level singleton keyed off config.DB_PATH, so every test
that touches it gets a fresh temporary database and a reset connection.
"""

import pytest

import config
import store.db as db


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """Point the store at a throwaway SQLite file and hand back the module."""
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(db, "_conn", None)
    db.init_db()
    yield db
    conn = db._conn
    if conn is not None:
        conn.close()


@pytest.fixture
def poll():
    """Factory for a successful poll row, overridable per test."""

    def _make(**overrides):
        row = {
            "chain": "ethereum",
            "ts": 1_700_000_000.0,
            "success": True,
            "error": None,
            "latency_ms": 250.0,
            "block_number": 18_000_000,
            "block_timestamp": 1_699_999_990,
            "tx_count": 150,
            "fee_metric": 15_000_000.0,
            "transfer_count": 40,
            "transfer_volume": 1_000_000.0,
            "schema_json": {
                "number": "str",
                "timestamp": "str",
                "gasUsed": "str",
                "gasLimit": "str",
                "transactions": "list",
            },
        }
        row.update(overrides)
        return row

    return _make
