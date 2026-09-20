"""A deliberately breakable vendor API, for demos and tests.

Monitoring is hard to show working, because a healthy feed and an unmonitored
one look the same. This serves a plausible pricing endpoint and lets you break
it on demand, in the specific ways real vendors break:

    python3 tools/mock_source.py --port 8099
    curl "http://127.0.0.1:8099/control?fault=schema_remove"
    curl "http://127.0.0.1:8099/control?fault=none"

Faults:
    none           a healthy feed with mild random drift
    slow           responses take 3s
    error          HTTP 503
    stale          `as_of` freezes three days in the past
    schema_add     an undocumented field appears
    schema_remove  `currency` disappears
    retype         `price` starts arriving as a string
    jump           the price moves 40% in one tick
    negative       the price goes negative
    flatline       the price stops moving entirely
    desequence     `sequence` goes backwards
"""

import argparse
import json
import random
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

FAULTS = (
    "none", "slow", "error", "stale", "schema_add", "schema_remove",
    "retype", "jump", "negative", "flatline", "desequence",
)


class MockVendor:
    """The state behind the endpoint: a price that drifts, and a fault switch."""

    def __init__(self, base_price: float = 100.0, seed: int = 7):
        self._lock = threading.Lock()
        self._random = random.Random(seed)
        self.base_price = base_price
        self.price = base_price
        self.sequence = 1000
        self.fault = "none"

    def set_fault(self, fault: str):
        if fault not in FAULTS:
            raise ValueError(f"unknown fault {fault!r}; known: {', '.join(FAULTS)}")
        with self._lock:
            self.fault = fault

    def next_payload(self):
        """Return (http_status, body_dict_or_None, delay_seconds)."""
        with self._lock:
            fault = self.fault

            if fault == "error":
                return 503, {"error": "upstream unavailable"}, 0.0

            if fault != "flatline":
                self.price = round(self.price * (1 + self._random.uniform(-0.002, 0.002)), 4)
            self.sequence += 1

            price = self.price
            sequence = self.sequence
            as_of = datetime.now(timezone.utc)

            if fault == "jump":
                price = round(price * 1.4, 4)
            elif fault == "negative":
                price = -1.0
            elif fault == "stale":
                as_of = as_of - timedelta(days=3)
            elif fault == "desequence":
                sequence = self.sequence - 50

            body = {
                "symbol": "ACME",
                "price": str(price) if fault == "retype" else price,
                "currency": "USD",
                "as_of": as_of.replace(microsecond=0).isoformat().replace("+00:00", "Z"),
                "sequence": sequence,
            }
            if fault == "schema_remove":
                body.pop("currency")
            elif fault == "schema_add":
                body["settlement_hint"] = "T+1"

            return 200, body, (3.0 if fault == "slow" else 0.0)


def make_handler(vendor: MockVendor):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _respond(self, status, payload):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/control":
                params = parse_qs(parsed.query)
                fault = (params.get("fault") or ["none"])[0]
                try:
                    vendor.set_fault(fault)
                except ValueError as e:
                    self._respond(400, {"error": str(e)})
                    return
                self._respond(200, {"fault": vendor.fault})
                return

            if parsed.path == "/price":
                status, body, delay = vendor.next_payload()
                if delay:
                    time.sleep(delay)
                self._respond(status, body)
                return

            self._respond(404, {"error": "not found", "paths": ["/price", "/control"]})

        def log_message(self, *args):
            pass  # the engine's own logs are the interesting ones

    return Handler


def serve(port: int = 8099, host: str = "127.0.0.1", vendor: MockVendor = None):
    """Start the server on a background thread; returns (server, vendor)."""
    vendor = vendor or MockVendor()
    server = ThreadingHTTPServer((host, port), make_handler(vendor))
    thread = threading.Thread(target=server.serve_forever, daemon=True, name="mock-vendor")
    thread.start()
    return server, vendor


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8099)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    server, vendor = serve(args.port, args.host)
    print(f"mock vendor on http://{args.host}:{args.port}/price")
    print(f"toggle faults: curl \"http://{args.host}:{args.port}/control?fault=<{'|'.join(FAULTS)}>\"")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        server.shutdown()
