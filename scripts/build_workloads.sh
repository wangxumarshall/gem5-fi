#!/usr/bin/env bash
# Rebuild all 5 model workload sets (SE + FS) from .S sources.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
python3 scripts/gen_workloads.py
python3 scripts/gen_m003_fs.py
echo "workloads built in $ROOT/workloads/rob/"
