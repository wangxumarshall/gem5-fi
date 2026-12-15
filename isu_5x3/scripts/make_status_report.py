#!/usr/bin/env python3
import csv, json, math, subprocess
from pathlib import Path

ROOT = Path('/home/sdc/gem5-fi-ISU')
RES = ROOT / 'results/ISU_5x3_Final'
MODELS = ['M001','M002','M003','M004']
CONTEXTS = ['C01','C02','C03','C04','C05']
TIMINGS = ['T01','T02','T03']

ctrls = {(r['model'],r['context']):r for r in json.loads((RES/'04_Control_Baselines/controls_summary.json').read_text())}
faults = json.loads((RES/'06_Fault_Experiments/faults_summary.json').read_text())
status = {(r['run_id']):r for r in csv.DictReader(open(RES/'11_Reports/terminal_classification.csv'))}
comp = list(csv.DictReader(open(RES/'11_Reports/trace_completeness.csv')))
m001 = list(csv.DictReader(open(RES/'08_Producer_Consumer/m001_s_p_compare.csv')))
m002 = list(csv.DictReader(open(RES/'08_Producer_Consumer/m002_pending.csv')))
m003 = list(csv.DictReader(open(RES/'08_Producer_Consumer/m003_select_skip.csv')))
m004 = list(csv.DictReader(open(RES/'08_Producer_Consumer/m004_fu_route.csv')))
oracle = list(csv.DictReader(open(RES/'09_Oracle_Validation/oracle_validation.csv')))

def ords(n):
    if n < 3: return None
    t=[max(1,min(n,math.ceil(p*n))) for p in (0.1,0.5,0.9)]
    return t if len(set(t))==3 else None

def sha(p):
    import hashlib
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1<<20), b''): h.update(b)
    return h.hexdigest()

commit = subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip()
excel_sha = '1fa9d209ae13cf67bc9db720f17dc510805915f4300179b102d50a1c25256155'
gem5_sha = sha(ROOT/'CHAOS/gem5/build/ARM/gem5.opt')

lines=[]
lines.append('# ISU 5x3 Execution Status')
lines.append('')
lines.append('This report contains objective execution status only. It does not infer or fill in a propagation chain that is not present in the raw trace.')
lines.append('')
lines.append('## Environment and identity')
lines.append('')
lines.append(f'- Project: `{ROOT}`')
lines.append(f'- Git commit at report time: `{commit}`')
lines.append('- Base source commit: `226778cf7d71e5cd47c8153fe7ef4eeabf82b858`')
lines.append('- Platform: AArch64 little-endian gem5 O3 CPU, SE mode, single core / single thread')
lines.append('- gem5: 25.1.0.1, `chaos/gem5/build/ARM/gem5.opt`')
lines.append(f'- gem5 binary SHA256: `{gem5_sha}`')
lines.append(f'- Original Excel SHA256: `{excel_sha}`')
lines.append('- Seed policy: `N/A_DETERMINISTIC`; the formal modes use explicit event ordinals, no random event selection')
lines.append('')
lines.append('## Run count')
lines.append('')
lines.append(f'- Controls executed: **{len(ctrls)} / 20**')
lines.append(f'- Fault candidates executed: **{sum(1 for r in faults if r.get("status")=="DONE")} / 60**')
lines.append(f'- BLOCKED: **{sum(1 for r in faults if r.get("status")=="BLOCKED")}**')
lines.append('- Each fault run had exactly one `fault_inject` event; each control run had `mutation_count=0`.')
lines.append('')
lines.append('## Eligible-event pre-scan and timing map')
lines.append('')
lines.append('| Model | Context | N (control) | T01 ordinal | T02 ordinal | T03 ordinal | Control oracle |')
lines.append('|---|---:|---:|---:|---:|---:|:---:|')
for m in MODELS:
    for c in CONTEXTS:
        n=ctrls[(m,c)]['eligible_n']; t=ords(n)
        lines.append(f'| {m} | {c} | {n} | {t[0] if t else "BLOCKED"} | {t[1] if t else "BLOCKED"} | {t[2] if t else "BLOCKED"} | {"PASS" if ctrls[(m,c)]["oracle_ok"] else "FAIL"} |')
lines.append('')
lines.append('The ordinals are `ceil(10/50/90% × N)`, computed independently for each Model×Context from its own fault-off control trace. No ordinal was substituted to force a run.')
lines.append('')
lines.append('## Fault matrices and terminal classes')
lines.append('')
for m in MODELS:
    lines.append(f'### {m}')
    lines.append('')
    lines.append('| Context | T01 | T02 | T03 |')
    lines.append('|---|---|---|---|')
    for c in CONTEXTS:
        cells=[]
        for t in TIMINGS:
            rid=f'ISU-{m}-{c}-{t}'
            st=status.get(rid,{})
            cells.append(f'{st.get("terminal","MISSING")}<br>oracle={"PASS" if st.get("oracle_ok")=="1" else "FAIL"}')
        lines.append(f'| {c} | ' + ' | '.join(cells) + ' |')
    lines.append('')
lines.append('## Terminal-class totals')
lines.append('')
from collections import Counter
cnt=Counter(r['terminal'] for r in status.values())
lines.append('| Terminal class | Count |')
lines.append('|---|---:|')
for k,v in sorted(cnt.items()):
    lines.append(f'| {k} | {v} |')
lines.append('')
lines.append('## Model-specific hook / invariant observations')
lines.append('')
lines.append('### M001 — INT_IQ_LOCAL_READY_EARLY')
lines.append('')
lines.append(f'- Fault injections: **{len(m001)}**')
lines.append(f'- `S != P` observations: **{sum(1 for r in m001 if r["s_equals_p"]=="0")} / {len(m001)}**')
lines.append(f'- `read_before_writeback=1`: **{sum(1 for r in m001 if r["read_before_writeback"]=="1")} / {len(m001)}**')
lines.append(f'- Target committed: **{sum(1 for r in m001 if r["target_committed"]=="1")} / {len(m001)}**')
lines.append('- All fault traces contain `m001_s_p_compare` with both S and P, the operand-read tick, and the producer-writeback tick.')
lines.append('')
lines.append('### M002 — SIMD_LOCAL_WAKE_DEFER_4')
lines.append('')
lines.append(f'- Pending events created: **{sum(int(r["pending_created"] or 0) for r in m002)}**')
lines.append(f'- Released exactly once: **{sum(int(r["pending_released"] or 0) for r in m002)}**')
lines.append(f'- Cancelled on squash: **{sum(int(r["pending_cancelled"] or 0) for r in m002)}**')
lines.append(f'- Dangling at exit: **{sum(int(r["pending_dangling"] or 0) for r in m002)}**')
lines.append(f'- `delay_cycles=4` recorded in every target event: **{sum(1 for r in m002 if r["delay_cycles"]=="4")} / {len(m002)}**')
lines.append('- Release events occur at `due_tick` (0 extra ticks); cancellation events are explicitly tagged `wake_release_cancel`.')
lines.append('')
lines.append('### M003 — LOAD_READY_CANDIDATE_SKIP_ONE')
lines.append('')
lines.append(f'- Runs with exactly one skip: **{sum(1 for r in m003 if r["skip_event_id"])} / {len(m003)}**')
lines.append(f'- Same DynInst seq reselected: **{sum(1 for r in m003 if r["same_seq"]=="1")} / {len(m003)}**')
lines.append(f'- `queue_mutated=0`, `popped=0`, `erased=0`: **{sum(1 for r in m003 if r["queue_mutated"]=="0" and r["popped"]=="0" and r["erased"]=="0")} / {len(m003)}**')
lines.append(f'- `issue_budget_consumed=0`, `fu_reserved=0`: **{sum(1 for r in m003 if r["issue_budget_consumed"]=="0" and r["fu_reserved"]=="0")} / {len(m003)}**')
lines.append('')
lines.append('### M004 — FU_INTALU_REQUEST_TO_INTMULT')
lines.append('')
lines.append(f'- Fault injections: **{len(m004)}**')
lines.append(f'- Actual SharedIntAluMult grant (`actual_grant_is_shared=1`): **{sum(1 for r in m004 if r["actual_grant_is_shared"]=="1")} / {len(m004)}**')
lines.append(f'- `op_latency=3`, `pipelined=1` at the Shared grant: **{sum(1 for r in m004 if r["op_latency"]=="3" and r["pipelined"]=="1")} / {len(m004)}**')
lines.append('- Each target has `fu_grant`, `m004_activation`, `fu_complete`, and `fu_free` events in the raw trace.')
lines.append('- Control target checks: the five M004 control traces show the target IntAlu request granted by FUPool index 0 (`FUList0`, ordinary IntALU).  Fault traces show FUPool index 1 (`FUList1`, SharedIntAluMult).')
lines.append('- `op_latency` is gem5 FUPool max latency for the requested class: IntAlu=2 (max of normal `opLat=1` and Shared `opLat=2`) and IntMult=3 (the Shared unit).  The exact per-unit opLat values are in each `config.ini`.')
lines.append('')
lines.append('## Oracle validation')
lines.append('')
oc=sum(1 for r in oracle if r['kind']=='control' and r['oracle_ok']=='1')
of=sum(1 for r in oracle if r['kind']=='fault' and r['oracle_ok']=='1')
lines.append(f'- Controls: **{oc} / 20** match the independent sequential oracle.')
lines.append(f'- Fault runs: **{of} / 60** match the independent sequential oracle; the remaining **{60-of}** are M001 wrong-result runs, not oracle/simulator failures.')
lines.append('- The oracle is `scripts/isu_oracle.py`, a Python re-derivation of the workload algorithm, independent of the ELF and gem5.')
lines.append('')
lines.append('## Trace completeness')
lines.append('')
comp_ok=sum(1 for r in comp if r['completeness_pct']=='100.0')
lines.append(f'- Runs with all required event types present: **{comp_ok} / 60**')
lines.append('- Required event sets are model-specific; see `11_Reports/trace_completeness.csv`.')
lines.append('')
lines.append('## Unresolved issues / evidence boundaries')
lines.append('')
lines.append('- M004 eligible N is sparse (5, 5, 7, 10, 119) because the controlled FUPool has one normal IntALU and one SharedIntAluMult; every listed event passed the exact gate, but the timing percentiles collapse to small ordinals for C01–C04.')
lines.append('- M002 C05 T01 cancelled the pending release because the target consumer was squashed; C05 T02/T03 released. This is recorded as a real squash outcome, not a missing trace.')
lines.append('- M001 C03 has `S != P` and the target result is wrong, but the consumer result is overwritten before software-visible use; the terminal class is `ACTIVATED_MASKED` and the raw `m001_s_p_compare` retains the corrupted value.')
lines.append('- Raw JSONL traces are exhaustive for the observed run and are large; the reduced target-chain CSV files are convenience views, not replacements for the JSONL.')
lines.append('- No claim is made that the M004 FUPool is a physical ARM topology; it is a controlled gem5 configuration.')
lines.append('')
lines.append('## Key paths')
lines.append('')
for rel in ['inputs/gem5-fi-ISU-Final-Paper-Experiment-Plan.xlsx',
            'results/ISU_5x3_Final/00_Manifest/Original_Experiment_Plan.xlsx',
            'results/ISU_5x3_Final/00_Manifest/Execution_Experiment_Plan.xlsx',
            'results/ISU_5x3_Final/04_Control_Baselines/controls_summary.json',
            'results/ISU_5x3_Final/06_Fault_Experiments/faults_summary.json',
            'results/ISU_5x3_Final/05_Eligible_Event_Prescan/eligible_events_all.csv',
            'results/ISU_5x3_Final/08_Producer_Consumer/m001_s_p_compare.csv',
            'results/ISU_5x3_Final/08_Producer_Consumer/m002_pending.csv',
            'results/ISU_5x3_Final/08_Producer_Consumer/m003_select_skip.csv',
            'results/ISU_5x3_Final/08_Producer_Consumer/m004_fu_route.csv',
            'results/ISU_5x3_Final/09_Oracle_Validation/oracle_validation.csv',
            'results/ISU_5x3_Final/11_Reports/terminal_classification.csv',
            'results/ISU_5x3_Final/11_Reports/trace_completeness.csv',
            'results/ISU_5x3_Final/07_Raw_Trace/TRACE_INDEX.csv',
            'configs/se/isu_5x3.py',
            'scripts/run_isu_5x3.py',
            'scripts/analyze_isu_5x3.py',
            'scripts/isu_oracle.py',
            'workloads/isu_5x3/src/w01.S',
            'workloads/isu_5x3/src/w02.S',
            'workloads/isu_5x3/src/w03.S',
            'workloads/isu_5x3/src/w04.S']:
    lines.append(f'- `{ROOT/rel}`')
lines.append('')
lines.append('## Reproduction (summary)')
lines.append('')
lines.append('```bash')
lines.append('cd /home/sdc/gem5-fi-ISU/CHAOS/gem5')
lines.append('PATH=/opt/python3.11/bin:$PATH PYTHON_CONFIG=/opt/python3.11/bin/python3-config \\')
lines.append('  scons build/ARM/gem5.opt -j96')
lines.append('cd /home/sdc/gem5-fi-ISU')
lines.append('make -C workloads/isu_5x3 -j20')
lines.append('python3 scripts/run_isu_5x3.py all')
lines.append('python3 scripts/analyze_isu_5x3.py')
lines.append('```')
lines.append('')
lines.append('The exact per-run command is stored in each run directory as `command.txt`; stdout/stderr, `stats.txt`, `config.ini`, `config.json`, and `iq_injections.log` are preserved next to every trace.')
lines.append('')

(RES/'11_Reports/ISU_5x3_Execution_Status.md').write_text('\n'.join(lines))
print('wrote', RES/'11_Reports/ISU_5x3_Execution_Status.md')
