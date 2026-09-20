"""Process-level configuration: where things live and how to reach them.

Thresholds are deliberately absent. Everything about what "healthy" means for
a source lives in that source's contract under contracts/, where it is
reviewable, versioned, and hashed into the evidence ledger. A threshold that
can be changed in a Python constant, outside the contract, is a threshold
nobody can prove was in force at the time of an incident.
"""

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("INTERLOCK_DB", os.path.join(BASE_DIR, "store", "interlock.db"))
CONTRACTS_DIR = os.environ.get("INTERLOCK_CONTRACTS", os.path.join(BASE_DIR, "contracts"))

DASHBOARD_HOST = os.environ.get("INTERLOCK_HOST", "127.0.0.1")
DASHBOARD_PORT = int(os.environ.get("INTERLOCK_PORT", "5050"))

HTTP_TIMEOUT_SEC = 10

# --- Native chain collectors -------------------------------------------------
# Endpoints and on-chain addresses the hand-written collectors need. These are
# identifiers, not tunables: changing one points at a different source, which
# is a contract change, not a config tweak.

ETH_RPC_URL = os.environ.get("INTERLOCK_ETH_RPC", "https://ethereum-rpc.publicnode.com")
SOL_RPC_URL = os.environ.get("INTERLOCK_SOL_RPC", "https://api.mainnet-beta.solana.com")

USDC_ETH_ADDRESS = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"
# keccak256("Transfer(address,address,uint256)")
USDC_ETH_TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
USDC_ETH_DECIMALS = 6
# How far back to look for transfers on the first poll, before a cursor exists.
ETH_COLD_START_BLOCKS = 5

USDC_SOL_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
# getSignaturesForAddress caps at 1000 per call; page backward with `before`
# until the `until` cursor is reached. Bounded so a stale or pruned cursor
# cannot turn one poll into unbounded pagination against a public endpoint.
SOL_SIGNATURES_MAX_PAGES = 10
