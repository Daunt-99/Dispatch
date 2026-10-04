#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  runtime=""
  for candidate in python3.11 python3.12 python3.13 python3; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; raise SystemExit(sys.version_info < (3, 11))' 2>/dev/null; then
      runtime="$candidate"
      break
    fi
  done
  if [ -z "$runtime" ]; then
    echo "Python 3.11 or newer is required. Install it from python.org and run this script again."
    exit 1
  fi
  "$runtime" -m venv .venv
fi
if [ ! -f .venv/installed-requirements.txt ] || ! cmp -s requirements.txt .venv/installed-requirements.txt; then
  .venv/bin/python -m pip install -r requirements.txt
  cp requirements.txt .venv/installed-requirements.txt
fi
echo "Dispatch is starting at http://127.0.0.1:8000"
exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
