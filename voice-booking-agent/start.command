#!/bin/bash
# Double-click to start the salon page. Sets everything up the first time.
cd "$(dirname "$0")" || exit 1

if [ ! -x .venv/bin/python ]; then
  echo "First start: setting up, this takes a minute..."
  PY=$(command -v python3.13 || command -v python3.12 || command -v python3)
  if ! "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
    echo "Python 3.12 or newer is needed."
    exit 1
  fi
  "$PY" -m venv .venv && .venv/bin/python -m pip install -q -e ".[dev]" || exit 1
fi

(sleep 2; open "http://localhost:8765") &
exec .venv/bin/python -m bookingagent.app
