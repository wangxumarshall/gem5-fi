#!/usr/bin/env python3
'''C05 SUPPLEMENTARY: inject on a C05 target decision whose DynInst is later
squashed in the golden run. Clearly marked SUPPLEMENTARY, not part of 5x3.'''
import os, csv, subprocess
ROOT='/home/sdc/gem5-fi-Dispatch/v2'
RUNS=os.path.join(ROOT,'runs')
RUNONE=os.path.join(ROOT,'scripts','run_one.sh')
DEC={'IQ_ROUTE_DECISION','IQ_ADMIT_QUERY','LQ_FULL_DECISION'}
def rows(rid):
    p=os.path.join(RUNS,'traces',rid+'.csv')
    return list(csv.DictReader(open(p))) if os.path.exists(p) else []
def run(m,c,mode,o,rid,t):
    r=subprocess.run([RUNONE,m,c,mode,str(o),rid,t],capture_output=True,text=True)
    return r.returncode
def app(rid):
    p=os.path.join(RUNS,'samples',rid,'stdout.txt')
    if not os.path.exists(p): return ''
    for line in open(p,errors='replace'):
        if 'RESULT=' in line: return line.strip()
    return ''
def oracle(m,c):
    p=os.path.join(ROOT,'workloads','oracle','native_oracle.tsv')
    for line in open(p):
        a=line.rstrip(chr(10)).split(chr(9))
        if a[0]==m+'_'+c: return a[2] if len(a)>2 else ''
    return ''
out=[]
for m in ['M001','M002','M003']:
    pre=rows('%s-C05-PRESCAN'%m)
    committed=set(int(r['Seq']) for r in pre if r['EventType']=='COMMIT')
    dec=[r for r in pre if r['EventType'] in DEC]
    cand=[(i+1,r) for i,r in enumerate(dec) if int(r['Seq']) not in committed]
    ctrl='SUPP-CTRL-%s-C05'%m
    run(m,'C05','control',0,ctrl,'SUPP')
    if not cand:
        out.append([m,'C05','SUPP','N/A','','','','BLOCKED_NO_SQUASH_CANDIDATE','',''])
        continue
    ordinal,r=cand[0]
    rid='SUPP-%s-C05-SQ'%m
    run(m,'C05','fault',ordinal,rid,'SUPP')
    rs=rows(rid)
    applied=[x for x in rs if x['EventType'].startswith('FAULT_APPLIED')]
    sq=[x for x in rs if x['EventType'] in ('SQUASHED','SQUASH_CLEANUP') and x['Seq']==r['Seq']]
    cm=[x for x in rs if x['EventType']=='COMMIT' and x['Seq']==r['Seq']]
    term='SQUASHED' if (sq and not cm) else ('COMMITTED' if cm else 'UNKNOWN')
    out.append([m,'C05','SUPP',ordinal,r['Seq'],r['PC'],r['EventID'],
                term,'squash_events=%d;commit=%d;applied=%d;result=%s;oracle=%s'%(
                len(sq),len(cm),len(applied),app(rid),oracle(m,'C05'))])
with open(os.path.join(RUNS,'supplementary_manifest.csv'),'w',newline='') as f:
    w=csv.writer(f); w.writerow(['ModelID','ContextID','RunType','Ordinal','TargetSeq',
        'TargetPC','DecisionEventID','Terminal','Evidence']); w.writerows(out)
print('supplementary done',len(out))
for r in out: print(r)
