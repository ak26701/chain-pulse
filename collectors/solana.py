"""Solana mainnet-beta collector.

Native for two reasons. The first is slot selection: `getSlot` returns the
tip, but a block for that slot is frequently not retrievable yet, so the
collector falls back one slot - a response-dependent second call.

The second is USDC activity. Ethereum's Transfer log carries the amount in
its `data` field, so volume sums straight out of `eth_getLogs`. Solana's SPL
`transfer` instruction (unlike `transferChecked`) never references the mint
account, so there is no cheap way to filter by asset and sum amounts without
indexing every instruction. This collector tracks the count of new signatures
touching the USDC mint instead - a defensible proxy for "USDC activity this
interval" that needs no indexer. It is a count, not a volume, and the contract
names the metric accordingly rather than letting it be mistaken for dollars.
"""

import logging

import config
from collectors.base import JsonRpcClient, RawResult, timed

log = logging.getLogger("interlock.collectors.solana")


class SolanaCollector:
    name = "solana"

    def __init__(self, contract=None, rpc_url=None, session=None):
        source = (contract.source if contract else {}) or {}
        self.rpc = JsonRpcClient(
            rpc_url or source.get("url") or config.SOL_RPC_URL,
            timeout_sec=float(source.get("timeout_sec", config.HTTP_TIMEOUT_SEC)),
            session=session,
        )
        self.usdc_mint = source.get("usdc_mint", config.USDC_SOL_MINT)
        self._last_signature = None

    def _usdc_signature_count(self) -> int:
        """New signatures touching the USDC mint since the last observation.

        Pages backward with `before` cursors past the 1000-per-call cap, up to
        a bounded number of pages. A mid-pagination failure returns what was
        accumulated rather than discarding the interval - a partial count is a
        usable, if low, data point; a null is not.
        """
        until = self._last_signature
        before = None
        total = 0
        newest = None

        for _ in range(config.SOL_SIGNATURES_MAX_PAGES):
            params = {"limit": 1000}
            if until:
                params["until"] = until
            if before:
                params["before"] = before
            try:
                signatures = self.rpc.call("getSignaturesForAddress", [self.usdc_mint, params])
            except Exception as e:
                log.warning("[solana] getSignaturesForAddress page failed: %s", e)
                break
            if not signatures:
                break
            if newest is None:
                newest = signatures[0]["signature"]
            total += len(signatures)
            if len(signatures) < 1000:
                break
            before = signatures[-1]["signature"]

        if newest:
            self._last_signature = newest
        return total

    def fetch(self) -> RawResult:
        with timed() as clock:
            try:
                slot = self.rpc.call("getSlot", [])
            except Exception as e:
                return RawResult(
                    success=False, error=f"{type(e).__name__}: {e}", latency_ms=clock.elapsed_ms()
                )

            block, block_slot, last_error = None, None, None
            for candidate in (slot, slot - 1):
                try:
                    block = self.rpc.call("getBlock", [candidate, {
                        "transactionDetails": "signatures",
                        "maxSupportedTransactionVersion": 0,
                        "rewards": False,
                    }])
                except Exception as e:
                    last_error = e
                    continue
                if block is not None:
                    block_slot = candidate
                    break

            if block is None:
                return RawResult(
                    success=False,
                    error=(
                        f"no block retrievable at slot {slot} or {slot - 1}"
                        + (f": {last_error}" if last_error else "")
                    ),
                    latency_ms=clock.elapsed_ms(),
                )

            usdc = {"signature_count": None}
            try:
                usdc["signature_count"] = self._usdc_signature_count()
            except Exception as e:
                log.warning("[solana] USDC signature count unavailable: %s", e)

        return RawResult(
            success=True,
            document={"block": block, "slot": block_slot, "usdc": usdc},
            latency_ms=clock.ms,
        )
