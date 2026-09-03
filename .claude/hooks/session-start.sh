#!/bin/bash
# SessionStart hook: prepare a Claude Code on the web container so `pytest` and
# `ruff` work immediately.
#
# A virtualenv is used rather than a system-wide pip install because the base
# image's Python is Debian-managed: installing flask over the distro's `blinker`
# fails with "Cannot uninstall blinker, RECORD file not found".
set -euo pipefail

# Local sessions manage their own environment; only set up the remote container.
if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ]; then
  exit 0
fi

cd "${CLAUDE_PROJECT_DIR:-$(dirname "$0")/../..}"

VENV=".venv"
if [ ! -x "$VENV/bin/python" ]; then
  python3 -m venv "$VENV"
fi

"$VENV/bin/python" -m pip install --quiet --upgrade pip
"$VENV/bin/python" -m pip install --quiet -r requirements-dev.txt

# Put the venv first on PATH so `pytest` / `ruff` / `python` resolve to it for
# the rest of the session.
if [ -n "${CLAUDE_ENV_FILE:-}" ]; then
  echo "export PATH=\"$PWD/$VENV/bin:\$PATH\"" >> "$CLAUDE_ENV_FILE"
  echo "export VIRTUAL_ENV=\"$PWD/$VENV\"" >> "$CLAUDE_ENV_FILE"
fi

echo "chain-pulse: venv ready ($("$VENV/bin/python" --version)); run 'pytest' and 'ruff check .'"
