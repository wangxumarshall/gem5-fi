#!/usr/bin/env python3
'''Build all v2 structured propagation evidence from raw traces.'''
import os, csv, json
ROOT='/home/sdc/gem5-fi-Dispatch/v2'
RUNS=os.path.join(ROOT,'runs')
V1=os.path.join('/home/sdc/gem5-fi-Dispatch','exp','runs')
MODELS=['M001','M002','M003']; CTXS=['C01','C02','C03','C04','C05']
TIMS=['T01','T02','T03']
DEC={'IQ_ROUTE_DECISION','IQ_ADMIT_QUERY','LQ_FULL_DECISION'}
FA={'FAULT_APPLIED_IQ_OWNER','FAULT_APPLIED_LQ_FALSE_FULL','FAULT_APPLIED_IQ_FALSE_FULL'}
PROC={'RENAME_DEST','RENAME_SRC','IQ_INSERT','LQ_INSERT','ISSUE','EXECUTE','WRITEBACK','COMMIT'}
RES={'DISPATCH_BLOCK','BLOCK_FEEDBACK_TO_RENAME','SKID_INSERT','DISPATCH_UNBLOCK','SKID_REMOVE','DISPATCH_RETRY','ADMISSION_REQUERY','IQ_ADMIT_QUERY_RETRY'}
CTRL={'SQUASHED','SQUASH_CLEANUP','SQUASH_RANGE','BRANCH_SQUASH'}

def rows(rid):
    p=os.path.join(RUNS,'traces',rid+'.csv')
    return list(csv.DictReader(open(p))) if os.path.exists(p) else []
def num(x):
    try: return int(x)
    except: return None
def evs(rs,types,seq=None):
    out=[]
    for r in rs:
        if r['EventType'] in types and (seq is None or num(r['Seq'])==seq):
            out.append(r)
    return out
def first(rs,types,seq=None):
    e=evs(rs,types,seq); return e[0] if e else None
def tk(r): return num(r['Tick']) if r else -1
def nv(r): return r['Note'] if r else ''
def hexval(note,phys):
    if not note: return None
    for seg in note.split(';'):
        if ('p'+str(phys)+',') in seg and 'v0x' in seg:
            try: return int(seg.split('v0x')[1].split(',')[0].split(';')[0],16)
            except: return None
    return None
def wbval(rs,seq):
    r=first(rs,{'WRITEBACK','EXECUTE'},seq)
    if not r: return None
    try: return int(r['Value'],16)
    except: return None

def main():
    plan=json.load(open(os.path.join(RUNS,'prescan_plan.json')))
    v1plan={}
    p1=os.path.join(V1,'prescan_plan.json')
    if os.path.exists(p1): v1plan=json.load(open(p1))
    man=list(csv.DictReader(open(os.path.join(RUNS,'run_manifest.csv'))))
    oracle={(r['ModelID'],r['ContextID']):r['Oracle'] for r in man}

    # 1) timing v1 vs v2
    with open(os.path.join(RUNS,'timing_v1_v2_comparison.csv'),'w',newline='') as f:
        w=csv.writer(f); w.writerow(['ModelID','ContextID','V1_N_raw','V1_N_committed',
            'V1_ordinals','V2_N_alleligible','V2_ordinals','Changed'])
        for m in MODELS:
            for c in CTXS:
                v1=v1plan.get(m+'_'+c,{})
                v2=plan.get(m+'_'+c,{})
                o1=str(v1.get('ordinals')); o2=str(v2.get('ordinals'))
                w.writerow([m,c,v1.get('N_raw',''),v1.get('N_committed',''),o1,
                            v2.get('N',''),o2,'YES' if o1!=o2 else 'NO'])

    # 2) eligibility audit (planned vs actual)
    with open(os.path.join(RUNS,'eligibility_audit.csv'),'w',newline='') as f:
        w=csv.writer(f); w.writerow(['SampleRunID','ModelID','ContextID','TimingID',
            'PlannedOrdinal','PlannedEventID','PlannedSeq','PlannedPC','PlannedTick',
            'PlannedOpClass','PlannedStatus','PlannedHeadSeq','PlannedEventType',
            'ActualEventID','ActualSeq','ActualPC','ActualTick','ActualOpClass',
            'Match','EligibilityNote'])
        for m in MODELS:
            for c in CTXS:
                pp=plan.get(m+'_'+c,{})
                tg=pp.get('targets') or []
                for tid,t in zip(TIMS,tg):
                    rid='DISP-%s-W5X3-%s-%s'%(m,c,tid)
                    rs=rows(rid)
                    ap=first(rs,FA)
                    dec=first(rs,{'IQ_ROUTE_DECISION','IQ_ADMIT_QUERY','LQ_FULL_DECISION'},int(t['Seq'])) if t else None
                    ok=False
                    if ap and t:
                        ok=(ap['Seq']==t['Seq'] and dec is not None and dec['EventID']==t['EventID'])
                    w.writerow([rid,m,c,tid,t['ordinal'],t['EventID'],t['Seq'],
                        t['PC'],t['Tick'],t['OpClass'],t['Status'],t['HeadSeq'],
                        t['EventType'],ap['EventID'] if ap else '',ap['Seq'] if ap else '',
                        ap['PC'] if ap else '',ap['Tick'] if ap else '',
                        ap['OpClass'] if ap else '','PASS' if ok else 'CHECK',
                        nv(dec)])

    # 3) physical register versions
    with open(os.path.join(RUNS,'physical_register_versions.csv'),'w',newline='') as f:
        w=csv.writer(f); w.writerow(['SampleRunID','ModelID','ContextID','TimingID',
            'EventID','ParentEventID','EventType','Seq','PC','ArchSrc','PhysSrc',
            'SrcGen','ArchDst','PhysDst','DstGen','ProducerSeq','Tick'])
        for m in MODELS:
            for c in CTXS:
                for tid in TIMS:
                    rid='DISP-%s-W5X3-%s-%s'%(m,c,tid)
                    for r in rows(rid):
                        if r['EventType'] in ('RENAME_DEST','RENAME_SRC','DEP_ESTABLISH','RENAME_OVERWRITE'):
                            w.writerow([rid,m,c,tid,r['EventID'],r['ParentEventID'],
                                r['EventType'],r['Seq'],r['PC'],r['ArchSrc'],
                                r['PhysSrc'],r['SrcGen'],r['ArchDst'],r['PhysDst'],
                                r['DstGen'],r['ProducerSeq'],r['Tick']])

    # 3b) C03 overwrite evidence: same arch reg redefined with new phys version
    with open(os.path.join(RUNS,'c03_overwrite_evidence.csv'),'w',newline='') as f:
        w=csv.writer(f); w.writerow(['SampleRunID','ModelID','ContextID','TimingID',
            'TargetSeq','TargetArch','TargetPhys','TargetGen','OverwriterSeq',
            'OverwriterPhys','OverwriterGen','ConsumerSeq','ConsumerPhys',
            'ConsumerReadValue','Note'])
        for m in MODELS:
            for c in CTXS:
                for tid in TIMS:
                    rid='DISP-%s-W5X3-%s-%s'%(m,c,tid)
                    rs=rows(rid)
                    for ow in evs(rs,{'RENAME_OVERWRITE'}):
                        arch=int(ow['ArchDst']); tseq=int(ow['ProducerSeq'])
                        tdest=None
                        for r in evs(rs,{'RENAME_DEST'},tseq):
                            if r['ArchDst']==str(arch): tdest=r; break
                        cons=[r for r in evs(rs,{'DEP_ESTABLISH'}) if r['ProducerSeq']==ow['Seq']]
                        if cons:
                            for d in cons:
                                ph=d['PhysSrc']; cr=hexval(nv(first(rs,{'ISSUE'},num(d['Seq']))),num(ph)) if ph else None
                                w.writerow([rid,m,c,tid,tseq,arch,
                                    tdest['PhysDst'] if tdest else '',
                                    tdest['DstGen'] if tdest else '',ow['Seq'],ow['PhysDst'],
                                    ow['DstGen'],d['Seq'],ph,'' if cr is None else hex(cr),
                                    'consumer reads overwriter phys version'])
                        else:
                            w.writerow([rid,m,c,tid,tseq,arch,
                                tdest['PhysDst'] if tdest else '',
                                tdest['DstGen'] if tdest else '',ow['Seq'],ow['PhysDst'],
                                ow['DstGen'],'','','','no consumer of overwritten version'])

    # 4) producer-consumer edges (actual dependency + read values)
    with open(os.path.join(RUNS,'producer_consumer_edges.csv'),'w',newline='') as f:
        w=csv.writer(f); w.writerow(['SampleRunID','ModelID','ContextID','TimingID',
            'TargetSeq','ProducerSeq','ConsumerSeq','ProducerIsTarget','ChainLevel',
            'ArchSrc','PhysSrc','SrcGen','ProducerWBValue','ConsumerReadValue',
            'ValueChanged','AffectedByFault'])
        for m in MODELS:
            for c in CTXS:
                for tid in TIMS:
                    rid='DISP-%s-W5X3-%s-%s'%(m,c,tid)
                    rs=rows(rid)
                    ap=first(rs,FA)
                    tgt=num(ap['Seq']) if ap else None
                    deps=evs(rs,{'DEP_ESTABLISH'})
                    adj={}
                    for d in deps:
                        ps=num(d['ProducerSeq']); cs=num(d['Seq'])
                        adj.setdefault(ps,[]).append(cs)
                    lvl={tgt:0} if tgt is not None else {}
                    q=[tgt] if tgt is not None else []
                    while q:
                        u=q.pop(0)
                        for v in adj.get(u,[]):
                            if v not in lvl: lvl[v]=lvl[u]+1; q.append(v)
                    for d in deps:
                        ps=num(d['ProducerSeq']); cs=num(d['Seq']); ph=num(d['PhysSrc'])
                        pw=wbval(rs,ps)
                        cr=hexval(nv(first(rs,{'ISSUE'},cs)),ph) if ph is not None else None
                        vc=1 if (pw is not None and cr is not None and pw!=cr) else 0
                        if ps not in lvl: continue
                        w.writerow([rid,m,c,tid,tgt,ps,cs,1 if ps==tgt else 0,
                            lvl.get(ps,''),d['ArchSrc'],ph,d['SrcGen'],
                            '' if pw is None else hex(pw),
                            '' if cr is None else hex(cr),vc,0])

    # 5) dispatch block / skid / retry per instruction
    with open(os.path.join(RUNS,'dispatch_block_skid_retry.csv'),'w',newline='') as f:
        w=csv.writer(f); w.writerow(['SampleRunID','ModelID','ContextID','TimingID',
            'Seq','PC','Tick','EventType','Status','Note'])
        for m in ('M002','M003'):
            for c in CTXS:
                for tid in TIMS:
                    rid='DISP-%s-W5X3-%s-%s'%(m,c,tid)
                    rs=rows(rid); ap=first(rs,FA); fs=num(ap['Seq']) if ap else None
                    if fs is None: continue
                    sel=evs(rs,set(RES)|{'DISPATCH_ADMISSION','IQ_INSERT','LQ_INSERT','SQUASH_CLEANUP','IQ_ADMIT_QUERY','LQ_FULL_DECISION'},fs)
                    sel.sort(key=lambda r:num(r['Tick']) or 0)
                    for r in sel:
                        w.writerow([rid,m,c,tid,r['Seq'],r['PC'],r['Tick'],
                            r['EventType'],r['Status'],r['Note']])

    # 6) execution / value trace
    with open(os.path.join(RUNS,'execution_value_trace.csv'),'w',newline='') as f:
        w=csv.writer(f); w.writerow(['SampleRunID','ModelID','ContextID','TimingID',
            'Seq','PC','EventType','Tick','IqIdx','FuIdx','Value','EffAddr','LqIdx',
            'Note'])
        for m in MODELS:
            for c in CTXS:
                for tid in TIMS:
                    rid='DISP-%s-W5X3-%s-%s'%(m,c,tid)
                    rs=rows(rid)
                    for r in evs(rs,{'ISSUE','EXECUTE','WRITEBACK','COMMIT'}):
                        w.writerow([rid,m,c,tid,r['Seq'],r['PC'],r['EventType'],
                            r['Tick'],r['IqIdx'],r['FuIdx'],r['Value'],r['EffAddr'],
                            r['LqIdx'],r['Note']])

    # 7) branch prediction / resolution
    rids=[r['SampleRunID'] for r in man]
    with open(os.path.join(RUNS,'branch_prediction_resolution.csv'),'w',newline='') as f:
        w=csv.writer(f); w.writerow(['SampleRunID','ModelID','ContextID','TimingID',
            'EventType','Seq','PC','Tick','PredTaken','PredTarget','ActualTaken',
            'ActualTarget','SquashSeq','Note'])
        for rid in rids:
            rs=rows(rid)
            for r in evs(rs,{'BRANCH_COMMIT','BRANCH_SQUASH'}):
                w.writerow([rid,r['Model'],r['Context'],r['Timing'],r['EventType'],
                    r['Seq'],r['PC'],r['Tick'],r['PredTaken'],r['PredTarg'],
                    r['ActualTaken'],r['ActualTarg'],r['SquashSeq'],r['Note']])

    # 8) squash cleanup
    with open(os.path.join(RUNS,'squash_cleanup.csv'),'w',newline='') as f:
        w=csv.writer(f); w.writerow(['SampleRunID','ModelID','ContextID','TimingID',
            'Seq','PC','EventType','Tick','ParentEventID','SquashSeq','Note'])
        for m in MODELS:
            for c in CTXS:
                for tid in TIMS:
                    rid='DISP-%s-W5X3-%s-%s'%(m,c,tid)
                    for r in evs(rows(rid),CTRL):
                        w.writerow([rid,m,c,tid,r['Seq'],r['PC'],r['EventType'],
                            r['Tick'],r['ParentEventID'],r['SquashSeq'],r['Note']])

    # 9) fault vs control timing
    with open(os.path.join(RUNS,'fault_control_timing_comparison.csv'),'w',newline='') as f:
        w=csv.writer(f); w.writerow(['ModelID','ContextID','TimingID','PlannedSeq',
            'FaultSeq','FaultDecision','CtrlDecision','FaultBlock','CtrlBlock',
            'FaultRetry','CtrlRetry','FaultIQInsert','CtrlIQInsert','FaultLQInsert',
            'CtrlLQInsert','FaultIssue','CtrlIssue','FaultExec','CtrlExec',
            'FaultWB','CtrlWB','FaultCommit','CtrlCommit','FaultRuntime','CtrlRuntime',
            'CommitDelta'])
        for m in MODELS:
            for c in CTXS:
                pp=plan.get(m+'_'+c,{}); tg=pp.get('targets') or []
                for tid,t in zip(TIMS,tg):
                    frid='DISP-%s-W5X3-%s-%s'%(m,c,tid)
                    crid='CTRL-DISP-%s-%s'%(m,c)
                    fr=rows(frid); cr=rows(crid)
                    ap=first(fr,FA); fs=num(ap['Seq']) if ap else num(t['Seq'])
                    seq=num(t['Seq'])
                    def T(rs,s,types):
                        return tk(first(rs,types,s))
                    fd=T(fr,fs,DEC); cd=T(cr,seq,DEC)
                    fb=T(fr,fs,{'DISPATCH_BLOCK'}); cb=T(cr,seq,{'DISPATCH_BLOCK'})
                    frt=T(fr,fs,{'DISPATCH_RETRY','ADMISSION_REQUERY','IQ_ADMIT_QUERY_RETRY'})
                    crt=T(cr,seq,{'DISPATCH_RETRY','ADMISSION_REQUERY','IQ_ADMIT_QUERY_RETRY'})
                    fiq=T(fr,fs,{'IQ_INSERT'}); ciq=T(cr,seq,{'IQ_INSERT'})
                    flq=T(fr,fs,{'LQ_INSERT'}); clq=T(cr,seq,{'LQ_INSERT'})
                    fis=T(fr,fs,{'ISSUE'}); cis=T(cr,seq,{'ISSUE'})
                    fex=T(fr,fs,{'EXECUTE'}); cex=T(cr,seq,{'EXECUTE'})
                    fwb=T(fr,fs,{'WRITEBACK'}); cwb=T(cr,seq,{'WRITEBACK'})
                    fcm=T(fr,fs,{'COMMIT'}); ccm=T(cr,seq,{'COMMIT'})
                    fre=tk(first(fr,{'RUN_END'})); cre=tk(first(cr,{'RUN_END'}))
                    delta=(fcm-ccm) if (fcm>=0 and ccm>=0) else ''
                    w.writerow([m,c,tid,seq,fs,fd,cd,fb,cb,frt,crt,fiq,ciq,flq,clq,
                        fis,cis,fex,cex,fwb,cwb,fcm,ccm,fre,cre,delta])

    # 10) integrity v2
    integ=[]
    for m in MODELS:
        for c in CTXS:
            for tid in TIMS:
                rid='DISP-%s-W5X3-%s-%s'%(m,c,tid)
                rs=rows(rid); ap=first(rs,FA)
                if not ap:
                    integ.append([rid,'FAIL','no_fault_applied']); continue
                fs=num(ap['Seq'])
                iq=[r for r in evs(rs,{'IQ_INSERT'},fs)]
                lq=[r for r in evs(rs,{'LQ_INSERT'},fs)]
                blk=first(rs,{'DISPATCH_BLOCK'},fs)
                sqc=first(rs,{'SQUASHED','SQUASH_CLEANUP'},fs)
                cm=first(rs,{'COMMIT'},fs)
                issue=first(rs,{'ISSUE'},fs)
                retry=first(rs,{'DISPATCH_RETRY','IQ_ADMIT_QUERY_RETRY','ADMISSION_REQUERY'},fs)
                # global duplicate insert markers
                gcnt={}
                for r in rs:
                    if r['EventType']=='IQ_INSERT_ALL':
                        k=num(r['Seq']); gcnt[k]=gcnt.get(k,0)+1
                gdup=[k for k,v in gcnt.items() if v>1]
                lcnt={}
                for r in rs:
                    if r['EventType']=='LQ_INSERT_ALL':
                        k=num(r['Seq']); lcnt[k]=lcnt.get(k,0)+1
                ldup=[k for k,v in lcnt.items() if v>1]
                ok=True; why=[]
                if len(iq)>1: ok=False; why.append('iq_ins_gt1=%d'%len(iq))
                if len(lq)>1: ok=False; why.append('lq_ins_gt1=%d'%len(lq))
                if gdup: ok=False; why.append('global_iq_dup=%s'%gdup)
                if ldup: ok=False; why.append('global_lq_dup=%s'%ldup)
                path='neither'
                if sqc and not cm: path='squashed'
                elif cm: path='committed'
                if path=='neither': ok=False; why.append('no_commit_and_no_squash')
                if path=='committed':
                    if m in ('M002','M003') and not blk: ok=False; why.append('no_block')
                    if m in ('M002','M003') and blk and iq and num(iq[0]['Tick'])<=num(blk['Tick']): ok=False; why.append('insert_before_block')
                    if m=='M002' and blk and lq and num(lq[0]['Tick'])<=num(blk['Tick']): ok=False; why.append('lq_insert_before_block')
                    if m in ('M002','M003') and not retry: ok=False; why.append('no_retry')
                    if m=='M002' and len(lq)!=1: ok=False; why.append('lq_ins=%d'%len(lq))
                    if len(iq)!=1: ok=False; why.append('iq_ins=%d'%len(iq))
                    if m=='M001' and issue and issue['IqIdx']!='1': ok=False; why.append('issue_iq!=1')
                    if m=='M001' and not cm: ok=False; why.append('no_commit')
                if path=='squashed':
                    why.append('squash_cleanup_present;commit_not_required')
                integ.append([rid,'PASS' if ok else 'FAIL',
                    'fault_seq=%s;iq_ins=%d;lq_ins=%d;block=%s;retry=%s;commit=%s;'
                    'squash=%s;path=%s;%s'%(fs,len(iq),len(lq),tk(blk),tk(retry),
                    tk(cm),tk(sqc),path,';'.join(why) if why else 'all_gates_ok')])
    with open(os.path.join(RUNS,'integrity_check.csv'),'w',newline='') as f:
        w=csv.writer(f); w.writerow(['SampleRunID','Status','Evidence']); w.writerows(integ)

    # 11) terminal classification
    term=[]
    for m in MODELS:
        for c in CTXS:
            pp=plan.get(m+'_'+c,{}); tg=pp.get('targets') or []
            for tid,t in zip(TIMS,tg):
                rid='DISP-%s-W5X3-%s-%s'%(m,c,tid)
                rs=rows(rid); ap=first(rs,FA)
                if not ap:
                    term.append([rid,m,c,tid,'INJECTION_NOT_ACTIVATED','no applied']); continue
                fs=num(ap['Seq'])
                iq=first(rs,{'IQ_INSERT'},fs); cm=first(rs,{'COMMIT'},fs)
                sq=first(rs,{'SQUASHED','SQUASH_CLEANUP'},fs)
                issue=first(rs,{'ISSUE'},fs)
                res=None
                p=os.path.join(RUNS,'samples',rid,'stdout.txt')
                if os.path.exists(p):
                    for line in open(p,errors='replace'):
                        if 'RESULT=' in line: res=line.strip(); break
                orc=oracle.get((m,c),'')
                if res is not None and res!=orc:
                    st='SDC'
                elif m=='M001':
                    if iq and issue and issue['IqIdx']=='1' and cm: st='ROUTE_ONLY'
                    elif sq and not cm: st='SQUASHED'
                    else: st='TRACE_INCOMPLETE'
                else:
                    if sq and not cm: st='SQUASHED'
                    elif iq and cm: st='ADMISSION_DELAY_ONLY'
                    else: st='TRACE_INCOMPLETE'
                term.append([rid,m,c,tid,st,'seq=%s;iq_ins=%s;commit=%s;squash=%s;result=%s;oracle=%s'%(
                    fs,bool(iq),tk(cm),tk(sq),res,orc)])
    with open(os.path.join(RUNS,'terminal_classification.csv'),'w',newline='') as f:
        w=csv.writer(f); w.writerow(['SampleRunID','ModelID','ContextID','TimingID',
            'TerminalState','Evidence']); w.writerows(term)

    # 12) event ledger (fault runs, all columns)
    cols=['SampleRunID','ModelID','ContextID','TimingID','EventID','ParentEventID',
          'EdgeKind','EventType','Tick','Tid','Seq','PC','Disasm','OpClass','IqIdx',
          'FuIdx','IQ0Free','IQ1Free','AltIq','Raw','Eff','Applied','ArchSrc',
          'PhysSrc','SrcGen','ArchDst','PhysDst','DstGen','ProducerSeq','Value',
          'EffAddr','LqIdx','PredTaken','PredTarg','ActualTaken','ActualTarg',
          'Status','HeadSeq','SquashSeq','Note']
    with open(os.path.join(RUNS,'event_ledger.csv'),'w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=cols); w.writeheader()
        for m in MODELS:
            for c in CTXS:
                for tid in TIMS:
                    rid='DISP-%s-W5X3-%s-%s'%(m,c,tid)
                    for r in rows(rid):
                        r['SampleRunID']=rid; r['ModelID']=m; r['ContextID']=c
                        r['TimingID']=tid; w.writerow({k:r.get(k,'') for k in cols})

    # 13) causal graph with typed edges
    graph={}
    for m in MODELS:
        for c in CTXS:
            for tid in TIMS:
                rid='DISP-%s-W5X3-%s-%s'%(m,c,tid)
                rs=rows(rid)
                nodes={}
                for r in rs:
                    nodes[r['EventID']]={'type':r['EventType'],'tick':r['Tick'],
                                         'seq':r['Seq'],'kind':r['EdgeKind']}
                edges=[]
                for r in rs:
                    p=r['ParentEventID']
                    if p and p!='0' and p in nodes:
                        kind=r['EdgeKind'] or 'PROC'
                        if r['EventType']=='DEP_ESTABLISH': kind='DATA'
                        elif r['EventType'] in CTRL: kind='CTRL'
                        elif r['EventType'] in RES: kind='RES'
                        elif r['EventType'] in PROC: kind='PROC'
                        edges.append({'from':p,'to':r['EventID'],'kind':kind})
                graph[rid]={'nodes':nodes,'edges':edges}
    with open(os.path.join(RUNS,'causal_graph.json'),'w') as f:
        json.dump(graph,f,indent=1)

    # summary
    tc={}
    for r in term: tc[r[4]]=tc.get(r[4],0)+1
    ip=sum(1 for r in integ if r[1]=='PASS')
    json.dump({'terminals':tc,'integrity_pass':ip,'integrity_total':len(integ)},
              open(os.path.join(RUNS,'summary.json'),'w'),indent=1)
    print(json.dumps({'terminals':tc,'integrity_pass':ip,'total':len(integ)},indent=1))

if __name__=='__main__': main()
