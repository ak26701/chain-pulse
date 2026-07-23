"""Volume anomaly check: is this interval's USDC transfer activity
statistically abnormal vs. a rolling baseline?

Rule: z-score of transfer_count against the mean/stdev of the last N
successful polls. Requires a minimum sample size before it will flag
anything, so the first few polls after startup don't generate noise.
"""

import statistics

import config


def check_volume_anomaly(poll: dict, history: list) -> dict:
    chain = poll["chain"]
    window = config.VOLUME_BASELINE_WINDOW
    min_samples = config.VOLUME_MIN_SAMPLES
    warn_z = config.VOLUME_Z_WARN
    crit_z = config.VOLUME_Z_CRIT
    rule = (
        f"transfer_count z-score vs rolling {window}-poll baseline must stay within "
        f"+/-{warn_z} (warn) / +/-{crit_z} (crit)"
    )

    if not poll["success"] or poll.get("transfer_count") is None:
        return {
            "check_name": "volume_anomaly",
            "severity": "crit" if not poll["success"] else "warn",
            "rule": rule,
            "message": (
                f"poll failed, no transfer count available ({poll.get('error') or 'unknown error'})"
                if not poll["success"]
                else "transfer count unavailable this poll"
            ),
            "value": None,
            "threshold": warn_z,
        }

    baseline_values = [
        h["transfer_count"]
        for h in history[:window]
        if h.get("transfer_count") is not None
    ]

    if len(baseline_values) < min_samples:
        return {
            "check_name": "volume_anomaly",
            "severity": "ok",
            "rule": rule,
            "message": (
                f"insufficient baseline data (n={len(baseline_values)}, need {min_samples}); "
                f"transfer_count={poll['transfer_count']}"
            ),
            "value": None,
            "threshold": warn_z,
        }

    mean = statistics.mean(baseline_values)
    stdev = statistics.pstdev(baseline_values)
    current = poll["transfer_count"]

    if stdev == 0:
        z = 0.0 if current == mean else (crit_z + 1) * (1 if current > mean else -1)
    else:
        z = (current - mean) / stdev

    if abs(z) > crit_z:
        severity = "crit"
    elif abs(z) > warn_z:
        severity = "warn"
    else:
        severity = "ok"

    return {
        "check_name": "volume_anomaly",
        "severity": severity,
        "rule": rule,
        "message": (
            f"transfer_count={current} vs baseline mean={mean:.1f} stdev={stdev:.1f} "
            f"(z={z:.2f}, n={len(baseline_values)})"
        ),
        "value": z,
        "threshold": warn_z,
    }
