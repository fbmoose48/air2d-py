#!/usr/bin/env bash
# AIR2D-Py local Linux launcher. Installs Python dependencies into .venv on first run.
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

fail() { printf 'AIR2D-Py: ERROR: %s\n' "$*" >&2; exit 1; }
info() { printf 'AIR2D-Py: %s\n' "$*"; }

[[ -f app.py && -f requirements.txt ]] || fail 'Run this script from the repository containing app.py and requirements.txt.'

if [[ -n "${AIR2D_PYTHON:-}" ]]; then
  PYTHON="$AIR2D_PYTHON"
else
  PYTHON=""
  for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
      if "$candidate" -c 'import sys; assert sys.version_info >= (3, 10)' >/dev/null 2>&1; then
        PYTHON="$candidate"
        break
      fi
    fi
  done
fi
[[ -n "$PYTHON" ]] || fail 'Python 3.10+ is required. Install Python and python3-venv using your distribution package manager.'
"$PYTHON" -c 'import sys; assert sys.version_info >= (3, 10)' >/dev/null 2>&1 || fail 'Selected Python must be version 3.10 or newer.'

if [[ ! -x .venv/bin/python ]]; then
  info 'Creating isolated Python environment in .venv ...'
  "$PYTHON" -m venv .venv || fail 'Could not create venv. On Debian/Ubuntu install python3-venv; on other distributions install the Python venv package.'
fi
VENV_PY="$ROOT/.venv/bin/python"

# Install on first launch or whenever requirements.txt changes. Never install
# into system Python and never use sudo/pip --break-system-packages.
STAMP="$ROOT/.venv/.air2d-requirements.sha256"
HASH="$(sha256sum requirements.txt | cut -d ' ' -f 1)"
OLD="$(cat "$STAMP" 2>/dev/null || true)"
if [[ "$HASH" != "$OLD" ]] || ! "$VENV_PY" -c 'import streamlit, numpy, scipy, pandas, openpyxl, matplotlib' >/dev/null 2>&1; then
  info 'Installing/updating dependencies inside .venv (internet may be required) ...'
  "$VENV_PY" -m pip install -r requirements.txt || fail 'Dependency installation failed. Check network access and pip error above.'
  printf '%s\n' "$HASH" > "$STAMP"
fi

info 'Starting Streamlit. Press Ctrl+C to stop.'
exec "$VENV_PY" -m streamlit run "$ROOT/app.py" "$@"
