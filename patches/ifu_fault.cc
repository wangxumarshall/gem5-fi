/*
 * IFU paper-experiment fault controller and propagation tracer.
 *
 * M001 Fetch::fetch local sequential next-PC (P+4 -> P+8)
 * M002 Fetch::processCacheCompletion one 4B slot keeps prior segment word
 * M003 Fetch::fetch decoder-word source slot (target -> donor)
 * M004 Fetch::tick FetchQueue head publish/pop hold (2 O3 cycles)
 *
 * Backend propagation is observed by the read-only IEX tracer in the same
 * binary and joined by DynInst seqNum.
 */

#include "cpu/o3/ifu_fault.hh"

#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <set>
#include <string>
#include <vector>

#include "base/types.hh"
#include "cpu/o3/dyn_inst.hh"
#include "sim/core.hh"

namespace gem5
{
namespace ifu
{

namespace
{

struct LastSegment
{
    bool valid = false;
    Addr base = 0;
    uint64_t epoch = 0;
    uint8_t bytes[64] = {};
};

struct PendingDecoder
{
    bool valid = false;
    Addr pc = 0;
    Addr base = 0;
    uint32_t word = 0;
    unsigned source_offset = 0;
    M003Token m3;
};

struct State
{
    bool initialized = false;
    bool observing = false;
    bool fault_enabled = false;
    std::string model, context, timing_id, run_id, sample_id, pair_id;
    std::string workload, fault_config, oracle_id, seed, gem5_commit;
    std::string elf_sha, config_sha, binary_sha;
    std::string selector_mode = "CENSUS";
    uint64_t select_ordinal = 0;
    uint64_t calibrated_n = 0;
    Addr target_pc = ~0ULL;
    Addr victim_pc = ~0ULL;
    Addr donor_pc = ~0ULL;
    Addr target_segment = ~0ULL;
    Addr roi_start = 0;
    Addr roi_end = ~0ULL;
    FILE *out = nullptr;
    uint64_t next_event_id = 1;
    uint64_t eligible_count = 0;
    uint64_t seen_events = 0;
    uint64_t skip_first = 0;
    uint64_t max_count = 0;
    uint64_t applied_count = 0;
    bool injected_once = false;
    bool timing_satisfied = false;
    uint64_t selected_ordinal = 0;
    uint64_t selected_seq = 0;
    LastSegment last;
    uint64_t segment_epoch = 0;
    PendingDecoder pending;
    bool hold_pending = false;
    uint64_t hold_seq = 0;
    uint64_t hold_due = 0;
    uint64_t hold_start = 0;
    uint64_t counted_seq = 0;
    uint64_t delivered_seq = 0;
    uint64_t hold_release_tick = 0;
    uint64_t hold_count = 0;
    uint64_t cancel_count = 0;
    std::set<uint64_t> counted;
};

State &state();

static inline bool
truthy(const char *v)
{
    return v && (std::strcmp(v, "1") == 0 || std::strcmp(v, "yes") == 0 ||
                 std::strcmp(v, "true") == 0);
}

static inline std::string
envs(const char *k, const char *d = "")
{
    const char *v = std::getenv(k);
    return v ? std::string(v) : std::string(d);
}

static inline uint64_t
envu(const char *k, uint64_t d)
{
    const char *v = std::getenv(k);
    return (v && *v) ? std::strtoull(v, nullptr, 0) : d;
}

static std::string
jstr(const std::string &s)
{
    std::string t;
    t.reserve(s.size() + 8);
    for (char c : s) {
        if (c == '"' || c == '\\')
            t.push_back('\\');
        t.push_back(c);
    }
    return t;
}

static inline uint32_t
load32(const uint8_t *p)
{
    return static_cast<uint32_t>(p[0]) |
           (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) |
           (static_cast<uint32_t>(p[3]) << 24);
}

static inline uint64_t
hashBytes(const uint8_t *p, unsigned n)
{
    uint64_t h = 1469598103934665603ULL;
    for (unsigned i = 0; i < n; ++i) {
        h ^= p[i];
        h *= 1099511628211ULL;
    }
    return h;
}

static inline bool
inRoi(const State &s, Addr pc)
{
    return pc >= s.roi_start && pc < s.roi_end;
}

static uint64_t
emit(const char *event, const std::string &body,
     const std::vector<uint64_t> &parents = {})
{
    State &s = state();
    if (!s.observing || !s.out)
        return 0;
    uint64_t id = s.next_event_id++;
    std::string plist = "[";
    bool first = true;
    for (uint64_t p : parents) {
        if (!p)
            continue;
        char b[32];
        std::snprintf(b, sizeof(b), "%s%" PRIu64, first ? "" : ",", p);
        plist += b;
        first = false;
    }
    plist += "]";
    std::fprintf(
        s.out,
        "{\"schema\":\"ifu-trace-v1\",\"event\":\"%s\",\"tick\":%" PRIu64
        ",\"event_id\":%" PRIu64 ",\"parent_event_ids\":%s,"
        "\"fault_id\":\"%s\",\"model\":\"%s\",\"context\":\"%s\","
        "\"timing_id\":\"%s\",\"run_id\":\"%s\",\"sample_id\":\"%s\","
        "\"pair_id\":\"%s\",\"fault_enabled\":%d,"
        "\"selector_mode\":\"%s\",\"select_ordinal\":%" PRIu64 ","
        "\"calibrated_n\":%" PRIu64 ",\"core\":\"0\"%s%s}\n",
        event, static_cast<uint64_t>(curTick()), id, plist.c_str(),
        jstr(s.fault_config).c_str(), jstr(s.model).c_str(),
        jstr(s.context).c_str(), jstr(s.timing_id).c_str(),
        jstr(s.run_id).c_str(), jstr(s.sample_id).c_str(),
        jstr(s.pair_id).c_str(), s.fault_enabled ? 1 : 0,
        jstr(s.selector_mode).c_str(), s.select_ordinal, s.calibrated_n,
        body.empty() ? "" : ",", body.c_str());
    std::fflush(s.out);
    return id;
}

} // anonymous namespace

namespace {

static void
initState(State &s)
{
    s.model = envs("IFU_MODEL");
    s.context = envs("IFU_CONTEXT");
    s.timing_id = envs("IFU_TIMING_ID");
    s.run_id = envs("IFU_RUN_ID");
    s.sample_id = envs("IFU_SAMPLE_ID");
    s.pair_id = envs("IFU_PAIR_ID");
    s.workload = envs("IFU_WORKLOAD");
    s.fault_config = envs("IFU_FAULT_CONFIG");
    s.oracle_id = envs("IFU_ORACLE_ID");
    s.seed = envs("IFU_SEED", "N/A_DETERMINISTIC");
    s.gem5_commit = envs("IFU_GEM5_COMMIT");
    s.elf_sha = envs("IFU_ELF_SHA256");
    s.config_sha = envs("IFU_CONFIG_SHA256");
    s.binary_sha = envs("IFU_BINARY_SHA256");
    s.selector_mode = envs("IFU_SELECTOR_MODE", "CENSUS");
    s.fault_enabled = truthy(std::getenv("IFU_FAULT_ENABLED"));
    s.target_pc = envu("IFU_TARGET_PC", ~0ULL);
    s.victim_pc = envu("IFU_VICTIM_PC", ~0ULL);
    s.donor_pc = envu("IFU_DONOR_PC", ~0ULL);
    s.target_segment = envu("IFU_TARGET_SEGMENT", ~0ULL);
    s.roi_start = envu("IFU_ROI_START", 0);
    s.roi_end = envu("IFU_ROI_END", ~0ULL);
    s.select_ordinal = envu("IFU_SELECT_ORDINAL", 0);
    s.calibrated_n = envu("IFU_CALIBRATED_N", 0);
    s.skip_first = envu("IFU_SKIP_FIRST", 0);
    s.max_count = envu("IFU_MAX_COUNT", 0);

    const char *path = std::getenv("IFU_TRACE_FILE");
    if (path && *path) {
        s.out = std::fopen(path, "w");
        if (!s.out)
            panic("IFU: cannot open trace '%s'\n", path);
        std::setvbuf(s.out, nullptr, _IOLBF, 0);
        s.observing = true;
        std::atexit([] {
            State &st = state();
            if (!st.out)
                return;
            char body[512];
            std::snprintf(
                body, sizeof(body),
                "\"observed_eligible\":%" PRIu64 ",\"applied_events\":%"
                PRIu64 ",\"injection_applied\":%d,"
                "\"timing_satisfied\":%d,\"timing_selected_ordinal\":%"
                PRIu64 ",\"timing_selected_seq\":%" PRIu64 ","
                "\"hold_count\":%" PRIu64 ",\"cancel_count\":%" PRIu64 ","
                "\"last_segment_epoch\":%" PRIu64 ",\"trace_complete\":1",
                st.eligible_count, st.applied_count,
                st.injected_once ? 1 : 0, st.timing_satisfied ? 1 : 0,
                st.selected_ordinal, st.selected_seq, st.hold_count,
                st.cancel_count, st.segment_epoch);
            emit("run_end", body);
            std::fflush(st.out);
            std::fclose(st.out);
            st.out = nullptr;
        });
    }
    s.initialized = true;
    if (s.observing) {
        char body[2048];
        std::snprintf(
            body, sizeof(body),
            "\"workload\":\"%s\",\"fault_config\":\"%s\","
            "\"oracle_id\":\"%s\",\"seed\":\"%s\","
            "\"gem5_commit\":\"%s\",\"target_pc\":\"0x%016" PRIx64 "\","
            "\"victim_pc\":\"0x%016" PRIx64 "\","
            "\"donor_pc\":\"0x%016" PRIx64 "\","
            "\"target_segment\":\"0x%016" PRIx64 "\","
            "\"roi_start\":\"0x%016" PRIx64 "\","
            "\"roi_end\":\"0x%016" PRIx64 "\",\"elf_sha256\":\"%s\","
            "\"config_sha256\":\"%s\",\"binary_sha256\":\"%s\","
            "\"trace_schema\":\"ifu-trace-v1\"",
            jstr(s.workload).c_str(), jstr(s.fault_config).c_str(),
            jstr(s.oracle_id).c_str(), jstr(s.seed).c_str(),
            jstr(s.gem5_commit).c_str(), s.target_pc, s.victim_pc,
            s.donor_pc, s.target_segment, s.roi_start, s.roi_end,
            jstr(s.elf_sha).c_str(), jstr(s.config_sha).c_str(),
            jstr(s.binary_sha).c_str());
        uint64_t id = s.next_event_id++;
        std::fprintf(
            s.out,
            "{\"schema\":\"ifu-trace-v1\",\"event\":\"run_start\","
            "\"tick\":%" PRIu64 ",\"event_id\":%" PRIu64 ","
            "\"parent_event_ids\":[],\"fault_id\":\"%s\","
            "\"model\":\"%s\",\"context\":\"%s\","
            "\"timing_id\":\"%s\",\"run_id\":\"%s\","
            "\"sample_id\":\"%s\",\"pair_id\":\"%s\","
            "\"fault_enabled\":%d,\"selector_mode\":\"%s\","
            "\"select_ordinal\":%" PRIu64 ",\"calibrated_n\":%" PRIu64 ","
            "\"core\":\"0\",%s}\n",
            static_cast<uint64_t>(curTick()), id,
            jstr(s.fault_config).c_str(), jstr(s.model).c_str(),
            jstr(s.context).c_str(), jstr(s.timing_id).c_str(),
            jstr(s.run_id).c_str(), jstr(s.sample_id).c_str(),
            jstr(s.pair_id).c_str(), s.fault_enabled ? 1 : 0,
            jstr(s.selector_mode).c_str(), s.select_ordinal,
            s.calibrated_n, body);
        std::fflush(s.out);
    }
}

State &
state()
{
    static State *s = nullptr;
    if (!s) {
        s = new State();
        initState(*s);
    }
    return *s;
}

} // anonymous namespace

static inline bool
countEligible(State &s)
{
    ++s.seen_events;
    if (s.seen_events <= s.skip_first)
        return false;
    if (s.max_count && s.eligible_count >= s.max_count)
        return false;
    ++s.eligible_count;
    return true;
}

static inline bool
selected_now(State &s, uint64_t ordinal)
{
    return s.selector_mode == "ORDINAL" && s.select_ordinal != 0 &&
           s.select_ordinal == ordinal;
}

static std::string
instName(o3::DynInst *d)
{
    return d && d->staticInst ? jstr(d->staticInst->getName()) : "";
}

bool
m001MaybeSkip(ThreadID tid, o3::DynInst *d, Addr anchor_pc,
              PCStateBase &next_pc, bool victim_younger_in_queue,
              unsigned fetch_queue_size)
{
    State &s = state();
    if (!s.observing || s.model != "M001" || !d)
        return false;
    if (anchor_pc != s.target_pc || !inRoi(s, anchor_pc))
        return false;
    if (d->isControl() || d->staticInst->isMacroop() ||
        d->staticInst->isMicroop())
        return false;
    const Addr normal_next = next_pc.instAddr();
    if (normal_next != anchor_pc + 4)
        return false;
    if (victim_younger_in_queue)
        return false;

    if (!countEligible(s))
        return false;
    uint64_t ord = s.eligible_count;
    bool sel = selected_now(s, ord);
    char body[768];
    std::snprintf(
        body, sizeof(body),
        "\"seq\":%" PRIu64 ",\"pc\":\"0x%016" PRIx64 "\","
        "\"tid\":%d,\"opcode\":\"%s\",\"anchor_pc\":\"0x%016" PRIx64
        "\",\"normal_next\":\"0x%016" PRIx64 "\","
        "\"victim_pc\":\"0x%016" PRIx64 "\","
        "\"victim_younger_in_queue\":%d,\"fetch_queue_size\":%u,"
        "\"eligible_ordinal\":%" PRIu64 ",\"selected\":%d",
        d->seqNum, anchor_pc, tid, instName(d).c_str(), anchor_pc,
        normal_next, s.victim_pc, victim_younger_in_queue ? 1 : 0,
        fetch_queue_size, ord, sel ? 1 : 0);
    uint64_t eid = emit("anchor_eligible", body);
    if (!sel)
        return false;

    s.selected_ordinal = ord;
    s.selected_seq = d->seqNum;
    s.timing_satisfied = true;
    if (!s.fault_enabled || s.injected_once)
        return false;

    next_pc.set(anchor_pc + 8);
    s.injected_once = true;
    s.applied_count = 1;
    char ib[512];
    std::snprintf(
        ib, sizeof(ib),
        "\"seq\":%" PRIu64 ",\"pc\":\"0x%016" PRIx64 "\","
        "\"tid\":%d,\"before_next\":\"0x%016" PRIx64 "\","
        "\"after_next\":\"0x%016" PRIx64 "\",\"eligible_ordinal\":%"
        PRIu64 ",\"mutation_count\":1",
        d->seqNum, anchor_pc, tid, normal_next, anchor_pc + 8, ord);
    emit("inject", ib, {eid});
    return true;
}

M002Token
m002BeforeFill(ThreadID tid, Addr segment_base, const uint8_t *packet_words,
               const uint8_t *old_buffer, uint64_t request_id,
               Addr request_va, Addr request_pa)
{
    M002Token tok;
    State &s = state();
    if (!s.observing || s.model != "M002")
        return tok;
    if (s.target_segment != ~0ULL && segment_base != s.target_segment)
        return tok;
    if (s.target_pc < segment_base || s.target_pc >= segment_base + 64)
        return tok;
    if (!s.last.valid || s.last.base == segment_base)
        return tok;
    unsigned off = static_cast<unsigned>(s.target_pc - segment_base);
    if (off + 4 > 64 || (off & 3))
        return tok;
    uint32_t old4 = load32(old_buffer + off);
    uint32_t new4 = load32(packet_words + off);
    if (old4 == new4)
        return tok;

    if (!countEligible(s))
        return tok;
    uint64_t ord = s.eligible_count;
    bool sel = selected_now(s, ord);
    char body[1024];
    std::snprintf(
        body, sizeof(body),
        "\"tid\":%d,\"request_id\":%" PRIu64 ",\"request_va\":\"0x%016"
        PRIx64 "\",\"request_pa\":\"0x%016" PRIx64 "\","
        "\"segment_base\":\"0x%016" PRIx64 "\",\"slot_offset\":%u,"
        "\"prev_segment_base\":\"0x%016" PRIx64 "\","
        "\"prev_epoch\":%" PRIu64 ",\"new_epoch\":%" PRIu64 ","
        "\"old4b\":\"0x%08x\",\"packet4b\":\"0x%08x\","
        "\"buffer_before_hash\":\"0x%016" PRIx64 "\","
        "\"eligible_ordinal\":%" PRIu64 ",\"selected\":%d",
        tid, request_id, request_va, request_pa, segment_base, off,
        s.last.base, s.last.epoch, s.segment_epoch + 1, old4, new4,
        hashBytes(old_buffer, 64), ord, sel ? 1 : 0);
    uint64_t eid = emit("fill_eligible", body);
    if (!sel)
        return tok;

    s.selected_ordinal = ord;
    s.timing_satisfied = true;
    if (!s.fault_enabled || s.injected_once)
        return tok;

    tok.active = true;
    tok.event_id = eid;
    tok.offset = off;
    tok.old4b = old4;
    tok.new4b = new4;
    tok.segment_base = segment_base;
    tok.prev_base = s.last.base;
    tok.prev_epoch = s.last.epoch;
    s.injected_once = true;
    s.applied_count = 1;
    return tok;
}

void
m002AfterFill(ThreadID tid, const M002Token &tok, uint8_t *new_buffer)
{
    State &s = state();
    if (!tok.active || !s.observing)
        return;
    new_buffer[tok.offset + 0] = tok.old4b & 0xff;
    new_buffer[tok.offset + 1] = (tok.old4b >> 8) & 0xff;
    new_buffer[tok.offset + 2] = (tok.old4b >> 16) & 0xff;
    new_buffer[tok.offset + 3] = (tok.old4b >> 24) & 0xff;
    char body[640];
    std::snprintf(
        body, sizeof(body),
        "\"tid\":%d,\"segment_base\":\"0x%016" PRIx64 "\","
        "\"slot_offset\":%u,\"installed_word\":\"0x%08x\","
        "\"incoming_packet_word\":\"0x%08x\","
        "\"buffer_after_restore_hash\":\"0x%016" PRIx64 "\","
        "\"mutation_count\":1",
        tid, tok.segment_base, tok.offset, tok.old4b, tok.new4b,
        hashBytes(new_buffer, 64));
    emit("inject", body, {tok.event_id});
}

void
noteAcceptedSegment(ThreadID tid, Addr segment_base, const uint8_t *buffer)
{
    State &s = state();
    s.last.valid = true;
    s.last.base = segment_base;
    s.last.epoch = ++s.segment_epoch;
    std::memcpy(s.last.bytes, buffer, 64);
}

unsigned
m003DonorOffset(Addr segment_base)
{
    State &s = state();
    if (s.donor_pc < segment_base || s.donor_pc >= segment_base + 64)
        return ~0u;
    return static_cast<unsigned>(s.donor_pc - segment_base);
}

M003Token
m003Select(ThreadID tid, Addr logical_pc, Addr segment_base,
           const uint8_t *buffer, unsigned blk_offset, unsigned inst_size,
           unsigned target_off, unsigned donor_off)
{
    M003Token tok;
    State &s = state();
    if (!s.observing || s.model != "M003")
        return tok;
    if (logical_pc != s.target_pc || !inRoi(s, logical_pc) || inst_size != 4)
        return tok;
    if (target_off + 4 > 64 || donor_off + 4 > 64)
        return tok;
    if (target_off != blk_offset * inst_size || (donor_off & 3))
        return tok;
    if (target_off == donor_off)
        return tok;
    uint32_t tw = load32(buffer + target_off);
    uint32_t dw = load32(buffer + donor_off);
    const uint32_t movz_w_mask = 0x7F800000u;
    const uint32_t movz_w_op = 0x52800000u;
    if (tw == 0 || dw == 0 || tw == dw)
        return tok;
    if ((tw & movz_w_mask) != movz_w_op || (dw & movz_w_mask) != movz_w_op)
        return tok;

    if (!countEligible(s))
        return tok;
    uint64_t ord = s.eligible_count;
    bool sel = selected_now(s, ord);
    tok.target_offset = target_off;
    tok.donor_offset = donor_off;
    tok.target_word = tw;
    tok.donor_word = dw;
    tok.segment_base = segment_base;
    char body[768];
    std::snprintf(
        body, sizeof(body),
        "\"tid\":%d,\"pc\":\"0x%016" PRIx64 "\","
        "\"segment_base\":\"0x%016" PRIx64 "\",\"target_offset\":%u,"
        "\"donor_offset\":%u,\"target_word\":\"0x%08x\","
        "\"donor_word\":\"0x%08x\",\"buffer_hash\":\"0x%016" PRIx64 "\","
        "\"eligible_ordinal\":%" PRIu64 ",\"selected\":%d",
        tid, logical_pc, segment_base, target_off, donor_off, tw, dw,
        hashBytes(buffer, 64), ord, sel ? 1 : 0);
    uint64_t eid = emit("word_select_eligible", body);
    tok.event_id = eid;
    if (!sel)
        return tok;

    s.selected_ordinal = ord;
    s.timing_satisfied = true;
    if (!s.fault_enabled || s.injected_once)
        return tok;

    tok.substituted = true;
    s.injected_once = true;
    s.applied_count = 1;
    char ib[512];
    std::snprintf(
        ib, sizeof(ib),
        "\"tid\":%d,\"pc\":\"0x%016" PRIx64 "\","
        "\"before_source_offset\":%u,\"after_source_offset\":%u,"
        "\"target_word\":\"0x%08x\",\"donor_word\":\"0x%08x\","
        "\"buffer_unchanged_hash\":\"0x%016" PRIx64 "\","
        "\"eligible_ordinal\":%" PRIu64 ",\"mutation_count\":1",
        tid, logical_pc, target_off, donor_off, tw, dw,
        hashBytes(buffer, 64), ord);
    emit("inject", ib, {eid});
    return tok;
}

void
noteDecoderWord(ThreadID tid, Addr logical_pc, Addr segment_base,
                uint32_t word, unsigned source_offset, const M003Token &m3)
{
    State &s = state();
    if (!s.observing)
        return;
    if (logical_pc != s.target_pc)
        return;
    s.pending.valid = true;
    s.pending.pc = logical_pc;
    s.pending.base = segment_base;
    s.pending.word = word;
    s.pending.source_offset = source_offset;
    s.pending.m3 = m3;
}

void
noteBuildInst(o3::DynInst *d)
{
    State &s = state();
    if (!s.observing || !d)
        return;
    if (s.pending.valid && s.pending.pc == d->pcState().instAddr()) {
        char body[640];
        std::snprintf(
            body, sizeof(body),
            "\"seq\":%" PRIu64 ",\"pc\":\"0x%016" PRIx64 "\","
            "\"tid\":%d,\"logical_pc\":\"0x%016" PRIx64 "\","
            "\"segment_base\":\"0x%016" PRIx64 "\","
            "\"decoder_input_word\":\"0x%08x\",\"source_offset\":%u,"
            "\"substituted\":%d,\"opcode\":\"%s\"",
            d->seqNum, d->pcState().instAddr(), d->threadNumber,
            s.pending.pc, s.pending.base, s.pending.word,
            s.pending.source_offset, s.pending.m3.substituted ? 1 : 0,
            instName(d).c_str());
        emit("decoder_word", body, {s.pending.m3.event_id});
        s.pending.valid = false;
    }
}

void
m004Cancel(ThreadID tid, const char *reason)
{
    State &s = state();
    if (!s.hold_pending)
        return;
    char body[384];
    std::snprintf(
        body, sizeof(body),
        "\"tid\":%d,\"hold_seq\":%" PRIu64 ",\"cancel_reason\":\"%s\","
        "\"eligible_tick\":%" PRIu64 ",\"due_tick\":%" PRIu64,
        tid, s.hold_seq, reason, s.hold_start, s.hold_due);
    emit("hold_cancel", body);
    s.hold_pending = false;
    s.hold_seq = 0;
    ++s.cancel_count;
}

bool
m004HeadGate(ThreadID tid, o3::DynInst *head, Tick due_tick,
             unsigned queue_depth, bool decode_ready)
{
    State &s = state();
    if (!s.observing || s.model != "M004" || !head || !decode_ready)
        return true;
    const Addr pc = head->pcState().instAddr();
    if (!inRoi(s, pc) || pc != s.target_pc)
        return true;
    if (head->isSquashed()) {
        m004Cancel(tid, "squashed");
        return true;
    }

    if (s.hold_pending) {
        if (head->seqNum != s.hold_seq) {
            m004Cancel(tid, "head_changed");
            /* fall through and consider the new head */
        } else if (curTick() < s.hold_due) {
            return false;
        } else {
            s.hold_pending = false;
            s.hold_release_tick = curTick();
            s.delivered_seq = s.hold_seq;
            char body[512];
            std::snprintf(
                body, sizeof(body),
                "\"tid\":%d,\"seq\":%" PRIu64 ",\"pc\":\"0x%016" PRIx64
                "\",\"eligible_tick\":%" PRIu64 ",\"due_tick\":%"
                PRIu64 ",\"release_tick\":%" PRIu64 ","
                "\"manual_hold_ticks\":%" PRIu64 ",\"publish_count\":1,"
                "\"pop_count\":1,\"queue_depth\":%u",
                tid, s.hold_seq, pc, s.hold_start, s.hold_due,
                s.hold_release_tick, s.hold_release_tick - s.hold_start,
                queue_depth);
            emit("hold_release", body);
            return true;
        }
    }

    if (s.counted.find(head->seqNum) != s.counted.end())
        return true;
    s.counted.insert(head->seqNum);
    if (!countEligible(s))
        return true;
    uint64_t ord = s.eligible_count;
    bool sel = selected_now(s, ord);
    char body[640];
    std::snprintf(
        body, sizeof(body),
        "\"seq\":%" PRIu64 ",\"pc\":\"0x%016" PRIx64 "\","
        "\"tid\":%d,\"queue_depth\":%u,\"decode_ready\":1,"
        "\"eligible_ordinal\":%" PRIu64 ",\"selected\":%d",
        head->seqNum, pc, tid, queue_depth, ord, sel ? 1 : 0);
    uint64_t eid = emit("queue_head_eligible", body);
    if (!sel)
        return true;

    s.selected_ordinal = ord;
    s.selected_seq = head->seqNum;
    s.timing_satisfied = true;
    if (!s.fault_enabled || s.injected_once)
        return true;

    s.injected_once = true;
    s.applied_count = 1;
    s.hold_pending = true;
    s.hold_seq = head->seqNum;
    s.hold_start = curTick();
    s.hold_due = due_tick;
    ++s.hold_count;
    char hb[512];
    std::snprintf(
        hb, sizeof(hb),
        "\"seq\":%" PRIu64 ",\"pc\":\"0x%016" PRIx64 "\","
        "\"tid\":%d,\"eligible_tick\":%" PRIu64 ",\"due_tick\":%"
        PRIu64 ",\"hold_cycles\":2,\"queue_depth\":%u",
        head->seqNum, pc, tid, s.hold_start, due_tick, queue_depth);
    emit("hold_arm", hb, {eid});
    return false;
}

void
noteDecodeReceive(o3::DynInst *d)
{
    State &s = state();
    if (!s.observing || !d)
        return;
    const Addr pc = d->pcState().instAddr();
    if (pc != s.target_pc)
        return;
    char body[384];
    std::snprintf(
        body, sizeof(body),
        "\"seq\":%" PRIu64 ",\"pc\":\"0x%016" PRIx64 "\",\"tid\":%d,"
        "\"opcode\":\"%s\"",
        d->seqNum, pc, d->threadNumber, instName(d).c_str());
    emit("decode_receive", body);
}

void
noteFetchSquash(ThreadID tid)
{
    State &s = state();
    bool had = s.last.valid || s.hold_pending;
    if (s.observing && had) {
        char body[256];
        std::snprintf(body, sizeof(body),
                      "\"tid\":%d,\"held_seq\":%" PRIu64,
                      tid, s.hold_seq);
        emit("fetch_squash", body);
    }
    s.last.valid = false;
    if (s.hold_pending)
        m004Cancel(tid, "fetch_squash");
}

void
noteDecodeSquash(ThreadID tid, uint64_t seq, Addr pc, uint64_t branch_seq,
                 const char *reason)
{
    State &s = state();
    if (!s.observing)
        return;
    /* Minimal evidence: only the configured target instruction.  This is the
     * DynInst whose survival determines the fault terminal state; recording
     * every cleared instruction would bloat the trace without adding proof. */
    if (pc != s.target_pc)
        return;
    char body[320];
    std::snprintf(
        body, sizeof(body),
        "\"seq\":%" PRIu64 ",\"pc\":\"0x%016" PRIx64 "\",\"tid\":%d,"
        "\"branch_seq\":%" PRIu64 ",\"reason\":\"%s\","
        "\"mechanism\":\"not_in_rob\"",
        seq, pc, tid, branch_seq, reason);
    emit("decode_squash", body);
}

} // namespace ifu
} // namespace gem5
