#!/usr/bin/env bash
# Creates an isolated Python 3.11.8 venv in ./.venv and installs pinned deps. Changes nothing outside this folder.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="$HOME/.pyenv/versions/3.11.8/bin/python"
[ -x "$PY" ] || { echo "pyenv 3.11.8 not found at $PY"; exit 1; }
"$PY" -m venv .venv
.venv/bin/pip install --upgrade pip==25.3 >/dev/null 2>&1 || true
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -c "import streamlit, fastapi, pandas, pydantic; print('deps ok')"
