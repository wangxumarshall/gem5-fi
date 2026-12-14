#!/usr/bin/env bash
set -uo pipefail
source "$(dirname "$0")/_env.sh"
: > "$RUNS/worklist_control.tsv"
for m in M001 M002 M003 M004; do for c in C01 C02 C03 C04 C05; do
  printf '%s\t%s\t%s\tcontrol\t0\n' "CTRL-${m}-${c}" "$m" "$c" >> "$RUNS/worklist_control.tsv"
  "$RNU_DIR/scripts/run_one.sh" "$m" "$c" control 0 "CTRL-${m}-${c}"
done; done
