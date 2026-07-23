"""Schema drift check: did the shape of the collector's raw response change
since the previous successful poll?

Rule: compare the current poll's top-level field->type snapshot against the
most recent prior successful poll for the same chain. New fields, removed
fields, and type changes on shared fields are all flagged - upstream API
changes are exactly the kind of silent breakage this is meant to catch.
"""


def check_schema_drift(poll: dict, previous: dict = None) -> dict:
    rule = "top-level response fields/types must match the previous successful poll"

    if not poll["success"]:
        return {
            "check_name": "schema_drift",
            "severity": "crit",
            "rule": rule,
            "message": f"poll failed, cannot compare schema ({poll.get('error') or 'unknown error'})",
            "value": None,
            "threshold": None,
        }

    if previous is None:
        return {
            "check_name": "schema_drift",
            "severity": "ok",
            "rule": rule,
            "message": "no prior successful poll to compare against yet (baseline established)",
            "value": 0,
            "threshold": 0,
        }

    current_schema = poll.get("schema_json") or {}
    previous_schema = previous.get("schema_json") or {}

    added = sorted(set(current_schema) - set(previous_schema))
    removed = sorted(set(previous_schema) - set(current_schema))
    type_changed = sorted(
        f for f in (set(current_schema) & set(previous_schema))
        if current_schema[f] != previous_schema[f]
    )

    problems = []
    severity = "ok"
    if removed:
        problems.append(f"field(s) removed: {', '.join(removed)}")
        severity = "crit"
    if type_changed:
        problems.append(f"field(s) changed type: {', '.join(type_changed)}")
        severity = "crit"
    if added:
        problems.append(f"new field(s) appeared: {', '.join(added)}")
        if severity == "ok":
            severity = "warn"

    total_diffs = len(added) + len(removed) + len(type_changed)

    if not problems:
        return {
            "check_name": "schema_drift",
            "severity": "ok",
            "rule": rule,
            "message": f"schema unchanged ({len(current_schema)} fields)",
            "value": 0,
            "threshold": 0,
        }

    return {
        "check_name": "schema_drift",
        "severity": severity,
        "rule": rule,
        "message": "; ".join(problems),
        "value": total_diffs,
        "threshold": 0,
    }
