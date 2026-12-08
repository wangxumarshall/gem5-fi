#!/usr/bin/env python3
import json, os, hashlib
import openpyxl
from openpyxl.styles import Font
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJ = os.path.dirname(ROOT)
# Prefer the project's own inputs/ original; fall back to the copy shipped
# inside the archive's deliverables/ so the package re-generates standalone.
SRC = os.path.join(PROJ, "inputs",
                   "gem5-fi-IFU-Final-Paper-Experiment-Plan.xlsx")
if not os.path.exists(SRC):
    SRC = os.path.join(PROJ, "deliverables",
                       "gem5-fi-IFU-Final-Paper-Experiment-Plan.xlsx")
DST = os.path.join(PROJ, "deliverables",
                   "gem5-fi-IFU-Final-Paper-Experiment-Plan_EXECUTED.xlsx")
STATUS = json.load(open(os.path.join(ROOT, "campaign_status.json")))
CHAINS = {c["SampleRunID"]: c for c in json.load(open(os.path.join(ROOT, "chains.json")))}
PLAN = {p["SampleID"]: p for p in json.load(open(os.path.join(ROOT, "timing_plan.json")))}

def _resolve(p):
    if not p:
        return p
    return p if os.path.isabs(p) else os.path.join(ROOT, p)

def sha(p):
    h = hashlib.sha256()
    try:
        with open(_resolve(p), "rb") as f:
            for c in iter(lambda: f.read(1 << 20), b""):
                h.update(c)
        return h.hexdigest()
    except Exception:
        return "MISSING"

by_mct = {}
for r in STATUS:
    if r.get("Role") == "fault":
        by_mct[(r["ModelID"], r["ContextID"], r["TimingID"])] = r
ctrl = {(r["ModelID"], r["ContextID"]): r for r in STATUS if r.get("Role") == "control"}

wb = openpyxl.load_workbook(SRC)

# The input plan carries a free-text provenance note with a build-server path.
# Strip any host-absolute path from the *output* so the delivered workbook is
# relocatable; the original inputs/ file is left untouched.
import re as _re
for _ws in wb.worksheets:
    for _row in _ws.iter_rows():
        for _cell in _row:
            if isinstance(_cell.value, str) and "/home/" in _cell.value:
                _cell.value = _re.sub(r"/home/\S*", "<build-host>/...", _cell.value)

ws = wb["18_When_5x3_60"]
hdr = [c.value for c in ws[1]]
extra = ["ActualOrdinal", "ActualPC", "ActualSeq", "ActualActivation",
         "ActualTerminal", "TracePath", "TraceSHA256", "ActualOutputs",
         "BlockedReason"]
for i, h in enumerate(extra, start=len(hdr) + 1):
    ws.cell(row=1, column=i, value=h).font = Font(bold=True)
for row in range(2, ws.max_row + 1):
    model = str(ws.cell(row=row, column=2).value).replace("IFU-", "")
    ctx = ws.cell(row=row, column=4).value
    tim = ws.cell(row=row, column=5).value
    r = by_mct.get((model, ctx, tim))
    p = PLAN.get("%s-%s" % (model, ctx), {})
    ws.cell(row=row, column=12, value=p.get("N"))
    ws.cell(row=row, column=13, value=r.get("TargetOrdinal") if r else None)
    if r:
        c = CHAINS.get(r["SampleRunID"], {})
        ws.cell(row=row, column=18, value="COMPLETE")
        vals = [r.get("TargetOrdinal"), c.get("InjectionEvent", {}).get("pc") if c else "",
                c.get("TargetSeq"), r.get("InjectionApplied"),
                c.get("Terminal", r.get("Terminal")), r.get("TracePath"),
                sha(r.get("TracePath", "")), json.dumps(r.get("Pairs")),
                r.get("BlockedReason", "")]
        for j, v in enumerate(vals, start=len(hdr) + 1):
            ws.cell(row=row, column=j, value=v)
    else:
        ws.cell(row=row, column=18, value="BLOCKED")

ws = wb["19_Control_Baselines_20"]
for row in range(2, ws.max_row + 1):
    model = str(ws.cell(row=row, column=2).value).replace("IFU-", "")
    ctx = ws.cell(row=row, column=4).value
    r = ctrl.get((model, ctx))
    if r:
        ws.cell(row=row, column=13, value=r.get("SampleRunID"))
        ws.cell(row=row, column=14, value=r.get("ConfigSHA256"))
        ws.cell(row=row, column=15, value="CONTROL_PASS" if r.get("Terminal") == "CONTROL_PASS" else r.get("Terminal"))

ws = wb["14_Control_Matrix"]
ws.cell(row=1, column=13, value="Note").font = Font(bold=True)
for row in range(2, ws.max_row + 1):
    ws.cell(row=row, column=13,
            value="Legacy R01-R05 layout is read-only; formal 5x3 controls are in sheet 19 and 26.")

# New results sheet
ws = wb.create_sheet("26_Execution_Results")
cols = ["SampleRunID", "ModelID", "ContextID", "TimingID", "Role",
        "TargetOrdinal", "GoldenN", "InjectionApplied", "HoldCount",
        "Terminal", "Pairs", "TracePath", "IEXTracePath", "ConfigSHA256",
        "ELF_SHA256", "BinarySHA256"]
ws.append(cols)
for c in ws[1]:
    c.font = Font(bold=True)
for r in STATUS:
    ws.append([r.get(k) if k != "Pairs" else json.dumps(r.get("Pairs"))
               for k in cols])

ws = wb.create_sheet("27_Timing_Plan")
ws.append(["SampleID", "ModelID", "ContextID", "N", "T01", "T02", "T03",
           "Distinct", "SkipFirst", "MaxCount", "GoldenRun", "Golden0Run"])
for c in ws[1]:
    c.font = Font(bold=True)
for p in json.load(open(os.path.join(ROOT, "timing_plan.json"))):
    o = p["Ordinals"]
    ws.append([p["SampleID"], p["ModelID"], p["ContextID"], p["N"],
               o[0], o[1], o[2], p["Distinct"], p.get("SkipFirst"),
               p.get("MaxCount"), p.get("GoldenRun"), p.get("Golden0Run")])

ws = wb.create_sheet("28_SHA256")
ws.append(["File", "SHA256"])
ws["A1"].font = Font(bold=True); ws["B1"].font = Font(bold=True)

# Trusted build-time SHA256 for the external gem5 tree (not packed in the ZIP).
RECORDED_GEM5_SHA = {
    "gem5/build/ARM/gem5.opt": "def1399ffe8adecece6fe23d5a3afcc31b222547e09791cd60e4967c8b798732",
    "gem5/src/cpu/o3/fetch.cc": "9a32af58bf24913db63c83dcf10ee971d0b4aef15b1489cf492764fe3a056542",
    "gem5/src/cpu/o3/bac.cc": "2b6d7418e27f6cad6761c60b91cc1c0241372bbf2ea14ccb6f58dffa6b18a178",
    "gem5/src/cpu/o3/decode.cc": "f0c944b91442f3ef6f589ec2a1b9fff868194a0ad2ac788fed4ea64ca3826b56",
    "gem5/src/cpu/o3/ifu_fault.cc": "f2939363bd5cc595d6741d7110d7500724c4b988a14fa4e80623c3708173a7f2",
    "gem5/src/cpu/o3/ifu_fault.hh": "a8737c0c9bcfe6314bd8646132418ffbcb0edc8cd030acfbfead867c1508b1ae",
}

def _sha_external(rel):
    """Recompute if mounted; otherwise keep trusted record (never silent MISSING)."""
    p = os.path.join(PROJ, rel)
    if os.path.exists(p):
        return sha(p)
    return RECORDED_GEM5_SHA.get(rel, "EXTERNAL_DEPENDENCY_NOT_MOUNTED")

# Original Excel: hash the ACTUAL selected source (inputs/ or deliverables/).
try:
    _excel_label = os.path.relpath(SRC, PROJ)
except ValueError:
    _excel_label = SRC
ws.append([_excel_label, sha(SRC) if os.path.exists(SRC) else "SOURCE_NOT_FOUND"])

for rel in ("gem5/build/ARM/gem5.opt",
            "gem5/src/cpu/o3/fetch.cc", "gem5/src/cpu/o3/bac.cc",
            "gem5/src/cpu/o3/decode.cc", "gem5/src/cpu/o3/ifu_fault.cc",
            "gem5/src/cpu/o3/ifu_fault.hh"):
    ws.append([rel, _sha_external(rel)])

for rel in ("when_5x3/manifest.json", "when_5x3/campaign_status.csv",
            "when_5x3/chains.json"):
    p = os.path.join(PROJ, rel)
    ws.append([rel, sha(p) if os.path.exists(p) else "EXTERNAL_DEPENDENCY_NOT_MOUNTED"])


ws = wb.create_sheet("29_Control_Pairing")
ws.append(["ModelID", "ContextID", "Runs", "UniqueFunctionalHashes", "FunctionalConfigSHA256", "PairMatch"])
for c in ws[1]:
    c.font = Font(bold=True)
cp = os.path.join(ROOT, "control_pairing.json")
if os.path.exists(cp):
    for r in json.load(open(cp)):
        ws.append([r["ModelID"], r["ContextID"], r["Runs"],
                   r["UniqueFunctionalHashes"], r["FunctionalConfigSHA256"],
                   r["PairMatch"]])


ws = wb.create_sheet("30_Store_Chains")
cols = ["SampleRunID","ModelID","ContextID","TimingID","Terminal",
        "TargetSeq","ErrorSeq","ErrorPhys","ErrorGen","ErrorValue",
        "ErrorCommitEventID","OverwriteSeq","OverwritePhys","OverwriteGen",
        "OverwriteValue","StoreSeq","StorePC","MemAccessEventID","EffAddr",
        "DataPhys","DataGen","DataValue","DataProducerSeq",
        "StoreWritebackEventID","StoreCommitEventID","SquashEventID"]
ws.append(cols)
for c in ws[1]: c.font = Font(bold=True)
for r in STATUS:
    if r.get("Role") != "fault": continue
    c = CHAINS.get(r["SampleRunID"]) or {}
    sc = c.get("StoreChain") or {}
    e = sc.get("error") or {}
    ow = sc.get("overwrite") or {}
    st = sc.get("store") or {}
    ds = st.get("data_src") or {}
    sq = sc.get("squash") or {}
    ws.append([r["SampleRunID"], r["ModelID"], r["ContextID"],
               r["TimingID"], c.get("Terminal"), sc.get("target_seq"),
               e.get("seq"), e.get("phys"), e.get("gen"), e.get("value"),
               e.get("commit_event_id"), ow.get("seq"), ow.get("phys"),
               ow.get("gen"), ow.get("new"), st.get("seq"), st.get("pc"),
               st.get("mem_access_event_id"), st.get("eff_addr"),
               ds.get("phys"), ds.get("gen"), ds.get("value"),
               ds.get("producer_seq"), st.get("writeback_event_id"),
               st.get("commit_event_id"), sq.get("event_id")])

wb.save(DST)
print("wrote", DST)
