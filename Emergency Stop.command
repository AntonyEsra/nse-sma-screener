#!/bin/zsh
set -eu
cd "$(dirname "$0")"
.venv/bin/python -m paper kill
