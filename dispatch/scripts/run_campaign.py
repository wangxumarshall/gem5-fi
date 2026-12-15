#!/usr/bin/env python3
'''DISP v2 campaign: timing over ALL eligible decision events (no commit filter).'''
import os, sys, csv, json, subprocess
ROOT='/home/sdc/gem5-fi-Dispatch/v2'
RUNS=os.path.join(ROOT,'runs')
RUNONE=os.path.join(ROOT,'scripts','run_one.sh')
MODELS=['M001','M002','M003']; CTXS=['C01','C02','C03','C04','C05']
DEC={'IQ_ROUTE_DECISION','IQ_ADMIT_QUERY','LQ_FULL_DECISION'}

def run(m,c,mode,o,rid,t):
    r=subprocess.run([RUNONE,m,c,mode,str(o),rid,t],capture_output=True,text=True)
    return r.returncode,r.stdout.strip(),r.stderr.strip()
def load(rid):
    p=os.path.join(RUNS,'traces',rid+'.csv')
    if not os.path.exists(p): return []
    return list(csv.DictReader(open(p)))
def oracle(m,c):
    p=os.path.join(ROOT,'workloads','oracle','native_oracle.tsv')
    for line in open(p):
        a=line.rstrip(chr(10)).split(chr(9))
        if a[0]==m+'_'+c: return a[2] if len(a)>2 else ''
    return ''
def app(rid):
    p=os.path.join(RUNS,'samples',rid,'stdout.txt')
    if not os.path.exists(p): return None
    for line in open(p,errors='replace'):
        if 'RESULT=' in line: return line.strip()
    return None

def main(stage):
    plan={}; trows=[]
    for m in MODELS:
        for c in CTXS:
            rid=f'{m}-{c}-PRESCAN'
            rc,o,e=run(m,c,'prescan',0,rid,'PRESCAN')
            rows=load(rid)
            elig=[r for r in rows if r['EventType'] in DEC]
            N=len(elig)
            ords=None; targets=None
            if N>=3:
                ks=[(N+9)//10,(N+1)//2,(9*N+9)//10]
                if len(set(ks))==3:
                    ords=ks
                    targets=[]
                    for k in ks:
                        r=elig[k-1]
                        targets.append({'ordinal':k,'EventID':r['EventID'],
                            'Seq':r['Seq'],'PC':r['PC'],'Tick':r['Tick'],
                            'OpClass':r['OpClass'],'Status':r['Status'],
                            'HeadSeq':r['HeadSeq'],'EventType':r['EventType']})
            plan[(m,c)]={'N':N,'ordinals':ords,'targets':targets,'rc':rc}
            for i,r in enumerate(elig):
                trows.append([m,c,rid,i+1,r['EventID'],r['EventType'],
                              r['Tick'],r['Seq'],r['PC'],r['OpClass'],
                              r['Status'],r['HeadSeq'],r['IqIdx'],r['Raw'],
                              r['Eff']])
            print('prescan',m,c,'N=',N,'ords=',ords,'rc=',rc)
    with open(os.path.join(RUNS,'timing_eligible_events.csv'),'w',newline='') as f:
        w=csv.writer(f); w.writerow(['ModelID','ContextID','SampleRunID',
            'StreamOrdinal','EventID','EventType','Tick','DynInstSeqNum','PC',
            'OpClass','Status','HeadSeq','IqIdx','Raw','Eff']); w.writerows(trows)
    json.dump({f'{m}_{c}':plan[(m,c)] for m in MODELS for c in CTXS},
              open(os.path.join(RUNS,'prescan_plan.json'),'w'),indent=1)
    if stage=='prescan': return
    man=[]
    for m in MODELS:
        for c in CTXS:
            p=plan[(m,c)]
            ctrl=f'CTRL-DISP-{m}-{c}'
            rc,_,_=run(m,c,'control',0,ctrl,'CTRL')
            man.append([ctrl,m,c,'control',0,'CTRL',rc,app(ctrl),oracle(m,c)])
            if not p['ordinals']:
                man.append([f'DISP-{m}-W5X3-{c}-BLOCKED',m,c,'fault','','',-1,'','','NO_ELIGIBLE_EVENT'])
                continue
            for tid,o in zip(['T01','T02','T03'],p['ordinals']):
                rid=f'DISP-{m}-W5X3-{c}-{tid}'
                rc,_,_=run(m,c,'fault',o,rid,tid)
                man.append([rid,m,c,'fault',o,tid,rc,app(rid),oracle(m,c)])
                print('fault',rid,'ord',o,'rc',rc)
    with open(os.path.join(RUNS,'run_manifest.csv'),'w',newline='') as f:
        w=csv.writer(f); w.writerow(['SampleRunID','ModelID','ContextID','Role',
            'Ordinal','TimingID','rc','AppResult','Oracle']); w.writerows(man)

if __name__=='__main__':
    main(sys.argv[1] if len(sys.argv)>1 else 'all')
