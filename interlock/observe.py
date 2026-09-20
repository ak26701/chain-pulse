"""Observations: the normalized record of one look at a source.

Every collector - the generic HTTP one driven entirely by a contract, and the
hand-written chain collectors that need multi-call logic YAML cannot express -
does exactly one job: return a `RawResult` holding the JSON document it
assembled, plus how long that took and whether it worked.

Everything after that is uniform. `build_observation` applies the contract's
metric paths and schema scope to the document and produces an `Observation`,
which is the only thing assertions, storage, the ledger and the gate ever see.
Keeping extraction out of collectors is what makes adding a source a config
change instead of an engineering project.
"""

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from interlock.extract import extract, schema_snapshot


@dataclass
class RawResult:
    """What a collector returns: a JSON document, or the reason there isn't one."""
    success: bool
    document: Any = field(default_factory=dict)
    error: Optional[str] = None
    latency_ms: Optional[float] = None


@dataclass
class Observation:
    """One evaluated look at a source, ready for assertions and storage."""
    source_id: str
    ts: float
    success: bool
    error: Optional[str] = None
    latency_ms: Optional[float] = None
    metrics: dict = field(default_factory=dict)
    schema: dict = field(default_factory=dict)
    contract_hash: str = ""
    id: Optional[int] = None  # assigned by the store on insert

    def metric(self, name: str) -> Optional[float]:
        return self.metrics.get(name)


def coerce_metric(value: Any, fmt: str) -> Optional[float]:
    """Turn a raw extracted value into a float under the declared format.

    Returns None rather than raising when the value is absent or the wrong
    shape. A metric that failed to parse is a real condition the contract has
    assertions for (required_fields, range, freshness all report a missing
    value); a traceback here would replace that specific signal with a generic
    poll failure and lose the detail.
    """
    if value is None:
        return None
    try:
        if fmt == "number":
            if isinstance(value, bool):
                return float(value)
            return float(value)
        if fmt == "hex_int":
            if isinstance(value, int):
                return float(value)
            text = str(value)
            return float(int(text, 16))
        if fmt == "count":
            return float(len(value))
        if fmt == "epoch_s":
            return float(value)
        if fmt == "epoch_ms":
            return float(value) / 1000.0
        if fmt == "iso8601":
            text = str(value).strip()
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            parsed = datetime.fromisoformat(text)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.timestamp()
        if fmt == "date":
            parsed = datetime.strptime(str(value).strip(), "%Y-%m-%d").replace(tzinfo=timezone.utc)
            return parsed.timestamp()
    except (TypeError, ValueError, OverflowError):
        return None
    return None


def build_observation(contract, raw: RawResult, ts: Optional[float] = None) -> Observation:
    """Apply a contract's metric paths and schema scope to a collector's document."""
    ts = time.time() if ts is None else ts

    if not raw.success:
        return Observation(
            source_id=contract.id,
            ts=ts,
            success=False,
            error=raw.error or "collector reported failure without an error message",
            latency_ms=raw.latency_ms,
            metrics={m.name: None for m in contract.metrics},
            schema={},
            contract_hash=contract.content_hash,
        )

    document = raw.document
    metrics = {}
    for m in contract.metrics:
        metrics[m.name] = coerce_metric(extract(document, m.path), m.format)

    return Observation(
        source_id=contract.id,
        ts=ts,
        success=True,
        error=None,
        latency_ms=raw.latency_ms,
        metrics=metrics,
        schema=schema_snapshot(document, contract.schema_scope),
        contract_hash=contract.content_hash,
    )
