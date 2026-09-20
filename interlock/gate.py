"""The gate: turning a verdict into a decision a consumer can act on.

A dashboard tells a human that a feed broke. A gate tells the code about to
use that feed not to. That difference is the whole reason this is a control
plane and not a monitoring tool - by the time a human reads the alert, the
pricing job has already run, and increasingly the thing acting on the data is
an automated process with no human in the loop at all.

Two decisions are encoded here, and both are per-contract because there is no
right global answer:

  policy       how bad things have to get before data stops flowing.
  on_stale     what to do when there is no recent verdict at all.

The second is the one teams get wrong. A gate that keeps serving its last
known-good answer after the engine has stopped observing is worse than no gate,
because it is confidently wrong. Failing closed is the safe default; a feed
whose absence should not take production down says so explicitly.
"""

import time
from dataclasses import dataclass, field
from typing import Optional

from interlock.assertions import SEVERITY_RANK, UNKNOWN, worst_severity

_BLOCKING_SEVERITIES = {
    "block_on_crit": {"crit"},
    "block_on_warn": {"warn", "crit"},
    "advisory": set(),
}


@dataclass
class GateDecision:
    source_id: str
    allow: bool
    severity: str
    policy: str
    evaluated_at: float
    observed_at: Optional[float] = None
    stale: bool = False
    age_sec: Optional[float] = None
    reasons: list = field(default_factory=list)
    failing: list = field(default_factory=list)
    ledger_seq: Optional[int] = None

    def to_dict(self) -> dict:
        return {
            "source_id": self.source_id,
            "allow": self.allow,
            "severity": self.severity,
            "policy": self.policy,
            "evaluated_at": self.evaluated_at,
            "observed_at": self.observed_at,
            "stale": self.stale,
            "age_sec": self.age_sec,
            "reasons": list(self.reasons),
            "failing": list(self.failing),
            "ledger_seq": self.ledger_seq,
        }


def decide(contract, latest_state: dict, now: float = None, ledger_seq: int = None) -> GateDecision:
    """Evaluate a contract's gate against the newest result for each assertion.

    `latest_state` maps assertion id -> the most recent stored result row, as
    returned by store.db.latest_assertion_state.
    """
    now = time.time() if now is None else now
    policy = contract.gate.policy
    blocking = _BLOCKING_SEVERITIES[policy]
    gated_ids = contract.gated_assertion_ids()

    rows = [latest_state[a_id] for a_id in gated_ids if a_id in latest_state]
    never_evaluated = [a_id for a_id in gated_ids if a_id not in latest_state]

    if not rows:
        return GateDecision(
            source_id=contract.id,
            allow=(contract.gate.on_stale == "allow"),
            severity=UNKNOWN,
            policy=policy,
            evaluated_at=now,
            stale=True,
            reasons=[
                "no verdict has ever been recorded for this source"
                + (f" (waiting on: {', '.join(never_evaluated)})" if never_evaluated else "")
            ],
            ledger_seq=ledger_seq,
        )

    observed_at = max(float(r["ts"]) for r in rows)
    age = now - observed_at
    stale = age > contract.gate.stale_after_sec
    severity = worst_severity([r["severity"] for r in rows])

    failing = [
        {
            "assertion_id": r["assertion_id"],
            "type": r["type"],
            "severity": r["severity"],
            "message": r["message"],
            "rule": r["rule"],
        }
        for r in sorted(
            rows, key=lambda r: SEVERITY_RANK.get(r["severity"], -1), reverse=True
        )
        if r["severity"] in blocking or (policy == "advisory" and r["severity"] in SEVERITY_RANK
                                         and SEVERITY_RANK[r["severity"]] > 0)
    ]

    reasons = [f"{f['assertion_id']}: {f['message']}" for f in failing]
    allow = severity not in blocking

    if never_evaluated:
        reasons.append(
            "assertions with no recorded result yet: " + ", ".join(never_evaluated)
        )

    if stale:
        reasons.insert(
            0,
            f"last verdict is {age:.0f}s old, past this contract's staleness limit "
            f"of {contract.gate.stale_after_sec:.0f}s",
        )
        if contract.gate.on_stale == "block":
            allow = False

    return GateDecision(
        source_id=contract.id,
        allow=allow,
        severity=severity,
        policy=policy,
        evaluated_at=now,
        observed_at=observed_at,
        stale=stale,
        age_sec=age,
        reasons=reasons,
        failing=failing,
        ledger_seq=ledger_seq,
    )
