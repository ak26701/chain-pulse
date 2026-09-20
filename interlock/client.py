"""Consumer-side clients: ask the gate before acting on a source.

This is the half of the product that lives in someone else's codebase, so it
is small on purpose, and both implementations share one rule: an error
reaching the gate is not permission to proceed. A client that fails open on a
network blip converts a monitoring outage into an unmonitored production run,
which is precisely the state the product exists to prevent. `fail_open=True`
is available for feeds whose absence genuinely should not stop the line, and
it has to be asked for.

    gate = InterlockClient("http://127.0.0.1:5050")

    with gate.guard("ecb-fx-reference-rates"):
        rate = fetch_rate()
        book_trade(rate)
"""

import time
from contextlib import contextmanager

from interlock.errors import GateClosed
from interlock.gate import GateDecision, decide


class _BaseGateClient:
    def decision(self, source_id: str) -> GateDecision:
        raise NotImplementedError

    def allowed(self, source_id: str) -> bool:
        return self.decision(source_id).allow

    def require(self, source_id: str) -> GateDecision:
        """Return the decision, or raise GateClosed if the data must not be used."""
        decision = self.decision(source_id)
        if not decision.allow:
            raise GateClosed(decision)
        return decision

    @contextmanager
    def guard(self, source_id: str):
        yield self.require(source_id)


class InterlockClient(_BaseGateClient):
    """Talks to a running dashboard/API over HTTP."""

    def __init__(self, base_url: str = "http://127.0.0.1:5050", timeout: float = 2.0,
                 fail_open: bool = False, session=None):
        import requests
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.fail_open = fail_open
        self._session = session or requests.Session()

    # A blocked gate answers 409, which is a real answer, not a transport
    # failure - non-Python consumers want a 4xx they can route on. Treating it
    # as an error here would replace the list of failing assertions with
    # "could not reach the gate", which is both wrong and the less useful of
    # the two messages.
    DECISION_STATUSES = (200, 409)

    def decision(self, source_id: str) -> GateDecision:
        try:
            response = self._session.get(
                f"{self.base_url}/api/gate/{source_id}", timeout=self.timeout
            )
            if response.status_code not in self.DECISION_STATUSES:
                response.raise_for_status()
                raise RuntimeError(f"unexpected status {response.status_code} from the gate")
            payload = response.json()
        except Exception as e:
            return GateDecision(
                source_id=source_id,
                allow=self.fail_open,
                severity="unknown",
                policy="unreachable",
                evaluated_at=time.time(),
                stale=True,
                reasons=[
                    f"could not reach the gate at {self.base_url}: {type(e).__name__}: {e}"
                    + ("; failing open as configured" if self.fail_open else "; failing closed")
                ],
            )
        return GateDecision(
            source_id=payload.get("source_id", source_id),
            allow=bool(payload.get("allow")),
            severity=payload.get("severity", "unknown"),
            policy=payload.get("policy", ""),
            evaluated_at=payload.get("evaluated_at") or time.time(),
            observed_at=payload.get("observed_at"),
            stale=bool(payload.get("stale")),
            age_sec=payload.get("age_sec"),
            reasons=list(payload.get("reasons") or []),
            failing=list(payload.get("failing") or []),
            ledger_seq=payload.get("ledger_seq"),
        )


class LocalGateClient(_BaseGateClient):
    """Reads the store directly, for consumers running in the engine's process
    or on the same host. No HTTP hop, and no way for the gate to be reachable
    while the store behind it is not."""

    def __init__(self, contracts, store=None):
        import store.db as default_store
        self._store = store or default_store
        self._contracts = {c.id: c for c in contracts}

    def decision(self, source_id: str) -> GateDecision:
        contract = self._contracts.get(source_id)
        if contract is None:
            return GateDecision(
                source_id=source_id, allow=False, severity="unknown", policy="unknown",
                evaluated_at=time.time(), stale=True,
                reasons=[f"no contract loaded for source {source_id!r}"],
            )
        tip = self._store.ledger_tip()
        return decide(
            contract,
            self._store.latest_assertion_state(source_id),
            ledger_seq=tip["seq"] if tip else None,
        )
