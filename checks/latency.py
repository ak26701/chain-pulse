"""Latency check: how long did the source take to respond, tracked over time?

Combines two rules and reports whichever is worse:
  1. absolute floor - always applies, catches a cold/no-baseline source that's
     simply slow (e.g. a public RPC having a bad day).
  2. adaptive - once enough history exists, flags latency that has drifted
     to several times this source's own rolling mean, even if still under
     the absolute floor (e.g. a source that's normally 200ms creeping to 3s).
"""

import statistics

import config

_SEVERITY_RANK = {"ok": 0, "warn": 1, "crit": 2}


def _worse(a: str, b: str) -> str:
    return a if _SEVERITY_RANK[a] >= _SEVERITY_RANK[b] else b


def check_latency(poll: dict, history: list) -> dict:
    window = config.LATENCY_BASELINE_WINDOW
    min_samples = config.LATENCY_MIN_SAMPLES
    abs_warn = config.LATENCY_ABS_WARN_MS
    abs_crit = config.LATENCY_ABS_CRIT_MS
    rel_warn_mult = config.LATENCY_REL_WARN_MULT
    rel_crit_mult = config.LATENCY_REL_CRIT_MULT
    rule = (
        f"latency must stay under {abs_warn:.0f}/{abs_crit:.0f}ms absolute, or "
        f"{rel_warn_mult}x/{rel_crit_mult}x this source's rolling mean once a baseline exists"
    )

    latency = poll.get("latency_ms")
    if latency is None:
        return {
            "check_name": "latency",
            "severity": "crit",
            "rule": rule,
            "message": (
                "no latency recorded, poll failed before responding "
                f"({poll.get('error') or 'unknown error'})"
            ),
            "value": None,
            "threshold": abs_warn,
        }

    if latency > abs_crit:
        abs_severity = "crit"
    elif latency > abs_warn:
        abs_severity = "warn"
    else:
        abs_severity = "ok"

    baseline_values = [h["latency_ms"] for h in history[:window] if h.get("latency_ms") is not None]

    rel_severity = "ok"
    mean = None
    if len(baseline_values) >= min_samples:
        mean = statistics.mean(baseline_values)
        if mean > 0:
            if latency > mean * rel_crit_mult:
                rel_severity = "crit"
            elif latency > mean * rel_warn_mult:
                rel_severity = "warn"

    severity = _worse(abs_severity, rel_severity)

    baseline_note = (
        f", baseline mean={mean:.0f}ms (n={len(baseline_values)})"
        if mean is not None
        else " (baseline not yet established)"
    )
    return {
        "check_name": "latency",
        "severity": severity,
        "rule": rule,
        "message": f"latency={latency:.0f}ms{baseline_note}",
        "value": latency,
        "threshold": abs_warn,
    }
