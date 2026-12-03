#!/usr/bin/env bash
# Run 25 Control baselines (5 models x 5 contexts).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUTROOT="${OUTROOT:-$ROOT/validation/runs}"
cd "$ROOT"
rm -f "$OUTROOT/results.csv" "$OUTROOT/results_m003.csv"
for m in m001 m002 m004 m005; do
  python3 scripts/driver.py --model "$m" --phase control --outroot "$OUTROOT" --version final
done
python3 scripts/driver_m003.py --phase control --outroot "$OUTROOT" --version final
