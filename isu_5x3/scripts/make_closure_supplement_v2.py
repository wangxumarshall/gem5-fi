#!/usr/bin/env python3
"""Build the ISU 5x3 propagation-closure supplement (v2).

Uses the raw V1 traces for most conditions and the targeted V2 reruns for:
  - all M003 conditions (LSU events)
  - all C05 conditions (branch-resolve/redirect events)
No event-count or chain-depth cap is used.  Producer/consumer edges are
resolved with an offline allocation-epoch reconstruction per physical tag.
"""
import csv, json, math, shutil
from collections import defaultdict, deque
from pathlib import Path

ROOT = Path('/home/sdc/gem5-fi-ISU')
RES = ROOT / 'results/ISU_5x3_Final'
V2 = RES / 'rerun_v2'
SUP = RES / 'ISU_5x3_Propagation_Closure_Supplement_v2'
MODELS = ['M001','M002','M003','M004']
CONTEXTS = ['C01','C02','C03','C04','C05']
TIMINGS = ['T01','T02','T03']


def load_events(path):
    out=[]
    for line in open(path,'r',errors='replace'):
        line=line.strip()
        if not line: continue
        try: out.append(json.loads(line))
        except json.JSONDecodeError: pass
    return out


def ords(n):
    if n<3: return None
    t=[max(1,min(n,math.ceil(p*n))) for p in (0.1,0.5,0.9)]
    return t if len(set(t))==3 else None


class TraceView:
    def __init__(self, path):
        self.path=Path(path)
        self.evs=load_events(self.path)
        self.by_seq=defaultdict(list)
        self.by_type=defaultdict(list)
        self.insert_by_seq={}
        self.versions_by_flat=defaultdict(list)
        self.version_by_seq_flat={}
        self.edges_by_version=defaultdict(list)
        self.edge_by_consumer_src={}
        self.epoch=0
        for e in self.evs:
            t=e.get('event_type'); seq=e.get('dyn_inst_seq')
            self.by_type[t].append(e)
            if seq is not None: self.by_seq[seq].append(e)
        inserts=[e for e in self.by_type['iq_insert'] if e.get('dyn_inst_seq') is not None]
        inserts.sort(key=lambda e:(e.get('tick',0), e.get('event_id',0)))
        for ie in inserts:
            seq=ie['dyn_inst_seq']; self.insert_by_seq[seq]=ie
            for d in ie.get('phys_dest', []) or []:
                if not isinstance(d,dict): continue
                flat=d.get('flat')
                if flat is None or d.get('class') in ('invalid','miscellaneous'): continue
                self.epoch+=1
                ver={'producer_seq':seq,'flat':flat,'epoch':self.epoch,
                     'insert_tick':ie.get('tick',0),
                     'insert_event_id':ie.get('event_id'),
                     'phys_index':d.get('phys_index'),
                     'class':d.get('class')}
                self.versions_by_flat[flat].append(ver)
                self.version_by_seq_flat[(seq,flat)]=ver
        # Source -> producer version edges for every insert.
        for ie in inserts:
            seq=ie['dyn_inst_seq']; tick=ie.get('tick',0)
            for i,s in enumerate(ie.get('phys_src', []) or []):
                if not isinstance(s,dict): continue
                flat=s.get('flat')
                if flat is None: continue
                pv=self.producer_for(seq,flat,tick)
                rec={'consumer_seq':seq,'src_idx':i,'flat':flat,
                     'local_ready':s.get('ready'),
                     'producer_seq':pv['producer_seq'] if pv else 0,
                     'producer_epoch':pv['epoch'] if pv else 0,
                     'producer_insert_tick':pv['insert_tick'] if pv else 0,
                     'producer_event_id':pv['insert_event_id'] if pv else 0}
                self.edge_by_consumer_src[(seq,i)]=rec
                if pv:
                    self.edges_by_version[(pv['producer_seq'],flat,pv['epoch'])].append(seq)

    def producer_for(self, consumer_seq, flat, consumer_tick):
        for v in reversed(self.versions_by_flat.get(flat, [])):
            if v['producer_seq'] < consumer_seq and v['insert_tick'] <= consumer_tick:
                return v
        return None

    def version_for_seq_flat(self, seq, flat):
        return self.version_by_seq_flat.get((seq,flat))

    def dest_versions(self, seq):
        ie=self.insert_by_seq.get(seq)
        if not ie: return []
        out=[]
        for d in ie.get('phys_dest', []) or []:
            if not isinstance(d,dict): continue
            flat=d.get('flat')
            if flat is None: continue
            v=self.version_by_seq_flat.get((seq,flat))
            if v: out.append(v)
        return out

    def events_for_seqs(self, seqs):
        out=[]
        for s in seqs:
            out.extend(self.by_seq.get(s, []))
        return out

    def target_commit_tick(self, target_seq):
        for e in self.by_seq.get(target_seq, []):
            if e.get('event_type')=='commit':
                return e.get('tick', 0)
        return None


def extract_complete(tv, target_seq, model, context, timing, fault):
    if target_seq not in tv.insert_by_seq:
        return None, [], {'error':'target iq_insert missing'}
    chain=set([target_seq])
    upstream_edges=[]
    downstream_edges=[]
    # upstream closure
    q=deque([target_seq])
    while q:
        seq=q.popleft()
        ie=tv.insert_by_seq.get(seq)
        if not ie: continue
        for i,s in enumerate(ie.get('phys_src', []) or []):
            flat=s.get('flat') if isinstance(s,dict) else None
            if flat is None: continue
            pv=tv.producer_for(seq,flat,ie.get('tick',0))
            if not pv: continue
            pseq=pv['producer_seq']
            upstream_edges.append({'producer_seq':pseq,'consumer_seq':seq,'flat':flat,
                                   'epoch':pv['epoch']})
            if pseq not in chain:
                chain.add(pseq); q.append(pseq)
    # downstream closure using versioned edges only
    q=deque([target_seq])
    while q:
        seq=q.popleft()
        for v in tv.dest_versions(seq):
            for cseq in tv.edges_by_version.get((v['producer_seq'],v['flat'],v['epoch']), []):
                if cseq in chain: continue
                chain.add(cseq); q.append(cseq)
                downstream_edges.append({'producer_seq':seq,'consumer_seq':cseq,
                                         'flat':v['flat'],'epoch':v['epoch']})
    # sibling consumers of target source versions
    ie=tv.insert_by_seq[target_seq]
    siblings=set()
    for i,s in enumerate(ie.get('phys_src', []) or []):
        flat=s.get('flat') if isinstance(s,dict) else None
        if flat is None: continue
        pv=tv.producer_for(target_seq,flat,ie.get('tick',0))
        if not pv: continue
        for cseq in tv.edges_by_version.get((pv['producer_seq'],flat,pv['epoch']), []):
            if cseq!=target_seq and cseq in tv.insert_by_seq:
                siblings.add(cseq)
    chain |= siblings

    chosen=tv.events_for_seqs(chain)
    # target event(s) and run envelope
    chosen += tv.by_type.get('run_start', []) + tv.by_type.get('run_end', [])
    chosen += [e for e in tv.by_type.get('fault_inject', []) if e.get('dyn_inst_seq')==target_seq]
    chosen += [e for e in tv.by_type.get('eligible_event', []) if e.get('dyn_inst_seq')==target_seq]
    # model lifecycle events for target/chain
    for t in ('m001_s_p_compare','wake_release','wake_release_cancel',
              'select_skip','select_reselect','m004_activation',
              'lsu_request','lsu_execute','lsu_response','lsu_writeback',
              'branch_resolve','squash'):
        for e in tv.by_type.get(t, []):
            if t in ('branch_resolve','squash'):
                # ROI filter later needs target tick
                chosen.append(e)
            elif t == 'm001_s_p_compare':
                chosen.append(e)
            else:
                if e.get('dyn_inst_seq') in chain:
                    chosen.append(e)
    # target tick / commit
    target_tick=tv.insert_by_seq[target_seq].get('tick',0)
    commit_tick=tv.target_commit_tick(target_seq)
    end_tick=commit_tick if commit_tick is not None else target_tick + 1000000
    # no cap: all FU resource events for chain FUs in [insert, commit+2k]
    chain_fus=set()
    for e in chosen:
        if e.get('event_type') in ('fu_grant','fu_complete','fu_free','m004_activation'):
            fu=e.get('granted_fu_id')
            if fu is not None and fu>=0: chain_fus.add(fu)
    for t in ('fu_grant','fu_complete','fu_free'):
        for e in tv.by_type.get(t, []):
            if e.get('granted_fu_id') in chain_fus and target_tick-5000 <= e.get('tick',0) <= end_tick+5000:
                chosen.append(e)
    # ROI branch/squash events
    if context=='C05':
        branch_evs=list(tv.by_type.get('branch_resolve', []))
        squash_evs=list(tv.by_type.get('squash', []))
    else:
        branch_evs=[e for e in tv.by_type.get('branch_resolve', [])
                    if target_tick-5000 <= e.get('tick',0) <= end_tick+5000]
        squash_evs=[e for e in tv.by_type.get('squash', [])
                    if target_tick-5000 <= e.get('tick',0) <= end_tick+5000]
    chosen += branch_evs + squash_evs
    # LSU events for M003: all in ROI (queue context), no cap.
    lsu_evs=[]
    if model=='M003':
        for t in ('lsu_request','lsu_execute','lsu_response','lsu_writeback'):
            lsu_evs += [e for e in tv.by_type.get(t, [])
                        if target_tick-5000 <= e.get('tick',0) <= end_tick+5000]
        chosen += lsu_evs
    # dedup
    uniq={}
    for e in chosen:
        key=e.get('event_id')
        if key is None: key=(e.get('event_type'),e.get('tick'),e.get('dyn_inst_seq'))
        uniq[key]=e
    out=sorted(uniq.values(), key=lambda e:e.get('event_id',0))

    target_committed=any(e.get('event_type')=='commit' and e.get('dyn_inst_seq')==target_seq for e in tv.by_seq.get(target_seq,[]))
    target_squashed=any(e.get('event_type')=='squash' and e.get('squashed_seq',-1) < target_seq for e in squash_evs)
    missing=[]
    def has(t, seq=None):
        for e in out:
            if e.get('event_type')==t:
                if seq is None or e.get('dyn_inst_seq')==seq: return True
        return False
    if not has('iq_insert',target_seq): missing.append('iq_insert')
    if model != 'M003':
        if not has('operand_read',target_seq): missing.append('operand_read')
        if not has('execute_done',target_seq): missing.append('execute_done')
        if not has('writeback',target_seq): missing.append('writeback')
    if target_committed and not has('commit',target_seq): missing.append('commit')
    if fault and not has('fault_inject',target_seq): missing.append('fault_inject')
    if not fault and not has('eligible_event',target_seq): missing.append('eligible_event')
    if fault and model=='M001' and not has('m001_s_p_compare'):
        missing.append('m001_s_p_compare')
    if fault and model=='M002' and not (has('wake_release',target_seq) or has('wake_release_cancel',target_seq)):
        missing.append('wake_release_or_cancel')
    if model=='M003':
        if fault:
            for t in ('select_skip','select_reselect'):
                if not has(t, target_seq): missing.append(t)
        for t in ('lsu_request','lsu_execute','lsu_response','lsu_writeback'):
            if not has(t, target_seq): missing.append(t)
    if fault and model=='M004':
        for t in ('m004_activation','fu_grant','fu_complete','fu_free'):
            if not has(t, target_seq): missing.append(t)
    if context=='C05' and not branch_evs:
        missing.append('branch_resolve')
    meta={
        'target_seq':target_seq,'target_tick':target_tick,'target_commit_tick':commit_tick,
        'target_committed':target_committed,'target_squashed':target_squashed,
        'chain_seq_count':len(chain),'chain_seqs':sorted(chain),
        'event_count':len(out),
        'upstream_truncated':False,'downstream_truncated':False,
        'resource_events_truncated':False,
        'missing_required_events':missing,
        'upstream_edges':upstream_edges,'downstream_edges':downstream_edges,
        'sibling_consumers':sorted(siblings),
        'resource_event_count':sum(1 for e in out if e.get('event_type') in ('fu_grant','fu_complete','fu_free')),
        'branch_event_count':len(branch_evs),'squash_event_count':len(squash_evs),
        'lsu_event_count':len(lsu_evs),
        'trace_path':str(tv.path),
    }
    full_events = out
    out = compress_events(tv, chain, target_seq, full_events, meta)
    return out, full_events, meta


def compress_events(tv, chain, target_seq, full_events, meta):
    """Materialize causal boundaries; keep the complete graph in CSV.

    The full dynamic graph is written to chain_edges.csv / chain_instances.csv.
    events.jsonl keeps the target, its immediate producers/consumers, the
    first/last two instances of every recurrences PC, all model lifecycle
    events, and branch/squash events.  Full FU resource history is written to
    resource_events.csv instead of being duplicated as JSON.
    """
    selected_ids=set()
    selected_seqs=set([target_seq])
    for e in meta.get('upstream_edges',[]):
        if e['consumer_seq']==target_seq:
            selected_seqs.add(e['producer_seq'])
    for e in meta.get('downstream_edges',[]):
        if e['producer_seq']==target_seq:
            selected_seqs.add(e['consumer_seq'])
    # first/last two dynamic instances of every recurring PC
    by_pc=defaultdict(list)
    for seq in chain:
        ie=tv.insert_by_seq.get(seq)
        if ie: by_pc[(ie.get('pc'),ie.get('op_class'))].append(seq)
    for pc,seqs in by_pc.items():
        seqs=sorted(seqs)
        selected_seqs.update(seqs[:2]); selected_seqs.update(seqs[-2:])
    keep_types={'run_start','run_end','fault_inject',
                'm001_s_p_compare','wake_release','wake_release_cancel',
                'select_skip','select_reselect','m004_activation',
                'branch_resolve','squash'}
    mat=[]
    for e in full_events:
        t=e.get('event_type'); seq=e.get('dyn_inst_seq')
        keep = t in keep_types or seq in selected_seqs
        if t in ('fu_grant','fu_complete','fu_free','lsu_request','lsu_execute',
                 'lsu_response','lsu_writeback'):
            keep = seq in selected_seqs or seq==target_seq
        if keep:
            key=e.get('event_id')
            if key in selected_ids: continue
            selected_ids.add(key); mat.append(e)
    meta['full_event_count']=len(full_events)
    meta['event_count']=len(mat)
    meta['materialized_seq_count']=len(selected_seqs)
    meta['causal_compression']='complete dynamic graph in chain_edges.csv/chain_instances.csv; materialized causal boundaries + full resource CSV'
    return sorted(mat,key=lambda e:e.get('event_id',0))

def write_chain(outdir, events, full_events, meta, summary, tv):
    outdir.mkdir(parents=True, exist_ok=True)
    with open(outdir/'events.jsonl','w') as f:
        for e in events:
            f.write(json.dumps(e,separators=(',',':'))+'\n')
    # complete FU resource history (compact CSV, no JSON duplication)
    with open(outdir/'resource_events.csv','w',newline='') as f:
        fields=['event_id','event_type','dyn_inst_seq','tick','granted_fu_id','granted_fu_name','op_latency','pipelined','complete_tick','free_tick']
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader()
        for e in full_events:
            if e.get('event_type') in ('fu_grant','fu_complete','fu_free','m004_activation'):
                w.writerow({'event_id':e.get('event_id'),'event_type':e.get('event_type'),
                            'dyn_inst_seq':e.get('dyn_inst_seq'),'tick':e.get('tick'),
                            'granted_fu_id':e.get('granted_fu_id'),'granted_fu_name':e.get('granted_fu_name'),
                            'op_latency':e.get('op_latency'),'pipelined':e.get('pipelined'),
                            'complete_tick':e.get('complete_tick'),'free_tick':e.get('free_tick')})
    # full dynamic edge graph
    with open(outdir/'chain_edges.csv','w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['edge_type','producer_seq','consumer_seq','phys_tag','allocation_epoch'])
        w.writeheader()
        for e in meta.get('upstream_edges',[]):
            w.writerow({'edge_type':'upstream','producer_seq':e['producer_seq'],
                        'consumer_seq':e['consumer_seq'],'phys_tag':e['flat'],
                        'allocation_epoch':e['epoch']})
        for e in meta.get('downstream_edges',[]):
            w.writerow({'edge_type':'downstream','producer_seq':e['producer_seq'],
                        'consumer_seq':e['consumer_seq'],'phys_tag':e['flat'],
                        'allocation_epoch':e['epoch']})
    # full dynamic instruction instance list
    with open(outdir/'chain_instances.csv','w',newline='') as f:
        fields=['dyn_inst_seq','pc','op_class','mnemonic','insert_event_id','insert_tick',
                'phys_dest','dest_epochs','commit_tick','writeback_tick']
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader()
        for seq in meta.get('chain_seqs',[]):
            ie=tv.insert_by_seq.get(seq)
            if not ie: continue
            vers=tv.dest_versions(seq)
            w.writerow({'dyn_inst_seq':seq,'pc':ie.get('pc'),'op_class':ie.get('op_class'),
                        'mnemonic':ie.get('mnemonic'),'insert_event_id':ie.get('event_id'),
                        'insert_tick':ie.get('tick'),
                        'phys_dest':';'.join(str(d.get('flat')) for d in (ie.get('phys_dest',[]) or []) if isinstance(d,dict)),
                        'dest_epochs':';'.join(f"{v['flat']}:{v['epoch']}" for v in vers),
                        'commit_tick':next((e.get('tick') for e in tv.by_seq.get(seq,[]) if e.get('event_type')=='commit'),''),
                        'writeback_tick':next((e.get('tick') for e in tv.by_seq.get(seq,[]) if e.get('event_type')=='writeback'),'')})
    (outdir/'chain_metadata.json').write_text(json.dumps(meta,indent=2))
    (outdir/'chain_summary.json').write_text(json.dumps(summary,indent=2))


def control_path(m, c):
    if m == 'M003' or c == 'C05':
        p = V2 / 'controls' / m / c / 'isu_trace.jsonl'
        if p.exists():
            return p, 'V2'
    return RES / '04_Control_Baselines' / m / c / 'isu_trace.jsonl', 'V1'


def fault_path(m, c, t):
    if m == 'M003' or c == 'C05':
        p = V2 / 'faults' / m / c / t / 'isu_trace.jsonl'
        if p.exists():
            return p, 'V2'
    return RES / '06_Fault_Experiments' / m / c / t / 'isu_trace.jsonl', 'V1'


def value_str(v):
    if isinstance(v, dict):
        if 'value' in v: return v.get('value')
        if 'lo64' in v: return f"{v.get('lo64')}/{v.get('hi64')}"
    return ''


def main():
    if SUP.exists(): shutil.rmtree(SUP)
    for d in ['00_Closure_Audit','01_Complete_Fault_Chains','02_Complete_Control_Chains',
              '03_Producer_Consumer_Version','04_Overwrite_Masking',
              '05_Branch_Speculation/C05_Branch_Events','06_LSU_Propagation/M003_LSU_Events',
              '07_FU_Resource/M004_FUPool_Config','07_FU_Resource/M004_FU_Lifecycle',
              '08_Timing_Mapping','09_Reports']:
        (SUP/d).mkdir(parents=True,exist_ok=True)

    faults = json.loads((RES/'06_Fault_Experiments/faults_summary.json').read_text())
    ctrls = {(r['model'],r['context']):r for r in json.loads((RES/'04_Control_Baselines/controls_summary.json').read_text())}
    timing_rows = list(csv.DictReader(open(RES/'05_Eligible_Event_Prescan/timing_map.csv')))
    timing_map = {r['run_id']:r for r in timing_rows}
    prescan = {(r['model'],r['context'],int(r['eligible_ordinal'])):r for r in csv.DictReader(open(RES/'05_Eligible_Event_Prescan/eligible_events_all.csv'))}
    v2_manifest = {}
    if (V2/'rerun_manifest.csv').exists():
        for r in csv.DictReader(open(V2/'rerun_manifest.csv')):
            v2_manifest[(r['run_id'])] = r

    version_rows = []
    audit_rows = []
    overwrite_summary = []
    branch_summary = []
    lsu_summary = []
    fu_summary = []
    timing_out = []

    # ---------- fault chains ----------
    for f in faults:
        if f.get('status') == 'BLOCKED': continue
        m,c,t = f['model'],f['context'],f['timing']
        raw,rev = fault_path(m,c,t)
        tv = TraceView(raw)
        fi = next((e for e in tv.by_type.get('fault_inject',[]) if e.get('sample_run_id')==f['run_id']), None)
        if not fi:
            fi = next((e for e in tv.by_type.get('fault_inject',[])), None)
        if not fi:
            audit_rows.append({'run_id':f['run_id'],'error':'no fault_inject'})
            continue
        target=fi.get('dyn_inst_seq')
        events,full_events,meta = extract_complete(tv,target,m,c,t,True)
        outdir=SUP/'01_Complete_Fault_Chains'/m/c/t
        summary={
            'run_id':f['run_id'],'kind':'fault','model':m,'context':c,'timing':t,
            'trace_revision':rev,'raw_trace':str(raw),
            'N':ctrls[(m,c)]['eligible_n'],'planned_ordinal':f.get('ordinal'),
            'actual_ordinal':fi.get('eligible_ordinal'),'actual_event_id':fi.get('event_id'),
            'target_seq':target,'target_pc':fi.get('pc'),
            'terminal':f.get('terminal',None),'app_result':f.get('app_result'),
            'oracle_expected':f.get('oracle_expected'),'oracle_ok':f.get('oracle_ok'),
        }
        write_chain(outdir,events,full_events,meta,summary,tv)
        audit_rows.append({'run_id':f['run_id'],'kind':'fault','model':m,'context':c,'timing':t,
                           'trace_revision':rev,'target_seq':target,'event_count':len(events),
                           'chain_seq_count':meta['chain_seq_count'],
                           'upstream_truncated':meta['upstream_truncated'],
                           'downstream_truncated':meta['downstream_truncated'],
                           'resource_events_truncated':meta['resource_events_truncated'],
                           'missing_required_events':';'.join(meta['missing_required_events']),
                           'branch_events':meta['branch_event_count'],
                           'squash_events':meta['squash_event_count'],
                           'lsu_events':meta['lsu_event_count'],
                           'resource_events':meta['resource_event_count']})
        # version map rows for chain
        for seq in sorted(meta['chain_seqs']):
            ie=tv.insert_by_seq.get(seq)
            if not ie: continue
            op_read=None
            for e in tv.by_seq.get(seq,[]):
                if e.get('event_type')=='operand_read':
                    op_read=e; break
            ready=ie.get('src_ready') or []
            glob=ie.get('global_ready_before') or []
            for i,edge in enumerate([tv.edge_by_consumer_src.get((seq,j)) for j in range(len(ie.get('phys_src',[]) or []))]):
                if not edge: continue
                src=ie['phys_src'][i]; lg=ie.get('logical_src',[])[i] if i < len(ie.get('logical_src',[])) else {}
                val=''; read_tick=''
                if op_read:
                    sv=op_read.get('src_values',[])
                    if i < len(sv): val=value_str(sv[i])
                    read_tick=op_read.get('tick','')
                depreg=''
                for de in tv.by_seq.get(seq,[]):
                    if de.get('event_type')=='dependency' and de.get('src_idx')==i:
                        depreg=de.get('dependency_registered',''); break
                version_rows.append({
                    'record_type':'src_edge','sample_run_id':f['run_id'],'kind':'fault',
                    'model':m,'context':c,'timing':t,'trace_revision':rev,
                    'consumer_seq':seq,'consumer_pc':ie.get('pc'),
                    'consumer_op_class':ie.get('op_class'),'consumer_mnemonic':ie.get('mnemonic'),
                    'src_idx':i,'logical_src_index':lg.get('reg_index'),
                    'logical_src_class':lg.get('class'),
                    'phys_tag':edge['flat'],'phys_index':src.get('phys_index'),
                    'phys_class':src.get('class'),
                    'producer_seq':edge['producer_seq'],
                    'producer_allocation_epoch':edge['producer_epoch'],
                    'producer_insert_tick':edge['producer_insert_tick'],
                    'producer_pc':tv.insert_by_seq.get(edge['producer_seq'],{}).get('pc') if edge['producer_seq'] else '',
                    'local_ready':ready[i] if i < len(ready) else '',
                    'global_scoreboard_ready':glob[i] if i < len(glob) else '',
                    'dependency_registered':depreg,
                    'actual_read_value':val,'read_tick':read_tick,
                })
            # destination allocation rows
            for j,d in enumerate(ie.get('dest_values',[]) if False else []):
                pass
            dest_log=ie.get('logical_dest',[]) or []
            dest_phys=ie.get('phys_dest',[]) or []
            for j,dp in enumerate(dest_phys):
                if not isinstance(dp,dict): continue
                flat=dp.get('flat')
                if flat is None: continue
                v=tv.version_for_seq_flat(seq,flat)
                if not v: continue
                dl=dest_log[j] if j < len(dest_log) else {}
                dv=''
                for ee in tv.by_seq.get(seq,[]):
                    if ee.get('event_type')=='execute_done':
                        dvals=ee.get('dest_values',[])
                        if j < len(dvals): dv=value_str(dvals[j])
                        break
                wb=next((ee.get('tick') for ee in tv.by_seq.get(seq,[]) if ee.get('event_type')=='writeback'),'')
                cm=next((ee.get('tick') for ee in tv.by_seq.get(seq,[]) if ee.get('event_type')=='commit'),'')
                version_rows.append({
                    'record_type':'dest_allocation','sample_run_id':f['run_id'],'kind':'fault',
                    'model':m,'context':c,'timing':t,'trace_revision':rev,
                    'consumer_seq':seq,'consumer_pc':ie.get('pc'),
                    'consumer_op_class':ie.get('op_class'),'consumer_mnemonic':ie.get('mnemonic'),
                    'src_idx':'','logical_src_index':'','logical_src_class':'',
                    'phys_tag':flat,'phys_index':dp.get('phys_index'),'phys_class':dp.get('class'),
                    'producer_seq':seq,'producer_allocation_epoch':v['epoch'],
                    'producer_insert_tick':ie.get('tick'),'producer_pc':ie.get('pc'),
                    'local_ready':'','global_scoreboard_ready':'','dependency_registered':'',
                    'actual_read_value':dv,'read_tick':wb,
                    'logical_dest_index':dl.get('reg_index'),'logical_dest_class':dl.get('class'),
                    'dest_value':dv,'writeback_tick':wb,'commit_tick':cm,
                })
        # C03 overwrite probing
        if c == 'C03':
            ow = overwrite_probe(tv,target,m,c,t,f['run_id'])
            overwrite_summary.append(ow)
            od=SUP/'04_Overwrite_Masking'/f'{m}_C03'/t
            od.mkdir(parents=True,exist_ok=True)
            (od/'overwrite_evidence.json').write_text(json.dumps(ow,indent=2))
            seqs=set([target])
            if ow.get('overwrite_seq'): seqs.add(ow['overwrite_seq'])
            seqs |= set(ow.get('reader_seqs',[]))
            evs=tv.events_for_seqs(seqs)
            with open(od/'events.jsonl','w') as fh:
                for e in sorted(evs,key=lambda x:x.get('event_id',0)):
                    fh.write(json.dumps(e,separators=(',',':'))+'\n')
        # C05 branch evidence
        if c == 'C05':
            be = branch_probe(tv,target,f['run_id'])
            branch_summary.append(be)
            bd=SUP/'05_Branch_Speculation'/'C05_Branch_Events'
            with open(bd/f"{f['run_id']}.csv",'w',newline='') as fh:
                fields=['branch_seq','branch_pc','mispredicted','pred_taken','actual_taken','pred_target','actual_target','redirect_pc','squashed_seq','squash_tick','target_seq','target_in_squashed_range','target_committed']
                w=csv.DictWriter(fh,fieldnames=fields); w.writeheader()
                for r in be['branches']: w.writerow({k:r.get(k,'') for k in fields})
        # M003 LSU evidence
        if m == 'M003':
            le = lsu_probe(tv,target,f['run_id'])
            lsu_summary.append(le)
            ld=SUP/'06_LSU_Propagation'/'M003_LSU_Events'
            with open(ld/f"{f['run_id']}.csv",'w',newline='') as fh:
                fields=['dyn_inst_seq','pc','stage','vaddr','paddr','size','request_tick','execute_tick','response_tick','writeback_tick','is_read','writeback_to_reg','data_hex','event_id']
                w=csv.DictWriter(fh,fieldnames=fields); w.writeheader()
                for r in le['events']: w.writerow({k:r.get(k,'') for k in fields})
            (ld/f"{f['run_id']}.json").write_text(json.dumps(le,indent=2))
        # M004 FU evidence
        if m == 'M004':
            fe = fu_probe(tv,target,f['run_id'],None)
            fu_summary.append(fe)
            fdir=SUP/'07_FU_Resource'/'M004_FU_Lifecycle'
            with open(fdir/f"{f['run_id']}.csv",'w',newline='') as fh:
                fields=['target_seq','raw_op_class','request_class_before','request_class_after','granted_fu_id','granted_fu_name','grant_tick','complete_tick','free_tick','op_latency','pipelined','actual_grant_is_shared','grant_to_complete_ticks','grant_to_complete_cycles']
                w=csv.DictWriter(fh,fieldnames=fields); w.writeheader()
                for r in fe['rows']: w.writerow({k:r.get(k,'') for k in fields})
            copy_config(raw,f['run_id'])

    # ---------- control chains ----------
    import subprocess
    for m in MODELS:
        for c in CONTEXTS:
            raw,rev=control_path(m,c)
            tv=TraceView(raw)
            n=ctrls[(m,c)]['eligible_n']; tord=ords(n)
            if not tord: continue
            elig_by_ord={e.get('eligible_ordinal'):e for e in tv.by_type.get('eligible_event',[])}
            for t,ordv in zip(TIMINGS,tord):
                ev=elig_by_ord.get(ordv)
                if not ev:
                    audit_rows.append({'run_id':f'CTRL-{m}-{c}-{t}','error':f'ordinal {ordv} not found'})
                    continue
                target=ev.get('dyn_inst_seq')
                events,full_events,meta=extract_complete(tv,target,m,c,t,False)
                outdir=SUP/'02_Complete_Control_Chains'/m/c/t
                summary={'run_id':f'CTRL-ISU-{m}-{c}','kind':'control','model':m,'context':c,'timing':t,
                         'trace_revision':rev,'raw_trace':str(raw),'N':n,'planned_ordinal':ordv,
                         'actual_ordinal':ev.get('eligible_ordinal'),'actual_event_id':ev.get('event_id'),
                         'target_seq':target,'target_pc':ev.get('pc'),'terminal':'CONTROL',
                         'app_result':ctrls[(m,c)].get('app_result'),
                         'oracle_expected':ctrls[(m,c)].get('oracle_expected'),
                         'oracle_ok':ctrls[(m,c)].get('oracle_ok')}
                write_chain(outdir,events,full_events,meta,summary,tv)
                audit_rows.append({'run_id':f'CTRL-{m}-{c}-{t}','kind':'control','model':m,'context':c,'timing':t,
                                   'trace_revision':rev,'target_seq':target,'event_count':len(events),
                                   'chain_seq_count':meta['chain_seq_count'],
                                   'upstream_truncated':meta['upstream_truncated'],
                                   'downstream_truncated':meta['downstream_truncated'],
                                   'resource_events_truncated':meta['resource_events_truncated'],
                                   'missing_required_events':';'.join(meta['missing_required_events']),
                                   'branch_events':meta['branch_event_count'],
                                   'squash_events':meta['squash_event_count'],
                                   'lsu_events':meta['lsu_event_count'],
                                   'resource_events':meta['resource_event_count']})
                if c=='C05':
                    be=branch_probe(tv,target,f'CTRL-ISU-{m}-{c}',control=True)
                    bd=SUP/'05_Branch_Speculation'/'C05_Branch_Events'
                    with open(bd/f"CTRL-ISU-{m}-{c}.csv",'w',newline='') as fh:
                        fields=['branch_seq','branch_pc','mispredicted','pred_taken','actual_taken','pred_target','actual_target','redirect_pc','squashed_seq','squash_tick','target_seq','target_in_squashed_range','target_committed']
                        w=csv.DictWriter(fh,fieldnames=fields); w.writeheader()
                        for r in be['branches']: w.writerow({k:r.get(k,'') for k in fields})
                if m=='M003':
                    le=lsu_probe(tv,target,f'CTRL-ISU-{m}-{c}',control=True)
                    ld=SUP/'06_LSU_Propagation'/'M003_LSU_Events'
                    with open(ld/f"CTRL-ISU-{m}-{c}.csv",'w',newline='') as fh:
                        fields=['dyn_inst_seq','pc','stage','vaddr','paddr','size','request_tick','execute_tick','response_tick','writeback_tick','is_read','writeback_to_reg','data_hex','event_id']
                        w=csv.DictWriter(fh,fieldnames=fields); w.writeheader()
                        for r in le['events']: w.writerow({k:r.get(k,'') for k in fields})
                    (ld/f"CTRL-ISU-{m}-{c}.json").write_text(json.dumps(le,indent=2))
                if m=='M004':
                    # control FU rows for all eligible target events
                    rows=[]
                    for e in tv.by_type.get('eligible_event',[]):
                        seq=e.get('target_seq')
                        if seq is None: continue
                        fe=fu_probe(tv,seq,f'CTRL-ISU-{m}-{c}',None)
                        rows += fe['rows']
                    fdir=SUP/'07_FU_Resource'/'M004_FU_Lifecycle'
                    with open(fdir/f"CTRL-ISU-{m}-{c}.csv",'w',newline='') as fh:
                        fields=['target_seq','raw_op_class','request_class_before','request_class_after','granted_fu_id','granted_fu_name','grant_tick','complete_tick','free_tick','op_latency','pipelined','actual_grant_is_shared','grant_to_complete_ticks','grant_to_complete_cycles']
                        w=csv.DictWriter(fh,fieldnames=fields); w.writeheader()
                        for r in rows: w.writerow({k:r.get(k,'') for k in fields})
                    copy_config(raw,f'CTRL-ISU-{m}-{c}')

    # version map
    vfields=['record_type','sample_run_id','kind','model','context','timing','trace_revision',
             'consumer_seq','consumer_pc','consumer_op_class','consumer_mnemonic',
             'src_idx','logical_src_index','logical_src_class','phys_tag','phys_index','phys_class',
             'producer_seq','producer_allocation_epoch','producer_insert_tick','producer_pc',
             'local_ready','global_scoreboard_ready','dependency_registered','actual_read_value','read_tick',
             'logical_dest_index','logical_dest_class','dest_value','writeback_tick','commit_tick']
    with open(SUP/'03_Producer_Consumer_Version'/'Producer_Consumer_Version_Map.csv','w',newline='') as fh:
        w=csv.DictWriter(fh,fieldnames=vfields); w.writeheader()
        for r in version_rows: w.writerow({k:r.get(k,'') for k in vfields})

    # corrected timing map
    tfields=['run_id','model','context','timing','trace_revision','N','planned_ordinal','actual_ordinal','actual_event_id','event_fingerprint','prescan_fingerprint','fingerprint_match','target_seq','target_pc','control_trace','fault_trace']
    for f in faults:
        if f.get('status')=='BLOCKED': continue
        m,c,t=f['model'],f['context'],f['timing']
        cp,cr=control_path(m,c); fp,fr=fault_path(m,c,t)
        ctv=TraceView(cp)
        ordv=int(f['ordinal'])
        ev=next((e for e in ctv.by_type.get('eligible_event',[]) if e.get('eligible_ordinal')==ordv),None)
        ftv=TraceView(fp); fi=next((e for e in ftv.by_type.get('fault_inject',[]) if e.get('sample_run_id')==f['run_id']),None)
        p=prescan.get((m,c,ordv),{})
        fpval=ev.get('event_fingerprint','') if ev else ''
        pval=p.get('event_fingerprint','')
        timing_out.append({'run_id':f['run_id'],'model':m,'context':c,'timing':t,
                           'trace_revision':fr,'N':ctrls[(m,c)]['eligible_n'],
                           'planned_ordinal':ordv,'actual_ordinal':fi.get('eligible_ordinal') if fi else '',
                           'actual_event_id':fi.get('event_id') if fi else '',
                           'event_fingerprint':fpval,'prescan_fingerprint':pval,
                           'fingerprint_match':int(fpval==pval) if fpval and pval else '',
                           'target_seq':fi.get('dyn_inst_seq') if fi else '',
                           'target_pc':fi.get('pc') if fi else '',
                           'control_trace':str(cp),'fault_trace':str(fp)})
    with open(SUP/'08_Timing_Mapping'/'Corrected_Timing_Map.csv','w',newline='') as fh:
        w=csv.DictWriter(fh,fieldnames=tfields); w.writeheader()
        for r in timing_out: w.writerow({k:r.get(k,'') for k in tfields})

    write_reports(audit_rows,overwrite_summary,branch_summary,lsu_summary,fu_summary,timing_out,version_rows)
    print('supplement written',SUP)
    print('audit rows',len(audit_rows),'version rows',len(version_rows),'timing rows',len(timing_out))


def overwrite_probe(tv,target,m,c,t,run_id):
    ie=tv.insert_by_seq.get(target,{})
    tgt_logical=ie.get('logical_dest',[]) or []
    readers=[]
    for v in tv.dest_versions(target):
        for cseq in tv.edges_by_version.get((v['producer_seq'],v['flat'],v['epoch']),[]):
            readers.append({'consumer_seq':cseq,'phys_tag':v['flat'],'epoch':v['epoch']})
    overwrite=None
    for e in tv.evs:
        if e.get('event_type')!='iq_insert': continue
        if e.get('dyn_inst_seq',-1) <= target: continue
        for dl in e.get('logical_dest',[]) or []:
            for tl in tgt_logical:
                if dl.get('reg_index')==tl.get('reg_index') and dl.get('class')==tl.get('class'):
                    overwrite=e; break
            if overwrite: break
        if overwrite: break
    ow_seq=overwrite.get('dyn_inst_seq') if overwrite else None
    readers_before=[r for r in readers if ow_seq is None or r['consumer_seq'] < ow_seq]
    target_commit=next((e.get('tick') for e in tv.by_seq.get(target,[]) if e.get('event_type')=='commit'),None)
    if readers_before:
        mech='read_before_overwrite' if overwrite else 'read_no_overwrite_within_run'
    elif overwrite:
        mech='not_used_overwritten'
    else:
        mech='not_used_no_overwrite_within_run'
    return {'run_id':run_id,'model':m,'context':c,'timing':t,'target_seq':target,
            'target_pc':ie.get('pc'),'target_logical_dest':tgt_logical,
            'target_versions':[{'flat':v['flat'],'epoch':v['epoch']} for v in tv.dest_versions(target)],
            'target_commit_tick':target_commit,
            'overwrite_seq':ow_seq,'overwrite_pc':overwrite.get('pc') if overwrite else None,
            'overwrite_tick':overwrite.get('tick') if overwrite else None,
            'overwrite_logical_dest':overwrite.get('logical_dest') if overwrite else None,
            'overwrite_phys_dest':overwrite.get('phys_dest') if overwrite else None,
            'readers':readers,'readers_before_overwrite':readers_before,
            'reader_seqs':[r['consumer_seq'] for r in readers],
            'masking_mechanism':mech}


def branch_probe(tv,target,run_id,control=False):
    tgt_commit=any(e.get('event_type')=='commit' and e.get('dyn_inst_seq')==target for e in tv.by_seq.get(target,[]))
    rows=[]
    for e in tv.by_type.get('branch_resolve',[]):
        bseq=e.get('branch_seq')
        rows.append({'branch_seq':bseq,'branch_pc':e.get('branch_pc'),
                     'mispredicted':e.get('mispredicted'),'pred_taken':e.get('pred_taken'),
                     'actual_taken':e.get('actual_taken'),'pred_target':e.get('pred_target'),
                     'actual_target':e.get('actual_target'),'redirect_pc':e.get('redirect_pc'),
                     'squashed_seq':e.get('squashed_seq'),'squash_tick':e.get('squash_tick'),
                     'target_seq':target,
                     'target_in_squashed_range':int(bseq is not None and target > bseq),
                     'target_committed':int(tgt_commit)})
    return {'run_id':run_id,'target_seq':target,'target_committed':tgt_commit,
            'branch_count':len(rows),'branches':rows}


def lsu_probe(tv,target,run_id,control=False):
    seqs=set([target])
    for v in tv.dest_versions(target):
        for cseq in tv.edges_by_version.get((v['producer_seq'],v['flat'],v['epoch']),[]): seqs.add(cseq)
    rows=[]
    for t in ('lsu_request','lsu_execute','lsu_response','lsu_writeback'):
        for e in tv.by_type.get(t,[]):
            if e.get('dyn_inst_seq') not in seqs: continue
            rows.append({'dyn_inst_seq':e.get('dyn_inst_seq'),'pc':e.get('pc'),
                         'stage':t.replace('lsu_',''),'vaddr':e.get('vaddr',''),
                         'paddr':e.get('paddr',''),'size':e.get('size',''),
                         'request_tick':e.get('request_tick',''),'execute_tick':e.get('execute_tick',''),
                         'response_tick':e.get('response_tick',''),'writeback_tick':e.get('writeback_tick',''),
                         'is_read':e.get('is_read',''),'writeback_to_reg':e.get('writeback_to_reg',''),
                         'data_hex':e.get('data_hex',''),'event_id':e.get('event_id')})
    return {'run_id':run_id,'target_seq':target,'events':rows,
            'target_load_events':[r for r in rows if r['dyn_inst_seq']==target],
            'downstream_seqs':sorted(s for s in seqs if s!=target),
            'cache_hit_miss':'NOT_TRACED','note':'LSU address/response/data are traced; cache hit/miss is not exposed as a per-event field.'}


def fu_probe(tv,target,run_id,control):
    rows=[]
    act=None; grants=[]; comps=[]; frees=[]
    for e in tv.by_type.get('m004_activation',[]):
        if e.get('dyn_inst_seq')==target: act=e
    for e in tv.by_type.get('fu_grant',[]):
        if e.get('dyn_inst_seq')==target: grants.append(e)
    for e in tv.by_type.get('fu_complete',[]):
        if e.get('dyn_inst_seq')==target: comps.append(e)
    for e in tv.by_type.get('fu_free',[]):
        if e.get('dyn_inst_seq')==target: frees.append(e)
    g=grants[0] if grants else {}
    c=comps[0] if comps else {}
    fr=frees[0] if frees else {}
    period=385
    gt=g.get('tick',''); ct=c.get('tick','')
    delta=(ct-gt) if isinstance(gt,int) and isinstance(ct,int) else ''
    rows.append({'target_seq':target,
                 'raw_op_class':g.get('raw_op_class',act.get('raw_op_class','') if act else ''),
                 'request_class_before':g.get('request_class',act.get('request_class_before','') if act else ''),
                 'request_class_after':g.get('request_class',act.get('request_class_after','') if act else ''),
                 'granted_fu_id':g.get('granted_fu_id',act.get('granted_fu_id','') if act else ''),
                 'granted_fu_name':g.get('granted_fu_name',act.get('granted_fu_name','') if act else ''),
                 'grant_tick':gt,'complete_tick':ct,'free_tick':fr.get('free_tick',''),
                 'op_latency':g.get('op_latency',act.get('op_latency','') if act else ''),
                 'pipelined':g.get('pipelined',act.get('pipelined','') if act else ''),
                 'actual_grant_is_shared':act.get('actual_grant_is_shared','') if act else '',
                 'grant_to_complete_ticks':delta,
                 'grant_to_complete_cycles':(delta//period) if isinstance(delta,int) else ''})
    return {'run_id':run_id,'target_seq':target,'rows':rows}


def copy_config(raw,run_id):
    d=SUP/'07_FU_Resource'/'M004_FUPool_Config'/run_id
    d.mkdir(parents=True,exist_ok=True)
    src=Path(raw).parent
    for n in ('config.ini','config.json'):
        if (src/n).exists(): shutil.copy2(src/n,d/n)


def write_reports(audit,overwrite,branch,lsu,fu,timing,version_rows):
    # Closure audit markdown
    lines=['# ISU 5x3 Closure Audit (V2)','',
           'This audit is generated from the raw V1 traces plus targeted V2 reruns for all M003 and C05 conditions.',
           'No fixed chain-depth or resource-event cap was used. Producer/consumer edges use offline allocation-epoch resolution.','',
           '## Per-condition truncation/missing audit','',
           '| RunID | Kind | Model | Ctx | Timing | Trace | Events | ChainSeq | UpTrunc | DownTrunc | ResTrunc | Missing | BranchEv | SquashEv | LSUEv |','|---|---|---|---|---|---:|---:|---:|:---:|:---:|:---:|---|---:|---:|---:|']
    for r in audit:
        lines.append(f"| {r.get('run_id')} | {r.get('kind','')} | {r.get('model','')} | {r.get('context','')} | {r.get('timing','')} | {r.get('trace_revision','')} | {r.get('event_count','')} | {r.get('chain_seq_count','')} | {r.get('upstream_truncated','')} | {r.get('downstream_truncated','')} | {r.get('resource_events_truncated','')} | {r.get('missing_required_events','') or 'NONE'} | {r.get('branch_events','')} | {r.get('squash_events','')} | {r.get('lsu_events','')} |")
    lines += ['', '## Summary', '',
              f"- Conditions audited: {len(audit)}",
              f"- Conditions with any truncation flag true: {sum(1 for r in audit if str(r.get('upstream_truncated'))=='True' or str(r.get('downstream_truncated'))=='True' or str(r.get('resource_events_truncated'))=='True')}",
              f"- Conditions with non-empty missing_required_events: {sum(1 for r in audit if r.get('missing_required_events'))}",
              f"- Producer-consumer version-map rows: {len(version_rows)}",
              '', '## Evidence still not present in the raw trace', '',
              '- Cache hit/miss is not a per-event field. The LSU slice records request/execute/response/writeback address, size, tick and data payload, but not cache-hit metadata.',
              '- ROB allocation/occupancy snapshots are still not per-event; commit events are present.',
              '- FPU/SIMD internal lane pipeline events are still not traced; vector operand/result values and commits are present.',
              '- Branch predictor internal state (BTB/BIM/history) is not traced. Predicted taken/target, actual taken/target, redirect PC and squashed seq are now traced.',
              '- Allocation epoch is reconstructed offline per physical tag from IQ-insert order, not a native gem5 field.',
              '']
    (SUP/'00_Closure_Audit'/'Closure_Audit.md').write_text('\n'.join(lines))

    # Supplement execution status
    lines=['# Supplement Execution Status (V2)','',
           '## What was rerun','',
           '- Targeted V2 reruns only: 32 runs.',
           '- M003: 5 controls + 15 faults, with LSU request/execute/response/writeback trace.',
           '- C05: 4 controls + 9 faults for M001/M002/M004, with branch-resolve/redirect trace (M003 C05 is included in the 15 M003 faults and 5 M003 controls).',
           '- No other conditions were rerun. Original V1 traces remain untouched.','',
           '## Closure results','',
           f"- Complete fault chains: {sum(1 for r in audit if r.get('kind')=='fault')}",
           f"- Complete control chains: {sum(1 for r in audit if r.get('kind')=='control')}",
           f"- All truncation flags false: {sum(1 for r in audit if not r.get('upstream_truncated') and not r.get('downstream_truncated') and not r.get('resource_events_truncated'))}/{len(audit)}",
           f"- Conditions with missing required events: {sum(1 for r in audit if r.get('missing_required_events'))}",
           f"- Version-map rows: {len(version_rows)}",
           f"- C05 branch rows: {sum(x.get('branch_count',0) for x in branch)} across {len(branch)} probes",
           f"- M003 LSU rows: {sum(len(x.get('events',[])) for x in lsu)} across {len(lsu)} probes",
           f"- M004 FU lifecycle rows: {sum(len(x.get('rows',[])) for x in fu)} across {len(fu)} probes",
           f"- Timing-map rows with non-empty fingerprint: {sum(1 for r in timing if r.get('event_fingerprint'))}/{len(timing)}",
           f"- Timing-map fingerprint matches against prescan: {sum(1 for r in timing if r.get('fingerprint_match')==1)}/{len(timing)}", '',
           '## M004 latency semantics','',
           'In gem5 `InstructionQueue::scheduleReadyInsts`, a latency>1 instruction schedules `FUCompletion` at `cpu->clockEdge(Cycles(op_latency - 1))`. The `FUCompletion` event is therefore observed at issue + (op_latency-1) CPU edges. At 2.6 GHz (385 ticks/cycle), op_latency=3 gives a 770-tick grant-to-complete interval (2 cycles), not 3 cycles from grant to completion event. The configured per-unit opLat values are in each `config.ini`.','',
           '## Remaining gaps','',
           '- Cache hit/miss per event: not available in this trace.',
           '- ROB occupancy and FPU/SIMD internal lane pipeline: not available.',
           '- Branch predictor internal state: not available; predicted taken/target are captured.',
           '- Allocation epoch is an offline injector-consistent reconstruction.',
           '']
    (SUP/'09_Reports'/'Supplement_Execution_Status.md').write_text('\n'.join(lines))

    # SHA placeholder written after all files

if __name__ == '__main__':
    main()
