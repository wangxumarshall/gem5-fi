#!/usr/bin/env python3
import csv, os, re, sys, collections
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS=os.environ.get("RUNS",os.path.join(ROOT,"runs"))
HEX=re.compile(r"^[0-9a-f]{16}$")
def stdout(s):
    p=os.path.join(RUNS,"samples",s,"stdout.txt"); v=[]
    if os.path.exists(p):
        v=[l.strip() for l in open(p,errors="replace") if HEX.match(l.strip())]
    return v
def rc(s):
    for l in open(os.path.join(RUNS,"index.tsv")):
        q=l.rstrip("\n").split("\t")
        if q and q[0]==s: return int(q[5])
    return 0
def trace(s):
    p=os.path.join(RUNS,"traces",s+".csv")
    return list(csv.DictReader(open(p,errors="replace"))) if os.path.exists(p) else []
def valid_csv(s):
    p=os.path.join(RUNS,"traces",s+".csv")
    if not os.path.exists(p): return False,"missing"
    rows=list(csv.reader(open(p,errors="replace"))); n=len(rows[0])
    if any(len(r)!=n for r in rows): return False,"column count"
    ids=[int(r[0]) for r in rows[1:]]
    if len(set(ids))!=len(ids): return False,"duplicate event id"
    if any(int(r[1])>=int(r[0]) for r in rows[1:]): return False,"parent>=id"
    return True,""
def fate(rows,seq):
    c=[e for e in rows if e["EventType"]=="COMMIT" and e["Seq"]==str(seq)]
    q=[e for e in rows if e["EventType"]=="SQUASH_INST" and e["Seq"]==str(seq)]
    if c: return "committed",c[-1]
    if q: return "squashed",q[-1]
    return "no_fate",None
def classify(m,c,sid,ctrl):
    ok,why=valid_csv(sid)
    if not ok: return False,"","","","","TRACE_INCOMPLETE",f"csv {why}",[]
    rows=trace(sid); out=stdout(sid); notes=[]
    if m=="M001":
        inj=[e for e in rows if e["EventType"]=="M001_INJECT_SWAP"]
        if not inj: return False,"","","","","INJECTION_NOT_ACTIVATED","no swap",notes
        seq=inj[0]["Seq"]; f,ev=fate(rows,seq)
        reads=[e for e in rows if e["EventType"]=="SRC_READ" and e["Seq"]==seq]
        notes.append("target_seq=%s fate=%s operands=%s"%(seq,f,"/".join(x["Value"] for x in reads[:2])))
        if f=="squashed": return True,inj[0]["EventID"],seq,inj[0]["Phys"],"","SQUASHED","",notes
        if f!="committed": return True,inj[0]["EventID"],seq,inj[0]["Phys"],"","TRACE_INCOMPLETE","no fate",notes
        if out!=ctrl: return True,inj[0]["EventID"],seq,ev["Phys"],ev["Value"],"SDC","",notes
        ov=[e for e in rows if e["EventType"]=="COMMIT" and int(e["Seq"])>int(seq) and e["Arch"]==ev["Arch"] and e["Value"]=="0"]
        if ov: notes.append("overwrite_commit=%s seq=%s X%s=0"%(ov[0]["EventID"],ov[0]["Seq"],ov[0]["Arch"]))
        return True,inj[0]["EventID"],seq,ev["Phys"],ev["Value"],"ACTIVATED_MASKED","",notes
    if m=="M002":
        fa=[e for e in rows if e["EventType"]=="M002_FAULT_CONFIRMED"]
        if not fa: return False,"","","","","INJECTION_NOT_ACTIVATED","no capture",notes
        seq=fa[0]["Seq"]; f,ev=fate(rows,seq)
        notes.append("consumer_seq=%s fate=%s Palt=%s value=%s"%(seq,f,fa[0]["Phys"],fa[0]["Value"]))
        if f=="squashed": return True,fa[0]["EventID"],seq,fa[0]["Phys"],fa[0]["Value"],"SQUASHED","",notes
        if f!="committed": return True,fa[0]["EventID"],seq,fa[0]["Phys"],fa[0]["Value"],"TRACE_INCOMPLETE","no fate",notes
        if out!=ctrl: return True,fa[0]["EventID"],seq,ev["Phys"],ev["Value"],"SDC","",notes
        ov=[e for e in rows if e["EventType"]=="COMMIT" and int(e["Seq"])>int(seq) and e["Arch"]==ev["Arch"] and e["Value"]=="0"]
        if ov: notes.append("overwrite_commit=%s seq=%s X%s=0"%(ov[0]["EventID"],ov[0]["Seq"],ov[0]["Arch"]))
        return True,fa[0]["EventID"],seq,ev["Phys"],ev["Value"],"ACTIVATED_MASKED","",notes
    if m=="M003":
        dfr=[e for e in rows if e["EventType"]=="M003_INJECT_DEFER"]
        add=[e for e in rows if e["EventType"]=="M003_ADDREG"]
        rej=[e for e in rows if e["EventType"]=="M003_DEFER_REJECT"]
        blk=[e for e in rows if e["EventType"]=="M003_CANRENAME_STALL"]
        if not dfr: return False,"","","","","INJECTION_NOT_ACTIVATED","no defer",notes
        notes.append("defer=%d addReg=%d reject=%d stall=%d due_delta=%s free=%s->%s"%(
            len(dfr),len(add),len(rej),len(blk),
            int(add[0]["Tick"])-int(dfr[0]["Tick"]) if add else "?",
            dfr[0]["Value"],add[0]["Value"] if add else "?"))
        if len(add)!=1 or rej: return True,dfr[0]["EventID"],dfr[0]["Seq"],dfr[0]["Phys"],"","TRACE_INCOMPLETE","bad defer",notes
        if out!=ctrl: return True,dfr[0]["EventID"],dfr[0]["Seq"],dfr[0]["Phys"],add[0]["Value"],"ARCH_STATE_CORRUPTION","",notes
        return True,dfr[0]["EventID"],dfr[0]["Seq"],dfr[0]["Phys"],add[0]["Value"],"RELEASE_DELAY_ONLY","",notes
    # M004
    sup=[e for e in rows if e["EventType"]=="M004_INJECT_SUPPRESS"]
    if not sup: return False,"","","","","INJECTION_NOT_ACTIVATED","no suppress",notes
    ph,ep=sup[0]["Phys"],sup[0]["Epoch"]; seen=False; cons=None
    for e in rows:
        if e is sup[0]: seen=True; continue
        if seen and e["EventType"]=="SRC_READ" and e["Phys"]==ph and e["Epoch"]==ep and e["Pc"]!="0x0":
            cons=e; break
    if not cons:
        ov=None
        for e in rows:
            if e["EventType"]=="DEST_RENAME" and e["Pc"]=="0x400130" and e["Arch"]=="11" and int(e["Seq"])>int(sup[0]["Seq"]):
                ov=e; break
        if ov:
            notes.append("no Pwrong consumer read; X11 redefined at m4_reset seq=%s (phys=%s) before use"%(ov["Seq"],ov["Phys"]))
            return True,sup[0]["EventID"],ov["Seq"],ov["Phys"],ov["Value"],"ACTIVATED_MASKED","",notes
        return True,sup[0]["EventID"],sup[0]["Seq"],ph,ep,"TRACE_INCOMPLETE","no consumer read",notes
    f,ev=fate(rows,cons["Seq"])
    notes.append("suppress_history=%s Pwrong=%s/%s consumer=%s value=%s fate=%s"%(sup[0]["Seq"],ph,ep,cons["Seq"],cons["Value"],f))
    if f=="squashed": return True,sup[0]["EventID"],cons["Seq"],ph,cons["Value"],"SQUASHED","",notes
    if f!="committed": return True,sup[0]["EventID"],cons["Seq"],ph,cons["Value"],"TRACE_INCOMPLETE","no fate",notes
    if out!=ctrl: return True,sup[0]["EventID"],cons["Seq"],ph,ev["Value"],"SDC","",notes
    ov=[e for e in rows if e["EventType"]=="COMMIT" and int(e["Seq"])>int(cons["Seq"]) and e["Arch"]=="21" and e["Value"]!=ev["Value"]]
    if ov: notes.append("later_overwrite=%s seq=%s X21=%s"%(ov[0]["EventID"],ov[0]["Seq"],ov[0]["Value"]))
    return True,sup[0]["EventID"],cons["Seq"],ph,ev["Value"],"ACTIVATED_MASKED","",notes

faults=[l.rstrip("\n").split("\t") for l in open(os.path.join(RUNS,"worklist_fault.tsv")) if l.strip()]
ctrls=[l.rstrip("\n").split("\t") for l in open(os.path.join(RUNS,"worklist_control.tsv")) if l.strip()]
ctrl_out={(r[1],r[2]):stdout(r[0]) for r in ctrls}
rows_out=[]
for _row in faults:
    if len(_row)==4: sid,m,c,o=_row
    else: sid,m,c,_,o=_row
    t=sid.rsplit("-",1)[-1]; r=rc(sid)
    if r!=0:
        rows_out.append([sid,m,c,t,o,r,False,"","","","","|".join(stdout(sid)),"|".join(ctrl_out.get((m,c),[])),"CRASH" if r!=124 else "HANG/TIMEOUT","rc=%d"%r])
        continue
    ap,ev,seq,ph,val,term,_,notes=classify(m,c,sid,ctrl_out.get((m,c),[]))
    rows_out.append([sid,m,c,t,o,r,ap,ev,seq,ph,val,"|".join(stdout(sid)),"|".join(ctrl_out.get((m,c),[])),term,"; ".join(notes)])
with open(os.path.join(RUNS,"analysis.tsv"),"w") as f:
    w=csv.writer(f,delimiter="\t"); w.writerow(["sample","model","context","timing","ordinal","rc","applied","fault_event","fault_seq","fault_phys","fault_value","output","control_output","terminal","evidence"])
    w.writerows(rows_out)
for r in rows_out: print("\t".join(map(str,r)))
print("HIST",dict(collections.Counter(r[13] for r in rows_out)))
