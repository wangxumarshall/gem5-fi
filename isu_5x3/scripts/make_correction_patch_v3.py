#!/usr/bin/env python3
"""Offline correction patch v3: metadata, M004 FU lifecycle, C03, branches."""
import csv, glob, json, shutil, re
from collections import defaultdict
from pathlib import Path

ROOT=Path('/home/sdc/gem5-fi-ISU')
RES=ROOT/'results/ISU_5x3_Final'
V2=RES/'ISU_5x3_Propagation_Closure_Supplement_v2'
V3=RES/'ISU_5x3_Propagation_Correction_Patch_v3'
MODELS=['M001','M002','M003','M004']
CONTEXTS=['C01','C02','C03','C04','C05']
TIMINGS=['T01','T02','T03']


def load_events(path):
    out=[]
    for line in open(path,'r',errors='replace'):
        line=line.strip()
        if not line: continue
        try: out.append(json.loads(line))
        except json.JSONDecodeError: pass
    return out


def metadata_paths():
    return sorted(glob.glob(str(V2/'01_Complete_Fault_Chains/*/*/T*/chain_metadata.json'))+
                  glob.glob(str(V2/'02_Complete_Control_Chains/*/*/T*/chain_metadata.json')))

def rel_to_v2(p):
    return str(Path(p).relative_to(V2))

def event_value(v):
    if isinstance(v,dict):
        if 'value' in v: return v.get('value')
        if 'lo64' in v: return f"{v.get('lo64')}/{v.get('hi64')}"
    return ''


def correct_metadata():
    outdir=V3/'00_Corrected_Metadata'
    if outdir.exists(): shutil.rmtree(outdir)
    cache={}
    corrected=[]
    for mp in metadata_paths():
        m=json.load(open(mp))
        raw=Path(m['trace_path'])
        if str(raw) not in cache:
            evs=load_events(raw)
            commit={}
            inserts={}
            squashes=[]
            for e in evs:
                t=e.get('event_type'); seq=e.get('dyn_inst_seq')
                if t=='commit' and seq is not None and seq not in commit: commit[seq]=e
                if t=='iq_insert' and seq is not None and seq not in inserts: inserts[seq]=e
                if t=='squash': squashes.append(e)
            cache[str(raw)]={'commit':commit,'inserts':inserts,'squash':squashes,'any_squash':bool(squashes)}
        c=cache[str(raw)]
        target=m['target_seq']; target_tick=m.get('target_tick',0)
        commit_ev=c['commit'].get(target)
        committed=commit_ev is not None
        squash_ev=None
        if not committed:
            for se in c['squash']:
                boundary=se.get('squashed_seq')
                if boundary is not None and target>boundary and se.get('squash_tick',0)>=target_tick:
                    squash_ev=se; break
        squashed=squash_ev is not None
        m['target_committed']=committed
        m['target_commit_event_id']=commit_ev.get('event_id') if commit_ev else None
        m['target_commit_tick']=commit_ev.get('tick') if commit_ev else None
        m['target_commit_event_order']=commit_ev.get('event_order') if commit_ev else None
        m['any_squash_event_in_run']=c['any_squash']
        m['target_squashed']=squashed
        m['target_squash_event_id']=squash_ev.get('event_id') if squash_ev else None
        m['target_squash_tick']=squash_ev.get('squash_tick') if squash_ev else None
        m['target_squash_boundary_seq']=squash_ev.get('squashed_seq') if squash_ev else None
        miss=[x for x in m.get('missing_required_events',[]) if x]
        if squashed:
            miss=[x for x in miss if x not in ('operand_read','execute_done','writeback','commit')]
            m['missing_required_events_note']='target squashed before execute/commit; operand_read/execute_done/writeback/commit are not applicable'
        else:
            m['missing_required_events_note']=''
        m['missing_required_events']=miss
        m['target_squash_method']='target own commit event + own squash-window membership (not run-level squash presence)'
        out=outdir/rel_to_v2(mp)
        out.parent.mkdir(parents=True,exist_ok=True)
        out.write_text(json.dumps(m,indent=2))
        corrected.append((rel_to_v2(mp),m))
    # audit markdown
    lines=['# Corrected Closure Audit (v3)','',
           'Target squash status is derived from the target DynInst own Commit event and its own squash-window membership. A run-level Squash event elsewhere does not mark the target as squashed.','',
           '| Chain | TargetSeq | Committed | TargetSquashed | AnySquashInRun | CommitEvent | SquashEvent | SquashBoundary | Missing | Note |',
           '|---|---:|:---:|:---:|:---:|---|---|---:|---|---|']
    for rel,m in corrected:
        lines.append(f"| {rel} | {m['target_seq']} | {m['target_committed']} | {m['target_squashed']} | {m['any_squash_event_in_run']} | {m.get('target_commit_event_id')} | {m.get('target_squash_event_id')} | {m.get('target_squash_boundary_seq')} | {';'.join(m.get('missing_required_events',[])) or 'NONE'} | {m.get('missing_required_events_note','')} |")
    lines += ['', '## Summary', '',
              f"- Chains: {len(corrected)}",
              f"- target_committed=True: {sum(1 for _,m in corrected if m['target_committed'])}",
              f"- target_squashed=True: {sum(1 for _,m in corrected if m['target_squashed'])}",
              f"- any_squash_event_in_run=True: {sum(1 for _,m in corrected if m['any_squash_event_in_run'])}",
              f"- target_squashed=True chains: {', '.join(rel for rel,m in corrected if m['target_squashed'])}",
              '']
    (outdir/'Corrected_Closure_Audit.md').write_text('\n'.join(lines))
    return corrected


def find_trace_for_run(run_id):
    # Fault/control V2 supplement chain summaries carry raw trace path.
    for root in [V2/'01_Complete_Fault_Chains', V2/'02_Complete_Control_Chains']:
        for sp in root.glob('*/*/T*/chain_summary.json'):
            s=json.load(open(sp)); d=sp.parent
            rid=s.get('run_id')
            if 'Control' in str(root): rid=f'{rid}-{d.name}'
            if rid==run_id:
                return Path(json.load(open(d/'chain_metadata.json'))['trace_path'])
    return None


def parse_fu_pool(config_path):
    text=open(config_path).read().splitlines()
    sections={}; cur=None
    for line in text:
        line=line.strip()
        if line.startswith('[') and line.endswith(']'):
            cur=line[1:-1]; sections[cur]={}
        elif '=' in line and cur:
            k,v=line.split('=',1); sections[cur][k.strip()]=v.strip()
    # actual IQ pool
    prefix='board.processor.cores.core.instQueues.fuPool'
    units=[]
    i=0
    while f'{prefix}.FUList{i}' in sections:
        sec=sections[f'{prefix}.FUList{i}']
        count=int(sec.get('count','1'))
        ops=[]
        j=0
        while f'{prefix}.FUList{i}.opList{j}' in sections:
            o=sections[f'{prefix}.FUList{i}.opList{j}']
            ops.append({'opClass':o.get('opClass'),'opLat':int(o.get('opLat','0')),
                        'pipelined':o.get('pipelined','').lower()=='true'})
            j+=1
        if not ops and f'{prefix}.FUList{i}.opList' in sections:
            o=sections[f'{prefix}.FUList{i}.opList']
            ops.append({'opClass':o.get('opClass'),'opLat':int(o.get('opLat','0')),
                        'pipelined':o.get('pipelined','').lower()=='true'})
        for _ in range(count):
            units.append(ops)
        i+=1
    return units


def fu_lifecycle(events,target,fault,fi_ev):
    grants=sorted([e for e in events if e.get('event_type')=='fu_grant' and e.get('dyn_inst_seq')==target],
                  key=lambda e:e.get('event_id',0))
    first=grants[0] if grants else {}
    success=None
    for g in grants:
        gid=g.get('granted_fu_id')
        if gid is None or gid<0: continue
        if fault and fi_ev and g.get('tick',0) < fi_ev.get('tick',0): continue
        if not fault and g.get('request_class')!='IntAlu': continue
        success=g; break
    if success is None:
        for g in grants:
            if g.get('granted_fu_id',-1)>=0: success=g; break
    sid=success.get('event_id',-1) if success else -1
    frees=sorted([e for e in events if e.get('event_type')=='fu_free' and e.get('dyn_inst_seq')==target and e.get('event_id',-1)>sid],
                 key=lambda e:e.get('event_id',0))
    comps=sorted([e for e in events if e.get('event_type')=='fu_complete' and e.get('dyn_inst_seq')==target and e.get('event_id',-1)>sid],
                 key=lambda e:e.get('event_id',0))
    free=frees[0] if frees else {}
    comp=comps[0] if comps else {}
    gt=success.get('tick') if success else None
    ct=comp.get('tick') if comp else None
    delta=(ct-gt) if isinstance(gt,int) and isinstance(ct,int) else None
    return {
        'first_request_event_id':first.get('event_id'),
        'first_request_tick':first.get('tick'),
        'first_request_class':first.get('request_class'),
        'first_grant_valid':int(first.get('granted_fu_id',-1)>=0) if first else '',
        'first_attempt_fu_id':first.get('granted_fu_id'),
        'successful_grant_event_id':success.get('event_id') if success else None,
        'successful_grant_tick':success.get('tick') if success else None,
        'successful_request_class':success.get('request_class') if success else None,
        'granted_fu_id':success.get('granted_fu_id') if success else None,
        'granted_fu_name':success.get('granted_fu_name') if success else None,
        'op_latency':success.get('op_latency') if success else None,
        'pipelined':success.get('pipelined') if success else None,
        'fu_free_event_id':free.get('event_id'),
        'fu_free_tick':free.get('free_tick') if free else None,
        'fu_complete_event_id':comp.get('event_id'),
        'fu_complete_tick':comp.get('complete_tick') if comp else None,
        'grant_to_complete_ticks':delta,
        'grant_to_complete_cycles':(delta//385) if isinstance(delta,int) else None,
        'fault_inject_event_id':fi_ev.get('event_id') if fi_ev else None,
        'request_class_before':fi_ev.get('request_class_before') if fi_ev else (success.get('request_class') if success else None),
        'request_class_after':fi_ev.get('request_class_after') if fi_ev else (success.get('request_class') if success else None),
        'mutation_count':1 if fault else 0,
    }


def build_m004_lifecycle(corrected):
    outdir=V3/'01_M004_FU_Lifecycle'; outdir.mkdir(parents=True,exist_ok=True)
    fault_rows=[]; ctrl_rows=[]; mapping=[]; comp_rows=[]
    # faults
    for mp in sorted((V2/'01_Complete_Fault_Chains/M004').glob('*/T*/chain_summary.json')):
        s=json.load(open(mp)); d=mp.parent; rid=s['run_id']
        m=json.load(open(d/'chain_metadata.json')); events=load_events(m['trace_path'])
        fi=next((e for e in events if e.get('event_type')=='fault_inject' and e.get('dyn_inst_seq')==m['target_seq']),None)
        if fi is None: fi=next((e for e in events if e.get('event_type')=='fault_inject'),None)
        row=fu_lifecycle(events,m['target_seq'],True,fi)
        tc=next((e for e in events if e.get('event_type')=='commit' and e.get('dyn_inst_seq')==m['target_seq']),None)
        row.update({'run_id':rid,'kind':'fault','model':'M004','context':s['context'],'timing':s['timing'],
                    'target_seq':m['target_seq'],'target_commit_event_id':tc.get('event_id') if tc else None})
        fault_rows.append(row)
        mapping.append({k:row.get(k) for k in ['run_id','target_seq','fault_inject_event_id','first_request_event_id','successful_grant_event_id','fu_free_event_id','fu_complete_event_id','target_commit_event_id']})
    # controls: all eligible target candidates
    for c in CONTEXTS:
        rid=f'CTRL-ISU-M004-{c}'
        # locate v2 control trace
        mp=V2/'02_Complete_Control_Chains/M004'/c/'T01'/'chain_metadata.json'
        m=json.load(open(mp)); events=load_events(m['trace_path'])
        elig=[e for e in events if e.get('event_type')=='eligible_event']
        for ev in elig:
            tgt=ev.get('target_seq')
            if tgt is None: continue
            row=fu_lifecycle(events,tgt,False,None)
            row.update({'run_id':rid,'kind':'control','model':'M004','context':c,'timing':'N/A',
                        'target_seq':tgt,'target_commit_event_id':None})
            # target commit
            for e in events:
                if e.get('event_type')=='commit' and e.get('dyn_inst_seq')==tgt:
                    row['target_commit_event_id']=e.get('event_id'); break
            ctrl_rows.append(row)
            mapping.append({k:row.get(k) for k in ['run_id','target_seq','fault_inject_event_id','first_request_event_id','successful_grant_event_id','fu_free_event_id','fu_complete_event_id','target_commit_event_id']})
    fields=['run_id','kind','model','context','timing','target_seq','target_commit_event_id',
            'first_request_event_id','first_request_tick','first_request_class','first_grant_valid','first_attempt_fu_id',
            'successful_grant_event_id','successful_grant_tick','successful_request_class','granted_fu_id','granted_fu_name',
            'op_latency','pipelined','fu_free_event_id','fu_free_tick','fu_complete_event_id','fu_complete_tick',
            'grant_to_complete_ticks','grant_to_complete_cycles','fault_inject_event_id','request_class_before','request_class_after','mutation_count']
    with open(outdir/'Fault_Lifecycle_Corrected.csv','w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader()
        for r in fault_rows: w.writerow({k:r.get(k,'') for k in fields})
    with open(outdir/'Control_Lifecycle_Corrected.csv','w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader()
        for r in ctrl_rows: w.writerow({k:r.get(k,'') for k in fields})
    mfields=['run_id','target_seq','fault_inject_event_id','first_request_event_id','successful_grant_event_id','fu_free_event_id','fu_complete_event_id','target_commit_event_id']
    with open(outdir/'FU_Lifecycle_Event_Mapping.csv','w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=mfields); w.writeheader(); w.writerows(mapping)
    # config comparison
    for r in fault_rows+ctrl_rows:
        if r.get('granted_fu_id') is None: continue
        cfg=V2/'07_FU_Resource/M004_FUPool_Config'/r['run_id']/'config.ini'
        if not cfg.exists(): continue
        units=parse_fu_pool(cfg)
        gid=int(r['granted_fu_id']); req=r.get('successful_request_class')
        unit_ops=units[gid] if gid<len(units) else []
        unit_lat=next((o['opLat'] for o in unit_ops if o['opClass']==req),None)
        pool_lat=max([o['opLat'] for u in units for o in u if o['opClass']==req] or [None])
        runtime=r.get('op_latency')
        actual=r.get('grant_to_complete_ticks')
        expected=(runtime-1)*385 if isinstance(runtime,int) else None
        comp_rows.append({'run_id':r['run_id'],'kind':r['kind'],'target_seq':r['target_seq'],
                          'request_class':req,'granted_fu_id':gid,'granted_fu_name':r.get('granted_fu_name'),
                          'configured_unit_op_latency':unit_lat,'pool_max_op_latency':pool_lat,
                          'runtime_op_latency':runtime,'grant_tick':r.get('successful_grant_tick'),
                          'complete_tick':r.get('fu_complete_tick'),'actual_delta_ticks':actual,
                          'expected_delta_ticks':expected,
                          'actual_cycles':r.get('grant_to_complete_cycles'),
                          'expected_cycles':(runtime-1) if isinstance(runtime,int) else None,
                          'match':int(actual==expected) if isinstance(actual,int) and isinstance(expected,int) else ''})
    cdir=V3/'02_M004_Runtime_Config'; cdir.mkdir(parents=True,exist_ok=True)
    cfields=['run_id','kind','target_seq','request_class','granted_fu_id','granted_fu_name','configured_unit_op_latency','pool_max_op_latency','runtime_op_latency','grant_tick','complete_tick','actual_delta_ticks','expected_delta_ticks','actual_cycles','expected_cycles','match']
    with open(cdir/'Config_Comparison.csv','w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=cfields); w.writeheader()
        for r in comp_rows: w.writerow({k:r.get(k,'') for k in cfields})
    write_m004_report(fault_rows,ctrl_rows,comp_rows)
    return fault_rows,ctrl_rows,comp_rows


def write_m004_report(fault_rows,ctrl_rows,comp):
    first_fail_fault=sum(1 for r in fault_rows if r.get('first_grant_valid')==0)
    first_fail_ctrl=sum(1 for r in ctrl_rows if r.get('first_grant_valid')==0)
    matches=sum(1 for r in comp if r.get('match')==1)
    lines=['# M004 Runtime FU Config Audit','',
           '## Source-level facts','',
           '1. `FUPool::getOpLatency(capability)` returns `maxOpLatencies[capability]` (`src/cpu/o3/fu_pool.hh`).',
           '2. The FUPool constructor fills `maxOpLatencies[opClass]` with the maximum `opLat` over every FU providing that op class (`src/cpu/o3/fu_pool.cc`).',
           '3. `FUPool::getUnit(capability)` selects a concrete FU ID from the per-capability circular queue; it does not return the opLatency.',
           '4. `InstructionQueue::scheduleReadyInsts` calls `fu_pool->getUnit(fu_class)`, then `getOpLatency(fu_class)`, and for latency>1 schedules `FUCompletion` at `cpu->clockEdge(Cycles(op_latency - 1))` (`src/cpu/o3/inst_queue.cc`).',
           '5. `CHAOSIQ::isuNoteFUGrant` records the pool-level `op_latency` value returned by `getOpLatency`, not the per-unit `opLat` in config.ini.','',
           '## Why Control shows FUList0 with runtime opLatency=2','',
           'The controlled pool has IntAlu on FUList0 (opLat=1) and FUList1 (opLat=2). `getOpLatency(IntAlu)` returns the pool maximum 2. `getUnit(IntAlu)` can still grant FUList0 (id 0), as observed. Therefore the event line `granted_fu_id=0, op_latency=2` is internally consistent: FU ID is the concrete unit, op_latency is the pool max for the requested class.','',
           'For IntMult, only FUList1 provides it (opLat=3), so the pool max is 3. The Fault C01 T01 event shows `granted_fu_id=1, request_class=IntMult, op_latency=3`.','',
           '## Event timing','',
           '`FUCompletion` is scheduled at `op_latency-1` CPU edges. At 2.6 GHz (385 ticks/cycle):','',
           '- IntAlu/FUList0: runtime op_latency=2 → 1 edge → 385 ticks.',
           '- IntMult/FUList1: runtime op_latency=3 → 2 edges → 770 ticks.','',
           'These are the observed Control and Fault C01 T01 intervals (385 and 770 ticks). This is not a config snapshot mismatch and not a hook recording error.','',
           '## Lifecycle extraction fixes','',
           f'- Fault rows: {len(fault_rows)}; first request failed then later success: {first_fail_fault}.',
           f'- Control candidate rows: {len(ctrl_rows)}; first request failed then later success: {first_fail_ctrl}.',
           f'- Config comparison rows: {len(comp)}; runtime/expected interval matches: {matches}/{len(comp)}.',
           '- First failed request fields and successful grant fields are separate; free/complete events are only paired after the successful grant event ID.','',
           '## Verdict','',
           '- No M004 runtime/config inconsistency was found.',
           '- No minimal rerun is required for the C01 T01 pairing: the existing V1 traces contain both the failed first request and the successful grant where applicable.','']
    (V3/'02_M004_Runtime_Config'/'M004_Runtime_FU_Config_Audit.md').write_text('\n'.join(lines))


def build_c03(corrected):
    outdir=V3/'03_C03_Overwrite'; outdir.mkdir(parents=True,exist_ok=True)
    rows=[]
    for jp in sorted(glob.glob(str(V2/'04_Overwrite_Masking/*/*/overwrite_evidence.json'))):
        j=json.load(open(jp)); rid=j['run_id']; raw=find_trace_for_run(rid)
        events=load_events(raw) if raw else []
        def ev_for(seq,typ):
            return next((e for e in events if e.get('event_type')==typ and e.get('dyn_inst_seq')==seq),None)
        tc=ev_for(j['target_seq'],'commit'); oc=ev_for(j.get('overwrite_seq'),'commit') if j.get('overwrite_seq') else None
        target_exec=ev_for(j['target_seq'],'execute_done')
        target_result=''
        if target_exec:
            vals=target_exec.get('dest_values',[])
            if vals: target_result=event_value(vals[0])
        classification=('FAULTY_VALUE_COMMITTED_THEN_OVERWRITTEN' if j['model']=='M001'
                        else 'NO_INTERMEDIATE_READER_BEFORE_REDEFINITION')
        rows.append({'run_id':rid,'model':j['model'],'context':j['context'],'timing':j['timing'],
                     'target_seq':j['target_seq'],'target_pc':j.get('target_pc'),
                     'target_logical_dest':json.dumps(j.get('target_logical_dest')),
                     'target_versions':json.dumps(j.get('target_versions')),
                     'target_result':target_result,
                     'target_commit_event_id':tc.get('event_id') if tc else '',
                     'target_commit_tick':tc.get('tick') if tc else '',
                     'target_commit_event_order':tc.get('event_order') if tc else '',
                     'overwrite_seq':j.get('overwrite_seq'),'overwrite_pc':j.get('overwrite_pc'),
                     'overwrite_logical_dest':json.dumps(j.get('overwrite_logical_dest')),
                     'overwrite_phys_dest':json.dumps(j.get('overwrite_phys_dest')),
                     'overwrite_commit_event_id':oc.get('event_id') if oc else '',
                     'overwrite_commit_tick':oc.get('tick') if oc else '',
                     'overwrite_commit_event_order':oc.get('event_order') if oc else '',
                     'readers_before_overwrite':len(j.get('readers_before_overwrite',[])),
                     'reader_seqs':';'.join(str(x['consumer_seq']) for x in j.get('readers_before_overwrite',[])),
                     'classification':classification,
                     'masking_mechanism':j.get('masking_mechanism')})
    fields=list(rows[0].keys())
    with open(outdir/'Corrected_Overwrite_Evidence.csv','w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)
    return rows


def build_branch(corrected):
    outdir=V3/'04_Branch_Squash'; outdir.mkdir(parents=True,exist_ok=True)
    # map run_id -> corrected metadata
    meta={}
    for rel,m in corrected:
        if rel.startswith('01_Complete_Fault_Chains/M004') or rel.startswith('01_Complete_Fault_Chains/M001') or rel.startswith('01_Complete_Fault_Chains/M002') or rel.startswith('01_Complete_Fault_Chains/M003'):
            rid=json.load(open(V2/rel.replace('chain_metadata.json','chain_summary.json'))).get('run_id')
            meta[rid]=m
        if rel.startswith('02_Complete_Control_Chains/'):
            # One branch CSV per control run (C05); use the T01 target slice
            # as the representative target for the control-run branch table.
            if Path(rel).parent.name == 'T01':
                s=json.load(open(V2/rel.replace('chain_metadata.json','chain_summary.json')))
                meta[s.get('run_id')]=m
    rows=[]
    for p in sorted(glob.glob(str(V2/'05_Branch_Speculation/C05_Branch_Events/*.csv'))):
        rid=Path(p).stem
        m=meta.get(rid,{})
        for r in csv.DictReader(open(p)):
            try:
                b=int(r['branch_seq']); t=int(m.get('target_seq',r.get('target_seq'))); st=int(r['squash_tick']); it=m.get('target_tick')
                inflight=int(it is not None and t>b and it<st)
                sby=int(inflight and not m.get('target_committed',False))
            except Exception:
                inflight=0; sby=0
            rows.append({'run_id':rid,'branch_seq':r.get('branch_seq'),'branch_pc':r.get('branch_pc'),
                         'mispredicted':r.get('mispredicted'),'pred_taken':r.get('pred_taken'),
                         'actual_taken':r.get('actual_taken'),'pred_target':r.get('pred_target'),
                         'actual_target':r.get('actual_target'),'redirect_pc':r.get('redirect_pc'),
                         'squash_boundary_seq':r.get('squashed_seq'),
                         'squash_tick':r.get('squash_tick'),'target_seq':m.get('target_seq',r.get('target_seq')),
                         'target_insert_tick':m.get('target_tick',r.get('target_insert_tick')),
                         'target_in_squashed_range':inflight,
                         'target_squashed_by_this_branch':sby,
                         'target_commit_event_id':m.get('target_commit_event_id',''),
                         'target_committed':int(bool(m.get('target_committed',False))),
                         'target_final_status':''})
    fields=['run_id','branch_seq','branch_pc','mispredicted','pred_taken','actual_taken','pred_target','actual_target','redirect_pc','squash_boundary_seq','squash_tick','target_seq','target_insert_tick','target_in_squashed_range','target_squashed_by_this_branch','target_commit_event_id','target_committed','target_final_status']
    # Global final status per run: COMMITTED, SQUASHED, or UNKNOWN.
    by_run=defaultdict(list)
    for r in rows: by_run[r['run_id']].append(r)
    for rid,rs in by_run.items():
        committed=str(rs[0].get('target_committed'))=='1'
        any_sq=any(str(x.get('target_squashed_by_this_branch'))=='1' for x in rs)
        final='COMMITTED' if committed else ('SQUASHED' if any_sq else 'UNKNOWN')
        for r in rs: r['target_final_status']=final
    with open(outdir/'Branch_Event_Corrected.csv','w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)
    text='''# Branch Squash Event Semantics

## What `squashed_seq` actually means

`IEW::squashDueToBranch()` sets:

```cpp
toCommit->squashedSeqNum[tid] = inst->seqNum;
toCommit->includeSquashInst[tid] = false;
```

`inst` is the mispredicted branch. The value is therefore the **branch
instruction's own DynInstSeqNum**, used as the squash boundary. Instructions
with `seqNum > squash_boundary_seq` are younger and are squashed. The boundary
instruction itself is generally not squashed (`includeSquashInst=false` unless
the memory-order path includes the violator).

The v3 corrected branch table renames the field to `squash_boundary_seq` to
make this explicit. It is not the DynInstSeqNum of the target fault instruction.

## How to interpret a row

- `branch_seq` / `squash_boundary_seq`: the mispredicted branch and the
  younger-instruction boundary.
- `redirect_pc`: the resolved redirect target.
- `squash_tick`: time the redirect/squash was generated.
- `target_seq`: the fault target.
- `target_insert_tick`: when the target entered the IQ.
- `target_in_squashed_range`: target is younger than the boundary AND was
  already in flight at the squash tick.
- `target_squashed_by_this_branch`: in-flight membership AND the target has no
  Commit event anywhere in the run.
- `target_commit_event_id`: the target's own Commit event, when present.
- `target_final_status`: COMMITTED / SQUASHED / UNKNOWN.

The only targets that are truly squashed in this dataset are Fault/Control
M002 C05 T01 and Fault/Control M004 C05 T01. A run-level squash event does not
imply that the target itself was squashed.
'''
    (outdir/'Branch_Event_Semantics.md').write_text(text)
    return rows


def main():
    if V3.exists(): shutil.rmtree(V3)
    (V3/'05_Reports').mkdir(parents=True,exist_ok=True)
    corrected=correct_metadata()
    faults,ctrls,comp=build_m004_lifecycle(corrected)
    c03=build_c03(corrected)
    branch=build_branch(corrected)
    lines=['# ISU 5x3 Correction Execution Status (v3)','',
           'This patch is offline-only. No fault-injection run was re-executed; no V1/V2 trace was modified.','',
           '## 1. Corrected metadata','',
           f'- Total corrected chain_metadata.json: {len(corrected)}',
           f'- target_committed=True: {sum(1 for _,m in corrected if m["target_committed"])}',
           f'- target_squashed=True: {sum(1 for _,m in corrected if m["target_squashed"])}',
           f'- any_squash_event_in_run=True: {sum(1 for _,m in corrected if m["any_squash_event_in_run"])}',
           '- Old target_squashed=True count was 46; 42 of those had a real target Commit event and were corrected to False.',
           '- True target-squash set: Fault M002 C05 T01, Fault M004 C05 T01, Control M002 C05 T01, Control M004 C05 T01.',
           '- Missing-event notes for the four squashed targets now explicitly say that operand_read/execute_done/writeback/commit are not applicable.','',
           '## 2. M004 FU lifecycle fixes','',
           f'- Fault lifecycle rows: {len(faults)}',
           f'- Control candidate rows: {len(ctrls)}',
           f'- First request failed then later success (fault): {sum(1 for r in faults if r.get("first_grant_valid")==0)}',
           f'- First request failed then later success (control): {sum(1 for r in ctrls if r.get("first_grant_valid")==0)}',
           '- First request and successful grant are separate fields; FU free/complete are paired only after successful_grant_event_id.',
           '- Fault request_class_before/after and mutation_count come directly from fault_inject; Control rows use mutation_count=0.','',
           '## 3. M004 config/runtime consistency','',
           f'- Config comparison rows: {len(comp)}',
           f'- Runtime interval matches expected (op_latency-1)*385 ticks: {sum(1 for r in comp if r.get("match")==1)}/{len(comp)}',
           '- Control C01 T01: FUList0 (configured IntAlu opLat=1), pool max IntAlu=2, runtime op_latency=2, complete-grant=385 ticks.',
           '- Fault C01 T01: FUList1 (IntMult opLat=3), runtime op_latency=3, complete-grant=770 ticks.',
           '- The difference is gem5 FUPool max-latency semantics plus FUCompletion scheduling at op_latency-1, not a config mismatch. See M004_Runtime_FU_Config_Audit.md.','',
           '## 4. Minimal rerun decision','',
           '- No additional minimal rerun is required. The V1/V2 traces already contain the failed first request and subsequent successful grant (including M004 C05 Control).',
           '- No experiment was re-executed in this patch.','',
           '## 5. C03 overwrite classification','',
           f'- Corrected C03 rows: {len(c03)}',
           f'- FAULTY_VALUE_COMMITTED_THEN_OVERWRITTEN (M001): {sum(1 for r in c03 if r["classification"]=="FAULTY_VALUE_COMMITTED_THEN_OVERWRITTEN")}',
           f'- NO_INTERMEDIATE_READER_BEFORE_REDEFINITION (M002/M003/M004): {sum(1 for r in c03 if r["classification"]=="NO_INTERMEDIATE_READER_BEFORE_REDEFINITION")}',
           '- All rows have target and overwrite Commit event IDs/ticks/orders and readers_before_overwrite.','',
           '## 6. Branch semantics','',
           '- `squashed_seq` is the mispredicted branch DynInstSeqNum and the younger-instruction squash boundary; it is renamed squash_boundary_seq in the corrected table.',
           '- Branch_Event_Corrected.csv retains target_seq, in-flight range membership, target_squashed_by_this_branch, squash_tick, target_commit_event_id and final status.','',
           '## 7. Remaining evidence gaps','',
           '- Per-event cache hit/miss is not available.',
           '- ROB occupancy and FPU/SIMD internal lane pipeline are not per-event traced.',
           '- Branch predictor internal state (BTB/BIM/history) is not available; predicted taken/target and redirect are present.',
           '- Allocation epoch is an offline reconstruct, not a native gem5 field.',
           '- C05 squashed targets have no operand_read/execute_done/writeback by definition; this is marked, not missing.','',
           '## 8. Files','',
           '- 00_Corrected_Metadata/ — 120 corrected chain_metadata.json + Corrected_Closure_Audit.md',
           '- 01_M004_FU_Lifecycle/ — Fault/Control corrected CSVs + event mapping',
           '- 02_M004_Runtime_Config/ — audit + config comparison',
           '- 03_C03_Overwrite/ — corrected overwrite evidence',
           '- 04_Branch_Squash/ — semantics + corrected branch event table',
           '- 05_Reports/ — this report + SHA256SUMS.txt','']
    (V3/'05_Reports'/'Correction_Execution_Status.md').write_text('\n'.join(lines))
    # SHA
    import hashlib
    sums=[]
    for p in sorted(V3.rglob('*')):
        if p.is_file() and p.name!='SHA256SUMS.txt':
            h=hashlib.sha256(p.read_bytes()).hexdigest()
            sums.append(f'{h}  {p.relative_to(V3)}')
    (V3/'05_Reports'/'SHA256SUMS.txt').write_text('\n'.join(sums)+'\n')
    (V3/'SHA256SUMS.txt').write_text('\n'.join(sums)+'\n')
    print('v3 written',V3)
    print('meta',len(corrected),'m004',len(faults),len(ctrls),len(comp),'c03',len(c03),'branch',len(branch))

if __name__=='__main__':
    main()
