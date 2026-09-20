"""A hash-linked evidence ledger over observations.

Monitoring output becomes interesting the moment somebody disputes it. A
vendor says their feed was fine during the window you were paid out for; a
regulator asks you to show that the price you acted on was the price you were
served. Both questions are about a record, and a record anyone can silently
edit after the fact answers neither.

Each entry commits to the one before it:

    entry_hash = sha256(prev_hash || canonical_json(payload))

Changing or deleting any historical entry invalidates every hash after it, so
tampering is detectable by recomputation rather than trust. This is ordinary
hash-chaining - the same construction as a git commit history - and it is
deliberately not a distributed ledger. It proves internal consistency, not
that the operator wrote the truth in the first place. Getting to the stronger
claim means periodically publishing a tip hash somewhere the operator does not
control, which the chain makes possible but does not itself provide.

The canonical bytes are stored verbatim alongside the hash, and verification
re-hashes those stored bytes rather than re-serializing the payload. A change
to how this module formats JSON can therefore never invalidate a historical
chain, which would otherwise be an own-goal every few releases.
"""

import hashlib
import json
from dataclasses import dataclass
from typing import Optional

GENESIS_HASH = "0" * 64


def canonical_json(payload) -> str:
    """Deterministic JSON: sorted keys, no incidental whitespace."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def hash_entry(prev_hash: str, canonical_payload: str) -> str:
    digest = hashlib.sha256()
    digest.update(prev_hash.encode("utf-8"))
    digest.update(canonical_payload.encode("utf-8"))
    return digest.hexdigest()


def schema_fingerprint(schema: dict) -> str:
    """Short digest of a schema snapshot.

    The ledger records the fingerprint rather than the full field map: it is
    enough to prove the shape at a point in time and to show when it changed,
    without the entry growing with the vendor's payload.
    """
    return hashlib.sha256(canonical_json(schema or {}).encode("utf-8")).hexdigest()[:16]


def build_payload(observation, results: list, verdict: str) -> dict:
    """The committed record of one observation and the verdict reached on it."""
    return {
        "source_id": observation.source_id,
        "observed_at": round(float(observation.ts), 6),
        "contract_hash": observation.contract_hash,
        "success": bool(observation.success),
        "error": observation.error,
        "latency_ms": None if observation.latency_ms is None else round(float(observation.latency_ms), 3),
        "metrics": {
            k: (None if v is None else round(float(v), 9))
            for k, v in sorted((observation.metrics or {}).items())
        },
        "schema_fingerprint": schema_fingerprint(observation.schema),
        "assertions": [
            {
                "id": r["assertion_id"],
                "type": r["type"],
                "severity": r["severity"],
                "value": None if r.get("value") is None else round(float(r["value"]), 9),
            }
            for r in sorted(results, key=lambda r: r["assertion_id"])
        ],
        "verdict": verdict,
    }


@dataclass
class ChainVerification:
    valid: bool
    entries_checked: int
    tip_hash: str = GENESIS_HASH
    broken_at_seq: Optional[int] = None
    reason: str = ""
    from_genesis: bool = True

    def __bool__(self) -> bool:
        return self.valid

    @property
    def claim(self) -> str:
        """What a passing verification actually proves, stated plainly."""
        if not self.valid:
            return "chain verification failed"
        if self.from_genesis:
            return f"every entry from genesis to seq {self.entries_checked} recomputes correctly"
        return (
            f"{self.entries_checked} entries recompute correctly against the supplied anchor; "
            "the anchor itself was taken on trust, not verified back to genesis"
        )


def verify_chain(entries, expected_prev: str = GENESIS_HASH) -> ChainVerification:
    """Recompute every link in a sequence of ledger entries, oldest first.

    Entries are mappings with `seq`, `prev_hash`, `entry_hash` and
    `payload_json` (the exact canonical bytes that were hashed). Returns the
    first sequence number where the chain stops holding, with the reason.

    `expected_prev` is the hash the first entry must point at. It defaults to
    genesis, which is the only setting that proves the whole history. Passing
    the stored hash of the entry before the window verifies just that window,
    a weaker claim that `ChainVerification.claim` states out loud so it cannot
    be quoted as if it were the strong one.
    """
    entries = list(entries)
    from_genesis = expected_prev == GENESIS_HASH
    expected_seq = None

    for i, entry in enumerate(entries):
        seq = entry["seq"]
        if expected_seq is None:
            expected_seq = seq
        elif seq != expected_seq:
            return ChainVerification(
                valid=False, entries_checked=i, tip_hash=expected_prev, broken_at_seq=seq,
                reason=f"sequence gap: expected seq {expected_seq}, found {seq}",
                from_genesis=from_genesis,
            )

        if entry["prev_hash"] != expected_prev:
            return ChainVerification(
                valid=False, entries_checked=i, tip_hash=expected_prev, broken_at_seq=seq,
                reason=(
                    f"entry {seq} points at prev_hash {entry['prev_hash'][:12]}... "
                    f"but the preceding entry hashes to {expected_prev[:12]}..."
                ),
                from_genesis=from_genesis,
            )

        recomputed = hash_entry(entry["prev_hash"], entry["payload_json"])
        if recomputed != entry["entry_hash"]:
            return ChainVerification(
                valid=False, entries_checked=i, tip_hash=expected_prev, broken_at_seq=seq,
                reason=(
                    f"entry {seq} payload does not match its hash "
                    f"(stored {entry['entry_hash'][:12]}..., recomputed {recomputed[:12]}...)"
                ),
                from_genesis=from_genesis,
            )

        expected_prev = entry["entry_hash"]
        expected_seq = seq + 1

    return ChainVerification(
        valid=True, entries_checked=len(entries), tip_hash=expected_prev,
        reason="chain intact" if entries else "ledger is empty",
        from_genesis=from_genesis,
    )
