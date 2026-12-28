/* RNU clean-start injector: deterministic, full producer-consumer tracing. */
#include "cpu/o3/rnu_fi.hh"
#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>
#include "arch/arm/regs/int.hh"
#include "arch/generic/isa.hh"
#include "cpu/o3/cpu.hh"
#include "cpu/o3/dyn_inst.hh"
#include "cpu/o3/free_list.hh"
#include "cpu/o3/rename.hh"
#include "cpu/o3/rename_map.hh"
#include "cpu/o3/scoreboard.hh"
#include "sim/eventq.hh"

namespace gem5 { namespace o3 {
namespace {
constexpr int kMaxClass = 8;
constexpr int kMaxPhys = 1024;
enum Kind : uint8_t { K_UNKNOWN = 0, K_ARCH_INIT = 1, K_INSN = 2, K_UNASSIGNED = 3 };
struct Tag { uint64_t epoch = 0; uint64_t owner = 0; uint8_t kind = K_UNKNOWN; };
Tag g_tag[kMaxClass][kMaxPhys];

FILE *g_fp = nullptr;
std::string g_model, g_role, g_runid, g_ctx, g_timing;
uint64_t g_ordinal = 0, g_eligible = 0, g_event = 0, g_batch = 0;
bool g_inited = false, g_applied = false;
uint64_t g_fault_seq = 0, g_fault_event = 0;
uint64_t g_pc1 = 0, g_pc2 = 0, g_pc3 = 0, g_pc4 = 0, g_arch = 11;
uint64_t g_release_tick = 0, g_due_tick = 0;
uint64_t g_deferred_pending = 0, g_deferred_created = 0, g_deferred_fired = 0;
uint64_t g_stall_events = 0;
UnifiedFreeList *g_fl = nullptr;
Scoreboard *g_sb = nullptr;
const RegClass *g_int_rc = nullptr;
std::unordered_map<uint64_t, uint64_t> g_prod_event;
std::unordered_map<uint64_t, uint64_t> g_last_event;
std::unordered_map<uint64_t, uint64_t> g_exec_event;
std::unordered_set<InstSeqNum> g_committed;

// M002
bool m2_pending = false, m2_inject = false;
UnifiedRenameMap *m2_front = nullptr;
const RegClass *m2_rc = nullptr;
RegIndex m2_idx = 0;
PhysRegIdPtr m2_pnew = nullptr, m2_palt = nullptr, m2_pold = nullptr;
InstSeqNum m2_producer = 0;
uint64_t m2_batch = 0, m2_producer_event = 0;

// M004
bool g_squash_mispredict = false;
InstSeqNum g_branch_sn = 0, g_done_sn = 0;
Addr g_branch_pc = 0;
ThreadID g_squash_tid = 0;
uint64_t g_mispredict_event = 0;
struct WrongWriter { InstSeqNum seq; PhysRegIdPtr tag; uint64_t epoch; bool exec; };
std::vector<WrongWriter> g_wrong;

uint64_t emit(const char *, uint64_t, uint64_t, InstSeqNum, ThreadID, int,
              PhysRegIdPtr, bool, bool, uint64_t, uint64_t, const std::string &);

uint64_t env_u64(const char *n, uint64_t d) {
    const char *s = std::getenv(n);
    return (s && *s) ? std::strtoull(s, nullptr, 0) : d;
}
std::string env_str(const char *n, const char *d) {
    const char *s = std::getenv(n);
    return (s && *s) ? std::string(s) : std::string(d);
}
std::string esc(const std::string &s) {
    std::string o;
    o.reserve(s.size() + 2);
    o.push_back('"');
    for (char c : s) {
        if (c == '"') { o.push_back('"'); o.push_back('"'); }
        else if (c == '\n' || c == '\r') o.push_back(' ');
        else o.push_back(c);
    }
    o.push_back('"');
    return o;
}
void init() {
    if (g_inited) return;
    g_inited = true;
    g_model = env_str("RNU_MODEL", "");
    if (g_model.empty()) return;
    g_role = env_str("RNU_ROLE", "fault");
    g_runid = env_str("RNU_RUNID", "RUN");
    g_ctx = env_str("RNU_CTX", "");
    g_timing = env_str("RNU_TIMING", "NA");
    g_ordinal = env_u64("RNU_ORDINAL", 0);
    g_pc1 = env_u64("RNU_PC", 0);
    g_pc2 = env_u64("RNU_PC2", 0);
    g_pc3 = env_u64("RNU_PC3", 0);
    g_pc4 = env_u64("RNU_PC4", 0);
    g_arch = env_u64("RNU_ARCH", 11);
    const char *p = std::getenv("RNU_TRACE");
    if (p && *p) {
        g_fp = std::fopen(p, "w");
        if (g_fp) {
            std::fprintf(g_fp, "EventID,ParentEventID,EventType,Tick,Pc,Seq,Tid,"
                "Batch,Arch,Cls,Phys,Epoch,OwnerSeq,OwnerKind,Ready,Free,"
                "Inflight,Value,Aux,Note\n");
            std::fflush(g_fp);
        } else {
            std::fprintf(stderr, "RNUI: cannot open trace %s\n", p);
        }
    }
}
inline int cls_of(PhysRegIdPtr r) { return r ? (int)r->classValue() : -1; }
inline int idx_of(PhysRegIdPtr r) { return r ? (int)r->index() : -1; }
inline bool valid_tag(PhysRegIdPtr r) {
    int c = cls_of(r), i = idx_of(r);
    return c >= 0 && c < kMaxClass && i >= 0 && i < kMaxPhys;
}
uint64_t epoch_of(PhysRegIdPtr r) { return valid_tag(r) ? g_tag[cls_of(r)][idx_of(r)].epoch : 0; }
uint64_t owner_of(PhysRegIdPtr r) { return valid_tag(r) ? g_tag[cls_of(r)][idx_of(r)].owner : 0; }
const char *kind_of(PhysRegIdPtr r) {
    if (!valid_tag(r)) return "NONE";
    switch (g_tag[cls_of(r)][idx_of(r)].kind) {
      case K_ARCH_INIT: return "ARCH_INIT";
      case K_INSN: return "INSN";
      case K_UNASSIGNED: return "UNASSIGNED";
      default: return "UNKNOWN";
    }
}
bool is_free(PhysRegIdPtr r) {
    return (g_fl && valid_tag(r)) ? g_fl->isFree((RegClassType)cls_of(r), r) : false;
}
bool is_ready(PhysRegIdPtr r) { return (g_sb && r) ? g_sb->getReg(r) : false; }
void mark_arch_init(PhysRegIdPtr r) {
    if (!valid_tag(r)) return;
    Tag &t = g_tag[cls_of(r)][idx_of(r)];
    if (t.owner == 0 && t.epoch == 0 && !is_free(r)) t.kind = K_ARCH_INIT;
}
uint64_t key_of(PhysRegIdPtr r) {
    if (!valid_tag(r)) return 0;
    return ((uint64_t)cls_of(r) << 56) ^ ((uint64_t)idx_of(r) << 32) ^
           (epoch_of(r) & 0xffffffffULL);
}
uint64_t pc_of(const DynInstPtr &i) { return i ? (uint64_t)i->pcState().instAddr() : 0; }
uint64_t fail_event(const DynInst *i) { return i ? g_last_event[(uint64_t)i->seqNum] : 0; }
uint64_t fail_event(const DynInstPtr &i) { return i ? g_last_event[(uint64_t)i->seqNum] : 0; }

uint64_t emit(const char *type, uint64_t parent, uint64_t pc, InstSeqNum sn,
              ThreadID tid, int arch, PhysRegIdPtr reg, bool ready_hint,
              bool free_hint, uint64_t val, uint64_t aux,
              const std::string &note) {
    if (!g_fp) return 0;
    uint64_t id = ++g_event;
    if (parent >= id) { parent = 0; }
    int cl = cls_of(reg), ph = idx_of(reg);
    int rd = reg ? (is_ready(reg) ? 1 : 0) : (ready_hint ? 1 : 0);
    int fr = reg ? (is_free(reg) ? 1 : 0) : (free_hint ? 1 : 0);
    std::fprintf(g_fp,
        "%" PRIu64 ",%" PRIu64 ",%s,%" PRIu64 ",0x%" PRIx64 ",%" PRIu64
        ",%d,%" PRIu64 ",%d,%d,%d,%" PRIu64 ",%" PRIu64 ",%s,%d,%d,%d,"
        "%" PRIu64 ",%" PRIu64 ",%s\n",
        id, parent, esc(type).c_str(), (uint64_t)curTick(), pc,
        (uint64_t)sn, (int)tid, g_batch, arch, cl, ph, epoch_of(reg),
        owner_of(reg), esc(kind_of(reg)).c_str(), rd, fr, 0, val, aux,
        esc(note).c_str());
    std::fflush(g_fp);
    return id;
}

} // anonymous namespace

bool RNUI::enabled() {
    init();
    if (g_model.empty()) return false;
    if (g_event == 0) {
        char n[256];
        std::snprintf(n, sizeof(n),
            "run=%s model=%s role=%s ordinal=%llu ctx=%s timing=%s arch=%llu",
            g_runid.c_str(), g_model.c_str(), g_role.c_str(),
            (unsigned long long)g_ordinal, g_ctx.c_str(), g_timing.c_str(),
            (unsigned long long)g_arch);
        emit("RUN_START", 0, 0, 0, 0, -1, nullptr, true, false, 0, 0, n);
    }
    return true;
}

void RNUI::onAlloc(int cls, PhysRegIdPtr reg) {
    if (!enabled() || !reg) return;
    int c = (int)reg->classValue();
    int i = (int)reg->index();
    if (c < 0 || c >= kMaxClass || i < 0 || i >= kMaxPhys) return;
    ++g_tag[c][i].epoch;
    g_tag[c][i].owner = 0;
    g_tag[c][i].kind = K_UNASSIGNED;
    emit("ALLOC", 0, 0, 0, 0, -1, reg, false, false,
         g_tag[c][i].epoch, g_fl ? g_fl->numFreeRegs((RegClassType)c) : 0,
         "freelist pop");
}
void RNUI::onFree(int cls, PhysRegIdPtr reg) {
    if (!enabled() || !reg) return;
    emit("FREE", 0, 0, 0, 0, -1, reg, true, true,
         epoch_of(reg),
         g_fl ? g_fl->numFreeRegs((RegClassType)(int)reg->classValue()) : 0,
         "freelist push");
}
bool watched_pc(uint64_t pc) {
    return pc && (pc == g_pc1 || pc == g_pc2 || pc == g_pc3 || pc == g_pc4);
}
bool trace_inst(const DynInst *i, PhysRegIdPtr r) {
    if (!i) return false;
    return (r && r->classValue() == IntRegClass) ||
           watched_pc((uint64_t)i->pcState().instAddr()) ||
           (g_fault_seq && i->seqNum == g_fault_seq);
}
void RNUI::onSrcRead(DynInst *inst, int idx, PhysRegIdPtr reg, uint64_t val) {
    if (!enabled() || !inst || !reg || !trace_inst(inst, reg)) return;
    mark_arch_init(reg);
    uint64_t parent = 0;
    auto it = g_prod_event.find(key_of(reg));
    if (it != g_prod_event.end()) parent = it->second;
    char note[96];
    std::snprintf(note, sizeof(note), "srcidx=%d producer_seq=%llu", idx,
                  (unsigned long long)owner_of(reg));
    uint64_t id = emit("SRC_READ", parent, pc_of(inst), inst->seqNum,
                       inst->threadNumber, (int)inst->srcRegIdx(idx).index(),
                       reg, true, false, val, owner_of(reg), note);
    g_last_event[inst->seqNum] = id;
}
void RNUI::onExecute(DynInst *inst, bool ok) {
    if (!enabled() || !inst) return;
    PhysRegIdPtr r = inst->numDestRegs() ? inst->renamedDestIdx(0) : nullptr;
    if (!trace_inst(inst, r)) return;
    uint64_t id = emit("EXECUTE", fail_event(inst), pc_of(inst), inst->seqNum,
                       inst->threadNumber, -1, nullptr, true, false,
                       ok ? 0 : 1, 0, "execute");
    g_exec_event[inst->seqNum] = id;
    g_last_event[inst->seqNum] = id;
}
void RNUI::onWriteback(DynInst *inst) {
    if (!enabled() || !inst) return;
    PhysRegIdPtr r = inst->numDestRegs() ? inst->renamedDestIdx(0) : nullptr;
    if (!trace_inst(inst, r)) return;
    uint64_t v = 0;
    int a = -1;
    for (int d = 0; d < (int)inst->numDestRegs(); ++d) {
        if (inst->renamedDestIdx(d)->classValue() == IntRegClass) {
            r = inst->renamedDestIdx(d);
            a = (int)inst->flattenedDestIdx(d).index();
            v = static_cast<CPU *>(inst->getCpuPtr())->getReg(r, inst->threadNumber);
            break;
        }
    }
    uint64_t parent = g_exec_event.count(inst->seqNum) ?
                      g_exec_event[inst->seqNum] : fail_event(inst);
    uint64_t id = emit("WRITEBACK", parent, pc_of(inst), inst->seqNum,
                       inst->threadNumber, a, r, true, false, v, 0,
                       "writeback to PRF");
    g_last_event[inst->seqNum] = id;
}
void RNUI::onSquashInst(DynInst *inst) {
    if (!enabled() || !inst) return;
    if (!trace_inst(inst, nullptr) && inst->seqNum != g_fault_seq) return;
    uint64_t id = emit("SQUASH_INST", fail_event(inst), pc_of(inst),
                       inst->seqNum, inst->threadNumber, -1, nullptr,
                       false, false, 0, 0, "dyninst squashed");
    g_last_event[inst->seqNum] = id;
}
void RNUI::onCommit(DynInst *inst) {
    if (!enabled() || !inst) return;
    PhysRegIdPtr r = inst->numDestRegs() ? inst->renamedDestIdx(0) : nullptr;
    if (!trace_inst(inst, r) && inst->seqNum != g_fault_seq) return;
    g_committed.insert(inst->seqNum);
    uint64_t v = 0; int a = -1;
    for (int d = 0; d < (int)inst->numDestRegs(); ++d) {
        if (inst->renamedDestIdx(d)->classValue() == IntRegClass) {
            r = inst->renamedDestIdx(d);
            a = (int)inst->flattenedDestIdx(d).index();
            v = static_cast<CPU *>(inst->getCpuPtr())->getReg(r, inst->threadNumber);
            break;
        }
    }
    uint64_t id = emit("COMMIT", fail_event(inst), pc_of(inst), inst->seqNum,
                       inst->threadNumber, a, r, true, false, v, 0,
                       "architectural commit");
    g_last_event[inst->seqNum] = id;
}

void RNUI::onBeforeSrcRename(Rename *, const DynInstPtr &, ThreadID) {}
void RNUI::onAfterSrcRename(Rename *rn, const DynInstPtr &inst, ThreadID tid) {
    if (!enabled() || !inst) return;
    g_fl = rn->rnuiFreeList(); g_sb = rn->rnuiScoreboard();
    if (!g_int_rc) g_int_rc = inst->tcBase()->getIsaPtr()->regClasses()[IntRegClass];

    if (g_model == "M002" && m2_pending) {
        bool same_batch = (g_batch == m2_batch);
        int x11 = -1;
        for (int i = 0; i < (int)inst->numSrcRegs(); ++i) {
            const RegId &sr = inst->srcRegIdx(i);
            if (sr.classValue() == IntRegClass && sr.index() == 11) { x11 = i; break; }
        }
        if (same_batch && x11 >= 0) {
            PhysRegIdPtr cap = inst->renamedSrcIdx(x11);
            uint64_t ev = emit("M002_CONSUMER_CAPTURE", m2_producer_event,
                               pc_of(inst), inst->seqNum, tid, 11, cap,
                               true, false, cap ? static_cast<CPU *>(inst->getCpuPtr())->getReg(cap, tid) : 0,
                               m2_palt ? (uint64_t)m2_palt->index() : 0,
                               m2_inject ? "fault_window" : "count_only");
            if (m2_inject && cap == m2_palt) {
                g_applied = true; g_fault_seq = inst->seqNum;
                uint64_t cid = emit("M002_FAULT_CONFIRMED", ev, pc_of(inst),
                    inst->seqNum, tid, 11, cap, true, false,
                    static_cast<CPU *>(inst->getCpuPtr())->getReg(cap, tid), 0,
                    "consumer captured Palt; injection applied once");
                g_fault_event = cid;
            }
            if (m2_inject) {
                RegId x11r = ArmISA::int_reg::X11.flatten(
                    *inst->tcBase()->getIsaPtr());
                m2_front->setEntry(x11r, m2_pnew);
                PhysRegIdPtr now = m2_front->lookup(x11r);
                emit("M002_RAT_RESTORE", ev, pc_of(inst), inst->seqNum, tid,
                     11, now, true, false, m2_pnew ? (uint64_t)m2_pnew->index() : 0,
                     0, "front RAT[X11] restored to Pnew");
            }
            m2_pending = m2_inject = false; m2_front = nullptr;
            m2_pnew = m2_palt = m2_pold = nullptr;
            return;
        }
        if (m2_inject && m2_front && m2_pnew) {
            RegId x11r = ArmISA::int_reg::X11.flatten(
                *inst->tcBase()->getIsaPtr());
            m2_front->setEntry(x11r, m2_pnew);
        }
        emit("M002_WINDOW_REVOKED", m2_producer_event, pc_of(inst),
             inst->seqNum, tid, 11, nullptr, false, false, g_batch, m2_batch,
             same_batch ? "next instruction does not read X11"
                        : "producer is last instruction of batch");
        m2_pending = m2_inject = false; m2_front = nullptr;
        m2_pnew = m2_palt = m2_pold = nullptr;
        return;
    }

    if (g_model == "M001" && pc_of(inst) == g_pc1) {
        if (inst->numSrcRegs() < 2) return;
        PhysRegIdPtr t0 = inst->renamedSrcIdx(0), t1 = inst->renamedSrcIdx(1);
        if (!t0 || !t1 || t0->classValue() != IntRegClass ||
            t1->classValue() != IntRegClass || t0->index() == t1->index()) return;
        if (!inst->readySrcIdx(0) || !inst->readySrcIdx(1)) return;
        if (g_fl->isFree(IntRegClass, t0) || g_fl->isFree(IntRegClass, t1)) return;
        uint64_t v0 = static_cast<CPU *>(inst->getCpuPtr())->getReg(t0, tid), v1 = static_cast<CPU *>(inst->getCpuPtr())->getReg(t1, tid);
        if (v0 == v1) return;
        mark_arch_init(t0); mark_arch_init(t1);
        ++g_eligible;
        char note[160];
        std::snprintf(note, sizeof(note),
            "ordinal=%llu t0=%d/%llu/%llu t1=%d/%llu/%llu values=%llu/%llu",
            (unsigned long long)g_eligible, t0->index(),
            (unsigned long long)epoch_of(t0), (unsigned long long)owner_of(t0),
            t1->index(), (unsigned long long)epoch_of(t1),
            (unsigned long long)owner_of(t1), (unsigned long long)v0,
            (unsigned long long)v1);
        uint64_t el = emit("M001_ELIGIBLE", 0, pc_of(inst), inst->seqNum, tid,
                           11, t0, true, false, v0, v1, note);
        if (g_role == "fault" && g_ordinal == g_eligible && !g_applied) {
            g_applied = true; g_fault_seq = inst->seqNum;
            uint64_t pre = emit("M001_PRE_BINDING", el, pc_of(inst),
                inst->seqNum, tid, 11, t1, true, false, v1, v0,
                "before swap: slot0=t0 slot1=t1");
            inst->renamedSrcIdx(0, t1); inst->renamedSrcIdx(1, t0);
            uint64_t inj = emit("M001_INJECT_SWAP", pre, pc_of(inst),
                inst->seqNum, tid, 11, t1, true, false, v1, v0,
                "state-changing: swapped slot0/slot1");
            g_fault_event = inj;
            emit("M001_POST_BINDING", inj, pc_of(inst), inst->seqNum, tid,
                 inst->srcRegIdx(0).index(), inst->renamedSrcIdx(0), true,
                 false, static_cast<CPU *>(inst->getCpuPtr())->getReg(inst->renamedSrcIdx(0), tid),
                 static_cast<CPU *>(inst->getCpuPtr())->getReg(inst->renamedSrcIdx(1), tid),
                 "after swap: slot0 reads t1 slot1 reads t0");
        }
    }
}

void RNUI::onAfterDestRename(Rename *rn, const DynInstPtr &inst, ThreadID tid) {
    if (!enabled() || !inst) return;
    g_fl = rn->rnuiFreeList(); g_sb = rn->rnuiScoreboard();
    if (!g_int_rc) g_int_rc = inst->tcBase()->getIsaPtr()->regClasses()[IntRegClass];
    bool did_int_dest = false;
    for (int d = 0; d < (int)inst->numDestRegs(); ++d) {
        PhysRegIdPtr nr = inst->renamedDestIdx(d);
        const RegId &flat = inst->flattenedDestIdx(d);
        if (!nr || flat.classValue() != IntRegClass || did_int_dest) continue;
        did_int_dest = true;
        int c = cls_of(nr), i = idx_of(nr);
        if (c >= 0 && c < kMaxClass && i >= 0 && i < kMaxPhys) {
            g_tag[c][i].owner = inst->seqNum;
            g_tag[c][i].kind = K_INSN;
        }
        uint64_t prev = 0;
        if (d < (int)inst->numDestRegs()) {
            PhysRegIdPtr pr = inst->prevDestIdx(d);
            prev = pr ? (uint64_t)pr->index() : 0;
        }
        uint64_t id = emit("DEST_RENAME", fail_event(inst), pc_of(inst),
            inst->seqNum, tid, (int)flat.index(), nr, false, false,
            inst->seqNum, prev, "dest tag bound; owner=seq");
        g_prod_event[key_of(nr)] = id;
        g_last_event[inst->seqNum] = id;
    }
    if (!did_int_dest) return;

    if (g_model == "M002" && pc_of(inst) == g_pc1) {
        for (int d = 0; d < (int)inst->numDestRegs(); ++d) {
            const RegId &flat = inst->flattenedDestIdx(d);
            if (flat.classValue() != IntRegClass || flat.index() != 11) continue;
            PhysRegIdPtr pnew = inst->renamedDestIdx(d);
            PhysRegIdPtr pold = inst->prevDestIdx(d);
            auto isa = inst->tcBase()->getIsaPtr();
            RegId x19 = ArmISA::int_reg::X19.flatten(*isa);
            RegId x11 = ArmISA::int_reg::X11.flatten(*isa);
            UnifiedRenameMap *front = rn->rnuiRenameMap(tid);
            PhysRegIdPtr palt = front->lookup(x19);
            UnifiedRenameMap &cm = rn->rnuiCpu()->commitRenameMapAccess()[tid];
            PhysRegIdPtr c19 = cm.lookup(x19), c11 = cm.lookup(x11);
            if (!pnew || !pold || !palt) return;
            if (pnew == pold || palt == pnew || palt == pold) return;
            if (g_fl->isFree(IntRegClass, palt)) return;
            if (!g_sb->getReg(palt)) return;
            mark_arch_init(palt);
            ++g_eligible;
            char note[220];
            std::snprintf(note, sizeof(note),
                "ordinal=%llu pnew=%d/%llu pold=%d/%llu palt=%d/%llu/%llu "
                "frontX11=%d committedX19=%d committedX11=%d",
                (unsigned long long)g_eligible, pnew->index(),
                (unsigned long long)epoch_of(pnew), pold->index(),
                (unsigned long long)epoch_of(pold), palt->index(),
                (unsigned long long)epoch_of(palt), (unsigned long long)owner_of(palt),
                front->lookup(x11) ? front->lookup(x11)->index() : -1,
                c19 ? c19->index() : -1, c11 ? c11->index() : -1);
            uint64_t el = emit("M002_PRODUCER", g_last_event[inst->seqNum],
                pc_of(inst), inst->seqNum, tid, 11, pnew, true, false,
                (uint64_t)palt->index(), (uint64_t)pold->index(), note);
            bool inject = (g_role == "fault" && g_ordinal == g_eligible &&
                           !g_applied);
            if (inject) {
                uint64_t pre = emit("M002_PRE_PUBLISH", el, pc_of(inst),
                    inst->seqNum, tid, 11, pnew, true, false,
                    (uint64_t)pnew->index(), (uint64_t)palt->index(),
                    "before wrong publish");
                front->setEntry(x11, palt);
                PhysRegIdPtr now = front->lookup(x11);
                uint64_t inj = emit("M002_INJECT_PUBLISH", pre, pc_of(inst),
                    inst->seqNum, tid, 11, now, true, false,
                    now ? (uint64_t)now->index() : 0,
                    (uint64_t)pnew->index(),
                    "state-changing: front RAT[X11]=Palt for this batch");
                g_fault_event = inj;
            }
            m2_pending = true; m2_inject = inject;
            m2_front = front; m2_rc = &flat.regClass(); m2_idx = flat.index();
            m2_pnew = pnew; m2_palt = palt; m2_pold = pold;
            m2_producer = inst->seqNum; m2_batch = g_batch;
            m2_producer_event = el;
            return;
        }
    }
    if (g_model == "M004" && pc_of(inst) == g_pc2) {
        for (int d = 0; d < (int)inst->numDestRegs(); ++d) {
            const RegId &flat = inst->flattenedDestIdx(d);
            if (flat.classValue() != IntRegClass || flat.index() != 11) continue;
            PhysRegIdPtr p = inst->renamedDestIdx(d);
            g_wrong.push_back({inst->seqNum, p, epoch_of(p), false});
            emit("M004_WRONG_WRITER_RENAMED", g_last_event[inst->seqNum],
                 pc_of(inst), inst->seqNum, tid, 11, p, false, false,
                 epoch_of(p), (uint64_t)owner_of(p),
                 "wrong-path X11 writer renamed");
            return;
        }
    }
    if (g_model == "M003" && g_deferred_pending > 0) {
        emit("M003_RENAME_REQUEST", g_last_event[inst->seqNum], pc_of(inst),
             inst->seqNum, tid, -1, nullptr, false, false,
             g_fl->numFreeRegs(IntRegClass), g_deferred_pending,
             "rename request while deferred Pold pending");
    }
}

void RNUI::onEndRenameBatch(Rename *rn, ThreadID tid) {
    if (!enabled()) return;
    ++g_batch;
    if (g_model == "M002" && m2_pending) {
        if (m2_inject && m2_front && m2_pnew && g_int_rc) {
            RegId x11(*g_int_rc, 11);
            m2_front->setEntry(x11, m2_pnew);
        }
        emit("M002_WINDOW_REVOKED", m2_producer_event, 0, m2_producer, tid,
             11, m2_pnew, true, false, 0, 0,
             "producer was last instruction of batch");
        m2_pending = m2_inject = false; m2_front = nullptr;
        m2_pnew = m2_palt = m2_pold = nullptr;
    }
}

int refs_in_map(UnifiedRenameMap *m, PhysRegIdPtr r) {
    if (!m || !g_int_rc || !r) return 0;
    int n = 0;
    for (int i = 0; i < 32; ++i)
        if (m->lookup(RegId(*g_int_rc, i)) == r) ++n;
    return n;
}

class DeferredReleaseEvent : public Event {
  public:
    UnifiedFreeList *fl = nullptr;
    PhysRegIdPtr reg = nullptr;
    uint64_t epoch = 0, due = 0, rel_tick = 0;
    InstSeqNum sn = 0;
    ThreadID tid = 0;
    void process() override { RNUI::fireDeferred(this); }
    const char *description() const override { return "RNUIDeferredRelease"; }
};

bool RNUI::maybeDeferRelease(Rename *rn, ThreadID tid, InstSeqNum commitSn,
                             const RegId &archReg, PhysRegIdPtr pold) {
    if (!enabled() || g_model != "M003" || !pold) return false;
    if (archReg.classValue() != IntRegClass || archReg.index() != 11) return false;
    g_fl = rn->rnuiFreeList(); g_sb = rn->rnuiScoreboard();
    if (g_fl->isFree(IntRegClass, pold)) return false;
    UnifiedRenameMap *front = rn->rnuiRenameMap(tid);
    UnifiedRenameMap &cm = rn->rnuiCpu()->commitRenameMapAccess()[tid];
    int frefs = refs_in_map(front, pold), crefs = refs_in_map(&cm, pold);
    unsigned hrefs = rn->rnuiHistoryRefCount(tid, pold, commitSn);
    uint64_t free_n = g_fl->numFreeRegs(IntRegClass);
    if (frefs || crefs || hrefs) {
        emit("M003_NOT_ELIGIBLE", 0, 0, commitSn, tid, 11, pold, true, false,
             free_n, (uint64_t)(frefs + crefs + hrefs),
             "Pold still referenced; not eligible");
        return false;
    }
    mark_arch_init(pold);
    ++g_eligible;
    char note[220];
    std::snprintf(note, sizeof(note),
        "ordinal=%llu pold=%d epoch=%llu owner=%llu front_refs=%d "
        "committed_refs=%d history_refs=%d free=%llu",
        (unsigned long long)g_eligible, pold->index(),
        (unsigned long long)epoch_of(pold), (unsigned long long)owner_of(pold),
        frefs, crefs, hrefs, (unsigned long long)free_n);
    uint64_t el = emit("M003_ELIGIBLE", 0, 0, commitSn, tid, 11, pold,
                       true, false, free_n, (uint64_t)hrefs, note);
    if (g_role == "fault" && g_ordinal == g_eligible && !g_applied) {
        uint64_t period = (uint64_t)rn->rnuiCpu()->clockPeriod();
        uint64_t release_tick = (uint64_t)curTick();
        uint64_t due = release_tick + 8ULL * period;
        auto *ev = new DeferredReleaseEvent();
        ev->fl = g_fl; ev->reg = pold; ev->epoch = epoch_of(pold);
        ev->due = due; ev->rel_tick = release_tick; ev->sn = commitSn; ev->tid = tid;
        rn->rnuiCpu()->schedule(ev, (Tick)due);
        ++g_deferred_pending; ++g_deferred_created;
        uint64_t inj = emit("M003_INJECT_DEFER", el, 0, commitSn, tid, 11,
            pold, true, false, release_tick, due,
            "state-changing: normal addReg suppressed; due=release+8*clockPeriod");
        g_fault_event = inj;
        g_applied = true; g_fault_seq = commitSn;
        return true;
    }
    emit("M003_RELEASE_NORMAL", el, 0, commitSn, tid, 11, pold, true, false,
         free_n, 0, "normal immediate addReg");
    return false;
}

void RNUI::fireDeferred(DeferredReleaseEvent *ev) {
    if (!ev) return;
    --g_deferred_pending; ++g_deferred_fired;
    bool same_epoch = (epoch_of(ev->reg) == ev->epoch);
    bool already_free = ev->fl->isFree(IntRegClass, ev->reg);
    if (!same_epoch || already_free) {
        emit("M003_DEFER_REJECT", g_fault_event, 0, ev->sn, ev->tid, 11,
             ev->reg, true, already_free, ev->epoch, epoch_of(ev->reg),
             "revalidation failed; no addReg");
        delete ev; return;
    }
    ev->fl->addReg(ev->reg);
    emit("M003_ADDREG", g_fault_event, 0, ev->sn, ev->tid, 11, ev->reg,
         true, true, ev->due, ev->fl->numFreeRegs(IntRegClass),
         "exactly one addReg at due tick");
    delete ev;
}

void RNUI::onCanRenameBlock(Rename *rn, const DynInstPtr &inst, ThreadID tid) {
    if (!enabled() || g_model != "M003" || g_deferred_pending == 0) return;
    g_fl = rn->rnuiFreeList();
    ++g_stall_events;
    emit("M003_CANRENAME_STALL", 0, pc_of(inst), inst ? inst->seqNum : 0, tid,
         -1, nullptr, false, false, g_fl->numFreeRegs(IntRegClass),
         g_deferred_pending, "canRename blocked while deferred Pold pending");
}

bool RNUI::onSquashHistoryEntry(Rename *rn, ThreadID tid, InstSeqNum hseq,
                                const RegId &arch, PhysRegIdPtr newPhys,
                                PhysRegIdPtr prevPhys, bool mispredict,
                                InstSeqNum branchSn, Addr branchPc) {
    if (!enabled() || g_model != "M004") return false;
    g_fl = rn->rnuiFreeList(); g_sb = rn->rnuiScoreboard();
    bool is_x11 = arch.classValue() == IntRegClass && arch.index() == 11;
    bool mp = mispredict || g_squash_mispredict;
    Addr bpc = branchPc ? branchPc : g_branch_pc;
    bool pc_ok = (g_pc4 == 0) || (bpc == g_pc4);
    WrongWriter *ww = nullptr;
    if (is_x11 && newPhys != prevPhys) {
        for (auto &w : g_wrong) {
            if (w.seq == hseq && w.tag == newPhys &&
                w.epoch == epoch_of(newPhys)) { ww = &w; break; }
        }
    }
    bool wrote = ww && g_exec_event.count(ww->seq) && !g_committed.count(ww->seq) &&
                 is_ready(newPhys);
    bool target = mp && pc_ok && is_x11 && newPhys != prevPhys && wrote;
    char note[220];
    std::snprintf(note, sizeof(note),
        "hseq=%llu prev=%d new=%d epoch=%llu owner=%llu writer_seq=%llu "
        "writer_exec=%d committed=%d ready=%d target=%d restored=%d "
        "branch_sn=%llu cutoff=%llu",
        (unsigned long long)hseq, prevPhys ? prevPhys->index() : -1,
        newPhys ? newPhys->index() : -1, (unsigned long long)epoch_of(newPhys),
        (unsigned long long)owner_of(newPhys),
        ww ? (unsigned long long)ww->seq : 0ULL,
        ww ? (g_exec_event.count(ww->seq) ? 1 : 0) : 0,
        g_committed.count(hseq) ? 1 : 0, is_ready(newPhys) ? 1 : 0,
        target ? 1 : 0, target ? 0 : 1, (unsigned long long)g_branch_sn,
        (unsigned long long)g_done_sn);
    uint64_t he = emit("M004_HISTORY_ENTRY", g_mispredict_event, 0, hseq, tid,
                       (int)arch.index(), newPhys, true, false,
                       (uint64_t)(prevPhys ? prevPhys->index() : 0),
                       (uint64_t)epoch_of(newPhys), note);
    if (!target) return false;
    ++g_eligible;
    char en[160];
    std::snprintf(en, sizeof(en), "ordinal=%llu target_history=%llu",
                  (unsigned long long)g_eligible, (unsigned long long)hseq);
    uint64_t el = emit("M004_ELIGIBLE", he, 0, hseq, tid, 11, newPhys,
                       true, false, (uint64_t)epoch_of(newPhys), 1, en);
    if (g_role == "fault" && g_ordinal == g_eligible && !g_applied) {
        uint64_t inj = emit("M004_INJECT_SUPPRESS", el, 0, hseq, tid, 11,
            newPhys, true, false, (uint64_t)epoch_of(newPhys), 1,
            "state-changing: front-map restore and paired Pwrong free skipped");
        g_fault_event = inj;
        g_applied = true; g_fault_seq = hseq;
        return true;
    }
    return false;
}

void RNUI::noteSquashSignal(bool mispredict, ThreadID tid, InstSeqNum doneSn,
                            InstSeqNum branchSn, Addr branchPc) {
    if (!enabled()) return;
    g_squash_mispredict = mispredict; g_done_sn = doneSn;
    g_branch_sn = branchSn; g_branch_pc = branchPc; g_squash_tid = tid;
    if (g_model == "M004") {
        if (mispredict) {
            g_mispredict_event = emit("M004_MISPREDICT", 0, (uint64_t)branchPc,
                branchSn, tid, -1, nullptr, false, false,
                (uint64_t)doneSn, 0, "real branch mispredict");
        } else {
            emit("M004_NONMISPRED_SQUASH", 0, 0, doneSn, tid, -1, nullptr,
                 false, false, 0, 0, "non-mispredict squash");
        }
    }
}
void RNUI::clearSquashSignal() { g_squash_mispredict = false; }

} // namespace o3
} // namespace gem5
