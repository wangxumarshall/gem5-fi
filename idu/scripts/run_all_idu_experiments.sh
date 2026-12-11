#!/usr/bin/env bash
# Unified IDU 5-model / 5-context / 3-timing experiment entry point.
#
#   ./run_all_idu_experiments.sh                 # full 25 preflight + 10 pilot + 100 formal
#   ./run_all_idu_experiments.sh --models M003   # one model
#   ./run_all_idu_experiments.sh --models M005 --contexts C01 --timings T02
#
# Extra arguments are forwarded to every phase (--models/--contexts/--timings/--timeout).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
export IDU_ROOT="${IDU_ROOT:-$ROOT}"
cd "$IDU_ROOT"
GEM5="$IDU_ROOT/gem5/build/ARM/gem5.opt"
if [[ ! -x "$GEM5" ]]; then
  echo "ERROR: missing gem5 binary at $GEM5" >&2
  echo "Build CHAOS/gem5 first (see idu/README.md)." >&2
  exit 2
fi
echo "== P1 golden + count-only =="
python3 scripts/run_idu_matrix.py preflight "$@"
echo "== P2 per-model pilot =="
python3 scripts/run_idu_matrix.py pilot "$@"
echo "== P3 formal 75 Fault + 25 Control =="
python3 scripts/run_idu_matrix.py formal "$@"
echo "== reports =="
python3 scripts/generate_reports.py
echo "DONE: see $IDU_ROOT/reports and $IDU_ROOT/experiments"
