"""Ethereum mainnet collector.

Two calls per observation against a public JSON-RPC endpoint (no API key):
the latest block header, and the USDC Transfer logs emitted since the block
this collector last saw. The log query is why this is native rather than a
YAML contract - the `fromBlock` argument depends on cursor state carried
between polls, which a declarative source cannot express.
"""

import logging

import config
from collectors.base import JsonRpcClient, RawResult, timed

log = logging.getLogger("interlock.collectors.ethereum")


class EthereumCollector:
    name = "ethereum"

    def __init__(self, contract=None, rpc_url=None, session=None):
        source = (contract.source if contract else {}) or {}
        self.rpc = JsonRpcClient(
            rpc_url or source.get("url") or config.ETH_RPC_URL,
            timeout_sec=float(source.get("timeout_sec", config.HTTP_TIMEOUT_SEC)),
            session=session,
        )
        self.usdc_address = source.get("usdc_address", config.USDC_ETH_ADDRESS)
        self.transfer_topic = source.get("transfer_topic", config.USDC_ETH_TRANSFER_TOPIC)
        self._last_block_number = None

    def fetch(self) -> RawResult:
        with timed() as clock:
            try:
                block = self.rpc.call("eth_getBlockByNumber", ["latest", False])
                if block is None:
                    raise RuntimeError("eth_getBlockByNumber returned a null block")
            except Exception as e:
                return RawResult(
                    success=False, error=f"{type(e).__name__}: {e}", latency_ms=clock.elapsed_ms()
                )

            block_number = int(block["number"], 16)
            from_block = (
                min(self._last_block_number + 1, block_number)
                if self._last_block_number is not None
                else max(block_number - config.ETH_COLD_START_BLOCKS, 0)
            )

            usdc = {
                "transfer_count": None,
                "transfer_volume": None,
                "from_block": from_block,
                "to_block": block_number,
            }
            try:
                logs = self.rpc.call("eth_getLogs", [{
                    "fromBlock": hex(from_block),
                    "toBlock": block["number"],
                    "address": self.usdc_address,
                    "topics": [self.transfer_topic],
                }])
                usdc["transfer_count"] = len(logs)
                usdc["transfer_volume"] = sum(
                    int(entry["data"], 16)
                    for entry in logs
                    if entry.get("data") and entry["data"] != "0x"
                ) / (10 ** config.USDC_ETH_DECIMALS)
            except Exception as e:
                # The block header is the primary signal and it succeeded. A
                # getLogs hiccup leaves the transfer metrics null, which the
                # contract's assertions report as missing rather than as zero -
                # recording it as zero would be a fabricated data point, and
                # would drag the rolling baseline down with it.
                log.warning("[ethereum] getLogs failed, transfer metrics unavailable: %s", e)

        self._last_block_number = block_number
        return RawResult(
            success=True,
            document={"block": block, "usdc": usdc},
            latency_ms=clock.ms,
        )
