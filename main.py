"""Interlock engine: watch every contract in contracts/ and record the verdicts.

    python3 main.py                 # run forever, one thread per contract
    python3 main.py --once          # one cycle per contract, then exit
    python3 main.py --only <id>     # restrict to specific contracts (repeatable)
    python3 main.py --contracts DIR # load contracts from somewhere else

Run alongside dashboard/server.py, which reads the same SQLite file.
"""

import argparse
import logging
import signal
import sys
import threading

import config
import store.db as db
from collectors.ethereum import EthereumCollector
from collectors.solana import SolanaCollector
from interlock.contract import load_contracts
from interlock.engine import SourceRunner, register_collector

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("interlock")

register_collector("ethereum", EthereumCollector)
register_collector("solana", SolanaCollector)

_VERDICT_LEVEL = {
    "ok": logging.INFO,
    "unknown": logging.INFO,
    "warn": logging.WARNING,
    "crit": logging.ERROR,
}


def log_cycle(runner, result):
    observation = result.observation
    log.log(
        _VERDICT_LEVEL.get(result.verdict, logging.INFO),
        "[%s] %s in %s | %s",
        observation.source_id,
        result.verdict.upper(),
        f"{observation.latency_ms:.0f}ms" if observation.latency_ms is not None else "no timing",
        ", ".join(f"{k}={_fmt(v)}" for k, v in sorted(observation.metrics.items())) or "no metrics",
    )
    for flagged in result.flagged:
        log.log(
            _VERDICT_LEVEL.get(flagged["severity"], logging.WARNING),
            "[%s]   %s (%s): %s",
            observation.source_id, flagged["assertion_id"], flagged["severity"], flagged["message"],
        )


def _fmt(value):
    if value is None:
        return "null"
    if float(value).is_integer() and abs(value) < 1e15:
        return f"{int(value)}"
    return f"{value:.6g}"


def build_runners(contracts):
    runners = []
    for contract in contracts:
        db.upsert_source(contract)
        runners.append(SourceRunner(contract))
    return runners


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the Interlock data-contract engine.")
    parser.add_argument("--contracts", default=config.CONTRACTS_DIR, help="contract directory")
    parser.add_argument("--once", action="store_true", help="run one cycle per contract and exit")
    parser.add_argument("--only", action="append", default=[], metavar="CONTRACT_ID",
                        help="only run this contract (repeatable)")
    args = parser.parse_args(argv)

    contracts = load_contracts(args.contracts)
    if args.only:
        wanted = set(args.only)
        unknown = wanted - {c.id for c in contracts}
        if unknown:
            parser.error(f"no such contract(s): {', '.join(sorted(unknown))}")
        contracts = [c for c in contracts if c.id in wanted]

    db.init_db()
    runners = build_runners(contracts)
    log.info(
        "loaded %d contract(s) from %s: %s",
        len(runners), args.contracts, ", ".join(r.contract.id for r in runners),
    )

    if args.once:
        worst = "ok"
        for runner in runners:
            result = runner.cycle()
            log_cycle(runner, result)
            if result.verdict == "crit" or (result.verdict == "warn" and worst == "ok"):
                worst = result.verdict
        tip = db.ledger_tip()
        if tip:
            log.info("ledger at seq %d, tip %s", tip["seq"], tip["entry_hash"][:16])
        return 1 if worst == "crit" else 0

    stop_event = threading.Event()

    def shutdown(signum, _frame):
        log.info("signal %s received, stopping after the current cycle", signum)
        stop_event.set()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    threads = []
    for runner in runners:
        thread = threading.Thread(
            target=runner.run_forever, args=(stop_event,), kwargs={"on_cycle": log_cycle},
            name=f"watch-{runner.contract.id}", daemon=True,
        )
        thread.start()
        threads.append(thread)

    # Block the main thread on the stop event rather than a sleep loop, so a
    # signal takes effect immediately instead of at the next tick.
    stop_event.wait()
    for thread in threads:
        thread.join(timeout=10)
    log.info("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
