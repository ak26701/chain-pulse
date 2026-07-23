"""Chain Pulse dashboard: a small Flask API in front of the SQLite store,
serving a single-page HTML/JS dashboard from dashboard/static/.

Run this in a separate process from main.py (the poller); they share the
same SQLite file via WAL mode.
"""

import os
import sys

from flask import Flask, jsonify, request, send_from_directory

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import store.db as db

app = Flask(__name__, static_folder="static", static_url_path="")

SEVERITY_RANK = {"ok": 0, "warn": 1, "crit": 2}
SEVERITY_TO_LIGHT = {"ok": "green", "warn": "yellow", "crit": "red"}


@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/api/health")
def api_health():
    chains = db.distinct_chains()
    result = {}
    for chain in chains:
        checks = db.latest_check_per_name(chain)
        worst = "ok"
        for c in checks.values():
            if SEVERITY_RANK.get(c["severity"], 0) > SEVERITY_RANK.get(worst, 0):
                worst = c["severity"]

        last_poll = db.last_successful_poll(chain)
        result[chain] = {
            "overall_severity": worst,
            "overall_light": SEVERITY_TO_LIGHT[worst],
            "checks": {
                name: {
                    "severity": c["severity"],
                    "rule": c["rule"],
                    "message": c["message"],
                    "ts": c["ts"],
                }
                for name, c in checks.items()
            },
            "last_block_number": last_poll["block_number"] if last_poll else None,
            "last_poll_ts": last_poll["ts"] if last_poll else None,
        }
    return jsonify(result)


@app.route("/api/incidents")
def api_incidents():
    limit = int(request.args.get("limit", 100))
    rows = db.recent_check_results(limit=limit, severity_in=["warn", "crit"])
    return jsonify(rows)


@app.route("/api/timeseries/<chain>")
def api_timeseries(chain):
    limit = int(request.args.get("limit", 200))
    rows = db.poll_history_for_chart(chain, limit=limit)
    for r in rows:
        r.pop("schema_json", None)
    return jsonify(rows)


@app.route("/api/chains")
def api_chains():
    return jsonify(db.distinct_chains())


if __name__ == "__main__":
    db.init_db()
    app.run(host="127.0.0.1", port=5050, debug=False)
