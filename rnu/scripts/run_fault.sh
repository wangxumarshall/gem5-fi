#!/usr/bin/env bash
set -uo pipefail
source "$(dirname "$0")/_env.sh"
PLAN=$RUNS/prescan/timing_plan.tsv
[ -f "$PLAN" ] || { echo "run prescan first"; exit 2; }
python3 - "$PLAN" "$RUNS/worklist_fault.tsv" <<'PY'
import sys,csv
with open(sys.argv[2],"w") as out:
  for r in csv.DictReader(open(sys.argv[1]),delimiter="\t"):
    if r["status"]!="PASS": continue
    for t in ("T01","T02","T03"):
      out.write(f'RNU-{r["model"]}-W5X3-{r["context"]}-{t}\t{r["model"]}\t{r["context"]}\tfault\t{r[t]}\n')
PY
while IFS=$'\t' read -r id m c mode ord; do
  RNU_TIMING=${id##*-} "$RNU_DIR/scripts/run_one.sh" "$m" "$c" fault "$ord" "$id"
done < "$RUNS/worklist_fault.tsv"
