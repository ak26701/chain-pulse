"""Ethereum collector: latest block metadata + USDC Transfer events via a public JSON-RPC endpoint.

No API key required (uses ethereum-rpc.publicnode.com). Each poll fetches the
latest block (number, timestamp, gas used, tx count) and USDC Transfer logs
emitted since the previous poll's block.
"""

import time

import requests

import config
from collectors.base import PollResult, schema_snapshot

USDC_DECIMALS = 6


class EthereumCollector:
    chain = "ethereum"

    def __init__(self, rpc_url=None, usdc_address=None, transfer_topic=None):
        self.rpc_url = rpc_url or config.ETH_RPC_URL
        self.usdc_address = usdc_address or config.USDC_ETH_ADDRESS
        self.transfer_topic = transfer_topic or config.USDC_ETH_TRANSFER_TOPIC
        self._session = requests.Session()
        self._last_block_number = None

    def _rpc(self, method: str, params: list):
        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        resp = self._session.post(self.rpc_url, json=payload, timeout=config.HTTP_TIMEOUT_SEC)
        resp.raise_for_status()
        body = resp.json()
        if "error" in body:
            raise RuntimeError(f"{method} RPC error: {body['error']}")
        return body["result"]

    def poll(self) -> PollResult:
        start = time.time()
        try:
            block = self._rpc("eth_getBlockByNumber", ["latest", False])
            if block is None:
                raise RuntimeError("eth_getBlockByNumber returned null result")
        except Exception as e:
            return PollResult(
                chain=self.chain,
                ts=time.time(),
                success=False,
                error=str(e),
                latency_ms=(time.time() - start) * 1000,
            )

        block_number = int(block["number"], 16)
        block_timestamp = int(block["timestamp"], 16)
        tx_count = len(block.get("transactions", []))
        gas_used = int(block["gasUsed"], 16)

        if self._last_block_number is not None:
            from_block_num = min(self._last_block_number + 1, block_number)
        else:
            from_block_num = max(block_number - 5, 0)

        transfer_count = None
        transfer_volume = None
        try:
            logs = self._rpc(
                "eth_getLogs",
                [
                    {
                        "fromBlock": hex(from_block_num),
                        "toBlock": block["number"],
                        "address": self.usdc_address,
                        "topics": [self.transfer_topic],
                    }
                ],
            )
            transfer_count = len(logs)
            transfer_volume = sum(
                int(log["data"], 16) for log in logs if log.get("data") and log["data"] != "0x"
            ) / (10 ** USDC_DECIMALS)
        except Exception:
            # A getLogs hiccup shouldn't fail the whole poll; block metadata still stands.
            pass

        self._last_block_number = block_number

        return PollResult(
            chain=self.chain,
            ts=time.time(),
            success=True,
            latency_ms=(time.time() - start) * 1000,
            block_number=block_number,
            block_timestamp=block_timestamp,
            tx_count=tx_count,
            fee_metric=float(gas_used),
            transfer_count=transfer_count,
            transfer_volume=transfer_volume,
            schema_json=schema_snapshot(block),
        )
