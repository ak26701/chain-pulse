"""The read side: a Flask API over the store, plus the single-page dashboard.

Two audiences share this process, and they are not equally important.

`/api/gate/<source_id>` is a production dependency - the consumer client calls
it before acting on data, so it stays cheap and does no chain verification.
Everything else serves the dashboard, where a human is watching and a hundred
milliseconds does not matter.

Run it alongside main.py; the two processes share one SQLite file over WAL.
"""

import logging
import os
import sys

from flask import Flask, jsonify, request, send_from_directory

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
import store.db as db  # noqa: E402
from interlock.assertions import SEVERITY_RANK, UNKNOWN, worst_severity  # noqa: E402
from interlock.contract import load_contracts  # noqa: E402
from interlock.gate import decide  # noqa: E402

log = logging.getLogger("interlock.dashboard")

app = Flask(__name__, static_folder="static", static_url_path="")

# Contracts are loaded once at startup. The gate has to answer from the same
# rules the engine evaluated, and re-reading YAML on every request would let
# the two drift apart mid-incident - exactly when they must agree.
CONTRACTS = {}


def load(contracts_dir=None):
    CONTRACTS.clear()
    for contract in load_contracts(contracts_dir or config.CONTRACTS_DIR):
        CONTRACTS[contract.id] = contract
    return CONTRACTS


@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/api/sources")
def api_sources():
    """Current health of every contract: verdict, gate decision, assertions, metrics."""
    tip = db.ledger_tip()
    payload = []
    for source_id, contract in sorted(CONTRACTS.items()):
        latest = db.latest_assertion_state(source_id)
        verdict = worst_severity(row["severity"] for row in latest.values())
        decision = decide(contract, latest, ledger_seq=tip["seq"] if tip else None)
        observations = db.recent_observations(source_id, limit=1)
        last = observations[0] if observations else None

        payload.append({
            "id": source_id,
            "name": contract.name,
            "vendor": contract.vendor,
            "owner": contract.owner,
            "tier": contract.tier,
            "description": contract.description,
            "poll_interval_sec": contract.poll_interval_sec,
            "contract_hash": contract.content_hash,
            "verdict": verdict,
            "gate": decision.to_dict(),
            "gated_assertions": list(contract.gated_assertion_ids()),
            "last_observed_at": last.ts if last else None,
            "last_latency_ms": last.latency_ms if last else None,
            "metrics": last.metrics if last else {},
            "assertions": [
                {
                    "id": a.id,
                    "type": a.type,
                    "gated": a.id in contract.gated_assertion_ids(),
                    "severity": latest.get(a.id, {}).get("severity", UNKNOWN),
                    "message": latest.get(a.id, {}).get("message", "no result recorded yet"),
                    "rule": latest.get(a.id, {}).get("rule", ""),
                    "ts": latest.get(a.id, {}).get("ts"),
                }
                for a in contract.assertions
            ],
        })

    payload.sort(key=lambda s: (-SEVERITY_RANK.get(s["verdict"], -1), s["id"]))
    return jsonify(payload)


@app.route("/api/gate/<source_id>")
def api_gate(source_id):
    """The enforcement endpoint. Consumers call this before using the data."""
    contract = CONTRACTS.get(source_id)
    if contract is None:
        return jsonify({
            "source_id": source_id, "allow": False, "severity": UNKNOWN, "policy": "unknown",
            "reasons": [f"no contract is loaded for source {source_id!r}"],
        }), 404
    tip = db.ledger_tip()
    decision = decide(
        contract, db.latest_assertion_state(source_id), ledger_seq=tip["seq"] if tip else None
    )
    return jsonify(decision.to_dict()), (200 if decision.allow else 409)


@app.route("/api/incidents")
def api_incidents():
    limit = min(int(request.args.get("limit", 100)), 1000)
    source_id = request.args.get("source")
    return jsonify(db.recent_assertion_results(
        limit=limit, source_id=source_id, severity_in=["warn", "crit"]
    ))


@app.route("/api/series/<source_id>")
def api_series(source_id):
    limit = min(int(request.args.get("limit", 200)), 2000)
    return jsonify(db.observation_series(source_id, limit=limit))


@app.route("/api/contracts/<source_id>")
def api_contract(source_id):
    contract = CONTRACTS.get(source_id)
    if contract is None:
        return jsonify({"error": f"no contract loaded for {source_id!r}"}), 404
    return jsonify({
        "id": contract.id, "name": contract.name, "tier": contract.tier,
        "vendor": contract.vendor, "owner": contract.owner,
        "description": contract.description, "path": contract.path,
        "content_hash": contract.content_hash,
        "poll_interval_sec": contract.poll_interval_sec,
        "schema_scope": contract.schema_scope,
        "metrics": [{"name": m.name, "path": m.path, "format": m.format} for m in contract.metrics],
        "assertions": [
            {"id": a.id, "type": a.type, "description": a.description,
             "params": {k: (list(v) if isinstance(v, tuple) else v) for k, v in a.params.items()}}
            for a in contract.assertions
        ],
        "gate": {
            "policy": contract.gate.policy, "stale_after_sec": contract.gate.stale_after_sec,
            "on_stale": contract.gate.on_stale, "assertions": list(contract.gated_assertion_ids()),
        },
    })


@app.route("/api/ledger")
def api_ledger():
    limit = min(int(request.args.get("limit", 25)), 500)
    return jsonify(db.ledger_entries(limit=limit, source_id=request.args.get("source")))


@app.route("/api/ledger/verify")
def api_ledger_verify():
    """Recompute the chain. Deliberately separate from the gate path - this
    walks every entry, and its cost grows with history."""
    result = db.verify_ledger()
    tip = db.ledger_tip()
    return jsonify({
        "valid": result.valid,
        "entries_checked": result.entries_checked,
        "from_genesis": result.from_genesis,
        "broken_at_seq": result.broken_at_seq,
        "reason": result.reason,
        "claim": result.claim,
        "tip_seq": tip["seq"] if tip else 0,
        "tip_hash": result.tip_hash,
    })


def create_app(contracts_dir=None):
    logging.basicConfig(level=logging.INFO)
    db.init_db()
    load(contracts_dir)
    return app


if __name__ == "__main__":
    create_app()
    log.info("serving %d contract(s) on http://%s:%d",
             len(CONTRACTS), config.DASHBOARD_HOST, config.DASHBOARD_PORT)
    app.run(host=config.DASHBOARD_HOST, port=config.DASHBOARD_PORT, debug=False)
