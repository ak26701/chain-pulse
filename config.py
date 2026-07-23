"""Central configuration for Chain Pulse: RPC endpoints, tracked assets, and check thresholds.

All thresholds live here so the checks/ modules stay pure logic and the
rules driving each flag are easy to point to during a demo.
"""

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "store", "chainpulse.db")

# --- RPC endpoints (public, no API key required) ---
ETH_RPC_URL = "https://ethereum-rpc.publicnode.com"
SOL_RPC_URL = "https://api.mainnet-beta.solana.com"

HTTP_TIMEOUT_SEC = 10

# --- Tracked asset: USDC on each chain ---
USDC_ETH_ADDRESS = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"
# keccak256("Transfer(address,address,uint256)")
USDC_ETH_TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
USDC_SOL_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
# getSignaturesForAddress caps at 1000/call; page backward via `before` until
# the `until` cursor is reached or this many pages are exhausted (safety cap
# so a stale/pruned cursor can't trigger unbounded pagination).
SOL_SIGNATURES_MAX_PAGES = 10

# --- Poll cadence per chain (seconds) ---
POLL_INTERVAL_SEC = {
    "ethereum": 15,
    "solana": 12,
}

# --- Freshness thresholds: age = poll_time - chain_reported_block_timestamp ---
# Ethereum blocks land roughly every ~12s; Solana slots roughly every ~0.4s
# but blockTime is only updated once per block, so give it more headroom.
FRESHNESS_WARN_SEC = {
    "ethereum": 60,
    "solana": 30,
}
FRESHNESS_CRIT_SEC = {
    "ethereum": 180,
    "solana": 90,
}

# --- Completeness: required top-level fields in each collector's raw response ---
REQUIRED_BLOCK_FIELDS = {
    "ethereum": ["number", "timestamp", "gasUsed", "gasLimit", "transactions"],
    "solana": ["blockHeight", "blockTime", "blockhash", "signatures"],
}

# --- Volume anomaly: rolling z-score baseline over recent successful polls ---
VOLUME_BASELINE_WINDOW = 20
VOLUME_MIN_SAMPLES = 5
VOLUME_Z_WARN = 2.5
VOLUME_Z_CRIT = 4.0

# --- Latency: adaptive (relative to rolling mean) with an absolute safety net ---
LATENCY_BASELINE_WINDOW = 20
LATENCY_MIN_SAMPLES = 5
LATENCY_ABS_WARN_MS = 2000
LATENCY_ABS_CRIT_MS = 6000
LATENCY_REL_WARN_MULT = 3.0
LATENCY_REL_CRIT_MULT = 6.0
