import pytest

import tools.mock_source as mock
from dashboard import server as dashboard
from interlock.contract import load_contract
from interlock.engine import SourceRunner


@pytest.fixture
def api(store, tmp_path):
    server, vendor = mock.serve(port=0)
    port = server.server_address[1]

    base = load_contract("contracts/demo-mock-pricing.yaml")
    contract = type(base)(**{
        **base.__dict__, "source": {**base.source, "url": f"http://127.0.0.1:{port}/price"},
    })
    store.upsert_source(contract)
    runner = SourceRunner(contract, store=store)

    dashboard.CONTRACTS.clear()
    dashboard.CONTRACTS[contract.id] = contract
    dashboard.app.config["TESTING"] = True
    with dashboard.app.test_client() as client:
        yield client, runner, vendor, contract
    server.shutdown()
    server.server_close()
    dashboard.CONTRACTS.clear()


def test_sources_reports_health_and_gate(api):
    client, runner, _, contract = api
    for _ in range(10):
        runner.cycle()

    body = client.get("/api/sources").get_json()
    assert len(body) == 1
    source = body[0]
    assert source["id"] == contract.id and source["verdict"] == "ok"
    assert source["gate"]["allow"] is True
    assert len(source["assertions"]) == len(contract.assertions)
    assert {a["id"] for a in source["assertions"] if a["gated"]} == set(contract.gated_assertion_ids())
    assert source["metrics"]["price"] > 0


def test_gate_endpoint_returns_409_when_it_blocks(api):
    client, runner, vendor, contract = api
    for _ in range(10):
        runner.cycle()
    assert client.get(f"/api/gate/{contract.id}").status_code == 200

    vendor.set_fault("negative")
    runner.cycle()
    response = client.get(f"/api/gate/{contract.id}")
    assert response.status_code == 409
    body = response.get_json()
    assert body["allow"] is False
    assert any("price_plausible" in r for r in body["reasons"])


def test_gate_endpoint_404s_on_an_unknown_source(api):
    client, _, _, _ = api
    response = client.get("/api/gate/not-a-source")
    assert response.status_code == 404 and response.get_json()["allow"] is False


def test_an_unexpected_status_still_fails_closed(api):
    """A 500 is a transport failure, not a verdict, and must not open the gate."""
    from interlock.client import InterlockClient

    class BrokenSession:
        def get(self, url, timeout=None):
            class R:
                status_code = 500
                def raise_for_status(self):
                    raise RuntimeError("HTTP 500")
                def json(self):
                    return {"allow": True}
            return R()

    decision = InterlockClient(session=BrokenSession()).decision("anything")
    assert not decision.allow and "could not reach the gate" in decision.reasons[0]


def test_http_client_round_trips_through_the_real_endpoint(api):
    """The consumer client and the API must agree on the wire format."""
    from interlock.client import InterlockClient
    from interlock.errors import GateClosed

    client, runner, vendor, contract = api
    for _ in range(10):
        runner.cycle()

    class _Response:
        """The two methods InterlockClient uses from a requests response."""
        def __init__(self, flask_response):
            self._inner = flask_response

        status_code = property(lambda self: self._inner.status_code)

        def raise_for_status(self):
            # Mirrors requests: any 4xx or 5xx raises. The client must decide
            # what a 409 means before calling this, not after.
            if self._inner.status_code >= 400:
                raise RuntimeError(f"HTTP {self._inner.status_code}")

        def json(self):
            return self._inner.get_json()

    class TestClientSession:
        """Adapts Flask's test client to the requests interface the client uses."""
        def get(self, url, timeout=None):
            return _Response(client.get(url[url.index("/api"):]))

    gate = InterlockClient(session=TestClientSession())
    assert gate.require(contract.id).allow

    vendor.set_fault("stale")
    runner.cycle()
    with pytest.raises(GateClosed) as e:
        with gate.guard(contract.id):
            pytest.fail("the guarded block must not run when the gate is closed")
    # The 409 must arrive as a decision carrying the failing assertion, not as
    # a transport error that merely happens to fail closed.
    assert "quote_fresh" in str(e.value), str(e.value)
    assert "could not reach" not in str(e.value)
    assert e.value.decision.severity == "crit"


def test_incidents_only_returns_flagged_results(api):
    client, runner, vendor, _ = api
    for _ in range(10):
        runner.cycle()
    assert client.get("/api/incidents").get_json() == []

    vendor.set_fault("negative")
    runner.cycle()
    incidents = client.get("/api/incidents").get_json()
    assert incidents and all(i["severity"] in ("warn", "crit") for i in incidents)
    assert any(i["assertion_id"] == "price_plausible" for i in incidents)


def test_series_is_chartable(api):
    client, runner, _, contract = api
    for _ in range(5):
        runner.cycle()
    series = client.get(f"/api/series/{contract.id}").get_json()
    assert len(series) == 5
    assert [row["ts"] for row in series] == sorted(row["ts"] for row in series)
    assert all("price" in row and "latency_ms" in row for row in series)


def test_contract_endpoint_exposes_the_rules_behind_a_flag(api):
    client, _, _, contract = api
    body = client.get(f"/api/contracts/{contract.id}").get_json()
    assert body["content_hash"] == contract.content_hash
    assert {a["id"] for a in body["assertions"]} == {a.id for a in contract.assertions}
    assert body["gate"]["policy"] == "block_on_crit"
    assert client.get("/api/contracts/nope").status_code == 404


def test_ledger_endpoints(api):
    client, runner, _, _ = api
    for _ in range(6):
        runner.cycle()

    entries = client.get("/api/ledger?limit=10").get_json()
    assert len(entries) == 6 and entries[0]["seq"] == 6  # newest first

    verification = client.get("/api/ledger/verify").get_json()
    assert verification["valid"] and verification["from_genesis"]
    assert verification["tip_seq"] == 6 and verification["entries_checked"] == 6
