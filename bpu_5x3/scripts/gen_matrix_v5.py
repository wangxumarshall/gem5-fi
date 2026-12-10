#!/usr/bin/env python3
import csv, json, shutil
from pathlib import Path
R3=Path("/home/sdc/gem5-fi-BPU/round3/faults")
R4=Path("/home/sdc/gem5-fi-BPU/round4/faults")
R5=Path("/home/sdc/gem5-fi-BPU/round5/faults")
OUT=Path("/home/sdc/gem5-fi-BPU/deliverables/BPU_Final_Execution_Evidence_Package_v5_compact/02_matrix")
MODELS=["M001","M002","M003","M004","M005"]
BLOCKED={("M004","C03")}
def L(p): return json.load(open(p)) if p.exists() else None
def meta(m,c,t,src,sfx=""):
    return L(src/f"BPU-{m}-{c}-{t}{sfx}/run_meta.json") or {}
def ctrl_meta(m,c,src,sfx=""):
    return meta(m,c,"CTRL",src,sfx)
def count_sum(m,c,src,sfx=""):
    return L(src/f"BPU-{m}-{c}-COUNT{sfx}/count_summary.json") or {}

faults=[]; ctrls=[]; cnts=[]
for m in MODELS:
    for c in ["C01","C02","C03","C04","C05"]:
        is_non_c05 = c!="C05"
        if (m,c) in BLOCKED:
            src,sfx=R3,""
        elif c=="C05":
            src,sfx = (R5,"-R5") if m=="M004" else (R4,"")
        else:
            src,sfx=R3,""
        cs = count_sum(m,c,src,sfx if c=="C05" else "")
        n=cs.get("N")
        # control
        cr = ctrl_meta(m,c,src,sfx if c=="C05" else "")
        status = "BLOCKED_DESIGN_CONFLICT" if (m,c) in BLOCKED else ("SUPERSEDED_BY_ROUND5" if (c=="C05" and m=="M004" and src==R4) else "ACTIVE")
        ctrls.append(dict(control_run=f"BPU-{m}-{c}-CTRL{sfx}", model=f"BPU-{m}", context=c,
                          terminal=cr.get("terminal"), result=cr.get("result"), status=status))
        cnts.append(dict(count_run=f"BPU-{m}-{c}-COUNT{sfx}", model=f"BPU-{m}", context=c,
                         N=n, t01=cs.get("t01"), t02=cs.get("t02"), t03=cs.get("t03"),
                         distinct=bool(cs.get("distinct")), status=status))
        for t in ["T01","T02","T03"]:
            fm = meta(m,c,t+"-F",src,sfx if c=="C05" else "")
            term = fm.get("terminal")
            if (m,c) in BLOCKED: term="BLOCKED_DESIGN_CONFLICT"
            elif c=="C05" and m=="M004" and src==R4: term="SUPERSEDED_BY_ROUND5"
            faults.append(dict(fault_run=f"BPU-{m}-{c}-{t}-F{sfx}", model=f"BPU-{m}", context=c, timing=t,
                               N=n, terminal=term, result=fm.get("result"), status=status))

def wcsv(p,rows):
    with open(p,"w",newline="") as f:
        w=csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
wcsv(OUT/"75_fault_matrix.csv", faults)
wcsv(OUT/"25_control_matrix.csv", ctrls)
wcsv(OUT/"25_count_matrix.csv", cnts)
json.dump(dict(faults=faults, controls=ctrls, counts=cnts), open(OUT/"matrix.json","w"), indent=2)
# M004 pairing csv
shutil.copy2("/home/sdc/gem5-fi-BPU/round5/validation/M004_RAS_pairing_all12.csv", OUT/"M004_RAS_pairing_all12.csv")
from collections import Counter
print("faults:",len(faults), dict(Counter(f['terminal'] for f in faults)))
print("controls:",len(ctrls), "count:",len(cnts))
