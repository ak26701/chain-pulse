"""Collector parsing and cursor logic, with the JSON-RPC layer stubbed out.

Nothing here touches the network: each test replaces the collector's _rpc
method with a scripted responder.
"""

import pytest

import config
from collectors.ethereum import EthereumCollector
from collectors.solana import SolanaCollector


def eth_block(number=18_000_000, timestamp=1_700_000_000, tx_count=3, gas_used=15_000_000):
    return {
        "number": hex(number),
        "timestamp": hex(timestamp),
        "gasUsed": hex(gas_used),
        "gasLimit": hex(30_000_000),
        "transactions": [f"0x{i:064x}" for i in range(tx_count)],
    }


def usdc_log(amount_units):
    return {"data": hex(amount_units)}


def stub_rpc(collector, responses):
    """Route _rpc by method name; a callable value is invoked with the params."""
    calls = []

    def _rpc(method, params):
        calls.append((method, params))
        value = responses[method]
        if callable(value):
            return value(params)
        if isinstance(value, Exception):
            raise value
        return value

    collector._rpc = _rpc
    return calls


def getlogs_filter(calls):
    """The filter object from the last eth_getLogs call."""
    return [params for method, params in calls if method == "eth_getLogs"][-1][0]


# --- Ethereum ---


def test_ethereum_parses_hex_block_fields():
    c = EthereumCollector()
    stub_rpc(c, {"eth_getBlockByNumber": eth_block(tx_count=5), "eth_getLogs": []})
    result = c.poll()

    assert result.success is True
    assert result.chain == "ethereum"
    assert result.block_number == 18_000_000
    assert result.block_timestamp == 1_700_000_000
    assert result.tx_count == 5
    assert result.fee_metric == 15_000_000.0
    assert result.latency_ms is not None


def test_ethereum_sums_transfer_volume_in_whole_usdc():
    """USDC has 6 decimals, so raw log amounts are scaled down by 1e6."""
    c = EthereumCollector()
    stub_rpc(
        c,
        {
            "eth_getBlockByNumber": eth_block(),
            "eth_getLogs": [usdc_log(1_500_000), usdc_log(2_500_000)],
        },
    )
    result = c.poll()
    assert result.transfer_count == 2
    assert result.transfer_volume == pytest.approx(4.0)


def test_ethereum_skips_logs_with_empty_data():
    c = EthereumCollector()
    stub_rpc(
        c,
        {"eth_getBlockByNumber": eth_block(), "eth_getLogs": [usdc_log(1_000_000), {"data": "0x"}]},
    )
    result = c.poll()
    assert result.transfer_count == 2
    assert result.transfer_volume == pytest.approx(1.0)


def test_ethereum_snapshots_the_response_schema():
    c = EthereumCollector()
    stub_rpc(c, {"eth_getBlockByNumber": eth_block(), "eth_getLogs": []})
    assert c.poll().schema_json == {
        "number": "str",
        "timestamp": "str",
        "gasUsed": "str",
        "gasLimit": "str",
        "transactions": "list",
    }


def test_ethereum_first_poll_uses_a_default_lookback_window():
    c = EthereumCollector()
    calls = stub_rpc(c, {"eth_getBlockByNumber": eth_block(number=100), "eth_getLogs": []})
    c.poll()
    assert int(getlogs_filter(calls)["fromBlock"], 16) == 95


def test_ethereum_subsequent_polls_resume_from_the_last_seen_block():
    """Without a cursor the transfer count would double-count blocks between polls."""
    c = EthereumCollector()
    calls = stub_rpc(c, {"eth_getBlockByNumber": eth_block(number=100), "eth_getLogs": []})
    c.poll()

    calls = stub_rpc(c, {"eth_getBlockByNumber": eth_block(number=105), "eth_getLogs": []})
    c.poll()
    log_filter = getlogs_filter(calls)
    assert int(log_filter["fromBlock"], 16) == 101
    assert int(log_filter["toBlock"], 16) == 105


def test_ethereum_does_not_scan_backwards_when_the_head_stalls():
    """If the node serves the same block twice, fromBlock must not exceed toBlock."""
    c = EthereumCollector()
    stub_rpc(c, {"eth_getBlockByNumber": eth_block(number=100), "eth_getLogs": []})
    c.poll()
    calls = stub_rpc(c, {"eth_getBlockByNumber": eth_block(number=100), "eth_getLogs": []})
    c.poll()
    assert int(getlogs_filter(calls)["fromBlock"], 16) == 100


def test_ethereum_survives_a_getlogs_failure():
    """Block metadata still stands; only the volume signal is lost for that poll."""
    c = EthereumCollector()
    stub_rpc(
        c,
        {"eth_getBlockByNumber": eth_block(), "eth_getLogs": RuntimeError("query returned too many results")},
    )
    result = c.poll()
    assert result.success is True
    assert result.block_number == 18_000_000
    assert result.transfer_count is None
    assert result.transfer_volume is None


def test_ethereum_block_fetch_failure_returns_a_failed_poll():
    c = EthereumCollector()
    stub_rpc(c, {"eth_getBlockByNumber": RuntimeError("502 Bad Gateway")})
    result = c.poll()
    assert result.success is False
    assert "502 Bad Gateway" in result.error
    assert result.latency_ms is not None


def test_ethereum_null_block_result_returns_a_failed_poll():
    """A JSON-RPC 'result: null' is a valid response but not a usable block."""
    c = EthereumCollector()
    stub_rpc(c, {"eth_getBlockByNumber": None})
    result = c.poll()
    assert result.success is False
    assert "null result" in result.error


# --- Solana ---


def sol_block(block_time=1_700_000_000, signature_count=3):
    return {
        "blockHeight": 200_000_000,
        "blockTime": block_time,
        "blockhash": "abc",
        "signatures": [f"sig{i}" for i in range(signature_count)],
    }


def sigs(n, prefix="s"):
    return [{"signature": f"{prefix}{i}"} for i in range(n)]


def test_solana_parses_block_metadata():
    c = SolanaCollector()
    stub_rpc(
        c,
        {
            "getSlot": 250_000_000,
            "getBlock": sol_block(signature_count=4),
            "getSignaturesForAddress": sigs(7),
        },
    )
    result = c.poll()

    assert result.success is True
    assert result.block_number == 250_000_000
    assert result.block_timestamp == 1_700_000_000
    assert result.tx_count == 4
    assert result.transfer_count == 7
    assert result.transfer_volume is None  # not summable on Solana; see README


def test_solana_falls_back_to_the_previous_slot():
    """The current slot often is not yet confirmed as a block."""
    c = SolanaCollector()

    def get_block(params):
        if params[0] == 250_000_000:
            raise RuntimeError("Block not available for slot 250000000")
        return sol_block()

    stub_rpc(c, {"getSlot": 250_000_000, "getBlock": get_block, "getSignaturesForAddress": []})
    result = c.poll()
    assert result.success is True
    assert result.block_number == 249_999_999


def test_solana_gives_up_after_both_candidate_slots():
    c = SolanaCollector()
    stub_rpc(c, {"getSlot": 250_000_000, "getBlock": RuntimeError("not available")})
    result = c.poll()
    assert result.success is False
    assert "getBlock unavailable" in result.error
    assert result.block_number == 250_000_000


def test_solana_getslot_failure_returns_a_failed_poll():
    c = SolanaCollector()
    stub_rpc(c, {"getSlot": RuntimeError("429 Too Many Requests")})
    result = c.poll()
    assert result.success is False
    assert "429" in result.error


def test_solana_paginates_past_the_1000_signature_cap():
    c = SolanaCollector()
    pages = [sigs(1000, "a"), sigs(250, "b")]
    calls = []

    def get_sigs(params):
        calls.append(params[1])
        return pages[len(calls) - 1]

    stub_rpc(c, {"getSlot": 1, "getBlock": sol_block(), "getSignaturesForAddress": get_sigs})
    assert c.poll().transfer_count == 1250
    assert calls[1]["before"] == "a999"


def test_solana_pagination_is_capped():
    """A stale cursor must not trigger unbounded paging against a public endpoint."""
    c = SolanaCollector()
    calls = []

    def get_sigs(params):
        calls.append(params[1])
        return sigs(1000)

    stub_rpc(c, {"getSlot": 1, "getBlock": sol_block(), "getSignaturesForAddress": get_sigs})
    result = c.poll()
    assert len(calls) == config.SOL_SIGNATURES_MAX_PAGES
    assert result.transfer_count == 1000 * config.SOL_SIGNATURES_MAX_PAGES


def test_solana_advances_its_cursor_to_the_newest_signature():
    c = SolanaCollector()
    stub_rpc(c, {"getSlot": 1, "getBlock": sol_block(), "getSignaturesForAddress": sigs(3, "x")})
    c.poll()
    assert c._last_signature == "x0"

    calls = []

    def get_sigs(params):
        calls.append(params[1])
        return []

    stub_rpc(c, {"getSlot": 1, "getBlock": sol_block(), "getSignaturesForAddress": get_sigs})
    c.poll()
    assert calls[0]["until"] == "x0"


def test_solana_keeps_a_partial_count_when_pagination_fails_midway():
    c = SolanaCollector()
    pages = [sigs(1000, "a"), RuntimeError("timeout")]
    calls = []

    def get_sigs(params):
        calls.append(params[1])
        page = pages[len(calls) - 1]
        if isinstance(page, Exception):
            raise page
        return page

    stub_rpc(c, {"getSlot": 1, "getBlock": sol_block(), "getSignaturesForAddress": get_sigs})
    result = c.poll()
    assert result.success is True
    assert result.transfer_count == 1000


def test_solana_null_block_time_is_carried_through_as_none():
    """freshness treats a null blockTime as crit; the collector must not invent one."""
    c = SolanaCollector()
    stub_rpc(
        c,
        {"getSlot": 1, "getBlock": sol_block(block_time=None), "getSignaturesForAddress": []},
    )
    assert c.poll().block_timestamp is None
