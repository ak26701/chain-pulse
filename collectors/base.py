"""Shared data model for collector poll results.

Every chain collector (ethereum.py, solana.py, ...) produces a PollResult so
that checks/ and store/ never need to know about chain-specific quirks.
"""

from dataclasses import asdict, dataclass, field
from typing import Optional


def schema_snapshot(d: dict) -> dict:
    """Top-level field-name -> type-name map, used for schema drift detection.

    Only the top level is snapshotted (not nested structures) since that's
    where additions/removals/type changes are meaningful signal for a
    consumer of the API, and it keeps the stored snapshot small.
    """
    return {k: type(v).__name__ for k, v in d.items()}


@dataclass
class PollResult:
    chain: str
    ts: float
    success: bool
    error: Optional[str] = None
    latency_ms: Optional[float] = None
    block_number: Optional[int] = None
    block_timestamp: Optional[int] = None
    tx_count: Optional[int] = None
    fee_metric: Optional[float] = None
    transfer_count: Optional[int] = None
    transfer_volume: Optional[float] = None
    schema_json: dict = field(default_factory=dict)

    def to_row(self) -> dict:
        return asdict(self)
