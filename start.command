#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
if [[ ! -x .venv/bin/python ]]; then
    PY=""
    for exe in python3 python3.14 python3.13 python3.12 python3.11; do
        if command -v "$exe" >/dev/null && "$exe" -c 'import sys; sys.exit(sys.version_info < (3,11))'; then
            PY="$exe"
            break
        fi
    done
    [[ -n "$PY" ]] || { echo 'Önce python.org üzerinden Python 3.11 veya üstünü kurun.'; exit 1; }
    "$PY" -m venv .venv
fi
if ! cmp -s requirements.txt .venv/.installed; then
    .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
    cp requirements.txt .venv/.installed
fi
exec .venv/bin/python -m obdlogger "$@"
