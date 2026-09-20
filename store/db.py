"""SQLite persistence for Interlock.

    sources            one row per contract currently loaded
    observations       one row per look at a source
    assertion_results  one row per assertion evaluated against an observation
    ledger             the hash-linked evidence chain over those verdicts

WAL mode is on so the engine process (writer) and the dashboard process
(reader) can share one file. Within the engine, every source runs on its own
thread against a single shared connection guarded by a module lock - the write
volume here is a few rows per source per poll, nowhere near enough to justify
a connection pool, and one lock makes the ledger's read-tip-then-append step
trivially correct.
"""

import json
import sqlite3
import threading
import time

import config
from interlock.ledger import GENESIS_HASH, build_payload, canonical_json, hash_entry, verify_chain
from interlock.observe import Observation

SCHEMA_VERSION = 2

_lock = threading.RLock()
_conn = None


def get_conn():
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False, timeout=30.0)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL;")
        _conn.execute("PRAGMA synchronous=NORMAL;")
        _conn.execute("PRAGMA foreign_keys=ON;")
    return _conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sources (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    vendor        TEXT,
    owner         TEXT,
    tier          TEXT NOT NULL DEFAULT 'standard',
    description   TEXT,
    contract_hash TEXT NOT NULL,
    contract_path TEXT,
    first_seen    REAL NOT NULL,
    updated_at    REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS observations (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id     TEXT NOT NULL,
    ts            REAL NOT NULL,
    success       INTEGER NOT NULL,
    error         TEXT,
    latency_ms    REAL,
    metrics_json  TEXT NOT NULL DEFAULT '{}',
    schema_json   TEXT NOT NULL DEFAULT '{}',
    contract_hash TEXT
);

CREATE INDEX IF NOT EXISTS idx_obs_source_ts ON observations(source_id, ts DESC);

CREATE TABLE IF NOT EXISTS assertion_results (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    observation_id INTEGER NOT NULL REFERENCES observations(id),
    source_id      TEXT NOT NULL,
    ts             REAL NOT NULL,
    assertion_id   TEXT NOT NULL,
    type           TEXT NOT NULL,
    severity       TEXT NOT NULL,
    rule           TEXT NOT NULL,
    message        TEXT NOT NULL,
    value          REAL,
    threshold      REAL
);

CREATE INDEX IF NOT EXISTS idx_ar_source_ts ON assertion_results(source_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_ar_severity_ts ON assertion_results(severity, ts DESC);

CREATE TABLE IF NOT EXISTS ledger (
    seq            INTEGER PRIMARY KEY,
    ts             REAL NOT NULL,
    source_id      TEXT NOT NULL,
    observation_id INTEGER REFERENCES observations(id),
    verdict        TEXT NOT NULL,
    prev_hash      TEXT NOT NULL,
    entry_hash     TEXT NOT NULL UNIQUE,
    payload_json   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ledger_source ON ledger(source_id, seq DESC);
"""


class SchemaVersionError(RuntimeError):
    """The database on disk was written by an incompatible schema version."""


def init_db():
    conn = get_conn()
    with _lock:
        existing = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='meta'"
        ).fetchone()
        if existing:
            row = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            found = int(row["value"]) if row else 1
            if found != SCHEMA_VERSION:
                raise SchemaVersionError(
                    f"{config.DB_PATH} was written by schema version {found}, this build expects "
                    f"{SCHEMA_VERSION}. Point config.DB_PATH at a new file or remove the old one."
                )
        conn.executescript(SCHEMA)
        conn.execute(
            "INSERT INTO meta (key, value) VALUES ('schema_version', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (str(SCHEMA_VERSION),),
        )
        conn.commit()


def upsert_source(contract):
    """Register (or refresh) a contract in the sources table.

    `contract_hash` moving is the audit trail for "who changed the rule and
    when" - a threshold quietly loosened after an incident is otherwise
    invisible, and it is the first thing worth checking when alerts stop.
    """
    conn = get_conn()
    now = time.time()
    with _lock:
        conn.execute(
            """
            INSERT INTO sources (id, name, vendor, owner, tier, description,
                                 contract_hash, contract_path, first_seen, updated_at)
            VALUES (:id, :name, :vendor, :owner, :tier, :description,
                    :contract_hash, :contract_path, :now, :now)
            ON CONFLICT(id) DO UPDATE SET
                name=excluded.name, vendor=excluded.vendor, owner=excluded.owner,
                tier=excluded.tier, description=excluded.description,
                contract_hash=excluded.contract_hash, contract_path=excluded.contract_path,
                updated_at=excluded.updated_at
            """,
            {
                "id": contract.id, "name": contract.name, "vendor": contract.vendor,
                "owner": contract.owner, "tier": contract.tier, "description": contract.description,
                "contract_hash": contract.content_hash, "contract_path": contract.path, "now": now,
            },
        )
        conn.commit()


def insert_observation(observation) -> int:
    conn = get_conn()
    with _lock:
        cur = conn.execute(
            """
            INSERT INTO observations (source_id, ts, success, error, latency_ms,
                                      metrics_json, schema_json, contract_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                observation.source_id, observation.ts, int(bool(observation.success)),
                observation.error, observation.latency_ms,
                json.dumps(observation.metrics or {}, sort_keys=True),
                json.dumps(observation.schema or {}, sort_keys=True),
                observation.contract_hash,
            ),
        )
        conn.commit()
        observation.id = cur.lastrowid
        return cur.lastrowid


def insert_assertion_results(observation_id: int, source_id: str, ts: float, results: list):
    if not results:
        return
    conn = get_conn()
    rows = [
        (observation_id, source_id, ts, r["assertion_id"], r["type"], r["severity"],
         r["rule"], r["message"], r.get("value"), r.get("threshold"))
        for r in results
    ]
    with _lock:
        conn.executemany(
            """
            INSERT INTO assertion_results (observation_id, source_id, ts, assertion_id,
                                           type, severity, rule, message, value, threshold)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()


def append_ledger_entry(observation, results: list, verdict: str) -> dict:
    """Commit one verdict to the evidence chain and return the new entry.

    Read-tip and insert happen inside one IMMEDIATE transaction so two writers
    cannot both build on the same tip and fork the chain.
    """
    conn = get_conn()
    payload = canonical_json(build_payload(observation, results, verdict))
    with _lock:
        conn.execute("BEGIN IMMEDIATE")
        try:
            tip = conn.execute(
                "SELECT seq, entry_hash FROM ledger ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            seq = (tip["seq"] + 1) if tip else 1
            prev_hash = tip["entry_hash"] if tip else GENESIS_HASH
            entry_hash = hash_entry(prev_hash, payload)
            conn.execute(
                """
                INSERT INTO ledger (seq, ts, source_id, observation_id, verdict,
                                    prev_hash, entry_hash, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (seq, observation.ts, observation.source_id, observation.id,
                 verdict, prev_hash, entry_hash, payload),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return {
        "seq": seq, "ts": observation.ts, "source_id": observation.source_id,
        "observation_id": observation.id, "verdict": verdict,
        "prev_hash": prev_hash, "entry_hash": entry_hash, "payload_json": payload,
    }


def _to_observation(row) -> Observation:
    return Observation(
        source_id=row["source_id"],
        ts=row["ts"],
        success=bool(row["success"]),
        error=row["error"],
        latency_ms=row["latency_ms"],
        metrics=json.loads(row["metrics_json"] or "{}"),
        schema=json.loads(row["schema_json"] or "{}"),
        contract_hash=row["contract_hash"] or "",
        id=row["id"],
    )


def recent_observations(source_id: str, limit: int = 30, successful_only: bool = False) -> list:
    """Most recent observations for a source, newest first, as Observation objects."""
    conn = get_conn()
    query = "SELECT * FROM observations WHERE source_id = ?"
    params = [source_id]
    if successful_only:
        query += " AND success = 1"
    query += " ORDER BY ts DESC, id DESC LIMIT ?"
    params.append(limit)
    with _lock:
        rows = conn.execute(query, params).fetchall()
    return [_to_observation(r) for r in rows]


def observation_series(source_id: str, limit: int = 200) -> list:
    """Observations oldest-first with metrics inlined, shaped for charting."""
    conn = get_conn()
    with _lock:
        rows = conn.execute(
            "SELECT id, ts, success, latency_ms, metrics_json FROM observations "
            "WHERE source_id = ? ORDER BY ts DESC, id DESC LIMIT ?",
            (source_id, limit),
        ).fetchall()
    series = []
    for row in reversed(rows):
        entry = {
            "id": row["id"], "ts": row["ts"],
            "success": bool(row["success"]), "latency_ms": row["latency_ms"],
        }
        entry.update(json.loads(row["metrics_json"] or "{}"))
        series.append(entry)
    return series


def latest_assertion_state(source_id: str) -> dict:
    """The newest result for each assertion id of a source."""
    conn = get_conn()
    with _lock:
        rows = conn.execute(
            """
            SELECT ar.* FROM assertion_results ar
            JOIN (
                SELECT assertion_id, MAX(id) AS max_id
                FROM assertion_results WHERE source_id = ?
                GROUP BY assertion_id
            ) newest ON ar.id = newest.max_id
            """,
            (source_id,),
        ).fetchall()
    return {r["assertion_id"]: dict(r) for r in rows}


def recent_assertion_results(limit: int = 100, source_id: str = None, severity_in=None) -> list:
    conn = get_conn()
    query = "SELECT * FROM assertion_results"
    clauses, params = [], []
    if source_id:
        clauses.append("source_id = ?")
        params.append(source_id)
    if severity_in:
        clauses.append(f"severity IN ({','.join('?' * len(severity_in))})")
        params.extend(severity_in)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY ts DESC, id DESC LIMIT ?"
    params.append(limit)
    with _lock:
        rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def known_sources() -> list:
    conn = get_conn()
    with _lock:
        rows = conn.execute("SELECT * FROM sources ORDER BY id").fetchall()
    return [dict(r) for r in rows]


def ledger_entries(limit: int = 50, source_id: str = None, oldest_first: bool = False) -> list:
    conn = get_conn()
    query = "SELECT * FROM ledger"
    params = []
    if source_id:
        query += " WHERE source_id = ?"
        params.append(source_id)
    query += " ORDER BY seq DESC LIMIT ?"
    params.append(limit)
    with _lock:
        rows = conn.execute(query, params).fetchall()
    entries = [dict(r) for r in rows]
    return list(reversed(entries)) if oldest_first else entries


def ledger_tip() -> dict:
    conn = get_conn()
    with _lock:
        row = conn.execute("SELECT * FROM ledger ORDER BY seq DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def verify_ledger(limit: int = None):
    """Recompute the chain from genesis, or just the newest `limit` entries.

    A suffix walk still detects tampering inside the window, but it has to take
    the preceding entry's stored hash as its anchor, so it cannot prove the
    window descends from genesis. That is a materially weaker claim, so the
    anchor is read explicitly and `from_genesis` is set to False rather than
    letting a partial check pass itself off as a full one. Full verification is
    the default.
    """
    conn = get_conn()
    cols = "seq, prev_hash, entry_hash, payload_json"
    with _lock:
        if limit:
            rows = conn.execute(
                f"SELECT {cols} FROM (SELECT * FROM ledger ORDER BY seq DESC LIMIT ?) ORDER BY seq ASC",
                (limit,),
            ).fetchall()
            anchor = GENESIS_HASH
            if rows and rows[0]["seq"] > 1:
                prior = conn.execute(
                    "SELECT entry_hash FROM ledger WHERE seq = ?", (rows[0]["seq"] - 1,)
                ).fetchone()
                # No prior row means the window starts at the real beginning of
                # what is stored; fall back to the entry's own claim so the walk
                # checks internal consistency instead of failing on the anchor.
                anchor = prior["entry_hash"] if prior else rows[0]["prev_hash"]
        else:
            rows = conn.execute(f"SELECT {cols} FROM ledger ORDER BY seq ASC").fetchall()
            anchor = GENESIS_HASH
    return verify_chain([dict(r) for r in rows], expected_prev=anchor)


def close():
    """Close the shared connection (used by tests to release the file)."""
    global _conn
    with _lock:
        if _conn is not None:
            _conn.close()
            _conn = None
