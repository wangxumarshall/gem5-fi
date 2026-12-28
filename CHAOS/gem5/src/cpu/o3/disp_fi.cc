/* DISP v2 injector + propagation tracer. */
#include "cpu/o3/disp_fi.hh"
#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <sstream>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include "cpu/o3/cpu.hh"
#include "cpu/o3/dyn_inst.hh"
#include "cpu/o3/inst_queue.hh"
#include "cpu/reg_class.hh"
#include "sim/eventq.hh"
namespace gem5 { namespace o3 {
namespace {
FILE *g_fp=nullptr; bool g_init=false, g_off=true;
std::string g_model,g_role,g_runid,g_ctx,g_timing,g_faultid;
uint64_t g_ordinal=0,g_npc=0,g_pc[8]={0},g_ev=0,g_elig=0,g_applied=0;
bool g_fired=false; uint64_t g_fault_seq=0,g_fault_ev=0;
std::unordered_map<uint64_t,std::string> g_disasm;
std::unordered_set<uint64_t> m1_seen,m2_seen,m3_seen; bool m2_req=false,m3_req=false;
std::unordered_map<uint64_t,uint64_t> g_dec,g_last,g_block;
std::unordered_map<uint64_t,int> g_state;      /* 1 dec 2 blk 3 skid 4 retry 5 ins 6 sq */
std::unordered_set<uint64_t> g_chain;
std::unordered_map<int,uint64_t> g_tgt_arch;
struct Own { uint64_t seq=0; int gen=0; int arch=-1; int aver=0; bool valid=false; };
std::unordered_map<int,int> g_archver;
const int kC=8,kP=2048; static Own g_own[kC][kP]; static int g_gen[kC][kP];
struct Ctx { std::string status="NA"; uint64_t head=0; };
std::unordered_map<int,Ctx> g_ctxmap;
uint64_t envu(const char*n,uint64_t d){const char*s=getenv(n);return(s&&*s)?strtoull(s,nullptr,0):d;}
std::string envs(const char*n,const char*d){const char*s=getenv(n);return(s&&*s)?std::string(s):std::string(d);}
std::string q(const std::string&s){std::string o="\"";for(char c:s){if(c=='\"')o+="\"\"";else if(c=='\n'||c=='\r')o+=' ';else o+=c;}o+='\"';return o;}
std::string S(int64_t v){return v<0?std::string():std::to_string(v);}
std::string H(bool h,uint64_t v){if(!h)return std::string();char b[24];snprintf(b,sizeof(b),"0x%" PRIx64,v);return b;}
uint64_t pcreg(const DynInst*d){return d?(uint64_t)d->pcState().instAddr():0;}
uint64_t pk(int c,int i){return ((uint64_t)(uint32_t)c<<32)|(uint32_t)i;}
void load_disasm(){const char*p=getenv("DISP_DISASM");if(!p||!*p)return;std::ifstream f(p);std::string ln;while(getline(f,ln)){size_t c=ln.find(':');if(c==std::string::npos)continue;char*e=nullptr;uint64_t a=strtoull(ln.c_str(),&e,16);if(e==ln.c_str())continue;size_t t1=ln.find('\t');if(t1==std::string::npos)continue;size_t t2=ln.find('\t',t1+1);std::string txt=(t2==std::string::npos)?ln.substr(t1+1):ln.substr(t2+1);while(!txt.empty()&&(txt.back()=='\r'||txt.back()==' '))txt.pop_back();g_disasm[a]=txt;}}
struct Ev{
  const char*type="NOTYPE"; const char*edge="PROC"; uint64_t parent=0; DynInst*d=nullptr;
  int iq=-1,fu=-1,alt=-1; unsigned iq0=0,iq1=0; int64_t raw=0,eff=0;
  int64_t asrc=-1,psrc=-1,psgen=-1,adst=-1,pdst=-1,pdgen=-1,pseq=-1;
  bool hasval=false; uint64_t value=0; bool hasaddr=false; uint64_t addr=0;
  int64_t lqidx=-1; int predt=-1; uint64_t predtarg=0; bool haspt=false;
  int actt=-1; uint64_t acttarg=0; bool hasat=false; InstSeqNum sq=0;
  bool haseq=false; uint64_t seqov=0;
  std::string status="",note="";
};
uint64_t emit(Ev&e,bool record=true){
  uint64_t id=++g_ev; if(!g_fp)return id;
  uint64_t seq=e.d?(uint64_t)e.d->seqNum:(e.haseq?e.seqov:0); int tid=e.d?(int)e.d->threadNumber:-1;
  uint64_t pc=pcreg(e.d); int opc=e.d?(int)e.d->opClass():-1;
  std::string dis; auto it=g_disasm.find(pc); if(it!=g_disasm.end())dis=it->second;
  std::string L; L.reserve(512);
  auto add=[&](const std::string&x){L+=x;L+=',';};
  add(std::to_string(id)); add(std::to_string(e.parent)); add(e.edge); add(e.type);
  add(std::to_string((uint64_t)curTick())); add(q(g_runid)); add(q(g_model));
  add(q(g_ctx)); add(q(g_timing)); add(q(g_role)); add(q(g_faultid));
  add(std::to_string(tid)); add(std::to_string(seq));
  { char b[24]; snprintf(b,sizeof(b),"0x%" PRIx64,pc); add(b); }
  add(q(dis)); add(std::to_string(opc));
  add(S(e.iq)); add(S(e.fu)); add(S(e.iq0)); add(S(e.iq1)); add(S(e.alt));
  add(S(e.raw)); add(S(e.eff)); add(S((int64_t)g_applied));
  add(S(e.asrc)); add(S(e.psrc)); add(S(e.psgen)); add(S(e.adst)); add(S(e.pdst));
  add(S(e.pdgen)); add(S(e.pseq)); add(H(e.hasval,e.value)); add(H(e.hasaddr,e.addr));
  add(S(e.lqidx)); add(S(e.predt)); add(H(e.haspt,e.predtarg)); add(S(e.actt));
  add(H(e.hasat,e.acttarg)); add(q(e.status)); add(S((int64_t)g_ctxmap[tid].head));
  add(S((int64_t)e.sq)); L+=q(e.note); L+='\n';
  fputs(L.c_str(),g_fp);
  fflush(g_fp); if(record&&e.d){g_last[seq]=id; if(!g_dec.count(seq))g_dec[seq]=id;} return id;
}
void init(){ if(g_init)return; g_init=true; g_model=envs("DISP_MODEL",""); if(g_model.empty()){g_off=true;return;} g_off=false;
  g_role=envs("DISP_ROLE","fault"); g_runid=envs("DISP_RUNID","RUN"); g_ctx=envs("DISP_CTX","");
  g_timing=envs("DISP_TIMING","NA"); g_faultid=envs("DISP_FAULTID",""); g_ordinal=envu("DISP_ORDINAL",0);
  for(int i=0;i<8;i++){char n[16];snprintf(n,sizeof(n),"DISP_PC%d",i+1);uint64_t v=envu(n,0);if(v)g_pc[g_npc++]=v;}
  load_disasm();
  const char*p=getenv("DISP_TRACE"); if(p&&*p){g_fp=fopen(p,"w"); if(g_fp){fprintf(g_fp,"EventID,ParentEventID,EdgeKind,EventType,Tick,RunID,Model,Context,Timing,Role,FaultID,Tid,Seq,PC,Disasm,OpClass,IqIdx,FuIdx,IQ0Free,IQ1Free,AltIq,Raw,Eff,Applied,ArchSrc,PhysSrc,SrcGen,ArchDst,PhysDst,DstGen,ProducerSeq,Value,EffAddr,LqIdx,PredTaken,PredTarg,ActualTaken,ActualTarg,Status,HeadSeq,SquashSeq,Note\n");fflush(g_fp);}}
  Ev e; e.type="RUN_START"; e.edge="ROOT"; e.note="model="+g_model+";role="+g_role+";ordinal="+std::to_string(g_ordinal); emit(e);
  atexit([]{DispFI::finish();});
}
inline bool fire(){return g_role=="fault"&&!g_fired&&g_ordinal>0&&g_elig==g_ordinal;}
o3::CPU* cpuf(DynInst*d){return d?dynamic_cast<o3::CPU*>(d->getCpuPtr()):nullptr;}
bool isint(PhysRegIdPtr r){return r&&r->classValue()==IntRegClass;}
uint64_t regval(DynInst*d,PhysRegIdPtr r){o3::CPU*c=cpuf(d);if(!c||!isint(r))return 0;return c->physRegFile().getReg(r);}
} // anon
bool DispFI::enabled(){init();return !g_off;}
bool DispFI::isTarget(const DynInst*d){init();if(g_off||!d)return false;uint64_t pc=pcreg(d);for(uint64_t i=0;i<g_npc;i++)if(g_pc[i]==pc)return true;return false;}
void DispFI::setDispatchContext(DynInst*d,ThreadID tid,const char*s,InstSeqNum head){
  init(); if(g_off)return; g_ctxmap[(int)tid]={s?s:"NA",(uint64_t)head};
  if(!d||!isTarget(d))return; if(d->isSquashed())return;
  Ev e; e.type="DISPATCH_ADMISSION"; e.d=d; e.status=g_ctxmap[(int)tid].status;
  e.raw=1; e.eff=1; e.parent=g_dec.count(d->seqNum)?g_dec[d->seqNum]:0; e.note="head_seq="+std::to_string(head); emit(e);
}
int DispFI::iqRouteDecision(DynInst*d,int ni,int ai,unsigned nf,unsigned af,int nq,int op,uint64_t cap){
  init(); if(g_off||!d||g_model!="M001")return ni;
  if(!isTarget(d)||d->isSquashed())return ni;
  if(!(ni==0&&ai>=0&&nf>0&&af>0&&cap))return ni;
  uint64_t sq=d->seqNum; if(!m1_seen.insert(sq).second)return ni;
  g_elig++; g_state[sq]=1; Ev e; e.type="IQ_ROUTE_DECISION"; e.parent=g_dec.count(sq)?g_dec[sq]:0; e.d=d; e.iq=ni; e.alt=ai; e.iq0=nf; e.iq1=af;
  e.raw=nf; e.eff=nf; e.status=g_ctxmap[(int)d->threadNumber].status;
  e.note="normal_iq="+std::to_string(ni)+";alt_iq="+std::to_string(ai)+";normal_free="+std::to_string(nf)+";alt_free="+std::to_string(af)+";n_iq="+std::to_string(nq)+";op_class="+std::to_string(op)+";fu_capable="+std::to_string((int)cap)+";elig="+std::to_string(g_elig);
  uint64_t ev=emit(e); g_dec[sq]=ev;
  if(fire()){g_fired=true;g_applied=1;g_fault_seq=sq;Ev a;a.type="FAULT_APPLIED_IQ_OWNER";a.edge="PROC";a.parent=ev;a.d=d;a.iq=ni;a.alt=ai;a.raw=ni;a.eff=ai;a.status=e.status;a.note="owner IQ0->IQ1";g_fault_ev=emit(a);return ai;}
  return ni;
}
unsigned DispFI::admissionQuery(IQUnit*iq,DynInst*d,unsigned raw,bool cap){
  init(); if(g_off||!d||g_model!="M003")return raw; (void)iq;
  if(!isTarget(d)||d->isSquashed())return raw; if(raw==0||!cap)return raw;
  uint64_t sq=d->seqNum;
  if(m3_seen.count(sq)){ if((int64_t)sq==(int64_t)g_fault_seq&&!m3_req){m3_req=true;Ev r;r.type="ADMISSION_REQUERY";r.edge="RES";r.parent=g_block.count(sq)?g_block[sq]:g_fault_ev;r.d=d;r.raw=raw;r.eff=raw;r.status=g_ctxmap[(int)d->threadNumber].status;r.note="retry admission query returns real capacity";emit(r);} return raw; }
  m3_seen.insert(sq); g_elig++; g_state[sq]=1; Ev e; e.type="IQ_ADMIT_QUERY"; e.parent=g_dec.count(sq)?g_dec[sq]:0; e.d=d; e.raw=raw; e.eff=raw; e.status=g_ctxmap[(int)d->threadNumber].status; e.note="raw_free="+std::to_string(raw)+";capable=1;elig="+std::to_string(g_elig);
  uint64_t ev=emit(e); g_dec[sq]=ev;
  if(fire()){g_fired=true;g_applied=1;g_fault_seq=sq;Ev a;a.type="FAULT_APPLIED_IQ_FALSE_FULL";a.parent=ev;a.d=d;a.raw=raw;a.eff=0;a.status=e.status;a.note="reported full while raw>0";g_fault_ev=emit(a);return 0;}
  return raw;
}
bool DispFI::lqFullDecision(DynInst*d,bool rawf,uint64_t lqf,uint64_t iqf){
  init(); if(g_off||!d||g_model!="M002")return rawf;
  if(!isTarget(d)||d->isSquashed())return rawf; if(rawf||lqf==0||iqf==0)return rawf;
  uint64_t sq=d->seqNum;
  if(m2_seen.count(sq)){ if((int64_t)sq==(int64_t)g_fault_seq&&!m2_req){m2_req=true;Ev r;r.type="ADMISSION_REQUERY";r.edge="RES";r.parent=g_block.count(sq)?g_block[sq]:g_fault_ev;r.d=d;r.raw=0;r.eff=0;r.status=g_ctxmap[(int)d->threadNumber].status;r.note="retry lqFull predicate raw=false";emit(r);} return rawf; }
  m2_seen.insert(sq); g_elig++; g_state[sq]=1; Ev e; e.type="LQ_FULL_DECISION"; e.parent=g_dec.count(sq)?g_dec[sq]:0; e.d=d; e.raw=0; e.eff=0; e.status=g_ctxmap[(int)d->threadNumber].status; e.note="raw_lq_full=0;lq_free="+std::to_string(lqf)+";iq_free="+std::to_string(iqf)+";elig="+std::to_string(g_elig);
  uint64_t ev=emit(e); g_dec[sq]=ev;
  if(fire()){g_fired=true;g_applied=1;g_fault_seq=sq;Ev a;a.type="FAULT_APPLIED_LQ_FALSE_FULL";a.parent=ev;a.d=d;a.raw=0;a.eff=1;a.status=e.status;a.note="effective lqFull true (raw false)";g_fault_ev=emit(a);return true;}
  return rawf;
}
void DispFI::onDestRename(DynInst*d,ThreadID tid){
  init(); if(g_off||!d)return; bool tgt=isTarget(d); bool chain=g_chain.count(d->seqNum)>0;
  for(int i=0;i<(int)d->numDestRegs();i++){PhysRegIdPtr r=d->renamedDestIdx(i);if(!r)continue;
    int c=(int)r->classValue(),x=(int)r->index(); if(c<0||c>=kC||x<0||x>=kP)continue;
    g_gen[c][x]++; Own&o=g_own[c][x]; o.seq=d->seqNum;o.gen=g_gen[c][x];o.arch=(int)d->destRegIdx(i).index();o.aver=++g_archver[o.arch];o.valid=true;
    if(tgt){ g_tgt_arch[o.arch]=d->seqNum;
      Ev e;e.type="RENAME_DEST";e.d=d;e.parent=g_last.count(d->seqNum)?g_last[d->seqNum]:0;e.adst=o.arch;e.pdst=x;e.pdgen=o.aver;e.note="target dest;physgen="+std::to_string(o.gen);emit(e);
    } else if(g_tgt_arch.count(o.arch)){
      g_chain.insert(d->seqNum);
      Ev e;e.type="RENAME_OVERWRITE";e.edge="DATA";e.d=d;e.parent=g_last.count(d->seqNum)?g_last[d->seqNum]:0;
      e.adst=o.arch;e.pdst=x;e.pdgen=o.aver;e.pseq=(int64_t)g_tgt_arch[o.arch];
      e.note="arch reg redefined with new phys version;physgen="+std::to_string(o.gen)+";target_seq="+std::to_string(g_tgt_arch[o.arch]);
      emit(e);
    } else if(chain){
      Ev e;e.type="RENAME_DEST";e.d=d;e.parent=g_last.count(d->seqNum)?g_last[d->seqNum]:0;e.adst=o.arch;e.pdst=x;e.pdgen=o.aver;e.note="chain dest;physgen="+std::to_string(o.gen);emit(e);
    } }
  if(tgt)g_chain.insert(d->seqNum);
}
void DispFI::onSrcRename(DynInst*d,ThreadID tid){
  init(); if(g_off||!d)return;
  bool tgt=isTarget(d); bool consumed=false; std::string srcs;
  for(int i=0;i<(int)d->numSrcRegs();i++){
    PhysRegIdPtr r=d->renamedSrcIdx(i); if(!r)continue;
    int c=(int)r->classValue(),x=(int)r->index(); if(c<0||c>=kC||x<0||x>=kP)continue;
    Own&o=g_own[c][x];
    bool match=o.valid&&o.gen==g_gen[c][x]&&o.seq!=d->seqNum;
    srcs+="s"+std::to_string(i)+":a"+std::to_string((int)d->srcRegIdx(i).index())+",p"+std::to_string(x)+",g"+std::to_string(o.valid?o.aver:0)+";";
    if(match){ bool inc=(g_chain.count(o.seq)>0)||(o.seq==g_fault_seq);
      if(inc){ Ev e; e.type="DEP_ESTABLISH"; e.edge="DATA"; e.d=d;
        e.parent=g_last.count(o.seq)?g_last[o.seq]:0;
        e.asrc=(int)d->srcRegIdx(i).index(); e.psrc=x; e.psgen=o.aver;
        e.pseq=(int64_t)o.seq; e.status=g_ctxmap[(int)d->threadNumber].status;
        e.note="src_idx="+std::to_string(i)+";producer_arch="+std::to_string(o.arch);
        emit(e); consumed=true; } }
  }
  if(tgt||consumed){ if(consumed)g_chain.insert(d->seqNum);
    Ev e; e.type="RENAME_SRC"; e.d=d; e.parent=g_last.count(d->seqNum)?g_last[d->seqNum]:0;
    e.status=g_ctxmap[(int)d->threadNumber].status; e.note=srcs; emit(e); }
}
void DispFI::onIQInsert(DynInst*d,int iq){
  init(); if(g_off||!d)return; bool tr=isTarget(d)||g_chain.count(d->seqNum);
  if(tr){ g_state[d->seqNum]=5; Ev e; e.type="IQ_INSERT"; e.edge="PROC"; e.d=d;
    e.parent=g_last.count(d->seqNum)?g_last[d->seqNum]:0; e.iq=iq; e.status=g_ctxmap[(int)d->threadNumber].status;
    e.note="actual IQ owner insert"; emit(e); if(isTarget(d))g_chain.insert(d->seqNum); }
  Ev a; a.type="IQ_INSERT_ALL"; a.d=d; a.iq=iq; a.note="global insert marker"; emit(a,false);
}
void DispFI::onBlock(ThreadID tid,const char*reason,const DynInst*cd){
  init(); if(g_off)return; DynInst*d=const_cast<DynInst*>(cd); if(!d)return;
  bool tr=isTarget(d)||g_chain.count(d->seqNum); if(!tr)return;
  if(g_state[d->seqNum]!=3) g_state[d->seqNum]=2; Ev e; e.type="DISPATCH_BLOCK"; e.edge="RES"; e.d=d;
  e.parent=g_dec.count(d->seqNum)?g_dec[d->seqNum]:0; e.status=g_ctxmap[(int)tid].status;
  e.note=reason?reason:""; uint64_t ev=emit(e); g_block[d->seqNum]=ev;
}
void DispFI::onBlockFeedback(ThreadID tid,const DynInst*cd,const char*reason){
  init(); if(g_off)return; DynInst*d=const_cast<DynInst*>(cd); if(!d)return;
  if(!(isTarget(d)||g_chain.count(d->seqNum)))return;
  Ev e; e.type="BLOCK_FEEDBACK_TO_RENAME"; e.edge="RES"; e.d=d;
  e.parent=g_block.count(d->seqNum)?g_block[d->seqNum]:0; e.status=g_ctxmap[(int)tid].status;
  e.note=std::string("toRename.iewUnblock=false;")+(reason?reason:""); emit(e);
}
void DispFI::onSkidInsertInst(DynInst*d){
  init(); if(g_off||!d)return; if(!(isTarget(d)||g_chain.count(d->seqNum)))return;
  g_state[d->seqNum]=3; Ev e; e.type="SKID_INSERT"; e.edge="RES"; e.d=d;
  e.parent=g_block.count(d->seqNum)?g_block[d->seqNum]:(g_dec.count(d->seqNum)?g_dec[d->seqNum]:0); e.status=g_ctxmap[(int)d->threadNumber].status;
  e.note="instruction moved to skid buffer"; emit(e);
}
void DispFI::onUnblock(ThreadID tid){
  init(); if(g_off)return; Ev e; e.type="DISPATCH_UNBLOCK"; e.edge="RES";
  e.sq=g_fault_seq; e.haseq=true; e.seqov=g_fault_seq; e.parent=g_block.count(g_fault_seq)?g_block[g_fault_seq]:0;
  e.status=g_ctxmap[(int)tid].status; e.note="normal unblock path"; emit(e);
}
void DispFI::onSkidRemove(DynInst*d){
  init(); if(g_off||!d)return; if(!(isTarget(d)||g_chain.count(d->seqNum)))return;
  if(g_state.count(d->seqNum)&&g_state[d->seqNum]==3){
    Ev e; e.type="SKID_REMOVE"; e.edge="RES"; e.d=d;
    e.parent=g_block.count(d->seqNum)?g_block[d->seqNum]:0; e.status=g_ctxmap[(int)d->threadNumber].status;
    e.note="retrying from skid"; emit(e);
    g_state[d->seqNum]=4; Ev r; r.type="DISPATCH_RETRY"; r.edge="RES"; r.d=d;
    r.parent=e.parent; r.status=e.status; r.note="same DynInstSeqNum retry"; emit(r);
  }
}
void DispFI::onLQInsert(DynInst*d,int64_t lq){
  init(); if(g_off||!d)return;
  if(isTarget(d)||g_chain.count(d->seqNum)){ Ev e; e.type="LQ_INSERT"; e.edge="PROC"; e.d=d; e.lqidx=lq;
    e.parent=g_last.count(d->seqNum)?g_last[d->seqNum]:0; e.status=g_ctxmap[(int)d->threadNumber].status;
    e.note="LSQUnit::insertLoad"; emit(e); if(isTarget(d))g_chain.insert(d->seqNum); }
  Ev a; a.type="LQ_INSERT_ALL"; a.d=d; a.lqidx=lq; a.note="global load insert marker"; emit(a,false);
}
void DispFI::onIssue(DynInst*d,int iq,int fu){
  init(); if(g_off||!d)return; bool tr=isTarget(d)||g_chain.count(d->seqNum); if(!tr)return;
  std::string note="iq="+std::to_string(iq)+";fu="+std::to_string(fu);
  char b[96];
  for(int i=0;i<(int)d->numSrcRegs();i++){PhysRegIdPtr r=d->renamedSrcIdx(i);if(!r)continue;int c=(int)r->classValue(),x=(int)r->index();int av=(c>=0&&c<kC&&x>=0&&x<kP)?g_own[c][x].aver:0;snprintf(b,sizeof(b),";s%d:a%d,p%d,g%d",i,(int)d->srcRegIdx(i).index(),x,av);note+=b;if(isint(r)){uint64_t v=regval(d,r);snprintf(b,sizeof(b),",v0x%" PRIx64,v);note+=b;}}
  for(int i=0;i<(int)d->numDestRegs();i++){PhysRegIdPtr r=d->renamedDestIdx(i);if(!r)continue;int c=(int)r->classValue(),x=(int)r->index();int av=(c>=0&&c<kC&&x>=0&&x<kP)?g_own[c][x].aver:0;snprintf(b,sizeof(b),";d%d:a%d,p%d,g%d",i,(int)d->destRegIdx(i).index(),x,av);note+=b;}
  Ev e; e.type="ISSUE"; e.edge="PROC"; e.d=d; e.iq=iq; e.fu=fu;
  e.parent=g_last.count(d->seqNum)?g_last[d->seqNum]:0; e.status=g_ctxmap[(int)d->threadNumber].status; e.note=note; emit(e);
}
void DispFI::onExecute(DynInst*d){
  init(); if(g_off||!d)return; if(!(isTarget(d)||g_chain.count(d->seqNum)))return;
  Ev e; e.type="EXECUTE"; e.edge="PROC"; e.d=d; e.parent=g_last.count(d->seqNum)?g_last[d->seqNum]:0;
  e.status=g_ctxmap[(int)d->threadNumber].status; std::string note="result"; char b[128];
  for(int i=0;i<(int)d->numDestRegs();i++){PhysRegIdPtr r=d->renamedDestIdx(i);if(!r)continue;int c=(int)r->classValue(),x=(int)r->index();int av=(c>=0&&c<kC&&x>=0&&x<kP)?g_own[c][x].aver:0;snprintf(b,sizeof(b),";d%d:a%d,p%d,g%d",i,(int)d->destRegIdx(i).index(),x,av);note+=b;if(isint(r)){uint64_t v=regval(d,r);snprintf(b,sizeof(b),",v0x%" PRIx64,v);note+=b;e.hasval=true;e.value=v;}}
  if(d->isLoad()){if(d->effAddrValid()){e.hasaddr=true;e.addr=(uint64_t)d->effAddr;}else if(d->physEffAddr){e.hasaddr=true;e.addr=(uint64_t)d->physEffAddr;}}
  e.note=note; emit(e);
}
void DispFI::onWriteback(DynInst*d){
  init(); if(g_off||!d)return; if(!(isTarget(d)||g_chain.count(d->seqNum)))return;
  Ev e; e.type="WRITEBACK"; e.edge="PROC"; e.d=d; e.parent=g_last.count(d->seqNum)?g_last[d->seqNum]:0;
  e.status=g_ctxmap[(int)d->threadNumber].status; std::string note="writeback"; char b[160];
  for(int i=0;i<(int)d->numDestRegs();i++){PhysRegIdPtr r=d->renamedDestIdx(i);if(!r)continue;int c=(int)r->classValue(),x=(int)r->index();int av=(c>=0&&c<kC&&x>=0&&x<kP)?g_own[c][x].aver:0;snprintf(b,sizeof(b),";d%d:a%d,p%d,g%d",i,(int)d->destRegIdx(i).index(),x,av);note+=b;if(isint(r)){uint64_t v=regval(d,r);snprintf(b,sizeof(b),",v0x%" PRIx64,v);note+=b;e.hasval=true;e.value=v;}}
  if(d->isLoad()){e.lqidx=(int64_t)d->lqIdx; if(d->effAddrValid()){e.hasaddr=true;e.addr=(uint64_t)d->effAddr;}else if(d->physEffAddr){e.hasaddr=true;e.addr=(uint64_t)d->physEffAddr;}}
  e.note=note; emit(e);
  if(d->isLoad()){Ev l;l.type="LQ_LOAD_DATA";l.edge="PROC";l.d=d;l.parent=g_last.count(d->seqNum)?g_last[d->seqNum]:0;l.lqidx=(int64_t)d->lqIdx;if(d->effAddrValid()){l.hasaddr=true;l.addr=(uint64_t)d->effAddr;}l.hasval=e.hasval;l.value=e.value;l.note="load data returned";emit(l);}
}
void DispFI::onCommit(DynInst*d){
  init(); if(g_off||!d)return; bool tr=isTarget(d)||g_chain.count(d->seqNum); if(!tr)return;
  Ev e; e.type="COMMIT"; e.edge="PROC"; e.d=d; e.parent=g_last.count(d->seqNum)?g_last[d->seqNum]:0;
  e.status=g_ctxmap[(int)d->threadNumber].status; e.note="committed"; emit(e);
  if(d->isControl()){
    Ev b; b.type="BRANCH_COMMIT"; b.edge="CTRL"; b.d=d; b.parent=g_last.count(d->seqNum)?g_last[d->seqNum]:0;
    b.predt=d->readPredTaken()?1:0; b.haspt=true; b.predtarg=(uint64_t)d->readPredTarg().instAddr();
    bool mp=d->mispredicted(); b.actt=mp?(!b.predt):b.predt; b.hasat=true;
    auto bt=d->branchTarget(); b.acttarg=bt?(uint64_t)bt->instAddr():0;
    b.status=g_ctxmap[(int)d->threadNumber].status; b.note=std::string("mispredicted=")+(mp?"1":"0"); emit(b);
  }
}
void DispFI::onBranchSquash(DynInst*d,ThreadID tid){
  init(); if(g_off||!d)return; Ev b; b.type="BRANCH_SQUASH"; b.edge="CTRL"; b.d=d; b.sq=d->seqNum;
  b.predt=d->readPredTaken()?1:0; b.haspt=true; b.predtarg=(uint64_t)d->readPredTarg().instAddr();
  bool mp=d->mispredicted(); b.actt=mp?(!b.predt):b.predt; b.hasat=true;
  auto bt=d->branchTarget(); b.acttarg=bt?(uint64_t)bt->instAddr():0;
  b.status=g_ctxmap[(int)tid].status;
  b.note=std::string("branch redirect;mispredicted=")+(mp?"1":"0")+";squash_boundary_seq="+std::to_string((uint64_t)d->seqNum); emit(b);
}
void DispFI::onSquash(DynInst*d,const char*reason){
  init(); if(g_off||!d)return; if(!(isTarget(d)||g_chain.count(d->seqNum)))return;
  g_state[d->seqNum]=6; Ev e; e.type="SQUASH_CLEANUP"; e.edge="CTRL"; e.d=d;
  e.parent=g_last.count(d->seqNum)?g_last[d->seqNum]:0; e.status=g_ctxmap[(int)d->threadNumber].status;
  e.note=reason?reason:""; emit(e);
}
void DispFI::onSquashRange(ThreadID tid,InstSeqNum done,const char*reason){
  init(); if(g_off)return;
  for(int c=0;c<kC;c++)for(int x=0;x<kP;x++){Own&o=g_own[c][x];if(o.valid&&(int64_t)o.seq>(int64_t)done)o.valid=false;}
  Ev e; e.type="SQUASH_RANGE"; e.edge="CTRL"; e.sq=done;
  e.parent=g_block.count(g_fault_seq)?g_block[g_fault_seq]:0; e.status=g_ctxmap[(int)tid].status;
  e.note=reason?reason:""; emit(e);
}
void DispFI::finish(){
  if(g_off)return; Ev e; e.type="RUN_END"; e.edge="ROOT"; e.raw=(int64_t)g_elig; e.eff=(int64_t)g_applied;
  e.note="events="+std::to_string(g_ev)+";eligible="+std::to_string(g_elig)+";applied="+std::to_string(g_applied)+";fault_seq="+std::to_string(g_fault_seq)+";fault_event="+std::to_string(g_fault_ev); emit(e);
  if(g_fp){fflush(g_fp);fclose(g_fp);g_fp=nullptr;}
}
}}
