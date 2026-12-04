#!/bin/zsh
cd -- "$(dirname -- "$0")"
exec python3 screener.py serve --mode public --port 8767 --open
