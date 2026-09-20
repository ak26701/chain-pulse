"""Shared plumbing for the hand-written collectors.

Native collectors exist for sources whose retrieval is real work: several
calls per observation, cursors carried between polls, follow-up requests that
depend on the first response. Their only contract with the engine is to return
a `RawResult` holding one JSON document - extraction, assertion, storage and
gating are identical from there on, whether the document came from twenty
lines of YAML or two hundred lines of Python.
"""

import time

import requests

from interlock.observe import RawResult

__all__ = ["JsonRpcClient", "RawResult", "timed"]


class JsonRpcClient:
    """Minimal JSON-RPC 2.0 client over a persistent HTTP session."""

    def __init__(self, url: str, timeout_sec: float = 10.0, session=None):
        self.url = url
        self.timeout_sec = timeout_sec
        self._session = session or requests.Session()
        self._next_id = 0

    def call(self, method: str, params: list):
        self._next_id += 1
        payload = {"jsonrpc": "2.0", "id": self._next_id, "method": method, "params": params}
        response = self._session.post(self.url, json=payload, timeout=self.timeout_sec)
        response.raise_for_status()
        body = response.json()
        if "error" in body:
            raise RuntimeError(f"{method}: {body['error']}")
        if "result" not in body:
            raise RuntimeError(f"{method}: response carried neither 'result' nor 'error'")
        return body["result"]


class timed:
    """Context manager recording elapsed wall time in milliseconds.

    Uses a monotonic clock so a system clock adjustment mid-request cannot
    produce a negative latency - which would otherwise be stored, charted, and
    fed into a rolling baseline as if it were a real measurement.
    """

    def __enter__(self):
        self._start = time.monotonic()
        self.ms = 0.0
        return self

    def elapsed_ms(self) -> float:
        """Time so far. Valid inside the block as well as after it, so an
        early return on the error path can record a real latency."""
        return (time.monotonic() - self._start) * 1000

    def __exit__(self, *exc):
        self.ms = self.elapsed_ms()
        return False
