"""Data contracts: the declarative description of what a consumer expects
from a data source it does not control.

A contract is the unit of work in Interlock. It names a source, says how to
reach it, names the metrics worth watching, declares the assertions that must
hold, and states what should happen to downstream consumers when they don't.
Everything else in the engine is machinery for evaluating one of these.

Contracts are loaded and fully validated up front. An unknown assertion type,
a metric reference that resolves to nothing, an unparseable path, a gate
pointing at an assertion that was renamed - all of it fails at load, where a
human is watching, rather than at 3am inside a poll loop.
"""

import hashlib
import json
import os
from dataclasses import dataclass, field
from typing import Any, Optional

import yaml

from interlock.errors import ContractError
from interlock.extract import parse_path

API_VERSION = "interlock/v1"

SEVERITIES = ("ok", "warn", "crit")
TIERS = ("critical", "important", "standard")
GATE_POLICIES = ("block_on_crit", "block_on_warn", "advisory")
ON_STALE = ("block", "allow")

# format -> whether the raw value must already be numeric
METRIC_FORMATS = ("number", "hex_int", "count", "epoch_s", "epoch_ms", "iso8601", "date")

# assertion type -> (required params, optional params with defaults)
ASSERTION_SPECS = {
    "availability": ((), {"severity": "crit"}),
    "latency": ((), {
        "warn_ms": 2000.0, "crit_ms": 6000.0,
        "rel_warn_mult": 3.0, "rel_crit_mult": 6.0,
        "window": 20, "min_samples": 5,
    }),
    "required_fields": (("fields",), {"severity": "crit"}),
    "schema_drift": ((), {"on_added": "warn", "on_removed": "crit", "on_type_change": "crit"}),
    "freshness": (("metric",), {"warn_sec": 60.0, "crit_sec": 180.0}),
    "range": (("metric",), {"min": None, "max": None, "severity": "crit"}),
    "zscore": (("metric",), {"window": 20, "min_samples": 5, "warn_z": 2.5, "crit_z": 4.0}),
    "monotonic": (("metric",), {"allow_equal": True, "severity": "crit"}),
    "jump": (("metric",), {"warn_pct": 10.0, "crit_pct": 25.0}),
}

# assertions whose `metric` param must name a declared metric
_METRIC_CONSUMERS = ("freshness", "range", "zscore", "monotonic", "jump")


@dataclass(frozen=True)
class Metric:
    name: str
    path: str
    format: str = "number"


@dataclass(frozen=True)
class Assertion:
    id: str
    type: str
    params: dict = field(default_factory=dict)
    description: str = ""


@dataclass(frozen=True)
class GatePolicy:
    """What downstream consumers should do when this contract is violated.

    `stale_after_sec` matters as much as the severity policy: a source that
    stopped being observed at all is not healthy, and a gate that reports the
    last known-good verdict forever is worse than no gate. `on_stale` makes
    the fail-open/fail-closed choice explicit per contract, because it is a
    real trade-off - a pricing feed should fail closed, an enrichment feed
    probably should not take the product down with it.
    """
    policy: str = "block_on_crit"
    stale_after_sec: float = 300.0
    on_stale: str = "block"
    assertions: tuple = ()  # empty = every assertion in the contract


@dataclass(frozen=True)
class DataContract:
    id: str
    name: str
    source: dict
    poll_interval_sec: float
    metrics: tuple
    assertions: tuple
    gate: GatePolicy
    vendor: str = ""
    owner: str = ""
    tier: str = "standard"
    description: str = ""
    schema_scope: str = "$"
    content_hash: str = ""
    path: str = ""

    def metric(self, name: str) -> Optional[Metric]:
        for m in self.metrics:
            if m.name == name:
                return m
        return None

    def assertion(self, assertion_id: str) -> Optional[Assertion]:
        for a in self.assertions:
            if a.id == assertion_id:
                return a
        return None

    def gated_assertion_ids(self) -> tuple:
        return self.gate.assertions or tuple(a.id for a in self.assertions)


def _require(condition: bool, message: str):
    if not condition:
        raise ContractError(message)


def _check_severity(value: Any, where: str):
    _require(value in SEVERITIES, f"{where}: severity must be one of {SEVERITIES}, got {value!r}")


def _parse_metrics(raw: Any, contract_id: str) -> tuple:
    if raw is None:
        return ()
    _require(isinstance(raw, dict), f"contract {contract_id}: 'metrics' must be a mapping")
    metrics = []
    for name, spec in raw.items():
        where = f"contract {contract_id}: metric {name!r}"
        if isinstance(spec, str):
            spec = {"path": spec}
        _require(isinstance(spec, dict), f"{where}: must be a path string or a mapping")
        path = spec.get("path")
        _require(isinstance(path, str), f"{where}: needs a 'path'")
        try:
            parse_path(path)
        except ValueError as e:
            raise ContractError(f"{where}: {e}") from e
        fmt = spec.get("format", "number")
        _require(fmt in METRIC_FORMATS, f"{where}: format must be one of {METRIC_FORMATS}, got {fmt!r}")
        metrics.append(Metric(name=str(name), path=path, format=fmt))
    return tuple(metrics)


# Types a schema snapshot can report, from type(value).__name__.
SNAPSHOT_TYPES = ("str", "int", "float", "bool", "list", "dict", "NoneType")


def _normalize_required_fields(raw: Any, where: str) -> dict:
    """Accept either form of `fields` and return {name: accepted_types_or_None}.

        fields: [price, currency]              presence only
        fields:                                presence and type
          price: [int, float]
          currency: str

    The mapping form exists because presence alone is not much of a contract.
    A vendor that starts serving a price as "100.23" instead of 100.23 has
    broken every consumer that does arithmetic on it, while every field is
    still present. schema_drift catches the moment it changes, but only that
    moment - the poll after, the new shape is simply the current shape. Type
    declarations are what keep asserting it afterwards.
    """
    if isinstance(raw, list):
        _require(bool(raw) and all(isinstance(f, str) for f in raw),
                 f"{where}: 'fields' as a list must be a non-empty list of strings")
        return {name: None for name in raw}

    _require(isinstance(raw, dict) and bool(raw),
             f"{where}: 'fields' must be a non-empty list of names or a mapping of name -> type(s)")
    normalized = {}
    for name, expected in raw.items():
        _require(isinstance(name, str), f"{where}: field names must be strings, got {name!r}")
        if expected is None:
            normalized[name] = None
            continue
        types = [expected] if isinstance(expected, str) else expected
        _require(isinstance(types, list) and bool(types) and all(isinstance(t, str) for t in types),
                 f"{where}: type for field {name!r} must be a type name or list of type names")
        for t in types:
            _require(t in SNAPSHOT_TYPES,
                     f"{where}: unknown type {t!r} for field {name!r} (known: {SNAPSHOT_TYPES})")
        normalized[name] = tuple(types)
    return normalized


def _parse_assertions(raw: Any, contract_id: str, metric_names: set) -> tuple:
    _require(isinstance(raw, list) and raw, f"contract {contract_id}: 'assertions' must be a non-empty list")
    assertions = []
    seen = set()
    for i, item in enumerate(raw):
        where = f"contract {contract_id}: assertions[{i}]"
        _require(isinstance(item, dict), f"{where}: must be a mapping")
        a_type = item.get("type")
        _require(a_type in ASSERTION_SPECS,
                 f"{where}: unknown assertion type {a_type!r} (known: {sorted(ASSERTION_SPECS)})")
        a_id = str(item.get("id") or a_type)
        _require(a_id not in seen, f"{where}: duplicate assertion id {a_id!r}")
        seen.add(a_id)

        required, defaults = ASSERTION_SPECS[a_type]
        params = dict(defaults)
        reserved = {"id", "type", "description"}
        for key, value in item.items():
            if key in reserved:
                continue
            _require(key in defaults or key in required,
                     f"{where} ({a_id}): unknown parameter {key!r} for type {a_type!r}")
            params[key] = value
        for key in required:
            _require(params.get(key) is not None, f"{where} ({a_id}): missing required parameter {key!r}")

        if a_type in _METRIC_CONSUMERS:
            metric_name = params["metric"]
            _require(metric_name in metric_names,
                     f"{where} ({a_id}): metric {metric_name!r} is not declared in 'metrics'")
        if a_type == "required_fields":
            params["fields"] = _normalize_required_fields(params["fields"], f"{where} ({a_id})")
        if a_type == "range":
            _require(params.get("min") is not None or params.get("max") is not None,
                     f"{where} ({a_id}): needs at least one of 'min' / 'max'")
        if a_type == "schema_drift":
            for key in ("on_added", "on_removed", "on_type_change"):
                _check_severity(params[key], f"{where} ({a_id}).{key}")
        if "severity" in params:
            _check_severity(params["severity"], f"{where} ({a_id})")

        assertions.append(Assertion(
            id=a_id, type=a_type, params=params, description=str(item.get("description") or "")
        ))
    return tuple(assertions)


def _parse_gate(raw: Any, contract_id: str, assertion_ids: set) -> GatePolicy:
    raw = raw or {}
    _require(isinstance(raw, dict), f"contract {contract_id}: 'gate' must be a mapping")
    policy = raw.get("policy", "block_on_crit")
    _require(policy in GATE_POLICIES, f"contract {contract_id}: gate.policy must be one of {GATE_POLICIES}")
    on_stale = raw.get("on_stale", "block")
    _require(on_stale in ON_STALE, f"contract {contract_id}: gate.on_stale must be one of {ON_STALE}")
    stale_after = raw.get("stale_after_sec", 300.0)
    _require(isinstance(stale_after, (int, float)) and stale_after > 0,
             f"contract {contract_id}: gate.stale_after_sec must be a positive number")
    gated = raw.get("assertions") or []
    _require(isinstance(gated, list), f"contract {contract_id}: gate.assertions must be a list")
    for a_id in gated:
        _require(a_id in assertion_ids,
                 f"contract {contract_id}: gate.assertions references unknown assertion {a_id!r}")
    return GatePolicy(
        policy=policy,
        stale_after_sec=float(stale_after),
        on_stale=on_stale,
        assertions=tuple(str(a) for a in gated),
    )


def _parse_source(raw: Any, contract_id: str) -> dict:
    _require(isinstance(raw, dict), f"contract {contract_id}: 'source' must be a mapping")
    s_type = raw.get("type")
    _require(isinstance(s_type, str) and s_type, f"contract {contract_id}: source.type is required")
    source = dict(raw)
    if s_type == "http_json":
        _require(isinstance(raw.get("url"), str) and raw["url"],
                 f"contract {contract_id}: http_json source needs a 'url'")
        source.setdefault("method", "GET")
        source.setdefault("timeout_sec", 10)
        source.setdefault("headers", {})
        source.setdefault("body", None)
        _require(str(source["method"]).upper() in ("GET", "POST"),
                 f"contract {contract_id}: source.method must be GET or POST")
    elif s_type.startswith("native:"):
        _require(len(s_type.split(":", 1)[1]) > 0,
                 f"contract {contract_id}: native source needs a collector name after 'native:'")
    else:
        raise ContractError(
            f"contract {contract_id}: unsupported source.type {s_type!r} "
            "(expected 'http_json' or 'native:<collector>')"
        )
    return source


def parse_contract(raw: dict, path: str = "") -> DataContract:
    """Validate a parsed YAML mapping into a DataContract."""
    _require(isinstance(raw, dict), f"{path or 'contract'}: top level must be a mapping")
    api_version = raw.get("apiVersion")
    _require(api_version == API_VERSION,
             f"{path or 'contract'}: apiVersion must be {API_VERSION!r}, got {api_version!r}")

    contract_id = raw.get("id")
    _require(isinstance(contract_id, str) and contract_id.strip(),
             f"{path or 'contract'}: 'id' is required")
    contract_id = contract_id.strip()

    tier = raw.get("tier", "standard")
    _require(tier in TIERS, f"contract {contract_id}: tier must be one of {TIERS}, got {tier!r}")

    poll = raw.get("poll") or {}
    _require(isinstance(poll, dict), f"contract {contract_id}: 'poll' must be a mapping")
    interval = poll.get("interval_sec", 60)
    _require(isinstance(interval, (int, float)) and interval > 0,
             f"contract {contract_id}: poll.interval_sec must be a positive number")

    schema_scope = raw.get("schema_scope", "$")
    try:
        parse_path(schema_scope)
    except ValueError as e:
        raise ContractError(f"contract {contract_id}: schema_scope: {e}") from e

    source = _parse_source(raw.get("source"), contract_id)
    metrics = _parse_metrics(raw.get("metrics"), contract_id)
    assertions = _parse_assertions(raw.get("assertions"), contract_id, {m.name for m in metrics})
    gate = _parse_gate(raw.get("gate"), contract_id, {a.id for a in assertions})

    canonical = json.dumps(raw, sort_keys=True, separators=(",", ":"), default=str)
    content_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    return DataContract(
        id=contract_id,
        name=str(raw.get("name") or contract_id),
        source=source,
        poll_interval_sec=float(interval),
        metrics=metrics,
        assertions=assertions,
        gate=gate,
        vendor=str(raw.get("vendor") or ""),
        owner=str(raw.get("owner") or ""),
        tier=tier,
        description=str(raw.get("description") or ""),
        schema_scope=schema_scope,
        content_hash=content_hash,
        path=path,
    )


def load_contract(path: str) -> DataContract:
    with open(path, "r", encoding="utf-8") as fh:
        try:
            raw = yaml.safe_load(fh)
        except yaml.YAMLError as e:
            raise ContractError(f"{path}: invalid YAML: {e}") from e
    return parse_contract(raw, path=path)


def load_contracts(directory: str) -> list:
    """Load every *.yaml / *.yml contract in a directory, sorted by id.

    Loading is all-or-nothing: one malformed contract raises rather than being
    skipped with a warning, so a typo can't silently stop a source from being
    monitored. A source nobody notices went unmonitored is the exact failure
    this product exists to prevent.
    """
    if not os.path.isdir(directory):
        raise ContractError(f"contract directory not found: {directory}")
    contracts = []
    seen = {}
    for filename in sorted(os.listdir(directory)):
        if not filename.endswith((".yaml", ".yml")):
            continue
        full = os.path.join(directory, filename)
        contract = load_contract(full)
        if contract.id in seen:
            raise ContractError(
                f"duplicate contract id {contract.id!r} in {filename} (already defined in {seen[contract.id]})"
            )
        seen[contract.id] = filename
        contracts.append(contract)
    return sorted(contracts, key=lambda c: c.id)
