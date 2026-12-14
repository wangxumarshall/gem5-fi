/* DISP deterministic Dispatch fault injector + propagation tracer. */
#include "cpu/o3/disp_fi.hh"

#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <unordered_map>
#include <unordered_set>

#include "cpu/o3/dyn_inst.hh"
#include "cpu/o3/inst_queue.hh"
#include "cpu/reg_class.hh"
#include "sim/eventq.hh"

namespace gem5 {
namespace o3 {

namespace {

FILE *g_fp = nullptr;
bool g_init = false, g_disabled = true;
std::string g_model, g_role, g_runid, g_ctx, g_timing, g_faultid;
uint64_t g_ordinal = 0, g_npc = 0, g_pc[8] = {0};
uint64_t g_ev = 0, g_elig = 0, g_applied = 0;
bool g_fired = false;

std::unordered_set<uint64_t> m1_seen, m2_seen, m3_seen;
std::unordered_set<uint64_t> m3_retry_emitted;
std::unordered_map<uint64_t, uint64_t> g_dec_ev;
std::unordered_map<uint64_t, uint64_t> g_last_ev;

uint64_t g_fault_seq = 0;
uint64_t g_fault_ev = 0;

struct Prod { uint64_t seq = 0, ev = 0, arch = 0; int cls = -1, idx = -1; };
std::unordered_map<uint64_t, Prod> g_prod;

uint64_t env_u64(const char *n, uint64_t d) {
    const char *s = std::getenv(n);
    return (s && *s) ? std::strtoull(s, nullptr, 0) : d;
}
std::string env_str(const char *n, const char *d) {
    const char *s = std::getenv(n);
    return (s && *s) ? std::string(s) : std::string(d);
}
std::string q(const std::string &s) {
    std::string o = "\"";
    for (char c : s) {
        if (c == '"') o += "\"\"";
        else if (c == '\n' || c == '\r') o += ' ';
        else o += c;
    }
    o += '"';
    return o;
}
uint64_t pcreg(const DynInst *d) {
    return d ? (uint64_t)d->pcState().instAddr() : 0;
}
uint64_t pkey(int cls, int idx) {
    return ((uint64_t)(uint32_t)cls << 32) | (uint32_t)idx;
}

uint64_t emit(const char *type, uint64_t parent, const DynInst *d,
              int iq_idx, unsigned iq0free, unsigned iq1free,
              int alt_iq, int64_t raw, int64_t eff, const std::string &note) {
    uint64_t id = ++g_ev;
    if (!g_fp) return id;
    uint64_t seq = d ? (uint64_t)d->seqNum : 0;
    int tid = d ? (int)d->threadNumber : -1;
    uint64_t pc = pcreg(d);
    int opc = d ? (int)d->opClass() : -1;
    std::fprintf(g_fp,
        "%" PRIu64 ",%" PRIu64 ",%s,%" PRIu64 ",%s,%s,%s,%s,%s,%s,%d,%" PRIu64
        ",0x%" PRIx64 ",%d,%d,%u,%u,%d,%" PRId64 ",%" PRId64 ",%u,%s\n",
        id, parent, type, (uint64_t)curTick(),
        g_runid.c_str(), g_model.c_str(), g_ctx.c_str(), g_timing.c_str(),
        g_role.c_str(), g_faultid.c_str(), tid, seq, pc, opc,
        iq_idx, iq0free, iq1free, alt_iq, raw, eff, g_applied, q(note).c_str());
    std::fflush(g_fp);
    if (d) {
        g_last_ev[seq] = id;
        if (g_dec_ev.find(seq) == g_dec_ev.end()) g_dec_ev[seq] = id;
    }
    return id;
}

void disp_init() {
    if (g_init) return;
    g_init = true;
    g_model = env_str("DISP_MODEL", "");
    if (g_model.empty()) { g_disabled = true; return; }
    g_disabled = false;
    g_role = env_str("DISP_ROLE", "fault");
    g_runid = env_str("DISP_RUNID", "RUN");
    g_ctx = env_str("DISP_CTX", "");
    g_timing = env_str("DISP_TIMING", "NA");
    g_faultid = env_str("DISP_FAULTID", "");
    g_ordinal = env_u64("DISP_ORDINAL", 0);
    for (int i = 0; i < 8; i++) {
        char nm[16]; std::snprintf(nm, sizeof(nm), "DISP_PC%d", i + 1);
        uint64_t v = env_u64(nm, 0);
        if (v) g_pc[g_npc++] = v;
    }
    const char *p = std::getenv("DISP_TRACE");
    if (p && *p) {
        g_fp = std::fopen(p, "w");
        if (!g_fp) { std::fprintf(stderr, "DispFI: cannot open %s\n", p); }
        else {
            std::fprintf(g_fp, "EventID,ParentEventID,EventType,Tick,RunID,"
                "Model,Context,Timing,Role,FaultID,Tid,Seq,PC,OpClass,IqIdx,"
                "IQ0Free,IQ1Free,AltIq,Raw,Eff,Applied,Note\n");
            std::fflush(g_fp);
        }
    }
    emit("RUN_START", 0, nullptr, -1, 0, 0, -1, 0, 0,
         "model=" + g_model + ";role=" + g_role + ";ordinal=" +
         std::to_string(g_ordinal) + ";npc=" + std::to_string(g_npc));
    std::atexit([](){ DispFI::finish(); });
}

inline bool fire_now(uint64_t elig) {
    return g_role == "fault" && !g_fired && g_ordinal > 0 && elig == g_ordinal;
}

void add_prod(DynInst *d, uint64_t ev) {
    if (!d) return;
    for (int i = 0; i < d->numDestRegs(); i++) {
        PhysRegIdPtr r = d->renamedDestIdx(i);
        if (!r) continue;
        Prod p; p.seq = d->seqNum; p.ev = ev; p.cls = (int)r->classValue();
        p.idx = (int)r->index();
        RegId a = d->destRegIdx(i); p.arch = (uint64_t)a.index();
        g_prod[pkey(p.cls, p.idx)] = p;
    }
}

} // namespace

bool DispFI::enabled() { disp_init(); return !g_disabled; }

bool DispFI::isTarget(const DynInst *d) {
    disp_init();
    if (g_disabled || !d) return false;
    uint64_t pc = pcreg(d);
    for (uint64_t i = 0; i < g_npc; i++) if (g_pc[i] == pc) return true;
    return false;
}

int DispFI::iqRouteDecision(DynInst *d, int normal_idx, int alt_idx,
                            unsigned normal_free, unsigned alt_free,
                            int num_iq, int op_class, uint64_t fu_capable) {
    disp_init();
    if (g_disabled || !d) return normal_idx;
    if (g_model != "M001") return normal_idx;
    if (!isTarget(d) || d->isSquashed()) return normal_idx;
    bool elig = (normal_idx == 0 && alt_idx >= 0 && normal_free > 0 &&
                 alt_free > 0 && fu_capable);
    if (!elig) return normal_idx;
    uint64_t seq = d->seqNum;
    if (!m1_seen.insert(seq).second) return normal_idx;
    g_elig++;
    char note[256];
    std::snprintf(note, sizeof(note),
        "normal_iq=%d;alt_iq=%d;normal_free=%u;alt_free=%u;n_iq=%d;"
        "op_class=%d;fu_capable=%" PRIu64 ";eligible_ordinal=%" PRIu64,
        normal_idx, alt_idx, normal_free, alt_free, num_iq, op_class,
        fu_capable, g_elig);
    uint64_t ev = emit("IQ_ROUTE_DECISION", 0, d, normal_idx, normal_free,
                       alt_free, alt_idx, (int64_t)normal_free,
                       (int64_t)normal_free, note);
    g_dec_ev[seq] = ev;
    if (fire_now(g_elig)) {
        g_fired = true; g_applied = 1; g_fault_seq = seq;
        g_fault_ev = emit("FAULT_APPLIED_IQ_OWNER", ev, d, normal_idx,
                          normal_free, alt_free, alt_idx, normal_idx,
                          alt_idx, "IQ owner pointer IQ0 -> IQ1");
        return alt_idx;
    }
    return normal_idx;
}

unsigned DispFI::admissionQuery(IQUnit *iq, DynInst *d, unsigned raw_free,
                                bool capable) {
    disp_init();
    if (g_disabled || !d) return raw_free;
    if (g_model != "M003") return raw_free;
    if (!isTarget(d) || d->isSquashed()) return raw_free;
    uint64_t seq = d->seqNum;
    if (raw_free == 0 || !capable) return raw_free;
    if (m3_seen.find(seq) != m3_seen.end()) {
        if ((int64_t)seq == (int64_t)g_fault_seq &&
            m3_retry_emitted.insert(seq).second) {
            emit("IQ_ADMIT_QUERY_RETRY", g_fault_ev, d, -1, raw_free, 0, -1,
                 (int64_t)raw_free, (int64_t)raw_free,
                 "retry admission query returns real capacity");
        }
        return raw_free;
    }
    m3_seen.insert(seq);
    g_elig++;
    char note[256];
    std::snprintf(note, sizeof(note),
        "raw_free=%u;capable=%d;eligible_ordinal=%" PRIu64,
        raw_free, (int)capable, g_elig);
    uint64_t ev = emit("IQ_ADMIT_QUERY", 0, d, -1, raw_free, 0, -1,
                       (int64_t)raw_free, (int64_t)raw_free, note);
    g_dec_ev[seq] = ev;
    if (fire_now(g_elig)) {
        g_fired = true; g_applied = 1; g_fault_seq = seq;
        g_fault_ev = emit("FAULT_APPLIED_IQ_FALSE_FULL", ev, d, -1, raw_free,
                          0, -1, (int64_t)raw_free, 0,
                          "admission reported full while raw_free>0");
        return 0;
    }
    return raw_free;
}

bool DispFI::lqFullDecision(DynInst *d, bool raw_full, uint64_t lq_free,
                            uint64_t iq_free, int dispatch_index) {
    disp_init();
    if (g_disabled || !d) return raw_full;
    if (g_model != "M002") return raw_full;
    if (!isTarget(d) || d->isSquashed()) return raw_full;
    bool elig = (!raw_full && lq_free > 0 && iq_free > 0);
    if (!elig) return raw_full;
    uint64_t seq = d->seqNum;
    if (!m2_seen.insert(seq).second) return raw_full;
    g_elig++;
    char note[256];
    std::snprintf(note, sizeof(note),
        "raw_lq_full=0;lq_free=%" PRIu64 ";iq_free=%" PRIu64
        ";dispatch_index=%d;eligible_ordinal=%" PRIu64,
        lq_free, iq_free, dispatch_index, g_elig);
    uint64_t ev = emit("LQ_FULL_DECISION", 0, d, -1, 0, 0, -1, 0, 0, note);
    g_dec_ev[seq] = ev;
    if (fire_now(g_elig)) {
        g_fired = true; g_applied = 1; g_fault_seq = seq;
        g_fault_ev = emit("FAULT_APPLIED_LQ_FALSE_FULL", ev, d, -1, 0, 0,
                          -1, 0, 1, "effective lqFull -> true (raw false)");
        return true;
    }
    return raw_full;
}

void DispFI::onIQInsert(DynInst *d, int iq_idx) {
    disp_init();
    if (g_disabled || !d) return;
    if (!isTarget(d) && g_prod.empty()) return;
    if (!isTarget(d)) return;
    uint64_t parent = g_fault_ev;
    uint64_t ev = emit("IQ_INSERT", parent, d, iq_idx, 0, 0, -1, 0, 0,
                       "actual IQ owner insert");
    add_prod(d, ev);
}

void DispFI::onBlock(ThreadID tid, const char *reason, const DynInst *cd) {
    disp_init();
    if (g_disabled) return;
    DynInst *d = const_cast<DynInst *>(cd);
    uint64_t parent = d ? g_dec_ev.count(d->seqNum) ? g_dec_ev[d->seqNum] : 0 : 0;
    emit("DISPATCH_BLOCK", parent, d, -1, 0, 0, -1, 0, 0, reason ? reason : "");
}

void DispFI::onUnblock(ThreadID tid) {
    disp_init();
    if (g_disabled) return;
    emit("DISPATCH_UNBLOCK", 0, nullptr, -1, 0, 0, -1, (int64_t)tid, 0,
         "normal unblock path");
}

void DispFI::onSkidInsert(ThreadID tid, unsigned n) {
    disp_init();
    if (g_disabled) return;
    emit("SKID_INSERT", 0, nullptr, -1, 0, 0, -1, (int64_t)tid, (int64_t)n,
         "dispatch blocked; instructions moved to skid buffer");
}

void DispFI::onLQInsert(DynInst *d, int64_t lq_idx) {
    disp_init();
    if (g_disabled || !d) return;
    bool tracked = isTarget(d) || g_last_ev.count(d->seqNum);
    if (!tracked) return;
    uint64_t parent = g_dec_ev.count(d->seqNum) ? g_dec_ev[d->seqNum] : 0;
    emit("LQ_INSERT", parent, d, -1, 0, 0, -1, lq_idx, 0,
         "LSQUnit::insertLoad real insertion");
}

void DispFI::onIssue(DynInst *d, int iq_idx, int fu_idx) {
    disp_init();
    if (g_disabled || !d) return;
    bool target = isTarget(d);
    bool consumed = false;
    uint64_t pedge = 0;
    std::string cnote;
    for (int i = 0; i < d->numSrcRegs(); i++) {
        PhysRegIdPtr r = d->renamedSrcIdx(i);
        if (!r) continue;
        auto it = g_prod.find(pkey((int)r->classValue(), (int)r->index()));
        if (it == g_prod.end() || it->second.seq == d->seqNum) continue;
        RegId a = d->srcRegIdx(i);
        char nb[256];
        std::snprintf(nb, sizeof(nb),
            "src_class=%d;src_phys=%d;src_arch=%d;producer_seq=%" PRIu64
            ";producer_event=%" PRIu64,
            (int)r->classValue(), (int)r->index(), (int)a.index(),
            it->second.seq, it->second.ev);
        cnote = nb;
        pedge = emit("CONSUMER_EDGE", it->second.ev, d, iq_idx, 0, 0, -1,
                     (int64_t)r->classValue(), (int64_t)r->index(), cnote);
        consumed = true;
        break;
    }
    if (target || consumed) {
        uint64_t parent = target ? g_fault_ev : pedge;
        char nb[128];
        std::snprintf(nb, sizeof(nb), "iq_idx=%d;fu_idx=%d;%s", iq_idx, fu_idx,
                      target ? "target-issue" : "consumer-issue");
        uint64_t ev = emit("ISSUE", parent, d, iq_idx, 0, 0, -1,
                           (int64_t)fu_idx, 0, nb);
        if (consumed) add_prod(d, ev);
    }
}

void DispFI::onWriteback(DynInst *d) {
    disp_init();
    if (g_disabled || !d) return;
    if (!isTarget(d) && !g_last_ev.count(d->seqNum)) return;
    uint64_t parent = g_last_ev.count(d->seqNum) ? g_last_ev[d->seqNum] : 0;
    std::string note = "writeback";
    for (int i = 0; i < d->numDestRegs(); i++) {
        PhysRegIdPtr r = d->renamedDestIdx(i);
        if (!r) continue;
        char nb[128];
        std::snprintf(nb, sizeof(nb), ";dest_class=%d;dest_phys=%d",
                      (int)r->classValue(), (int)r->index());
        note += nb;
    }
    emit("WRITEBACK", parent, d, -1, 0, 0, -1, 0, 0, note);
}

void DispFI::onCommit(DynInst *d) {
    disp_init();
    if (g_disabled || !d) return;
    if (!isTarget(d) && !g_last_ev.count(d->seqNum)) return;
    uint64_t parent = g_last_ev.count(d->seqNum) ? g_last_ev[d->seqNum] : 0;
    emit("COMMIT", parent, d, -1, 0, 0, -1, 0, 0, "committed");
}

void DispFI::onSquash(DynInst *d, const char *reason) {
    disp_init();
    if (g_disabled || !d) return;
    if (!isTarget(d) && !g_last_ev.count(d->seqNum)) return;
    uint64_t parent = g_last_ev.count(d->seqNum) ? g_last_ev[d->seqNum] : 0;
    emit("SQUASHED", parent, d, -1, 0, 0, -1, 0, 0, reason ? reason : "");
}

void DispFI::onSquashRange(ThreadID tid, InstSeqNum done, const char *reason) {
    disp_init();
    if (g_disabled) return;
    char nb[160];
    std::snprintf(nb, sizeof(nb), "tid=%d;done_seq=%" PRIu64 ";%s",
                  (int)tid, (uint64_t)done, reason ? reason : "");
    emit("SQUASH_RANGE", 0, nullptr, -1, 0, 0, -1, (int64_t)done, 0, nb);
}

void DispFI::finish() {
    if (g_disabled) return;
    char nb[160];
    std::snprintf(nb, sizeof(nb),
        "events=%" PRIu64 ";eligible=%" PRIu64 ";applied=%" PRIu64
        ";fault_seq=%" PRIu64 ";fault_event=%" PRIu64,
        g_ev, g_elig, g_applied, g_fault_seq, g_fault_ev);
    emit("RUN_END", 0, nullptr, -1, 0, 0, -1, (int64_t)g_elig,
         (int64_t)g_applied, nb);
    if (g_fp) { std::fflush(g_fp); std::fclose(g_fp); g_fp = nullptr; }
}

} // namespace o3
} // namespace gem5
