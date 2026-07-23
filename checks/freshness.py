"""Freshness check: is the latest data point recent enough for this chain?

Rule: age = poll_time - chain_reported_block_timestamp must stay under a
per-chain threshold. A stalled RPC node, a lagging indexer, or a chain halt
all show up here first.
"""

import config


def check_freshness(poll: dict) -> dict:
    chain = poll["chain"]
    warn_sec = config.FRESHNESS_WARN_SEC[chain]
    crit_sec = config.FRESHNESS_CRIT_SEC[chain]
    rule = f"latest block timestamp must be within {warn_sec}s (warn) / {crit_sec}s (crit) of poll time"

    if not poll["success"] or poll.get("block_timestamp") is None:
        return {
            "check_name": "freshness",
            "severity": "crit",
            "rule": rule,
            "message": f"poll failed, no block timestamp available ({poll.get('error') or 'unknown error'})",
            "value": None,
            "threshold": warn_sec,
        }

    age = poll["ts"] - poll["block_timestamp"]

    if age > crit_sec:
        severity = "crit"
        threshold = crit_sec
    elif age > warn_sec:
        severity = "warn"
        threshold = warn_sec
    else:
        severity = "ok"
        threshold = warn_sec

    return {
        "check_name": "freshness",
        "severity": severity,
        "rule": rule,
        "message": f"latest block is {age:.1f}s old (block #{poll.get('block_number')})",
        "value": age,
        "threshold": threshold,
    }
