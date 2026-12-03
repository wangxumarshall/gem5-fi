#!/usr/bin/env bash
# Classify SDC/Masked vs Control and check frozen reference statistics.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUTROOT="${OUTROOT:-$ROOT/validation/runs}"
cd "$ROOT"
python3 scripts/validate.py --outroot "$OUTROOT" --expected-check "$@"
