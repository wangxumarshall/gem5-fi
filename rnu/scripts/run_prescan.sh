#!/usr/bin/env bash
set -uo pipefail
source "$(dirname "$0")/_env.sh"
mkdir -p "$RUNS/traces" "$RUNS/samples" "$RUNS/prescan"
: > "$RUNS/index.tsv"
for m in M001 M002 M003 M004; do for c in C01 C02 C03 C04 C05; do
  "$RNU_DIR/scripts/run_one.sh" "$m" "$c" count 0 "SCAN-${m}-${c}"
done; done
python3 - "$RUNS" <<'PY'
import sys, os, math, csv
runs=sys.argv[1]; rows=[]
for m in ("M001","M002","M003","M004"):
  for c in ("C01","C02","C03","C04","C05"):
    tr=os.path.join(runs,"traces",f"SCAN-{m}-{c}.csv"); n=0; fps=[]
    if os.path.exists(tr):
      for line in open(tr):
        p=line.rstrip("\n").split(",")
        if len(p)<20: continue
        if m=="M002":
          if p[2]=='"M002_CONSUMER_CAPTURE"' and p[19]=='"count_only"':
            n+=1; fps.append((p[4],p[5],p[10],p[11],p[12]))
        elif p[2]==f'"{m}_ELIGIBLE"':
          n+=1; fps.append((p[4],p[5],p[10],p[11],p[12]))
    t=[math.ceil(x*n) for x in (0.1,0.5,0.9)] if n else [0,0,0]
    ok=n>=3 and len(set(t))==3
    rows.append([m,c,n,t[0],t[1],t[2],"PASS" if ok else "BLOCKED",";".join("|".join(x) for x in fps[:4])])
out=os.path.join(runs,"prescan","timing_plan.tsv")
with open(out,"w") as f:
  w=csv.writer(f,delimiter="\t"); w.writerow(["model","context","N","T01","T02","T03","status","fingerprints"]); w.writerows(rows)
for r in rows: print("\t".join(map(str,r[:7])))
PY
