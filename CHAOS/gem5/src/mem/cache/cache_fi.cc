/*
 * CACHE-FI event tracer and directed injector implementation.
 */
#include "mem/cache/cache_fi.hh"

#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <algorithm>
#include <fstream>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

#include "mem/cache/base.hh"
#include "mem/cache/cache.hh"
#include "mem/cache/cache_blk.hh"
#include "mem/cache/replacement_policies/replaceable_entry.hh"
#include "mem/cache/tags/base_set_assoc.hh"
#include "mem/packet.hh"
#include "cpu/o3/dyn_inst.hh"
#include "sim/cur_tick.hh"

namespace gem5
{

namespace
{

constexpr unsigned kLine = 64;

std::string
jstr(const std::string &s)
{
    std::string o;
    o.reserve(s.size() + 2);
    o.push_back('"');
    for (char c : s) {
        if (c == '"' || c == '\\') {
            o.push_back('\\');
            o.push_back(c);
        } else if (c == '\n') {
            o += "\\n";
        } else if (c == '\r') {
            o += "\\r";
        } else if (c == '\t') {
            o += "\\t";
        } else if (static_cast<unsigned char>(c) < 0x20) {
            char b[8];
            std::snprintf(b, sizeof(b), "\\u%04x",
                          static_cast<unsigned char>(c));
            o += b;
        } else {
            o.push_back(c);
        }
    }
    o.push_back('"');
    return o;
}

std::string
hexv(uint64_t v)
{
    char b[32];
    std::snprintf(b, sizeof(b), "0x%016" PRIx64, v);
    return b;
}

std::string
hex32(uint32_t v)
{
    char b[16];
    std::snprintf(b, sizeof(b), "0x%08x", v);
    return b;
}

uint64_t
parse_u64(const char *s, uint64_t dflt)
{
    if (!s || !*s)
        return dflt;
    return std::strtoull(s, nullptr, 0);
}

std::vector<Addr>
parse_list(const char *s)
{
    std::vector<Addr> out;
    if (!s)
        return out;
    std::string t(s);
    size_t p = 0;
    while (p < t.size()) {
        size_t q = t.find(',', p);
        if (q == std::string::npos)
            q = t.size();
        std::string one = t.substr(p, q - p);
        if (!one.empty())
            out.push_back(static_cast<Addr>(std::strtoull(one.c_str(),
                                                          nullptr, 0)));
        p = q + 1;
    }
    return out;
}

uint32_t
read32(const uint8_t *p)
{
    uint32_t v = 0;
    std::memcpy(&v, p, 4);
    return v;
}

uint64_t
read64(const uint8_t *p)
{
    uint64_t v = 0;
    std::memcpy(&v, p, 8);
    return v;
}

} // anonymous namespace

void finish_run();

struct CacheFiState
{
    bool enabled = false;
    std::string mode;
    std::string model;
    std::string context;
    std::string timing;
    std::string sample_id;
    std::string fault_id;
    std::string reader_cache;
    std::ofstream out;
    uint64_t event_id = 0;
    uint64_t eligible = 0;
    uint64_t attempted = 0;
    uint64_t applied = 0;
    uint64_t ordinal = 0;
    uint64_t planned_n = 0;
    bool consumed = false;
    bool finished = false;
    uint64_t last_eligible_id = 0;
    uint64_t last_inject_id = 0;
    uint64_t needle = 0;
    unsigned byte_off = 0;
    unsigned bit = 0;
    Addr target_pc = 0;
    Addr b_pa = 0;
    Addr fault_line = MaxAddr;
    std::set<Addr> target_lines;
    std::set<Addr> target_vas;
    std::set<Addr> b_lines;
    std::set<Addr> commit_pcs;
    std::set<Addr> reg_pcs;
    std::map<std::pair<std::string, Addr>, uint64_t> epochs;
    std::set<std::pair<uintptr_t, Addr>> seen_m001;
    std::set<std::pair<uintptr_t, Addr>> seen_m005;
    std::set<Addr> m004_written;
    struct M004MemVer { uint64_t version = 0; uint64_t write_eid = 0;
                        uint8_t byte = 0; };
    std::map<Addr, M004MemVer> m004_memver;
    bool m005_have_old = false;
    uint64_t m005_old_word = 0;
    bool m003_have_before = false;
    uint8_t m003_before_byte = 0;
    uint64_t fault_epoch = 0;
    bool trace_all = false;
    bool trace_loads = false;
    Addr pc_lo = 0;
    Addr pc_hi = 0;
    bool fault_mode() const { return mode == "fault"; }
};

CacheFiState &S()
{
    static CacheFiState *s = nullptr;
    if (!s) {
        s = new CacheFiState();
        const char *mode = std::getenv("CACHEFI_MODE");
        s->mode = mode ? mode : "";
        s->enabled = (s->mode == "prescan" || s->mode == "control" ||
                      s->mode == "fault");
        if (!s->enabled)
            return *s;
        const char *v = nullptr;
        v = std::getenv("CACHEFI_MODEL"); s->model = v ? v : "";
        v = std::getenv("CACHEFI_CONTEXT"); s->context = v ? v : "";
        v = std::getenv("CACHEFI_TIMING"); s->timing = v ? v : "";
        v = std::getenv("CACHEFI_SAMPLE_ID"); s->sample_id = v ? v : "";
        v = std::getenv("CACHEFI_READER_CACHE"); s->reader_cache = v ? v : "";
        s->fault_id = s->sample_id.empty()
            ? (s->model + "-" + s->context + "-" + s->timing)
            : s->sample_id;
        s->ordinal = parse_u64(std::getenv("CACHEFI_ORDINAL"), 0);
        s->planned_n = parse_u64(std::getenv("CACHEFI_N"), 0);
        s->trace_all = parse_u64(std::getenv("CACHEFI_TRACE_ALL"), 0) != 0;
        s->trace_loads = parse_u64(std::getenv("CACHEFI_TRACE_LOADS"), 0) != 0;
        // Targeted dynamic-instruction tracing: all instructions inside
        // [PC_LO, PC_HI) are traced without enabling whole-guest tracing
        // (used for the M005 payload in FS).
        s->pc_lo = parse_u64(std::getenv("CACHEFI_PC_LO"), 0);
        s->pc_hi = parse_u64(std::getenv("CACHEFI_PC_HI"), 0);
        s->byte_off = static_cast<unsigned>(
            parse_u64(std::getenv("CACHEFI_BYTE_OFFSET"), 0));
        s->bit = static_cast<unsigned>(
            parse_u64(std::getenv("CACHEFI_BIT"), 0));
        s->target_pc = parse_u64(std::getenv("CACHEFI_TARGET_PC"), 0);
        s->b_pa = parse_u64(std::getenv("CACHEFI_B_PA"), 0);
        for (Addr a : parse_list(std::getenv("CACHEFI_TARGET_PAS")))
            s->target_lines.insert(a & ~Addr(kLine - 1));
        for (Addr a : parse_list(std::getenv("CACHEFI_TARGET_VAS")))
            s->target_vas.insert(a & ~Addr(kLine - 1));
        for (Addr a : parse_list(std::getenv("CACHEFI_B_PAS")))
            s->b_lines.insert(a & ~Addr(kLine - 1));
        for (Addr a : parse_list(std::getenv("CACHEFI_COMMIT_PCS")))
            s->commit_pcs.insert(a);
        for (Addr a : parse_list(std::getenv("CACHEFI_REG_PCS")))
            s->reg_pcs.insert(a);
        if (s->target_pc)
            s->target_lines.insert(s->target_pc & ~Addr(kLine - 1));
        if (!s->target_pc) {
            v = std::getenv("CACHEFI_COMMIT_PCS");
            (void)v;
        }
        const char *path = std::getenv("CACHEFI_OUT");
        if (path && *path) {
            s->out.open(path, std::ios::out | std::ios::trunc);
            s->out.setf(std::ios::unitbuf);
        }
        std::atexit(finish_run);
    }
    return *s;
}

namespace
{

bool
has(const std::string &s, const char *needle)
{
    return s.find(needle) != std::string::npos;
}

int
core_id(const std::string &cache)
{
    size_t p = cache.find("cpu");
    if (p == std::string::npos)
        return 0;
    p += 3;
    int v = 0;
    while (p < cache.size() && cache[p] >= '0' && cache[p] <= '9') {
        v = v * 10 + (cache[p] - '0');
        ++p;
    }
    return v;
}

// Classic configurations and the stdlib private L1 hierarchy give
// equivalent caches different object names.
bool
isInstructionCache(const std::string &name)
{
    return has(name, "icache") || has(name, "l1i-cache-");
}

bool
isDataCache(const std::string &name)
{
    return has(name, "dcache") || has(name, "l1d-cache-");
}

bool
model_cache(const std::string &cache)
{
    CacheFiState &s = S();
    if (cache.empty())
        return false;
    if (s.model == "CACHE-M001")
        return isInstructionCache(cache);
    if (s.model == "CACHE-M002")
        return isDataCache(cache) && !has(cache, "l2") &&
               !has(cache, "cpu1");
    if (s.model == "CACHE-M003" || s.model == "CACHE-M004" ||
        s.model == "CACHE-M006")
        return has(cache, "l2");
    if (s.model == "CACHE-M005") {
        if (!s.reader_cache.empty())
            return cache == s.reader_cache ||
                   cache == (s.reader_cache + ".tags");
        return isDataCache(cache) && !has(cache, "cpu1");
    }
    return false;
}

bool
target_line(Addr addr)
{
    if (addr == MaxAddr)
        return false;
    return S().target_lines.count(addr & ~Addr(kLine - 1)) != 0;
}

bool
b_line(Addr addr)
{
    return S().b_lines.count(addr & ~Addr(kLine - 1)) != 0;
}

bool
target_pkt(PacketPtr pkt)
{
    if (!pkt || !pkt->req)
        return false;
    if (target_line(pkt->getAddr()) || b_line(pkt->getAddr()))
        return true;
    if (!S().target_vas.empty() && pkt->req->hasVaddr()) {
        Addr v = pkt->req->getVaddr();
        if (v != MaxAddr &&
            S().target_vas.count(v & ~Addr(kLine - 1)))
            return true;
    }
    return false;
}

bool
in_pc_range(Addr pc)
{
    CacheFiState &s = S();
    return s.pc_hi > s.pc_lo && pc >= s.pc_lo && pc < s.pc_hi;
}

uint64_t
epoch(const std::string &cache, Addr addr)
{
    auto &m = S().epochs;
    auto it = m.find({cache, addr & ~Addr(kLine - 1)});
    return it == m.end() ? 0 : it->second;
}

uint64_t
emit(const std::string &ev, const std::string &cache, Addr pa,
     int set, int way, uint64_t ep, const std::string &extra,
     uint64_t parent, bool eligible)
{
    CacheFiState &s = S();
    if (!s.enabled)
        return 0;
    uint64_t eid = ++s.event_id;
    uint64_t eid_for_json = eligible ? eid : 0;
    std::ostringstream o;
    o << "{"
      << "\"schema_version\":\"cache_fi_v1\""
      << ",\"EventID\":" << eid
      << ",\"ParentEventID\":" << parent
      << ",\"SampleRunID\":" << jstr(s.sample_id)
      << ",\"ModelID\":" << jstr(s.model)
      << ",\"ContextID\":" << jstr(s.context)
      << ",\"TimingID\":" << jstr(s.timing)
      << ",\"FaultID\":" << jstr(s.fault_id)
      << ",\"Event\":" << jstr(ev)
      << ",\"Tick\":" << curTick()
      << ",\"Cache\":" << jstr(cache)
      << ",\"PA\":" << jstr(hexv(pa))
      << ",\"Set\":" << set
      << ",\"Way\":" << way
      << ",\"line_epoch\":" << ep
      << ",\"CoreID\":" << core_id(cache)
      << ",\"EligibleEventID\":" << eid_for_json
      << ",\"Ordinal\":" << (eligible ? s.eligible : 0)
      << ",\"N\":" << s.planned_n
      << ",\"armed\":" << (s.fault_mode() && !s.applied ? 1 : 0)
      << ",\"eligible\":" << (eligible ? 1 : 0)
      << ",\"attempted\":" << s.attempted
      << ",\"applied\":" << s.applied
      << ",\"consumed\":" << (s.consumed ? 1 : 0)
      << ",\"reason\":\"\"";
    std::string ex = extra;
    while (!ex.empty() && ex.front() == ',')
        ex.erase(0, 1);
    if (!ex.empty())
        o << "," << ex;
    o << "}\n";
    if (s.out.is_open())
        s.out << o.str();
    return eid;
}

bool
start_eligible(const std::string &ev, const std::string &cache, Addr pa,
               int set, int way, uint64_t ep, const std::string &extra)
{
    CacheFiState &s = S();
    ++s.eligible;
    std::string e = extra;
    while (!e.empty() && e.front() == ',')
        e.erase(0, 1);
    if (!e.empty())
        e += ",";
    e += "\"match\":\"eligible\"";
    s.last_eligible_id = emit(ev, cache, pa, set, way, ep, e, 0, true);
    return s.fault_mode() && s.ordinal > 0 && s.eligible == s.ordinal;
}

void
mark_consumed(const std::string &ev, const std::string &cache, Addr pa,
              int set, int way, uint64_t ep, const std::string &extra,
              uint64_t parent)
{
    CacheFiState &s = S();
    s.consumed = true;
    (void)extra;
    emit(ev, cache, pa, set, way, ep, "\"consumed_here\":1", parent,
         false);
}

} // anonymous namespace

void
finish_run()
{
    CacheFiState &s = S();
    if (!s.enabled || s.finished)
        return;
    s.finished = true;
    std::ostringstream o;
    o << "\"eligible_total\":" << s.eligible
      << ",\"attempted_total\":" << s.attempted
      << ",\"applied_total\":" << s.applied
      << ",\"consumed_total\":" << (s.consumed ? 1 : 0)
      << ",\"planned_N\":" << s.planned_n
      << ",\"planned_ordinal\":" << s.ordinal
      << ",\"actual_ordinal\":" << s.eligible
      << ",\"final_tick\":" << curTick()
      << ",\"simulator_status\":\"normal_exit\"";
    emit("run_end", "", 0, -1, -1, 0, o.str(), 0, false);
    if (s.out.is_open())
        s.out.flush();
}

bool
cacheFiEnabled()
{
    return S().enabled;
}

bool
cacheFiWantsReg(Addr pc)
{
    CacheFiState &s = S();
    return s.enabled && (s.reg_pcs.count(pc) != 0 || in_pc_range(pc));
}

bool
cacheFiWantsCommit(Addr pc)
{
    CacheFiState &s = S();
    if (!s.enabled)
        return false;
    return s.commit_pcs.count(pc) != 0 || in_pc_range(pc);
}

namespace
{

/** Common dynamic-instruction identity fields for CPU-side events. */
std::string
inst_fields(o3::DynInst *d)
{
    const Addr pc = d->pcState().instAddr();
    std::ostringstream x;
    x << "\"tid\":" << d->threadNumber
      << ",\"cpuId\":" << d->cpuId()
      << ",\"DynInstSeqNum\":" << d->seqNum
      << ",\"pc\":\"" << hexv(pc) << "\""
      << ",\"disasm\":" << jstr(d->staticInst->disassemble(pc))
      << ",\"inst_name\":" << jstr(d->staticInst->getName())
      << ",\"is_load\":" << (d->isLoad() ? 1 : 0)
      << ",\"is_store\":" << (d->isStore() ? 1 : 0)
      << ",\"is_control\":" << (d->isControl() ? 1 : 0)
      << ",\"is_squashed_now\":" << (d->isSquashed() ? 1 : 0)
      << ",\"num_srcs\":" << d->numSrcRegs()
      << ",\"num_dests\":" << d->numDestRegs();
    return x.str();
}

bool
track_inst(Addr pc)
{
    CacheFiState &s = S();
    return s.trace_all || in_pc_range(pc) ||
           s.reg_pcs.count(pc) != 0 || s.commit_pcs.count(pc) != 0;
}

} // anonymous namespace

void
cacheFiNoteSrcRead(o3::DynInst *d, int idx, uint64_t val)
{
    CacheFiState &s = S();
    if (!s.enabled || !d)
        return;
    if (!track_inst(d->pcState().instAddr()))
        return;
    const RegId arch = d->staticInst->srcRegIdx(idx);
    const PhysRegIdPtr ph = d->renamedSrcIdx(idx);
    std::ostringstream x;
    x << inst_fields(d)
      << ",\"src_idx\":" << idx
      << ",\"src_arch_reg\":" << arch.index()
      << ",\"src_arch_name\":" << jstr(arch.className())
      << ",\"src_phys_reg\":" << (ph ? ph->index() : -1)
      << ",\"src_phys_class\":" << jstr(ph ? ph->className() : "")
      << ",\"src_value\":\"" << hexv(val) << "\"";
    emit("cpu_src_read", "cpu", 0, -1, -1, 0, x.str(), 0, false);
}

void
cacheFiNoteStoreAccess(o3::DynInst *d, Addr ea, Addr pea, unsigned size)
{
    CacheFiState &s = S();
    if (!s.enabled || !d || !d->isStore())
        return;
    const Addr pc = d->pcState().instAddr();
    if (!s.trace_all && !track_inst(pc))
        return;
    std::ostringstream x;
    x << inst_fields(d)
      << ",\"eff_addr\":\"" << hexv(ea) << "\""
      << ",\"phys_eff_addr\":\"" << hexv(pea) << "\""
      << ",\"eff_size\":" << size
      << ",\"line\":\"" << hexv(pea & ~Addr(kLine - 1)) << "\""
      << ",\"line_is_target\":"
      << (target_line(pea) ? 1 : 0);
    emit("cpu_store_access", "cpu", pea, -1, -1, 0, x.str(),
         s.last_inject_id, false);
}

void
cacheFiNoteLoadAccess(o3::DynInst *d, Addr ea, Addr pea, unsigned size)
{
    CacheFiState &s = S();
    if (!s.enabled || !d || !d->isLoad())
        return;
    const Addr pc = d->pcState().instAddr();
    if (!s.trace_all && !s.trace_loads && !track_inst(pc))
        return;
    const Addr line = pea & ~Addr(kLine - 1);
    const unsigned po = pea & (kLine - 1);
    const int rel = static_cast<int>(s.byte_off) - static_cast<int>(po);
    const bool covers = rel >= 0 && rel + size > 0 &&
                        rel + 1 <= static_cast<int>(size);
    std::ostringstream x;
    x << inst_fields(d)
      << ",\"eff_addr\":\"" << hexv(ea) << "\""
      << ",\"phys_eff_addr\":\"" << hexv(pea) << "\""
      << ",\"eff_size\":" << size
      << ",\"line\":\"" << hexv(line) << "\""
      << ",\"pkt_offset\":" << po
      << ",\"line_is_target\":" << (target_line(line) ? 1 : 0)
      << ",\"line_is_fault\":" << (line == s.fault_line ? 1 : 0)
      << ",\"target_byte\":" << s.byte_off
      << ",\"target_byte_in_pkt\":" << rel
      << ",\"covers_target\":" << (covers ? 1 : 0);
    emit("cpu_load_access", "cpu", pea, -1, -1, 0, x.str(),
         s.last_inject_id, false);
}

void
cacheFiNoteInstCommit(o3::DynInst *d)
{
    CacheFiState &s = S();
    if (!s.enabled || !d)
        return;
    const Addr pc = d->pcState().instAddr();
    if (!track_inst(pc))
        return;
    std::ostringstream x;
    x << inst_fields(d) << ",\"state\":\"commit\"";
    for (size_t i = 0; i < d->numDestRegs(); ++i) {
        const RegId arch = d->staticInst->destRegIdx(i);
        const PhysRegIdPtr ph = d->renamedDestIdx(i);
        x << ",\"dest" << i << "_arch_reg\":" << arch.index()
          << ",\"dest" << i << "_phys_reg\":" << (ph ? ph->index() : -1);
    }
    emit("cpu_commit", "cpu", 0, -1, -1, 0, x.str(), 0, false);
}

void
cacheFiNoteInstSquash(o3::DynInst *d)
{
    CacheFiState &s = S();
    if (!s.enabled || !d)
        return;
    const Addr pc = d->pcState().instAddr();
    if (!track_inst(pc))
        return;
    std::ostringstream x;
    x << inst_fields(d) << ",\"state\":\"squash\""
      << ",\"squash_reason\":\"rob_squash\"";
    emit("cpu_squash_inst", "cpu", 0, -1, -1, 0, x.str(), 0, false);
}

void
cacheFiNoteLookup(const char *cache, PacketPtr pkt, CacheBlk *blk,
                  unsigned blk_size)
{
    CacheFiState &s = S();
    if (!s.enabled || !pkt || !pkt->req)
        return;
    if (!model_cache(cache) || !target_pkt(pkt)) {
        if (std::getenv("CACHEFI_DEBUG_ALL") && isInstructionCache(cache)) {
            std::ostringstream d;
            d << "\"debug_pa\":\"" << hexv(pkt->getAddr()) << "\"";
            emit("debug_lookup", cache, pkt->getAddr(), -1, -1, 0, d.str(),
                 0, false);
        }
        return;
    }
    int set = blk ? static_cast<int>(blk->getSet()) : -1;
    int way = blk ? static_cast<int>(blk->getWay()) : -1;
    const Addr line = pkt->getAddr() & ~Addr(kLine - 1);
    std::ostringstream x;
    x << "\"RequestID\":\"" << hexv((uintptr_t)pkt->req.get()) << "\""
      << ",\"PacketID\":" << pkt->id
      << ",\"cmd\":\"" << pkt->cmdString() << "\""
      << ",\"hit\":" << (blk ? 1 : 0)
      << ",\"pc\":\""
      << hexv(pkt->req->hasVaddr() ? pkt->req->getVaddr() : 0) << "\""
      << ",\"size\":" << pkt->getSize()
      << ",\"pkt_offset\":" << pkt->getOffset(kLine)
      << ",\"line_is_fault\":" << (line == s.fault_line ? 1 : 0)
      << ",\"secure\":" << (pkt->isSecure() ? 1 : 0);
    if (blk) {
        x << ",\"tag\":\"" << hexv(blk->getTag()) << "\""
          << ",\"valid\":" << (blk->isValid() ? 1 : 0)
          << ",\"readable\":"
          << (blk->isSet(CacheBlk::ReadableBit) ? 1 : 0)
          << ",\"writable\":"
          << (blk->isSet(CacheBlk::WritableBit) ? 1 : 0)
          << ",\"dirty\":" << (blk->isSet(CacheBlk::DirtyBit) ? 1 : 0);
    }
    emit(blk ? "cache_hit" : "cache_miss", cache,
         pkt->getAddr() & ~Addr(kLine - 1), set, way,
         epoch(cache, pkt->getAddr()), x.str(), 0, false);
    if (s.applied && blk && blk->isValid()) {
        unsigned po = pkt->getOffset(kLine);
        if (s.model == "CACHE-M003" && has(cache, "l2") &&
            (pkt->getAddr() & ~Addr(kLine - 1)) == s.fault_line &&
            s.byte_off + 1 <= kLine) {
            uint8_t b = blk->data[s.byte_off];
            const bool corrupt =
                ((b >> (s.bit & 7u)) & 1u) == s.needle;
            const uint64_t ep = epoch(cache, pkt->getAddr());
            const int rel = static_cast<int>(s.byte_off) -
                            static_cast<int>(po);
            const bool covers = blk->isSet(CacheBlk::ReadableBit) &&
                                pkt->isRead() && rel >= 0 &&
                                rel + 1 <= static_cast<int>(pkt->getSize());
            std::ostringstream y;
            y << "\"RequestID\":\""
              << hexv((uintptr_t)pkt->req.get()) << "\""
              << ",\"PacketID\":" << pkt->id
              << ",\"cmd\":\"" << pkt->cmdString() << "\""
              << ",\"hit\":1"
              << ",\"pkt_offset\":" << po
              << ",\"target_byte\":" << s.byte_off
              << ",\"target_byte_in_pkt\":" << rel
              << ",\"covers_target\":" << (covers ? 1 : 0)
              << ",\"block_byte_at_target\":\"" << hex32(b) << "\""
              << ",\"corrupt_bit_present\":" << (corrupt ? 1 : 0)
              << ",\"line_epoch\":" << ep
              << ",\"inject_epoch\":" << s.fault_epoch
              << ",\"same_generation\":"
              << (ep == s.fault_epoch ? 1 : 0)
              << ",\"readable\":"
              << (blk->isSet(CacheBlk::ReadableBit) ? 1 : 0);
            if (covers)
                y << ",\"hit_byte\":\"" << hex32(b) << "\"";
            emit("m003_l2_hit_faultline", cache,
                 pkt->getAddr() & ~Addr(kLine - 1), set, way, ep, y.str(),
                 s.last_inject_id, false);
            if (corrupt && covers && !s.consumed) {
                mark_consumed("m003_l2_hit_corrupt_block", cache,
                              pkt->getAddr() & ~Addr(kLine - 1), set, way,
                              ep, "\"hit_byte\":\"" + hex32(b) + "\"",
                              s.last_inject_id);
            }
        } else if (s.model == "CACHE-M005" && s.m005_have_old &&
                   po + 8 <= kLine) {
            uint64_t w = read64(blk->data + po);
            if (w == s.m005_old_word) {
                mark_consumed("m005_post_read_old_l1d", cache,
                              pkt->getAddr() & ~Addr(kLine - 1), set, way,
                              epoch(cache, pkt->getAddr()),
                              "\"post_word\":\"" + hexv(w) + "\"",
                              s.last_inject_id);
            }
        }
    }
}

void
cacheFiM001Satisfy(const char *cache, PacketPtr pkt, CacheBlk *blk,
                   unsigned blk_size)
{
    CacheFiState &s = S();
    if (!s.enabled || s.model != "CACHE-M001" || !pkt || !pkt->req ||
        !blk || !blk->isValid())
        return;
    if (!model_cache(cache) || !pkt->isRead() || !pkt->req->isInstFetch())
        return;
    Addr line = pkt->getAddr() & ~Addr(kLine - 1);
    if (!target_line(line))
        return;
    unsigned off = s.byte_off;
    if (off + 4 > kLine)
        return;
    uint32_t before = read32(blk->data + off);
    std::ostringstream x;
    x << "\"RequestID\":\"" << hexv((uintptr_t)pkt->req.get()) << "\""
      << ",\"PacketID\":" << pkt->id
      << ",\"FetchPC\":\"" << hexv(s.target_pc ? s.target_pc
                                               : pkt->req->getVaddr())
      << "\""
      << ",\"target_byte\":" << off
      << ",\"target_bit\":" << s.bit
      << ",\"elf_word\":\"" << hex32(before) << "\""
      << ",\"blk_way\":" << blk->getWay()
      << ",\"blk_set\":" << blk->getSet()
      << ",\"dirty\":" << (blk->isSet(CacheBlk::DirtyBit) ? 1 : 0)
      << ",\"fetch_buffer_check\":\"l1i_request_seen\"";
    bool selected = start_eligible("m001_ifetch_lookup", cache, line,
                                   blk->getSet(), blk->getWay(),
                                   epoch(cache, line), x.str());
    if (selected && !s.applied) {
        ++s.attempted;
        uint8_t before_byte = blk->data[off];
        blk->data[off] ^= static_cast<uint8_t>(1u << (s.bit & 7u));
        uint8_t after_byte = blk->data[off];
        s.needle = (after_byte >> (s.bit & 7u)) & 1u;
        s.fault_line = line;
        s.applied = 1;
        uint32_t after = read32(blk->data + off);
        std::ostringstream y;
        y << "\"RequestID\":\"" << hexv((uintptr_t)pkt->req.get()) << "\""
          << ",\"FetchPC\":\"" << hexv(s.target_pc ? s.target_pc
                                               : pkt->req->getVaddr())
          << "\""
          << ",\"byte_before\":\"" << hex32(before_byte) << "\""
          << ",\"byte_after\":\"" << hex32(after_byte) << "\""
          << ",\"word_before\":\"" << hex32(before) << "\""
          << ",\"word_after\":\"" << hex32(after) << "\""
          << ",\"target_byte\":" << off
          << ",\"target_bit\":" << s.bit
          << ",\"reason\":\"directed_resident_l1i_xor\"";
        s.last_inject_id = emit("m001_inject", cache, line,
                                blk->getSet(), blk->getWay(),
                                epoch(cache, line), y.str(),
                                s.last_eligible_id, false);
        mark_consumed("m001_inject_returned_to_fetch", cache, line,
                      blk->getSet(), blk->getWay(), epoch(cache, line),
                      "\"fetched_word\":\"" + hex32(after) + "\"",
                      s.last_inject_id);
    } else if (s.applied) {
        std::ostringstream y;
        y << "\"RequestID\":\"" << hexv((uintptr_t)pkt->req.get()) << "\""
          << ",\"word_now\":\"" << hex32(before) << "\""
          << ",\"inject_event\":" << s.last_inject_id;
        emit("m001_post_inject_fetch", cache, line, blk->getSet(),
             blk->getWay(), epoch(cache, line), y.str(),
             s.last_inject_id, false);
    }
}

void
cacheFiAfterSatisfy(const char *cache, PacketPtr pkt, CacheBlk *blk,
                    unsigned blk_size)
{
    CacheFiState &s = S();
    if (!s.enabled || !pkt || !blk || !blk->isValid())
        return;
    if (!model_cache(cache) || !target_pkt(pkt) ||
        !pkt->isRead() || !pkt->hasData())
        return;
    Addr line = pkt->getAddr() & ~Addr(kLine - 1);
    const uint8_t *pd = pkt->getConstPtr<uint8_t>();
    unsigned poff = pkt->getOffset(kLine);
    std::ostringstream x;
    x << "\"RequestID\":\"" << hexv((uintptr_t)pkt->req.get()) << "\""
      << ",\"PacketID\":" << pkt->id
      << ",\"blk_set\":" << blk->getSet()
      << ",\"blk_way\":" << blk->getWay()
      << ",\"tag\":\"" << hexv(blk->getTag()) << "\""
      << ",\"dirty\":" << (blk->isSet(CacheBlk::DirtyBit) ? 1 : 0)
      << ",\"pkt_offset\":" << poff;
    if (s.model == "CACHE-M001") {
        unsigned off = s.byte_off;
        if (poff + off + 4 <= pkt->getSize()) {
            uint32_t w = read32(pd + poff + off);
            x << ",\"fetched_word\":\"" << hex32(w) << "\"";
            if (s.applied && !s.consumed)
                mark_consumed("m001_fetch_response", cache, line,
                              blk->getSet(), blk->getWay(),
                              epoch(cache, line), x.str(),
                              s.last_inject_id);
        }
    } else if (s.model == "CACHE-M002") {
        if (poff + 4 <= pkt->getSize()) {
            uint32_t w = read32(pd + poff);
            x << ",\"returned_word\":\"" << hex32(w) << "\"";
            if (s.applied && !s.consumed)
                mark_consumed("m002_data_returned", cache, line,
                              blk->getSet(), blk->getWay(),
                              epoch(cache, line), x.str(),
                              s.last_inject_id);
        }
    } else if (s.model == "CACHE-M003") {
        const int rel = static_cast<int>(s.byte_off) -
                        static_cast<int>(poff);
        const bool covers = rel >= 0 &&
                            rel + 1 <= static_cast<int>(pkt->getSize());
        x << ",\"target_byte\":" << s.byte_off
          << ",\"covers_target\":" << (covers ? 1 : 0);
        if (covers) {
            uint8_t b = pd[rel];
            const bool corrupt =
                ((b >> (s.bit & 7u)) & 1u) == s.needle;
            x << ",\"read_byte\":\"" << hex32(b) << "\""
              << ",\"target_byte_value\":\"" << hex32(b) << "\""
              << ",\"corrupt_bit_seen\":" << (corrupt ? 1 : 0)
              << ",\"line_epoch\":" << epoch(cache, line)
              << ",\"inject_epoch\":" << s.fault_epoch
              << ",\"same_generation\":"
              << (epoch(cache, line) == s.fault_epoch ? 1 : 0);
            if (s.applied && corrupt) {
                emit("m003_response_target_byte", cache, line,
                     blk->getSet(), blk->getWay(), epoch(cache, line),
                     x.str(), s.last_inject_id, false);
                if (!s.consumed)
                    mark_consumed("m003_l2_block_consumed", cache, line,
                                  blk->getSet(), blk->getWay(),
                                  epoch(cache, line), x.str(),
                                  s.last_inject_id);
            }
        }
    } else if (s.model == "CACHE-M005") {
        if (8 <= pkt->getSize()) {
            uint64_t w = read64(pd + poff);
            const bool reader_l1d = isDataCache(cache) && !has(cache, "l2");
            const bool cpu_read = pkt->getSize() < static_cast<int>(kLine);
            x << ",\"post_word\":\"" << hexv(w) << "\""
              << ",\"old_word\":\"" << hexv(s.m005_old_word) << "\""
              << ",\"old_value_seen\":"
              << (s.m005_have_old && w == s.m005_old_word ? 1 : 0)
              << ",\"reader_l1d\":" << (reader_l1d ? 1 : 0)
              << ",\"cpu_read\":" << (cpu_read ? 1 : 0)
              << ",\"post_source\":\""
              << (reader_l1d ? "reader_L1D" :
                  (has(cache, "l2") ? "L2" : "other")) << "\"";
            emit("m005_post_read", cache, line, blk->getSet(),
                 blk->getWay(), epoch(cache, line), x.str(),
                 s.last_inject_id, false);
            if (s.applied && !s.consumed && cpu_read && s.m005_have_old &&
                w == s.m005_old_word)
                mark_consumed("m005_post_read_old_l1d", cache, line,
                              blk->getSet(), blk->getWay(),
                              epoch(cache, line), x.str(),
                              s.last_inject_id);
        }
    } else if (s.model == "CACHE-M006") {
        x << ",\"probe_line\":\"" << hexv(line) << "\""
          << ",\"is_B\":" << (b_line(line) ? 1 : 0);
        emit("m006_probe_read", cache, line, blk->getSet(), blk->getWay(),
             epoch(cache, line), x.str(), s.last_inject_id, false);
    }
}

CacheBlk *
cacheFiM002Access(const char *tags_name, BaseSetAssoc *tags, PacketPtr pkt,
                  CacheBlk *matched, unsigned blk_size)
{
    CacheFiState &s = S();
    if (!s.enabled || s.model != "CACHE-M002" || !pkt || !matched ||
        !tags || !matched->isValid())
        return matched;
    if (!model_cache(tags_name) || !pkt->isRead() ||
        pkt->req->isCacheMaintenance() || pkt->req->isUncacheable() ||
        pkt->req->isPrefetch() || pkt->isAtomicOp())
        return matched;
    Addr line = pkt->getAddr() & ~Addr(kLine - 1);
    if (!target_line(line))
        return matched;
    CacheBlk *b = nullptr;
    if (s.b_pa) {
        b = tags->findBlock({s.b_pa & ~Addr(kLine - 1), pkt->isSecure()});
    }
    if (!b || !b->isValid() || !b->isSet(CacheBlk::ReadableBit) ||
        b->isSet(CacheBlk::DirtyBit) || b->getSet() != matched->getSet() ||
        b->getTag() == matched->getTag()) {
        std::ostringstream x;
        x << "\"reason\":\"legal_B_not_found\""
          << ",\"matched_way\":" << matched->getWay()
          << ",\"B_PA\":\"" << hexv(s.b_pa) << "\"";
        emit("m002_eligibility_rejected", tags_name, line,
             matched->getSet(), matched->getWay(), epoch(tags_name, line),
             x.str(), 0, false);
        return matched;
    }
    unsigned off = pkt->getOffset(kLine);
    std::ostringstream x;
    x << "\"RequestID\":\"" << hexv((uintptr_t)pkt->req.get()) << "\""
      << ",\"PacketID\":" << pkt->id
      << ",\"matched_way\":" << matched->getWay()
      << ",\"matched_tag\":\"" << hexv(matched->getTag()) << "\""
      << ",\"selected_way\":" << b->getWay()
      << ",\"selected_tag\":\"" << hexv(b->getTag()) << "\""
      << ",\"selected_PA\":\"" << hexv(s.b_pa & ~Addr(kLine - 1)) << "\""
      << ",\"offset\":" << off
      << ",\"A_byte\":\"" << hex32(matched->data[off]) << "\""
      << ",\"B_byte\":\"" << hex32(b->data[off]) << "\""
      << ",\"B_dirty\":0,\"B_readable\":1,\"same_set\":1"
      << ",\"tag_unchanged\":1";
    if (start_eligible("m002_lookup_A", tags_name, line, matched->getSet(),
                       matched->getWay(), epoch(tags_name, line), x.str()) &&
        !s.applied) {
        ++s.attempted;
        s.fault_line = line;
        s.applied = 1;
        std::ostringstream y;
        y << "\"matched_way\":" << matched->getWay()
          << ",\"selected_way\":" << b->getWay()
          << ",\"offset\":" << off
          << ",\"returned_B_byte\":\"" << hex32(b->data[off]) << "\""
          << ",\"touch_target\":\"selected_B\""
          << ",\"reason\":\"directed_way_substitution\"";
        s.last_inject_id = emit("m002_inject", tags_name, line,
                                matched->getSet(), b->getWay(),
                                epoch(tags_name, line), y.str(),
                                s.last_eligible_id, false);
        mark_consumed("m002_data_returned", tags_name, line,
                      matched->getSet(), b->getWay(),
                      epoch(tags_name, line),
                      "\"returned_B_byte\":\"" + hex32(b->data[off]) +
                      "\"", s.last_inject_id);
        return b;
    }
    return matched;
}

void
cacheFiOnFill(const char *cache, PacketPtr pkt, CacheBlk *blk,
              bool has_old_data, unsigned blk_size)
{
    CacheFiState &s = S();
    if (!s.enabled || !blk || !blk->isValid() || !pkt)
        return;
    Addr line = (pkt->getAddr()) & ~Addr(kLine - 1);
    if (std::getenv("CACHEFI_DEBUG_ALL")) {
        std::ostringstream d;
        d << "\"n_target\":" << s.target_lines.size()
          << ",\"n_b\":" << s.b_lines.size()
          << ",\"pa\":\"" << hexv(line) << "\"";
        emit("debug_fill", cache, line, -1, -1, 0, d.str(), 0, false);
    }
    if (!target_line(line) && !b_line(line))
        return;
    uint64_t ep = ++s.epochs[{std::string(cache), line}];
    std::ostringstream x;
    x << "\"cmd\":\"" << pkt->cmdString() << "\""
      << ",\"has_old_data\":" << (has_old_data ? 1 : 0)
      << ",\"fill_set\":" << blk->getSet()
      << ",\"fill_way\":" << blk->getWay()
      << ",\"tag\":\"" << hexv(blk->getTag()) << "\""
      << ",\"pkt_size\":" << pkt->getSize()
      << ",\"pkt_offset\":" << pkt->getOffset(kLine)
      << ",\"RequestID\":\"" << hexv((uintptr_t)pkt->req.get()) << "\""
      << ",\"PacketID\":" << pkt->id;
    if (pkt->hasData()) {
        const uint8_t *pd = pkt->getConstPtr<uint8_t>();
        unsigned po = pkt->getOffset(kLine);
        if (s.byte_off + 1 <= pkt->getSize() - po)
            x << ",\"ingress_byte\":\"" << hex32(pd[po + s.byte_off]) << "\"";
        if (s.byte_off + 8 <= pkt->getSize() - po)
            x << ",\"ingress_word64\":\"" << hexv(read64(pd + po + s.byte_off))
              << "\"";
    }
    if (s.byte_off + 1 <= kLine)
        x << ",\"installed_byte\":\"" << hex32(blk->data[s.byte_off]) << "\"";
    emit("line_fill", cache, line, blk->getSet(), blk->getWay(), ep,
         x.str(), 0, false);

    if (s.model == "CACHE-M004" && s.applied && !s.consumed &&
        has(cache, "l2") && line == s.fault_line && s.byte_off < kLine) {
        uint8_t b = blk->data[s.byte_off];
        if (((b >> (s.bit & 7u)) & 1u) == s.needle) {
            mark_consumed("m004_cold_read_corrupt", cache, line,
                          blk->getSet(), blk->getWay(), ep,
                          "\"fill_byte\":\"" + hex32(b) + "\"",
                          s.last_inject_id);
        }
    }

    if (s.model == "CACHE-M006" && s.applied && line == s.fault_line) {
        std::ostringstream y;
        y << "\"refill_line\":\"" << hexv(line) << "\""
          << ",\"refill_epoch\":" << ep
          << ",\"source\":\"downstream_correct_refill\"";
        mark_consumed("m006_B_refill_after_evict", cache, line,
                      blk->getSet(), blk->getWay(), ep, y.str(),
                      s.last_inject_id);
    }

    // M003 eligible event (frozen plan 17_Context_5x6 / 20_Timing_Pilots):
    // "First full-line cacheable demand memory response for target L2 line;
    // no prior valid target block; not prefetch/Upgrade; exact PA/line_epoch;
    // L2 handleFill installation."  Each independent install generation
    // (including an epoch-2 refill after a real eviction) is eligible: at
    // that fill there is no prior valid target block.  Only duplicate MSHR
    // targets of the same fill are excluded; this hook runs once per fill.
    if (s.model != "CACHE-M003" || !has(cache, "l2") || has_old_data ||
        !pkt->isResponse() || !pkt->hasData() ||
        pkt->req->isPrefetch() || pkt->req->isUncacheable() ||
        pkt->getSize() != kLine || s.byte_off + 1 > kLine)
        return;
    unsigned po = pkt->getOffset(kLine);
    if (po + s.byte_off + 1 > pkt->getSize())
        return;
    const uint8_t *pd = pkt->getConstPtr<uint8_t>();
    uint8_t ingress = pd[po + s.byte_off];
    uint8_t installed = blk->data[s.byte_off];
    std::ostringstream y;
    y << "\"RequestID\":\"" << hexv((uintptr_t)pkt->req.get()) << "\""
      << ",\"PacketID\":" << pkt->id
      << ",\"MSHRID\":0"
      << ",\"ingress_byte\":\"" << hex32(ingress) << "\""
      << ",\"installed_before_xor\":\"" << hex32(installed) << "\""
      << ",\"target_byte\":" << s.byte_off
      << ",\"target_bit\":" << s.bit
      << ",\"first_fill\":1"
      << ",\"old_valid_block\":" << (has_old_data ? 1 : 0);
    if (start_eligible("m003_l2_fill_install", cache, line, blk->getSet(),
                       blk->getWay(), ep, y.str()) && !s.applied) {
        ++s.attempted;
        s.m003_before_byte = installed;
        s.m003_have_before = true;
        blk->data[s.byte_off] ^= static_cast<uint8_t>(1u << (s.bit & 7u));
        uint8_t after = blk->data[s.byte_off];
        s.needle = (after >> (s.bit & 7u)) & 1u;
        s.fault_line = line;
        s.fault_epoch = ep;
        s.applied = 1;
        std::ostringstream z;
        z << "\"ingress_byte\":\"" << hex32(ingress) << "\""
          << ",\"installed_after_xor\":\"" << hex32(after) << "\""
          << ",\"first_difference_layer\":\"L2_CacheBlk\""
          << ",\"reason\":\"directed_install_xor\"";
        s.last_inject_id = emit("m003_inject", cache, line, blk->getSet(),
                                blk->getWay(), ep, z.str(),
                                s.last_eligible_id, false);
    }
}

void
cacheFiOnWriteback(const char *cache, PacketPtr pkt, CacheBlk *src,
                   unsigned blk_size)
{
    CacheFiState &s = S();
    if (!s.enabled || s.model != "CACHE-M004" || !pkt || !src)
        return;
    if (!has(cache, "l2") || pkt->cmd != MemCmd::WritebackDirty ||
        !src->isValid() || !target_line(pkt->getAddr()) ||
        !pkt->hasData())
        return;
    Addr line = pkt->getAddr() & ~Addr(kLine - 1);
    if (s.byte_off + 1 > pkt->getSize())
        return;
    uint8_t *pd = pkt->getPtr<uint8_t>();
    uint8_t before = pd[s.byte_off];
    std::ostringstream x;
    x << "\"PacketID\":" << pkt->id
      << ",\"cmd\":\"" << pkt->cmdString() << "\""
      << ",\"source_set\":" << src->getSet()
      << ",\"source_way\":" << src->getWay()
      << ",\"source_dirty\":1"
      << ",\"source_byte\":\"" << hex32(src->data[s.byte_off]) << "\""
      << ",\"payload_before\":\"" << hex32(before) << "\""
      << ",\"target_byte\":" << s.byte_off
      << ",\"target_bit\":" << s.bit;
    if (start_eligible("m004_l2_writeback", cache, line, src->getSet(),
                       src->getWay(), epoch(cache, line), x.str()) &&
        !s.applied) {
        ++s.attempted;
        pd[s.byte_off] ^= static_cast<uint8_t>(1u << (s.bit & 7u));
        uint8_t after = pd[s.byte_off];
        s.needle = (after >> (s.bit & 7u)) & 1u;
        s.fault_line = line;
        s.applied = 1;
        std::ostringstream y;
        y << "\"PacketID\":" << pkt->id
          << ",\"payload_before\":\"" << hex32(before) << "\""
          << ",\"payload_after\":\"" << hex32(after) << "\""
          << ",\"reason\":\"directed_inflight_payload_xor\"";
        s.last_inject_id = emit("m004_inject", cache, line, src->getSet(),
                                src->getWay(), epoch(cache, line), y.str(),
                                s.last_eligible_id, false);
    }
}

void
cacheFiOnWriteBufferEnqueue(const char *cache, PacketPtr pkt)
{
    CacheFiState &s = S();
    if (!s.enabled || s.model != "CACHE-M004" || !pkt ||
        !target_line(pkt->getAddr()))
        return;
    std::ostringstream x;
    x << "\"PacketID\":" << pkt->id
      << ",\"cmd\":\"" << pkt->cmdString() << "\""
      << ",\"layer\":\"writeBuffer\""
      << ",\"applied\":" << s.applied;
    emit("m004_writebuffer_enqueue", cache, pkt->getAddr() & ~Addr(kLine - 1),
         -1, -1, epoch(cache, pkt->getAddr()), x.str(),
         s.last_inject_id, false);
}

void
cacheFiOnWriteBufferSend(const char *cache, PacketPtr pkt)
{
    CacheFiState &s = S();
    if (!s.enabled || s.model != "CACHE-M004" || !pkt ||
        !target_line(pkt->getAddr()))
        return;
    std::ostringstream x;
    x << "\"PacketID\":" << pkt->id
      << ",\"cmd\":\"" << pkt->cmdString() << "\""
      << ",\"layer\":\"writeBuffer_dequeue_send\""
      << ",\"applied\":" << s.applied;
    emit("m004_writebuffer_send", cache, pkt->getAddr() & ~Addr(kLine - 1),
         -1, -1, epoch(cache, pkt->getAddr()), x.str(),
         s.last_inject_id, false);
}

void
cacheFiOnWriteBufferSnoopHit(const char *cache, PacketPtr snoop,
                             PacketPtr wb_pkt, bool respond,
                             bool invalidate)
{
    CacheFiState &s = S();
    if (!s.enabled || s.model != "CACHE-M004" || !snoop || !wb_pkt)
        return;
    if (!target_line(wb_pkt->getAddr()))
        return;
    const unsigned byte_off = s.byte_off;
    Addr line = wb_pkt->getAddr() & ~Addr(kLine - 1);
    std::ostringstream x;
    x << "\"SnoopPacketID\":" << snoop->id
      << ",\"WritebackPacketID\":" << wb_pkt->id
      << ",\"snoop_cmd\":\"" << snoop->cmdString() << "\""
      << ",\"wb_cmd\":\"" << wb_pkt->cmdString() << "\""
      << ",\"needsResponse\":" << (snoop->needsResponse() ? 1 : 0)
      << ",\"isRead\":" << (snoop->isRead() ? 1 : 0)
      << ",\"isInvalidate\":" << (snoop->isInvalidate() ? 1 : 0)
      << ",\"will_respond\":" << (respond ? 1 : 0)
      << ",\"will_cancel\":"
      << ((invalidate && wb_pkt->cmd != MemCmd::WriteClean) ? 1 : 0);
    if (wb_pkt->hasData() && byte_off < wb_pkt->getSize())
        x << ",\"wb_payload_byte\":\""
          << hex32(wb_pkt->getConstPtr<uint8_t>()[byte_off]) << "\"";
    emit("m004_wb_snoop_hit", cache, line, -1, -1,
         epoch(cache, wb_pkt->getAddr()), x.str(), s.last_inject_id,
         false);
    if (invalidate && wb_pkt->cmd != MemCmd::WriteClean)
        emit("m004_wb_cancel", cache, line, -1, -1,
             epoch(cache, wb_pkt->getAddr()),
             "\"reason\":\"invalidate_snoop_discards_pending_wb\"",
             s.last_inject_id, false);
}

void
cacheFiOnMemCtrlWrite(PacketPtr pkt)
{
    CacheFiState &s = S();
    if (!s.enabled || s.model != "CACHE-M004" || !pkt || !pkt->isWrite() ||
        !target_line(pkt->getAddr()))
        return;
    std::ostringstream x;
    x << "\"PacketID\":" << pkt->id
      << ",\"cmd\":\"" << pkt->cmdString() << "\""
      << ",\"size\":" << pkt->getSize();
    if (pkt->hasData() && s.byte_off < pkt->getSize())
        x << ",\"payload_byte\":\""
          << hex32(pkt->getConstPtr<uint8_t>()[s.byte_off]) << "\"";
    emit("m004_memctrl_accept", "mem_ctrl", pkt->getAddr() & ~Addr(kLine - 1),
         -1, -1, 0, x.str(), s.last_inject_id, false);
}

void
cacheFiOnMemoryWrite(PacketPtr pkt)
{
    CacheFiState &s = S();
    if (!s.enabled || s.model != "CACHE-M004" || !pkt || !pkt->isWrite() ||
        !target_line(pkt->getAddr()))
        return;
    Addr line = pkt->getAddr() & ~Addr(kLine - 1);
    auto &mv = s.m004_memver[line];
    const uint64_t ver = ++mv.version;
    uint8_t byte = 0;
    std::ostringstream x;
    x << "\"PacketID\":" << pkt->id
      << ",\"cmd\":\"" << pkt->cmdString() << "\""
      << ",\"BackingStoreVersion\":" << ver;
    if (pkt->hasData() && s.byte_off < pkt->getSize()) {
        byte = pkt->getConstPtr<uint8_t>()[s.byte_off];
        x << ",\"backing_store_byte\":\"" << hex32(byte) << "\"";
    }
    if (s.applied && line == s.fault_line) {
        s.m004_written.insert(line);
        x << ",\"corrupt_payload_visible\":1";
    }
    uint64_t eid = emit("m004_backing_store_write", "abstract_memory", line,
                        -1, -1, 0, x.str(), s.last_inject_id, false);
    mv.write_eid = eid;
    mv.byte = byte;
}

void
cacheFiOnMemoryRead(PacketPtr pkt)
{
    CacheFiState &s = S();
    if (s.enabled && std::getenv("CACHEFI_DEBUG_ALL")) {
        std::ostringstream d;
        d << "\"model\":\"" << s.model << "\""
          << ",\"isRead\":" << (pkt && pkt->isRead() ? 1 : 0)
          << ",\"hasData\":" << (pkt && pkt->hasData() ? 1 : 0)
          << ",\"size\":" << (pkt ? pkt->getSize() : -1)
          << ",\"target\":"
          << (pkt && target_line(pkt->getAddr()) ? 1 : 0);
        emit("debug_mem_read", "abstract_memory",
             pkt ? pkt->getAddr() : 0, -1, -1, 0, d.str(), 0, false);
    }
    if (!s.enabled || s.model != "CACHE-M004" || !pkt || !pkt->isRead() ||
        !target_line(pkt->getAddr()))
        return;
    Addr line = pkt->getAddr() & ~Addr(kLine - 1);
    auto it = s.m004_memver.find(line);
    const uint64_t ver = it == s.m004_memver.end() ? 0 : it->second.version;
    const uint64_t weid = it == s.m004_memver.end() ? 0 : it->second.write_eid;
    const unsigned po = pkt->getOffset(kLine);
    const int rel = static_cast<int>(s.byte_off) - static_cast<int>(po);
    const bool covers = rel >= 0 &&
                        rel + 1 <= static_cast<int>(pkt->getSize());
    uint8_t b = 0;
    std::ostringstream x;
    x << "\"RequestID\":\"" << hexv((uintptr_t)pkt->req.get()) << "\""
      << ",\"PacketID\":" << pkt->id
      << ",\"cmd\":\"" << pkt->cmdString() << "\""
      << ",\"pkt_offset\":" << po
      << ",\"target_byte\":" << s.byte_off
      << ",\"covers_target\":" << (covers ? 1 : 0)
      << ",\"line_is_fault\":" << (line == s.fault_line ? 1 : 0)
      << ",\"BackingStoreVersion\":" << ver
      << ",\"SourceBackingStoreWriteEventID\":" << weid;
    if (covers) {
        b = pkt->getConstPtr<uint8_t>()[rel];
        x << ",\"cold_read_byte\":\"" << hex32(b) << "\""
          << ",\"target_byte_value\":\"" << hex32(b) << "\""
          << ",\"corrupt_bit_seen\":"
          << (((b >> (s.bit & 7u)) & 1u) == s.needle ? 1 : 0);
        if (s.applied && line == s.fault_line &&
            s.m004_written.count(line) && !s.consumed &&
            ((b >> (s.bit & 7u)) & 1u) == s.needle)
            mark_consumed("m004_cold_read_corrupt", "abstract_memory", line,
                          -1, -1, 0, x.str(), s.last_inject_id);
    }
    emit("m004_memory_read_response", "abstract_memory", line, -1, -1,
         ver, x.str(), weid, false);
    emit("m004_cold_read_source", "abstract_memory", line, -1, -1, ver,
         x.str(), s.last_inject_id, false);
}

bool
cacheFiM005SkipSnoop(const char *cache, PacketPtr pkt, CacheBlk *blk,
                     unsigned blk_size)
{
    CacheFiState &s = S();
    if (!s.enabled || s.model != "CACHE-M005" || !pkt || !pkt->req ||
        !blk || !blk->isValid())
        return false;
    if (!model_cache(cache) || !target_pkt(pkt))
        return false;
    if (std::getenv("CACHEFI_DEBUG_ALL")) {
        std::ostringstream d;
        d << "\"cmd\":\"" << pkt->cmdString() << "\""
          << ",\"needsWritable\":" << (pkt->needsWritable() ? 1 : 0)
          << ",\"isInvalidate\":" << (pkt->isInvalidate() ? 1 : 0)
          << ",\"isRead\":" << (pkt->isRead() ? 1 : 0)
          << ",\"blk_valid\":1"
          << ",\"blk_dirty\":" << (blk->isSet(CacheBlk::DirtyBit) ? 1 : 0)
          << ",\"blk_writable\":"
          << (blk->isSet(CacheBlk::WritableBit) ? 1 : 0)
          << ",\"blk_readable\":"
          << (blk->isSet(CacheBlk::ReadableBit) ? 1 : 0);
        emit("m005_snoop_seen", cache, pkt->getAddr() & ~Addr(kLine - 1),
             blk->getSet(), blk->getWay(), epoch(cache, pkt->getAddr()),
             d.str(), 0, false);
    }
    if (!pkt->isInvalidate() || !pkt->needsWritable())
        return false;
    if (blk->isSet(CacheBlk::DirtyBit) ||
        blk->isSet(CacheBlk::WritableBit))
        return false;
    Addr line = pkt->getAddr() & ~Addr(kLine - 1);
    auto key = std::make_pair((uintptr_t)pkt->req.get(), line);
    if (s.seen_m005.count(key))
        return false;
    s.seen_m005.insert(key);
    unsigned off = pkt->getOffset(kLine);
    uint64_t old = 0;
    if (off + 8 <= kLine)
        old = read64(blk->data + off);
    s.m005_old_word = old;
    s.m005_have_old = true;
    std::ostringstream x;
    x << "\"RequestID\":\"" << hexv((uintptr_t)pkt->req.get()) << "\""
      << ",\"PacketID\":" << pkt->id
      << ",\"SnoopTxnID\":" << pkt->id
      << ",\"cmd\":\"" << pkt->cmdString() << "\""
      << ",\"snoop_cmd\":\"invalidate\""
      << ",\"reader_valid_before\":1"
      << ",\"reader_dirty\":0"
      << ",\"reader_writable\":0"
      << ",\"reader_set\":" << blk->getSet()
      << ",\"reader_way\":" << blk->getWay()
      << ",\"old_word\":\"" << hexv(old) << "\"";
    if (start_eligible("m005_snoop_hit_reader_l1d", cache, line,
                       blk->getSet(), blk->getWay(), epoch(cache, line),
                       x.str()) && !s.applied) {
        ++s.attempted;
        s.applied = 1;
        std::ostringstream y;
        y << "\"RequestID\":\"" << hexv((uintptr_t)pkt->req.get()) << "\""
          << ",\"PacketID\":" << pkt->id
          << ",\"SnoopTxnID\":" << pkt->id
          << ",\"invalidateBlock\":\"SKIPPED_ONCE\""
          << ",\"reader_valid_after\":1"
          << ",\"reader_state_after\":\"clean_shared_stale\""
          << ",\"reason\":\"directed_remote_invalidate_skip\"";
        s.last_inject_id = emit("m005_inject_skip", cache, line,
                                blk->getSet(), blk->getWay(),
                                epoch(cache, line), y.str(),
                                s.last_eligible_id, false);
        return true;
    }
    return false;
}

CacheBlk *
cacheFiM006Victim(const char *tags_name, BaseSetAssoc *tags, Addr addr,
                  CacheBlk *victim,
                  const std::vector<ReplaceableEntry *> &entries,
                  unsigned blk_size)
{
    CacheFiState &s = S();
    if (!s.enabled || s.model != "CACHE-M006" || !tags || !victim ||
        !victim->isValid() || !has(tags_name, "l2") || !target_line(addr))
        return victim;
    Addr line = addr & ~Addr(kLine - 1);
    std::ostringstream cand;
    cand << "[";
    bool first = true;
    for (auto *e : entries) {
        CacheBlk *b = static_cast<CacheBlk *>(e);
        if (!first)
            cand << ",";
        first = false;
        cand << "{\"way\":" << b->getWay()
             << ",\"set\":" << b->getSet()
             << ",\"tag\":\"" << hexv(b->getTag()) << "\""
             << ",\"valid\":" << (b->isValid() ? 1 : 0)
             << ",\"dirty\":" << (b->isSet(CacheBlk::DirtyBit) ? 1 : 0)
             << ",\"readable\":"
             << (b->isSet(CacheBlk::ReadableBit) ? 1 : 0)
             << ",\"PA\":\"" << hexv(tags->regenerateBlkAddr(b)) << "\""
             << "}";
    }
    cand << "]";
    CacheBlk *b = nullptr;
    for (auto *e : entries) {
        CacheBlk *c = static_cast<CacheBlk *>(e);
        if (c == victim || !c->isValid() || c->isSet(CacheBlk::DirtyBit) ||
            !c->isSet(CacheBlk::ReadableBit))
            continue;
        Addr cpa = tags->regenerateBlkAddr(c) & ~Addr(kLine - 1);
        if (!s.b_lines.empty() && !b_line(cpa))
            continue;
        if (cpa == line)
            continue;
        b = c;
        break;
    }
    if (!b) {
        std::ostringstream x;
        x << "\"normal_victim_way\":" << victim->getWay()
          << ",\"candidates\":" << cand.str()
          << ",\"reason\":\"no_legal_B_substitute\"";
        emit("m006_eligibility_rejected", tags_name, line, victim->getSet(),
             victim->getWay(), epoch(tags_name, line), x.str(), 0, false);
        return victim;
    }
    std::ostringstream x;
    x << "\"normal_victim_way\":" << victim->getWay()
      << ",\"normal_victim_tag\":\"" << hexv(victim->getTag()) << "\""
      << ",\"selected_victim_way\":" << b->getWay()
      << ",\"selected_victim_tag\":\"" << hexv(b->getTag()) << "\""
      << ",\"candidates\":" << cand.str()
      << ",\"C_line\":\"" << hexv(line) << "\""
      << ",\"full_set\":1"
      << ",\"replacement_policy\":\"LRU\"";
    if (start_eligible("m006_l2_victim_decision", tags_name, line,
                       victim->getSet(), victim->getWay(),
                       epoch(tags_name, line), x.str()) && !s.applied) {
        ++s.attempted;
        s.fault_line = tags->regenerateBlkAddr(b) & ~Addr(kLine - 1);
        s.applied = 1;
        std::ostringstream y;
        y << "\"normal_victim_way\":" << victim->getWay()
          << ",\"selected_victim_way\":" << b->getWay()
          << ",\"selected_victim_PA\":\""
          << hexv(tags->regenerateBlkAddr(b) & ~Addr(kLine - 1)) << "\""
          << ",\"evict_blocks_uses_selected\":1"
          << ",\"reason\":\"directed_clean_victim_substitution\"";
        s.last_inject_id = emit("m006_inject", tags_name, line,
                                victim->getSet(), b->getWay(),
                                epoch(tags_name, line), y.str(),
                                s.last_eligible_id, false);
        return b;
    }
    return victim;
}

void
cacheFiNoteEvict(const char *cache, PacketPtr pkt, CacheBlk *blk,
                 unsigned blk_size)
{
    CacheFiState &s = S();
    if (!s.enabled || !blk || !pkt ||
        (!target_line(pkt->getAddr()) && !b_line(pkt->getAddr())))
        return;
    Addr line = pkt->getAddr() & ~Addr(kLine - 1);
    std::ostringstream x;
    x << "\"PacketID\":" << pkt->id
      << ",\"cmd\":\"" << pkt->cmdString() << "\""
      << ",\"evicted_set\":" << blk->getSet()
      << ",\"evicted_way\":" << blk->getWay()
      << ",\"evicted_tag\":\"" << hexv(blk->getTag()) << "\""
      << ",\"evicted_dirty\":"
      << (blk->isSet(CacheBlk::DirtyBit) ? 1 : 0)
      << ",\"is_B\":" << (b_line(line) ? 1 : 0)
      << ",\"line_epoch\":" << epoch(cache, line)
      << ",\"line_is_fault\":" << (line == s.fault_line ? 1 : 0);
    if (s.byte_off + 1 <= kLine && blk->isValid())
        x << ",\"evicted_byte_at_target\":\""
          << hex32(blk->data[s.byte_off]) << "\"";
    emit("cache_evict", cache, line, blk->getSet(), blk->getWay(),
         epoch(cache, line), x.str(), s.last_inject_id, false);
}

void
cacheFiOnMshrService(const char *cache, PacketPtr pkt, CacheBlk *blk,
                     bool from_blk, unsigned blk_size)
{
    CacheFiState &s = S();
    if (!s.enabled || !pkt || !target_line(pkt->getAddr()))
        return;
    Addr line = pkt->getAddr() & ~Addr(kLine - 1);
    // A block containing the corrupted byte is not "consumed" unless the
    // request being served actually reads (covers) that byte.  R3 marked
    // the offset-0 initial fill request as a consumer merely because the
    // block held the corrupt byte at offset 8.
    const unsigned po = pkt->getOffset(kLine);
    const int rel = static_cast<int>(s.byte_off) - static_cast<int>(po);
    const bool covers = pkt->isRead() && rel >= 0 &&
                        rel + 1 <= static_cast<int>(pkt->getSize());
    std::ostringstream x;
    x << "\"RequestID\":\"" << hexv((uintptr_t)pkt->req.get()) << "\""
      << ",\"PacketID\":" << pkt->id
      << ",\"source\":" << jstr(from_blk ? "CacheBlk" : "Packet")
      << ",\"from_blk\":" << (from_blk ? 1 : 0)
      << ",\"pkt_has_data\":" << (pkt->hasData() ? 1 : 0)
      << ",\"pkt_offset\":" << po
      << ",\"pkt_size\":" << pkt->getSize()
      << ",\"covers_target\":" << (covers ? 1 : 0);
    if (blk && blk->isValid()) {
        x << ",\"blk_set\":" << blk->getSet()
          << ",\"blk_way\":" << blk->getWay();
        if (s.byte_off + 1 <= kLine)
            x << ",\"blk_byte\":\"" << hex32(blk->data[s.byte_off]) << "\"";
    }
    emit("mshr_target_service", cache, line, blk ? blk->getSet() : -1,
         blk ? blk->getWay() : -1, epoch(cache, line), x.str(),
         s.last_inject_id, false);
    // Whole-line requests (getSize() == kLine), e.g. the L2-side request
    // forwarded by an L1D miss, cover every offset by construction and
    // cannot tell which byte the software actually read.  Only a
    // CPU-facing (L1D) demand packet with a sub-line size can prove that
    // the target byte was consumed.
    const bool cpu_demand = !has(cache, "l2") &&
                            pkt->getSize() < static_cast<int>(kLine);
    if (s.applied && !s.consumed && s.model == "CACHE-M003" && covers &&
        cpu_demand && blk && blk->isValid() && line == s.fault_line &&
        s.byte_off < kLine) {
        uint8_t b = blk->data[s.byte_off];
        if (((b >> (s.bit & 7u)) & 1u) == s.needle) {
            mark_consumed("m003_mshr_blk_corrupt", cache, line,
                          blk->getSet(), blk->getWay(), epoch(cache, line),
                          "\"blk_byte\":\"" + hex32(b) + "\"",
                          s.last_inject_id);
        }
    }
}

void
cacheFiNoteCommit(ThreadID tid, Addr pc, uint64_t seq,
                  const std::string &disasm)
{
    CacheFiState &s = S();
    if (!s.enabled || (!s.commit_pcs.count(pc) && !in_pc_range(pc)))
        return;
    std::ostringstream x;
    x << "\"tid\":" << tid
      << ",\"DynInstSeqNum\":" << seq
      << ",\"pc\":\"" << hexv(pc) << "\""
      << ",\"disasm\":" << jstr(disasm);
    emit("commit", "", pc & ~Addr(kLine - 1), -1, -1, 0, x.str(),
         s.last_inject_id, false);
}

void
cacheFiNoteLoadPacket(o3::DynInst *d, PacketPtr pkt)
{
    CacheFiState &s = S();
    if (!s.enabled || !d || !pkt || !pkt->req)
        return;
    const Addr pc = d->pcState().instAddr();
    const bool wanted = s.trace_all || s.trace_loads || in_pc_range(pc) ||
                        s.reg_pcs.count(pc) != 0;
    if (!wanted)
        return;
    const Addr line = pkt->getAddr() & ~Addr(kLine - 1);
    const unsigned po = pkt->getOffset(kLine);
    std::ostringstream x;
    x << inst_fields(d)
      << ",\"RequestID\":\"" << hexv((uintptr_t)pkt->req.get()) << "\""
      << ",\"PacketID\":" << pkt->id
      << ",\"PA\":\"" << hexv(pkt->getAddr()) << "\""
      << ",\"line\":\"" << hexv(line) << "\""
      << ",\"pkt_offset\":" << po
      << ",\"size\":" << pkt->getSize()
      << ",\"line_is_target\":" << (target_line(line) ? 1 : 0)
      << ",\"line_is_fault\":" << (line == s.fault_line ? 1 : 0);
    const RegId arch = d->staticInst->destRegIdx(0);
    const PhysRegIdPtr ph = d->renamedDestIdx(0);
    if (d->numDestRegs() > 0) {
        x << ",\"dest_arch_reg\":" << arch.index()
          << ",\"dest_phys_reg\":" << (ph ? ph->index() : -1);
    }
    if (pkt->hasData()) {
        const uint8_t *pd = pkt->getConstPtr<uint8_t>();
        if (pkt->getSize() >= 8)
            x << ",\"data64\":\"" << hexv(read64(pd)) << "\"";
        x << ",\"data_hex\":\"";
        const unsigned n = std::min<unsigned>(pkt->getSize(), 16);
        for (unsigned i = 0; i < n; ++i) {
            char b[4];
            std::snprintf(b, sizeof(b), "%02x", pd[i]);
            x << b;
        }
        x << "\"";
        const int rel = static_cast<int>(s.byte_off) - static_cast<int>(po);
        if (line == s.fault_line && rel >= 0 &&
            rel + 1 <= static_cast<int>(pkt->getSize())) {
            x << ",\"target_byte_offset\":" << s.byte_off
              << ",\"target_byte_in_pkt\":" << rel
              << ",\"target_byte_value\":\"" << hex32(pd[rel]) << "\"";
            if (rel + 8 <= static_cast<int>(pkt->getSize()))
                x << ",\"target_word64\":\"" << hexv(read64(pd + rel))
                  << "\"";
        }
    }
    emit("cpu_load_packet_received", "cpu", pkt->getAddr(), -1, -1, 0,
         x.str(), s.last_inject_id, false);
}

void
cacheFiNoteRegWrite(o3::DynInst *d, int idx, uint64_t val, uint64_t old)
{
    CacheFiState &s = S();
    if (!s.enabled || !d)
        return;
    const Addr pc = d->pcState().instAddr();
    if (!track_inst(pc))
        return;
    const RegId arch = d->staticInst->destRegIdx(idx);
    const auto *phys = d->renamedDestIdx(idx);
    std::ostringstream x;
    x << inst_fields(d)
      << ",\"dest_idx\":" << idx
      << ",\"dest_arch_reg\":" << arch.index()
      << ",\"dest_arch_name\":" << jstr(arch.className())
      << ",\"dest_phys_reg\":" << (phys ? phys->index() : -1)
      << ",\"dest_phys_class\":" << jstr(phys ? phys->className() : "")
      << ",\"old\":\"" << hexv(old) << "\""
      << ",\"new\":\"" << hexv(val) << "\""
      << ",\"is_load\":" << (d->isLoad() ? 1 : 0)
      << ",\"is_store\":" << (d->isStore() ? 1 : 0);
    const char *ev = d->isLoad() ? "load_result_writeback"
                                 : "consumer_writeback";
    emit(ev, "cpu", 0, -1, -1, 0, x.str(), s.last_inject_id, false);
}

void
cacheFiNoteSquash(ThreadID tid, uint64_t seq, const char *reason)
{
    CacheFiState &s = S();
    if (!s.enabled)
        return;
    std::ostringstream x;
    x << "\"tid\":" << tid
      << ",\"squashed_seq\":" << seq
      << ",\"squash_reason\":" << jstr(reason ? reason : "");
    emit("squash", "", 0, -1, -1, 0, x.str(), 0, false);
}

} // namespace gem5
