"""Path extraction and schema snapshotting for JSON documents.

Contracts address fields inside a source's response with a deliberately small
path syntax rather than a full JSONPath implementation:

    $               the whole document
    $.a.b           object keys
    $.a[0]          list index (negative indices count from the end)
    $.a[].b         not supported - contracts extract scalars, not collections

The restriction is the point. A contract is an operational artifact that gets
reviewed like any other config; a path someone can read at a glance and be
sure about is worth more than an expressive one they have to trace. Anything
needing real traversal belongs in a native collector, where it can be tested.
"""

import re
from typing import Any

_SEGMENT = re.compile(r"([^.\[\]]+)|\[(-?\d+)\]")

_MISSING = object()


def parse_path(path: str) -> list:
    """Compile a path string into a list of (kind, value) segments.

    Raises ValueError on syntax the extractor cannot honor, so a malformed
    path surfaces when a contract is loaded rather than mid-poll.
    """
    if not isinstance(path, str) or not path.strip():
        raise ValueError("path must be a non-empty string")
    raw = path.strip()
    if raw == "$":
        return []
    if not raw.startswith("$"):
        raise ValueError(f"path must start with '$': {path!r}")

    body = raw[1:]
    segments = []
    pos = 0
    while pos < len(body):
        if body[pos] == ".":
            pos += 1
            continue
        match = _SEGMENT.match(body, pos)
        if not match or match.start() != pos:
            raise ValueError(f"cannot parse path {path!r} at offset {pos + 1}")
        key, index = match.group(1), match.group(2)
        if key is not None:
            segments.append(("key", key))
        else:
            segments.append(("index", int(index)))
        pos = match.end()

    if not segments:
        raise ValueError(f"path {path!r} resolves to no segments")
    return segments


def extract(document: Any, path: str, default: Any = None) -> Any:
    """Resolve `path` against `document`, returning `default` if any segment misses.

    A missing value is not an error here: "the field the contract expects is
    absent" is exactly what the required_fields assertion exists to report, and
    it reports it better than a traceback would.
    """
    value = _resolve(document, parse_path(path))
    return default if value is _MISSING else value


def exists(document: Any, path: str) -> bool:
    """True when `path` resolves to a present (possibly null) value."""
    return _resolve(document, parse_path(path)) is not _MISSING


def _resolve(document: Any, segments: list) -> Any:
    current = document
    for kind, value in segments:
        if kind == "key":
            if not isinstance(current, dict) or value not in current:
                return _MISSING
            current = current[value]
        else:
            if not isinstance(current, list):
                return _MISSING
            try:
                current = current[value]
            except IndexError:
                return _MISSING
    return current


def schema_snapshot(document: Any, scope: str = "$") -> dict:
    """Field-name -> type-name map for the object at `scope`.

    Only the immediate level is snapshotted. Nested traversal would turn every
    upstream payload-size change into a diff, and the signal a consumer
    actually cares about - a field they read appearing, vanishing, or changing
    type - lives at the level they address. Contracts that care about a nested
    object point `scope` at it directly.
    """
    node = extract(document, scope, default=None)
    if not isinstance(node, dict):
        return {}
    return {k: type(v).__name__ for k, v in node.items()}
