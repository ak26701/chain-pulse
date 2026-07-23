"""Chain Pulse poller: runs each chain's collector on its own interval,
persists poll results, and evaluates observability checks against each poll.

Run alongside dashboard/server.py (separate process) to see live results.
"""

import logging
import threading
import time

import config
import store.db as db
from checks.runner import run_checks
from collectors.ethereum import EthereumCollector
from collectors.solana import SolanaCollector

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("chainpulse")

SEVERITY_LOG_LEVEL = {"ok": logging.INFO, "warn": logging.WARNING, "crit": logging.ERROR}

COLLECTORS = {
    "ethereum": EthereumCollector(),
    "solana": SolanaCollector(),
}


def poll_loop(chain: str, collector, interval_sec: int, stop_event: threading.Event):
    log.info("starting poller for %s (every %ss)", chain, interval_sec)
    while not stop_event.is_set():
        poll_result = collector.poll()
        poll_row = poll_result.to_row()
        poll_id = db.insert_poll(poll_row)
        poll_row["id"] = poll_id

        if poll_row["success"]:
            log.info(
                "[%s] poll ok: block=%s tx_count=%s transfers=%s latency=%.0fms",
                chain,
                poll_row.get("block_number"),
                poll_row.get("tx_count"),
                poll_row.get("transfer_count"),
                poll_row.get("latency_ms") or 0.0,
            )
        else:
            log.error("[%s] poll failed: %s", chain, poll_row.get("error"))

        results = run_checks(poll_row, poll_id)
        for r in results:
            level = SEVERITY_LOG_LEVEL.get(r["severity"], logging.INFO)
            log.log(level, "[%s] %s -> %s: %s", chain, r["check_name"], r["severity"], r["message"])

        stop_event.wait(interval_sec)


def main():
    db.init_db()
    stop_event = threading.Event()
    threads = []
    for chain, collector in COLLECTORS.items():
        interval = config.POLL_INTERVAL_SEC[chain]
        t = threading.Thread(target=poll_loop, args=(chain, collector, interval, stop_event), daemon=True)
        t.start()
        threads.append(t)

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        log.info("shutting down...")
        stop_event.set()
        for t in threads:
            t.join(timeout=5)


if __name__ == "__main__":
    main()
