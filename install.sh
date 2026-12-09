#!/usr/bin/env sh
# clew installer for macOS / Linux. Finds 64-bit Python 3.11+ and runs "clew init".
set -eu

ROOT=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
PROBE="import sys,struct;sys.exit(not(sys.version_info>=(3,11) and struct.calcsize('P')==8))"
PY=""

# -P keeps the current folder off sys.path, so a planted clew/ or struct.py cannot run
for cand in python3 python; do
  if command -v "$cand" >/dev/null 2>&1; then
    if "$cand" -P -c "$PROBE" >/dev/null 2>&1; then
      PY="$cand"
      break
    fi
  fi
done

if [ -z "$PY" ]; then
  echo "[clew] 64-bit Python 3.11 or newer was not found." >&2
  echo "[clew] Install Python 3.11+ (e.g. brew install python@3.12 or apt install python3), then run this script again." >&2
  exit 1
fi

PYTHONPATH="$ROOT" exec "$PY" -P -X utf8 -m clew init "$@"
