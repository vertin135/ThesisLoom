#!/usr/bin/env bash
set -euo pipefail
export PYTHONIOENCODING=utf-8
exec python3 -m thesisloom "$@"
