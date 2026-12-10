#!/usr/bin/env bash
#
# build_workloads.sh — compile the 5 BPU workload ELFs from the frozen .S
# sources (bpu_5x3/src/*.S). Each .S already contains all five contexts
# (C01-C05), dispatched at runtime by argv[1] ("C01".."C05").
#
# Native aarch64 host; host gcc, no cross toolchain. Run from repo root or
# from bpu_5x3/scripts (the script resolves its own location).
#
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"            # bpu_5x3/
SRC="$ROOT/src"
OUT="$ROOT/build"

mkdir -p "$OUT"
for f in bpu_btb_hit bpu_direction bpu_indirect bpu_ras_push bpu_local_update; do
    gcc -nostdlib -static -o "$OUT/$f" "$SRC/$f.S"
    echo "built $OUT/$f"
done
echo "Built 5 BPU workload ELFs into $OUT"