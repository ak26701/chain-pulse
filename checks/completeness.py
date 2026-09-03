"""Completeness check: are all expected fields present, and is the block
sequence moving forward without gaps or regressions?

Two rules bundled under one check:
  1. every field in config.REQUIRED_BLOCK_FIELDS for this chain must be
     present (and non-null) in the poll's schema snapshot.
  2. block_number must not decrease vs. the previous successful poll
     (a decrease means a reorg/rollback the collector should not silently
     paper over).
"""

import config


def check_completeness(poll: dict, previous: dict = None) -> dict:
    chain = poll["chain"]
    required = config.REQUIRED_BLOCK_FIELDS[chain]
    rule = (
        f"required fields present ({', '.join(required)}); "
        "block_number must not decrease vs previous successful poll"
    )

    if not poll["success"]:
        return {
            "check_name": "completeness",
            "severity": "crit",
            "rule": rule,
            "message": f"poll failed, cannot verify completeness ({poll.get('error') or 'unknown error'})",
            "value": None,
            "threshold": None,
        }

    schema = poll.get("schema_json") or {}
    missing = [f for f in required if schema.get(f) in (None, "NoneType")]

    regressed = (
        previous is not None
        and previous.get("block_number") is not None
        and poll.get("block_number") is not None
        and poll["block_number"] < previous["block_number"]
    )

    problems = []
    if missing:
        problems.append(f"missing field(s): {', '.join(missing)}")
    if regressed:
        problems.append(
            f"block_number regressed ({previous['block_number']} -> {poll['block_number']})"
        )

    if problems:
        return {
            "check_name": "completeness",
            "severity": "crit",
            "rule": rule,
            "message": "; ".join(problems),
            "value": len(missing),
            "threshold": 0,
        }

    return {
        "check_name": "completeness",
        "severity": "ok",
        "rule": rule,
        "message": (
            f"all {len(required)} required fields present, "
            f"block #{poll.get('block_number')} sequence intact"
        ),
        "value": 0,
        "threshold": 0,
    }
