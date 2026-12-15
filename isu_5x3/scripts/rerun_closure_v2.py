#!/usr/bin/env python3
"""Targeted V2 reruns for evidence closure: M003 LSU and all C05 branch."""
import csv, json, math, shutil, subprocess, sys
from pathlib import Path

ROOT = Path('/home/sdc/gem5-fi-ISU')
RES = ROOT / 'results/ISU_5x3_Final'
OUT = RES / 'rerun_v2'
GEM5 = ROOT / 'CHAOS/gem5/build/ARM/gem5.opt'
CONFIG = ROOT / 'configs/se/isu_5x3.py'
WL = ROOT / 'workloads/isu_5x3/build'
MW = {'M001':'W01','M002':'W02','M003':'W03','M004':'W04'}

def elf(m,c): return WL / f'{MW[m].lower()}_{c.lower()}.elf'
def pc(m,c):
    out=subprocess.check_output(['/usr/bin/nm',str(elf(m,c))],text=True)
    for line in out.splitlines():
        p=line.split()
        if p and p[-1]=='isu_target': return int(p[0],16)
    raise RuntimeError('no target')

def run(run_id,m,c,t,fault,skip,outdir,flags):
    outdir=Path(outdir)
    if outdir.exists(): shutil.rmtree(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    cmd=[str(GEM5),f'--outdir={outdir}',str(CONFIG),f'--cmd={elf(m,c)}',
         f'--run-id={run_id}',f'--model={m}',f'--context={c}',f'--timing={t}',
         f'--fault-id={run_id if fault else "N/A"}',
         f'--target-pc=0x{pc(m,c):x}','--trace']+flags
    if fault: cmd += ['--fault-enabled',f'--event-skip={skip}']
    else: cmd += ['--count-only']
    if m=='M004': cmd += ['--m004-pool']
    with open(outdir/'gem5.stdout','w') as so, open(outdir/'gem5.stderr','w') as se:
        r=subprocess.run(cmd,cwd=str(ROOT),stdout=so,stderr=se,timeout=300)
    (outdir/'command.txt').write_text(' '.join(cmd)+'\n')
    (outdir/'returncode.txt').write_text(str(r.returncode)+'\n')
    return r.returncode,outdir

def count_elig(outdir):
    n=0
    for line in open(Path(outdir)/'isu_trace.jsonl',errors='replace'):
        try:e=json.loads(line)
        except:continue
        if e.get('event_type')=='eligible_event': n+=1
    return n

def app_result(outdir):
    vals=[]
    for line in open(Path(outdir)/'gem5.stdout',errors='replace'):
        s=line.strip()
        if len(s)==16 and all(ch in '0123456789abcdefABCDEF' for ch in s): vals.append(s.upper())
    return vals[-1] if vals else None

def ords(n):
    t=[max(1,min(n,math.ceil(p*n))) for p in (0.1,0.5,0.9)]
    return t if len(set(t))==3 else None

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    ctrls={(r['model'],r['context']):r for r in json.loads((RES/'04_Control_Baselines/controls_summary.json').read_text())}
    timing={r['run_id']:r for r in csv.DictReader(open(RES/'05_Eligible_Event_Prescan/timing_map.csv'))}
    rows=[]
    # M003 controls/faults: both branch and LSU traces.
    for c in ['C01','C02','C03','C04','C05']:
        m='M003'; rid=f'CTRL-ISU-{m}-{c}'
        out=OUT/'controls'/m/c
        rc,_=run(rid,m,c,'N/A',False,0,out,['--trace-branch','--trace-lsu'])
        n=count_elig(out); res=app_result(out)
        rows.append({'run_id':rid,'kind':'control','model':m,'context':c,'timing':'N/A','rc':rc,'N':n,'app_result':res,'outdir':str(out),'flags':'trace-branch,trace-lsu'})
        t=ords(n)
        if not t: continue
        for timing_id,ordv in zip(['T01','T02','T03'],t):
            rid=f'ISU-{m}-{c}-{timing_id}'
            out=OUT/'faults'/m/c/timing_id
            rc,_=run(rid,m,c,timing_id,True,ordv-1,out,['--trace-branch','--trace-lsu'])
            rows.append({'run_id':rid,'kind':'fault','model':m,'context':c,'timing':timing_id,'rc':rc,'N':n,'ordinal':ordv,'app_result':app_result(out),'outdir':str(out),'flags':'trace-branch,trace-lsu'})
    # C05 for M001/M002/M004: controls + faults.
    for m in ['M001','M002','M004']:
        c='C05'; rid=f'CTRL-ISU-{m}-{c}'
        out=OUT/'controls'/m/c
        rc,_=run(rid,m,c,'N/A',False,0,out,['--trace-branch','--trace-lsu'])
        n=count_elig(out)
        rows.append({'run_id':rid,'kind':'control','model':m,'context':c,'timing':'N/A','rc':rc,'N':n,'app_result':app_result(out),'outdir':str(out),'flags':'trace-branch,trace-lsu'})
        for tid in ['T01','T02','T03']:
            rid=f'ISU-{m}-{c}-{tid}'
            tr=timing[rid]; ordv=int(tr['planned_ordinal'])
            out=OUT/'faults'/m/c/tid
            rc,_=run(rid,m,c,tid,True,ordv-1,out,['--trace-branch','--trace-lsu'])
            rows.append({'run_id':rid,'kind':'fault','model':m,'context':c,'timing':tid,'rc':rc,'N':tr['N'],'ordinal':ordv,'app_result':app_result(out),'outdir':str(out),'flags':'trace-branch,trace-lsu'})
    with open(OUT/'rerun_manifest.csv','w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['run_id','kind','model','context','timing','rc','N','ordinal','app_result','outdir','flags'])
        w.writeheader(); w.writerows(rows)
    print('runs',len(rows))
    for r in rows:
        print(r['run_id'],r['kind'],'N',r['N'],'ord',r.get('ordinal'),'rc',r['rc'],'out',r['app_result'])

if __name__ == '__main__':
    main()
