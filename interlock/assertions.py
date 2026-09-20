"""The assertion engine: evaluates a contract's declared rules against an observation.

Every assertion is a pure function of (assertion, observation, history). It
returns a severity, the human-readable rule it enforced, and a message stating
what it actually saw. Nothing reads global config and nothing writes state,
which means an assertion can be replayed against stored history to answer
"would this rule have caught the incident?" - the question that decides
whether a threshold is worth keeping.

On severities: `unknown` means the assertion could not be evaluated, almost
always because the request itself failed. It is deliberately not `crit`. When
a source goes down, exactly one assertion should fire - `availability` - and
the rest should stand aside. Marking all nine critical turns one outage into
nine alerts and buries the one line that says what broke.
"""

import statistics
from typing import Optional

SEVERITY_RANK = {"ok": 0, "warn": 1, "crit": 2}
UNKNOWN = "unknown"


def worst_severity(severities) -> str:
    """Worst of a set of severities, ignoring `unknown`.

    Returns `unknown` only when nothing was actually evaluated - an important
    distinction from `ok`, which claims the source was checked and was fine.
    """
    ranked = [s for s in severities if s in SEVERITY_RANK]
    if not ranked:
        return UNKNOWN
    return max(ranked, key=lambda s: SEVERITY_RANK[s])


def _result(assertion, severity, rule, message, value=None, threshold=None) -> dict:
    return {
        "assertion_id": assertion.id,
        "type": assertion.type,
        "severity": severity,
        "rule": rule,
        "message": message,
        "value": None if value is None else float(value),
        "threshold": None if threshold is None else float(threshold),
    }


def _skipped(assertion, rule, observation) -> dict:
    reason = observation.error or "collector returned no document"
    return _result(assertion, UNKNOWN, rule, f"not evaluated - the request itself failed ({reason})")


def _previous_successful(history) -> Optional[object]:
    for obs in history:
        if obs.success:
            return obs
    return None


def _baseline(history, metric_name, window, attr=None) -> list:
    """Most recent `window` non-null values of a metric across successful observations."""
    values = []
    for obs in history:
        if not obs.success:
            continue
        value = getattr(obs, attr) if attr else obs.metrics.get(metric_name)
        if value is not None:
            values.append(float(value))
        if len(values) >= window:
            break
    return values


# --------------------------------------------------------------------------
# assertion implementations
# --------------------------------------------------------------------------

def _availability(assertion, observation, history, contract):
    severity = assertion.params["severity"]
    rule = "the source must return a usable response"
    if observation.success:
        return _result(assertion, "ok", rule, "source responded", value=1, threshold=1)
    return _result(
        assertion, severity, rule,
        f"request failed: {observation.error or 'unknown error'}",
        value=0, threshold=1,
    )


def _latency(assertion, observation, history, contract):
    p = assertion.params
    warn_ms, crit_ms = float(p["warn_ms"]), float(p["crit_ms"])
    rel_warn, rel_crit = float(p["rel_warn_mult"]), float(p["rel_crit_mult"])
    window, min_samples = int(p["window"]), int(p["min_samples"])
    rule = (
        f"response time must stay under {warn_ms:.0f}ms (warn) / {crit_ms:.0f}ms (crit), "
        f"and under {rel_warn}x / {rel_crit}x this source's rolling {window}-observation mean"
    )

    latency = observation.latency_ms
    if latency is None:
        return _skipped(assertion, rule, observation)

    if latency > crit_ms:
        severity = "crit"
    elif latency > warn_ms:
        severity = "warn"
    else:
        severity = "ok"

    baseline = _baseline(history, None, window, attr="latency_ms")
    note = " (no baseline yet)"
    if len(baseline) >= min_samples:
        mean = statistics.mean(baseline)
        note = f", baseline mean {mean:.0f}ms over n={len(baseline)}"
        if mean > 0:
            if latency > mean * rel_crit:
                severity = worst_severity([severity, "crit"])
            elif latency > mean * rel_warn:
                severity = worst_severity([severity, "warn"])

    return _result(
        assertion, severity, rule,
        f"responded in {latency:.0f}ms{note}",
        value=latency, threshold=warn_ms,
    )


def _required_fields(assertion, observation, history, contract):
    """Presence, non-nullness, and - where the contract declares them - types.

    This is the durable half of schema enforcement. schema_drift reports the
    instant a shape changes and then goes quiet, because from the next poll on
    the new shape is the baseline. Anything that must keep holding belongs
    here, where it is re-asserted against every single observation.
    """
    fields = assertion.params["fields"]  # {name: accepted types or None}
    severity = assertion.params["severity"]
    described = ", ".join(
        name if types is None else f"{name}:{'|'.join(types)}"
        for name, types in fields.items()
    )
    rule = f"at {contract.schema_scope}, these must be present and non-null: {described}"

    if not observation.success:
        return _skipped(assertion, rule, observation)

    schema = observation.schema or {}
    missing, nulled, mistyped = [], [], []
    for name, accepted in fields.items():
        if name not in schema:
            missing.append(name)
            continue
        actual = schema[name]
        if actual == "NoneType":
            nulled.append(name)
            continue
        # bool is a subclass of int in Python, but a vendor swapping a number
        # for a flag is a real change, so they are kept distinct here.
        if accepted is not None and actual not in accepted:
            mistyped.append(f"{name} is {actual}, expected {'|'.join(accepted)}")

    problems = []
    if missing:
        problems.append(f"absent: {', '.join(missing)}")
    if nulled:
        problems.append(f"present but null: {', '.join(nulled)}")
    if mistyped:
        problems.append("wrong type: " + "; ".join(mistyped))

    if problems:
        return _result(
            assertion, severity, rule, "; ".join(problems),
            value=len(missing) + len(nulled) + len(mistyped), threshold=0,
        )
    typed = sum(1 for t in fields.values() if t is not None)
    return _result(
        assertion, "ok", rule,
        f"all {len(fields)} required fields present"
        + (f", {typed} type-checked" if typed else ""),
        value=0, threshold=0,
    )


def _schema_drift(assertion, observation, history, contract):
    p = assertion.params
    rule = (
        f"the field set at {contract.schema_scope} must match the previous successful observation "
        f"(added={p['on_added']}, removed={p['on_removed']}, type change={p['on_type_change']})"
    )

    if not observation.success:
        return _skipped(assertion, rule, observation)

    previous = _previous_successful(history)
    if previous is None:
        return _result(
            assertion, "ok", rule,
            f"first successful observation - baseline set at {len(observation.schema)} fields",
            value=0, threshold=0,
        )

    current, prior = observation.schema or {}, previous.schema or {}
    added = sorted(set(current) - set(prior))
    removed = sorted(set(prior) - set(current))
    retyped = sorted(f for f in set(current) & set(prior) if current[f] != prior[f])

    problems, severities = [], ["ok"]
    if removed:
        problems.append(f"removed: {', '.join(removed)}")
        severities.append(p["on_removed"])
    if retyped:
        problems.append(
            "retyped: " + ", ".join(f"{f} {prior[f]}->{current[f]}" for f in retyped)
        )
        severities.append(p["on_type_change"])
    if added:
        problems.append(f"added: {', '.join(added)}")
        severities.append(p["on_added"])

    total = len(added) + len(removed) + len(retyped)
    if not problems:
        return _result(
            assertion, "ok", rule, f"schema unchanged ({len(current)} fields)", value=0, threshold=0
        )
    return _result(
        assertion, worst_severity(severities), rule, "; ".join(problems), value=total, threshold=0
    )


def _freshness(assertion, observation, history, contract):
    p = assertion.params
    metric = p["metric"]
    warn_sec, crit_sec = float(p["warn_sec"]), float(p["crit_sec"])
    rule = (
        f"'{metric}' must be within {warn_sec:.0f}s (warn) / {crit_sec:.0f}s (crit) "
        "of the time we observed it"
    )

    if not observation.success:
        return _skipped(assertion, rule, observation)

    value = observation.metrics.get(metric)
    if value is None:
        return _result(
            assertion, "crit", rule,
            f"'{metric}' is missing or unparseable, so the data's age cannot be established",
            value=None, threshold=warn_sec,
        )

    age = observation.ts - float(value)

    # A timestamp ahead of our own clock is its own kind of broken: either the
    # vendor's clock is wrong or we are reading a field that is not what we
    # think it is. Silently treating it as maximally fresh hides both.
    if age < -warn_sec:
        return _result(
            assertion, "warn", rule,
            f"'{metric}' is {abs(age):.1f}s in the future - vendor clock skew or wrong field",
            value=age, threshold=warn_sec,
        )

    if age > crit_sec:
        severity, threshold = "crit", crit_sec
    elif age > warn_sec:
        severity, threshold = "warn", warn_sec
    else:
        severity, threshold = "ok", warn_sec

    return _result(
        assertion, severity, rule, f"data is {age:.1f}s old", value=age, threshold=threshold
    )


def _range(assertion, observation, history, contract):
    p = assertion.params
    metric, severity = p["metric"], p["severity"]
    low, high = p.get("min"), p.get("max")
    bounds = []
    if low is not None:
        bounds.append(f">= {low}")
    if high is not None:
        bounds.append(f"<= {high}")
    rule = f"'{metric}' must be {' and '.join(bounds)}"

    if not observation.success:
        return _skipped(assertion, rule, observation)

    value = observation.metrics.get(metric)
    if value is None:
        return _result(
            assertion, severity, rule, f"'{metric}' is missing or unparseable",
            value=None, threshold=None,
        )

    if low is not None and value < float(low):
        return _result(
            assertion, severity, rule, f"{metric}={value:g} is below the floor of {low:g}",
            value=value, threshold=float(low),
        )
    if high is not None and value > float(high):
        return _result(
            assertion, severity, rule, f"{metric}={value:g} is above the ceiling of {high:g}",
            value=value, threshold=float(high),
        )
    return _result(
        assertion, "ok", rule, f"{metric}={value:g} is within bounds",
        value=value, threshold=float(high if high is not None else low),
    )


def _zscore(assertion, observation, history, contract):
    p = assertion.params
    metric = p["metric"]
    window, min_samples = int(p["window"]), int(p["min_samples"])
    warn_z, crit_z = float(p["warn_z"]), float(p["crit_z"])
    rule = (
        f"'{metric}' must stay within +/-{warn_z} (warn) / +/-{crit_z} (crit) standard deviations "
        f"of its rolling {window}-observation baseline"
    )

    if not observation.success:
        return _skipped(assertion, rule, observation)

    value = observation.metrics.get(metric)
    if value is None:
        return _result(assertion, UNKNOWN, rule, f"'{metric}' unavailable this observation")

    baseline = _baseline(history, metric, window)
    if len(baseline) < min_samples:
        return _result(
            assertion, "ok", rule,
            f"{metric}={value:g}; baseline still building (n={len(baseline)}, need {min_samples})",
            value=None, threshold=warn_z,
        )

    mean = statistics.mean(baseline)
    stdev = statistics.pstdev(baseline)

    if stdev == 0:
        # A perfectly flat baseline has no scale to measure deviation against.
        # Any movement off it is notable, but calling it an infinite z-score
        # would be a number nobody can act on, so report the plain fact.
        if value == mean:
            return _result(
                assertion, "ok", rule,
                f"{metric}={value:g}, flat at the baseline value over n={len(baseline)}",
                value=0.0, threshold=warn_z,
            )
        return _result(
            assertion, "warn", rule,
            f"{metric}={value:g} moved off a perfectly flat baseline of {mean:g} "
            f"(n={len(baseline)}); no variance to score against",
            value=None, threshold=warn_z,
        )

    z = (value - mean) / stdev
    if abs(z) > crit_z:
        severity, threshold = "crit", crit_z
    elif abs(z) > warn_z:
        severity, threshold = "warn", warn_z
    else:
        severity, threshold = "ok", warn_z

    return _result(
        assertion, severity, rule,
        f"{metric}={value:g} vs baseline mean {mean:.4g} sd {stdev:.4g} (z={z:.2f}, n={len(baseline)})",
        value=z, threshold=threshold,
    )


def _monotonic(assertion, observation, history, contract):
    p = assertion.params
    metric, severity = p["metric"], p["severity"]
    allow_equal = bool(p["allow_equal"])
    rule = f"'{metric}' must never {'decrease' if allow_equal else 'fail to increase'}"

    if not observation.success:
        return _skipped(assertion, rule, observation)

    value = observation.metrics.get(metric)
    if value is None:
        return _result(assertion, UNKNOWN, rule, f"'{metric}' unavailable this observation")

    previous = None
    for obs in history:
        if obs.success and obs.metrics.get(metric) is not None:
            previous = float(obs.metrics[metric])
            break

    if previous is None:
        return _result(
            assertion, "ok", rule, f"{metric}={value:g}; no prior value to compare against",
            value=value, threshold=None,
        )

    if value < previous or (not allow_equal and value == previous):
        return _result(
            assertion, severity, rule,
            f"{metric} went backwards: {previous:g} -> {value:g}",
            value=value - previous, threshold=0,
        )
    return _result(
        assertion, "ok", rule, f"{metric} advanced {previous:g} -> {value:g}",
        value=value - previous, threshold=0,
    )


def _jump(assertion, observation, history, contract):
    p = assertion.params
    metric = p["metric"]
    warn_pct, crit_pct = float(p["warn_pct"]), float(p["crit_pct"])
    rule = (
        f"'{metric}' must not move more than {warn_pct:g}% (warn) / {crit_pct:g}% (crit) "
        "between consecutive observations"
    )

    if not observation.success:
        return _skipped(assertion, rule, observation)

    value = observation.metrics.get(metric)
    if value is None:
        return _result(assertion, UNKNOWN, rule, f"'{metric}' unavailable this observation")

    previous = None
    for obs in history:
        if obs.success and obs.metrics.get(metric) is not None:
            previous = float(obs.metrics[metric])
            break

    if previous is None:
        return _result(
            assertion, "ok", rule, f"{metric}={value:g}; no prior value to compare against",
            value=None, threshold=warn_pct,
        )
    if previous == 0:
        # Percent change off zero is undefined; say so rather than reporting a
        # number that looks like a measurement.
        moved = value != 0
        return _result(
            assertion, "warn" if moved else "ok", rule,
            f"{metric} moved 0 -> {value:g}; percent change is undefined from a zero baseline"
            if moved else f"{metric} held at 0",
            value=None, threshold=warn_pct,
        )

    pct = abs(value - previous) / abs(previous) * 100.0
    if pct > crit_pct:
        severity, threshold = "crit", crit_pct
    elif pct > warn_pct:
        severity, threshold = "warn", warn_pct
    else:
        severity, threshold = "ok", warn_pct

    return _result(
        assertion, severity, rule,
        f"{metric} moved {previous:g} -> {value:g} ({pct:.2f}%)",
        value=pct, threshold=threshold,
    )


EVALUATORS = {
    "availability": _availability,
    "latency": _latency,
    "required_fields": _required_fields,
    "schema_drift": _schema_drift,
    "freshness": _freshness,
    "range": _range,
    "zscore": _zscore,
    "monotonic": _monotonic,
    "jump": _jump,
}


def evaluate(contract, observation, history) -> list:
    """Run every assertion in a contract against one observation.

    `history` is prior observations for this source, newest first. One
    assertion raising must not stop the others: a bug in a single rule should
    cost that rule's signal, not the whole source's monitoring. The failure is
    reported in place, as a crit, so it is impossible to mistake for a pass.
    """
    results = []
    for assertion in contract.assertions:
        evaluator = EVALUATORS.get(assertion.type)
        if evaluator is None:  # unreachable via load_contract, which validates types
            results.append(_result(
                assertion, "crit", "assertion type must be implemented",
                f"no evaluator registered for type {assertion.type!r}",
            ))
            continue
        try:
            results.append(evaluator(assertion, observation, history, contract))
        except Exception as e:
            results.append(_result(
                assertion, "crit", f"{assertion.type} assertion must evaluate without error",
                f"assertion raised {type(e).__name__}: {e}",
            ))
    return results
