"""The generic collector: fetches a JSON document over HTTP, driven entirely
by a contract's `source` block.

This is the collector most sources use. Onboarding a vendor API is writing a
YAML file - no Python, no deploy of new collector code - which is the whole
point: the cost of monitoring the hundredth dependency has to approach zero or
teams will only ever monitor the first three.

Anything that needs more than one request, cursor state, or response-dependent
follow-up calls belongs in a native collector instead (see ethereum.py).
"""

import time

import requests

from interlock.observe import RawResult


class HttpJsonCollector:
    def __init__(self, contract, session=None):
        source = contract.source
        self.source_id = contract.id
        self.method = str(source.get("method", "GET")).upper()
        self.url = source["url"]
        self.headers = dict(source.get("headers") or {})
        self.body = source.get("body")
        self.timeout_sec = float(source.get("timeout_sec", 10))
        self._session = session or requests.Session()

    def fetch(self) -> RawResult:
        start = time.monotonic()
        try:
            if self.method == "POST":
                response = self._session.post(
                    self.url, json=self.body, headers=self.headers, timeout=self.timeout_sec
                )
            else:
                response = self._session.get(
                    self.url, headers=self.headers, timeout=self.timeout_sec
                )
            elapsed_ms = (time.monotonic() - start) * 1000
            response.raise_for_status()
            document = response.json()
        except Exception as e:
            return RawResult(
                success=False,
                error=f"{type(e).__name__}: {e}",
                latency_ms=(time.monotonic() - start) * 1000,
            )

        return RawResult(success=True, document=document, latency_ms=elapsed_ms)
