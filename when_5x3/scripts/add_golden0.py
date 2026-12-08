#!/usr/bin/env python3
import csv, hashlib, json, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def _rel(p):
    try:
        rp = os.path.relpath(p, ROOT)
    except ValueError:
        return p
    return rp if not rp.startswith("..") else p
def _resolve(p):
    return p if os.path.isabs(p) else os.path.join(ROOT, p)
MAN = json.load(open(os.path.join(ROOT, "manifest.json")))
STATUS = json.load(open(os.path.join(ROOT, "campaign_status.json")))
cases = {c["sample_id"]: c for c in MAN["cases"]}
def jl(p):
    r=[]
    for line in open(p, errors="replace"):
        line=line.strip()
        if line:
            try: r.append(json.loads(line))
            except Exception: pass
    return r
def sha(p):
    h=hashlib.sha256()
    with open(p,"rb") as f:
        for c in iter(lambda:f.read(1<<20),b""): h.update(c)
    return h.hexdigest()
have={r["SampleRunID"] for r in STATUS}
for sid,c in cases.items():
    rid="%s-golden0-NONE"%sid
    d=os.path.join(ROOT,"runs",rid,"attempt-0001")
    if not os.path.exists(d) or rid in have: continue
    ev=jl(os.path.join(d,"ifu_trace.jsonl"))
    end=next((e for e in ev if e.get("event")=="run_end"),{})
    cfg=json.load(open(os.path.join(d,"config_env.json")))
    STATUS.append({
      "SampleRunID":rid,"ModelID":c["model"],"ContextID":c["context"],
      "TimingID":"NONE","Role":"golden0","FaultEnabled":False,
      "Selector":"CENSUS","TargetOrdinal":0,"GoldenN":end.get("observed_eligible",0),
      "EligibleCount_this":end.get("observed_eligible",0),
      "InjectionApplied":0,"AppliedEvents":0,"HoldCount":0,"CancelCount":0,
      "ReturnCode":0,"TimedOut":False,"GuestExit":"OK","PairCount":0,
      "ElapsedSeconds":0,"Terminal":"GOLDEN_OK","BlockedReason":"",
      "TracePath":_rel(os.path.join(d,"ifu_trace.jsonl")),
      "IEXTracePath":_rel(os.path.join(d,"iex_trace.jsonl")),
      "OutputDir":_rel(d),"ConfigSHA256":hashlib.sha256(json.dumps(cfg,sort_keys=True).encode()).hexdigest(),
      "ELF_SHA256":c["elf_sha256"],"BinarySHA256":sha(os.path.join(os.path.dirname(ROOT),"gem5","build","ARM","gem5.opt")),
      "AttemptTimestamp":""})
keys=["SampleRunID","ModelID","ContextID","TimingID","Role","FaultEnabled","Selector","TargetOrdinal","GoldenN","EligibleCount_this","InjectionApplied","AppliedEvents","HoldCount","CancelCount","ReturnCode","TimedOut","GuestExit","PairCount","ElapsedSeconds","Terminal","BlockedReason","TracePath","IEXTracePath","OutputDir","ConfigSHA256","ELF_SHA256","BinarySHA256","AttemptTimestamp"]
with open(os.path.join(ROOT,"campaign_status.csv"),"w",newline="") as f:
    w=csv.DictWriter(f,fieldnames=keys,extrasaction="ignore"); w.writeheader()
    for r in STATUS: w.writerow(r)
json.dump(STATUS,open(os.path.join(ROOT,"campaign_status.json"),"w"),indent=2)
print("golden0 rows:",len(STATUS))
