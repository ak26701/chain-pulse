"""The engine: one contract, one cycle.

    fetch -> observe -> assert -> persist -> commit to the ledger

A cycle is deliberately synchronous and self-contained. Each source runs on
its own thread, and a slow or failing source affects only its own schedule -
the common failure mode of a monitoring system going quiet because one
dependency hung is worth the thread.

History is read before the new observation is written, so a rolling baseline
never includes the point being scored against it. That ordering is the
difference between a z-score that flags an outlier and one that is quietly
diluted by it.
"""

import logging
import threading
import time
from dataclasses import dataclass
from typing import Optional

import store.db as db
from collectors.http_json import HttpJsonCollector
from interlock.assertions import evaluate, worst_severity
from interlock.errors import ContractError
from interlock.observe import build_observation

log = logging.getLogger("interlock.engine")

# Native collectors are registered by name; a contract reaches one with
# `source.type: native:<name>`. They exist for sources whose retrieval needs
# real logic - multiple calls, cursors, response-dependent follow-ups - that a
# declarative contract should not try to express.
NATIVE_COLLECTORS = {}

_DEFAULT_HISTORY = 30
_HISTORY_HEADROOM = 5


def register_collector(name: str, factory):
    NATIVE_COLLECTORS[name] = factory


def build_collector(contract, session=None):
    source_type = contract.source["type"]
    if source_type == "http_json":
        return HttpJsonCollector(contract, session=session)
    name = source_type.split(":", 1)[1]
    factory = NATIVE_COLLECTORS.get(name)
    if factory is None:
        raise ContractError(
            f"contract {contract.id}: no native collector registered as {name!r} "
            f"(registered: {sorted(NATIVE_COLLECTORS) or 'none'})"
        )
    return factory(contract)


def history_window(contract) -> int:
    """How much history this contract's assertions actually need.

    Reading exactly what the widest rolling window asks for, plus a little
    headroom, keeps the per-cycle query bounded no matter how long the source
    has been running.
    """
    windows = [
        int(a.params["window"]) for a in contract.assertions if "window" in a.params
    ]
    return max(windows + [_DEFAULT_HISTORY]) + _HISTORY_HEADROOM


@dataclass
class CycleResult:
    observation: object
    results: list
    verdict: str
    ledger_entry: Optional[dict] = None

    @property
    def flagged(self) -> list:
        return [r for r in self.results if r["severity"] in ("warn", "crit")]


class SourceRunner:
    """Runs one contract on its own cadence."""

    def __init__(self, contract, collector=None, store=db):
        self.contract = contract
        self.collector = collector or build_collector(contract)
        self.store = store
        self.window = history_window(contract)

    def cycle(self) -> CycleResult:
        raw = self.collector.fetch()
        observation = build_observation(self.contract, raw)

        history = self.store.recent_observations(
            self.contract.id, limit=self.window, successful_only=True
        )
        results = evaluate(self.contract, observation, history)
        verdict = worst_severity(r["severity"] for r in results)

        self.store.insert_observation(observation)
        self.store.insert_assertion_results(
            observation.id, observation.source_id, observation.ts, results
        )
        entry = self.store.append_ledger_entry(observation, results, verdict)

        return CycleResult(
            observation=observation, results=results, verdict=verdict, ledger_entry=entry
        )

    def run_forever(self, stop_event: threading.Event, on_cycle=None):
        """Poll until stopped. A failing cycle must never kill the thread.

        A collector raising is already handled inside the collector, which
        returns a failed RawResult. This catch is for the layer below that -
        a locked database, a disk that filled up - where the right behavior is
        to log loudly, keep the schedule, and let the gate's staleness rule
        report the silence to consumers.
        """
        interval = self.contract.poll_interval_sec
        log.info(
            "watching %s (%s) every %.0fs - %d assertions, gate=%s",
            self.contract.id, self.contract.name, interval,
            len(self.contract.assertions), self.contract.gate.policy,
        )
        while not stop_event.is_set():
            started = time.monotonic()
            try:
                result = self.cycle()
                if on_cycle:
                    on_cycle(self, result)
            except Exception:
                log.exception("[%s] cycle failed; will retry next interval", self.contract.id)
            # Schedule against the cycle's start so a slow source drifts less.
            elapsed = time.monotonic() - started
            stop_event.wait(max(0.0, interval - elapsed))
