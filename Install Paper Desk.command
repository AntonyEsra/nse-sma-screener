#!/bin/zsh
set -eu
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install -r paper/requirements.txt
fi
.venv/bin/python -m unittest -q test_paper test_screener test_orb test_volume test_edge test_gap test_upstox_data
.venv/bin/python -m paper.launch install
.venv/bin/python -m paper status
/usr/bin/open .paper/dashboard.html
