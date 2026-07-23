"""Solana collector: latest finalized slot/block metadata + USDC mint activity
via the public mainnet-beta JSON-RPC endpoint. No API key required.

USDC transfer volume on Solana can't be cheaply summed the way Ethereum's
Transfer log `data` field allows (SPL `transfer` instructions don't carry
the mint account), so we track transfer *count* as the volume proxy: the
number of new transaction signatures referencing the USDC mint account
since the previous poll, via getSignaturesForAddress.
"""

import time

import requests

import config
from collectors.base import PollResult, schema_snapshot


class SolanaCollector:
    chain = "solana"

    def __init__(self, rpc_url=None, usdc_mint=None):
        self.rpc_url = rpc_url or config.SOL_RPC_URL
        self.usdc_mint = usdc_mint or config.USDC_SOL_MINT
        self._session = requests.Session()
        self._last_signature = None

    def _rpc(self, method: str, params: list):
        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        resp = self._session.post(self.rpc_url, json=payload, timeout=config.HTTP_TIMEOUT_SEC)
        resp.raise_for_status()
        body = resp.json()
        if "error" in body:
            raise RuntimeError(f"{method} RPC error: {body['error']}")
        return body["result"]

    def _count_signatures_since_last_poll(self) -> int:
        """True count of USDC-mint signatures since the last poll, paginating
        past getSignaturesForAddress's 1000-per-call cap via `before` cursors.

        Bounded by SOL_SIGNATURES_MAX_PAGES so a stale/pruned `until` cursor
        can't trigger unbounded pagination against a public endpoint. A
        mid-pagination failure returns whatever was accumulated so far rather
        than discarding the whole poll's count.
        """
        until = self._last_signature
        before = None
        total = 0
        newest_signature = None

        for _ in range(config.SOL_SIGNATURES_MAX_PAGES):
            params = {"limit": 1000}
            if until:
                params["until"] = until
            if before:
                params["before"] = before
            try:
                sigs = self._rpc("getSignaturesForAddress", [self.usdc_mint, params])
            except Exception:
                break
            if not sigs:
                break
            if newest_signature is None:
                newest_signature = sigs[0]["signature"]
            total += len(sigs)
            if len(sigs) < 1000:
                break
            before = sigs[-1]["signature"]

        if newest_signature:
            self._last_signature = newest_signature
        return total

    def poll(self) -> PollResult:
        start = time.time()
        try:
            slot = self._rpc("getSlot", [])
        except Exception as e:
            return PollResult(
                chain=self.chain,
                ts=time.time(),
                success=False,
                error=str(e),
                latency_ms=(time.time() - start) * 1000,
            )

        block = None
        block_slot = slot
        for candidate in (slot, slot - 1):
            try:
                block = self._rpc(
                    "getBlock",
                    [candidate, {"transactionDetails": "signatures", "maxSupportedTransactionVersion": 0}],
                )
                block_slot = candidate
                if block is not None:
                    break
            except Exception:
                continue

        if block is None:
            return PollResult(
                chain=self.chain,
                ts=time.time(),
                success=False,
                error=f"getBlock unavailable for slot {slot} (and {slot - 1})",
                latency_ms=(time.time() - start) * 1000,
                block_number=slot,
            )

        tx_count = len(block.get("signatures", []))

        transfer_count = None
        try:
            transfer_count = self._count_signatures_since_last_poll()
        except Exception:
            pass

        return PollResult(
            chain=self.chain,
            ts=time.time(),
            success=True,
            latency_ms=(time.time() - start) * 1000,
            block_number=block_slot,
            block_timestamp=block.get("blockTime"),
            tx_count=tx_count,
            fee_metric=None,
            transfer_count=transfer_count,
            transfer_volume=None,
            schema_json=schema_snapshot(block),
        )
