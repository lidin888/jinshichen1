#!/usr/bin/env bash
set -e

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$BASE_DIR"

export PYTHONPATH="$BASE_DIR"
exec python3 -m system.manager.manager "$@"
