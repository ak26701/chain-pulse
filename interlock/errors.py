"""Exception types shared across the Interlock engine."""


class ContractError(Exception):
    """A data contract is malformed, references an unknown assertion type, or
    fails validation at load time. Raised during contract loading, never at
    evaluation time — a bad contract should stop a deploy, not a poll loop."""


class GateClosed(Exception):
    """Raised by the consumer client when a source's gate denies use of the data.

    Carries the full decision so the caller can log the specific assertions
    that failed rather than just "something was wrong".
    """

    def __init__(self, decision):
        self.decision = decision
        reasons = "; ".join(decision.reasons) or "no reason recorded"
        super().__init__(f"gate closed for source '{decision.source_id}': {reasons}")
