#!/usr/bin/env bash
# Run 75 formal Fault samples (+ M003 controls). Prescan-agnostic: the driver
# computes N per (model,context) from the control run, then T01/T02/T03 ordinals.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUTROOT="${OUTROOT:-$ROOT/validation/runs}"
cd "$ROOT"
for m in m001 m002 m004 m005; do
  python3 scripts/driver.py --model "$m" --outroot "$OUTROOT" --version final
done
python3 scripts/driver_m003.py --phase all --outroot "$OUTROOT" --version final
