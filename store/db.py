"""SQLite persistence layer for Chain Pulse.

Two tables:
  polls          - one row per collector poll (raw metrics + schema snapshot)
  check_results  - one row per observability check evaluated against a poll

WAL mode is enabled so the poller process (writer) and dashboard process
(reader) can share the same file concurrently.
"""

import json
import sqlite3
import threading

import config

_lock = threading.Lock()
_conn = None


def get_conn():
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL;")
        _conn.execute("PRAGMA foreign_keys=ON;")
    return _conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS polls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chain TEXT NOT NULL,
    ts REAL NOT NULL,
    success INTEGER NOT NULL,
    error TEXT,
    latency_ms REAL,
    block_number INTEGER,
    block_timestamp INTEGER,
    tx_count INTEGER,
    fee_metric REAL,
    transfer_count INTEGER,
    transfer_volume REAL,
    schema_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_polls_chain_ts ON polls(chain, ts);

CREATE TABLE IF NOT EXISTS check_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    poll_id INTEGER NOT NULL REFERENCES polls(id),
    chain TEXT NOT NULL,
    ts REAL NOT NULL,
    check_name TEXT NOT NULL,
    severity TEXT NOT NULL,
    rule TEXT NOT NULL,
    message TEXT NOT NULL,
    value REAL,
    threshold REAL
);

CREATE INDEX IF NOT EXISTS idx_checks_chain_ts ON check_results(chain, ts);
CREATE INDEX IF NOT EXISTS idx_checks_severity ON check_results(severity);
"""


def init_db():
    conn = get_conn()
    with _lock:
        conn.executescript(SCHEMA)
        conn.commit()


def insert_poll(poll: dict) -> int:
    """Insert a poll result dict (see collectors/base.py PollResult.to_row()). Returns poll id."""
    conn = get_conn()
    with _lock:
        cur = conn.execute(
            """
            INSERT INTO polls (
                chain, ts, success, error, latency_ms, block_number,
                block_timestamp, tx_count, fee_metric, transfer_count,
                transfer_volume, schema_json
            ) VALUES (:chain, :ts, :success, :error, :latency_ms, :block_number,
                      :block_timestamp, :tx_count, :fee_metric, :transfer_count,
                      :transfer_volume, :schema_json)
            """,
            {**poll, "schema_json": json.dumps(poll.get("schema_json") or {})},
        )
        conn.commit()
        return cur.lastrowid


def insert_check_results(poll_id: int, chain: str, ts: float, results: list):
    if not results:
        return
    conn = get_conn()
    rows = [
        {
            "poll_id": poll_id,
            "chain": chain,
            "ts": ts,
            "check_name": r["check_name"],
            "severity": r["severity"],
            "rule": r["rule"],
            "message": r["message"],
            "value": r.get("value"),
            "threshold": r.get("threshold"),
        }
        for r in results
    ]
    with _lock:
        conn.executemany(
            """
            INSERT INTO check_results (
                poll_id, chain, ts, check_name, severity, rule, message, value, threshold
            ) VALUES (:poll_id, :chain, :ts, :check_name, :severity, :rule, :message, :value, :threshold)
            """,
            rows,
        )
        conn.commit()


def _poll_row(row: sqlite3.Row) -> dict:
    d = dict(row)
    try:
        d["schema_json"] = json.loads(d["schema_json"]) if d.get("schema_json") else {}
    except (TypeError, json.JSONDecodeError):
        d["schema_json"] = {}
    return d


def recent_polls(chain: str, limit: int = 20, successful_only: bool = True) -> list:
    """Most recent polls for a chain, newest first."""
    conn = get_conn()
    q = "SELECT * FROM polls WHERE chain = :chain"
    if successful_only:
        q += " AND success = 1"
    q += " ORDER BY ts DESC LIMIT :limit"
    with _lock:
        rows = conn.execute(q, {"chain": chain, "limit": limit}).fetchall()
    return [_poll_row(r) for r in rows]


def last_successful_poll(chain: str):
    rows = recent_polls(chain, limit=1, successful_only=True)
    return rows[0] if rows else None


def recent_check_results(limit: int = 200, chain: str = None, severity_in=None) -> list:
    conn = get_conn()
    q = "SELECT * FROM check_results"
    clauses = []
    params = {"limit": limit}
    if chain:
        clauses.append("chain = :chain")
        params["chain"] = chain
    if severity_in:
        placeholders = ",".join(f"'{s}'" for s in severity_in)
        clauses.append(f"severity IN ({placeholders})")
    if clauses:
        q += " WHERE " + " AND ".join(clauses)
    q += " ORDER BY ts DESC LIMIT :limit"
    with _lock:
        rows = conn.execute(q, params).fetchall()
    return [dict(r) for r in rows]


def latest_check_per_name(chain: str) -> dict:
    """Latest check_result row for each check_name, for a chain's current health."""
    conn = get_conn()
    with _lock:
        rows = conn.execute(
            """
            SELECT cr.* FROM check_results cr
            INNER JOIN (
                SELECT check_name, MAX(ts) AS max_ts
                FROM check_results
                WHERE chain = :chain
                GROUP BY check_name
            ) latest
            ON cr.check_name = latest.check_name AND cr.ts = latest.max_ts
            WHERE cr.chain = :chain
            """,
            {"chain": chain},
        ).fetchall()
    return {r["check_name"]: dict(r) for r in rows}


def distinct_chains() -> list:
    conn = get_conn()
    with _lock:
        rows = conn.execute("SELECT DISTINCT chain FROM polls ORDER BY chain").fetchall()
    return [r["chain"] for r in rows]


def poll_history_for_chart(chain: str, limit: int = 200) -> list:
    rows = recent_polls(chain, limit=limit, successful_only=False)
    rows.reverse()
    return rows
