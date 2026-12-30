/*
 * CACHE-FI: event-normalized fault injection and evidence tracing for the
 * Classic cache / coherence models CACHE-M001 .. CACHE-M006.
 *
 * The model, context, target and ordinal are supplied through environment
 * variables so that Control, pre-scan and Fault runs use the same binary.
 * All hooks are no-ops unless CACHEFI_MODE is set to "prescan", "control"
 * or "fault".
 */
#ifndef __MEM_CACHE_CACHE_FI_HH__
#define __MEM_CACHE_CACHE_FI_HH__

#include <cstdint>
#include <string>
#include <vector>

#include "base/types.hh"

namespace gem5
{

namespace o3 { class DynInst; }

class Packet;
class CacheBlk;
class ReplaceableEntry;
class BaseSetAssoc;

typedef Packet *PacketPtr;

/** True when a CACHE-FI run is configured. */
bool cacheFiEnabled();

/** Emit one cache lookup (hit or miss) for a target line. */
void cacheFiNoteLookup(const char *cache, PacketPtr pkt, CacheBlk *blk,
                       unsigned blk_size);

/** M001: called at the top of BaseCache::satisfyRequest. */
void cacheFiM001Satisfy(const char *cache, PacketPtr pkt, CacheBlk *blk,
                        unsigned blk_size);

/** Called at the end of BaseCache::satisfyRequest for real read data. */
void cacheFiAfterSatisfy(const char *cache, PacketPtr pkt, CacheBlk *blk,
                         unsigned blk_size);

/** M002: called after the normal findBlock but before stats/touch. */
CacheBlk *cacheFiM002Access(const char *tags_name, BaseSetAssoc *tags,
                            PacketPtr pkt, CacheBlk *matched,
                            unsigned blk_size);

/** Generic fill hook; records line epochs and M003 installation fault. */
void cacheFiOnFill(const char *cache, PacketPtr pkt, CacheBlk *blk,
                   bool has_old_data, unsigned blk_size);

/** M004: writeback payload hook after the dirty block has been copied. */
void cacheFiOnWriteback(const char *cache, PacketPtr pkt, CacheBlk *src,
                        unsigned blk_size);
void cacheFiOnWriteBufferEnqueue(const char *cache, PacketPtr pkt);
void cacheFiOnWriteBufferSend(const char *cache, PacketPtr pkt);
void cacheFiOnMemCtrlWrite(PacketPtr pkt);
void cacheFiOnMemoryWrite(PacketPtr pkt);
void cacheFiOnMemoryRead(PacketPtr pkt);

/** M004: a snoop matched a still-pending WritebackDirty in the write buffer.
 *  respond: the wb payload will be supplied upstream (propagation);
 *  cancel:  the entry will be discarded and never reach MemCtrl (legal
 *  pre-visible cancel). Non-semantic observation only. */
void cacheFiOnWriteBufferSnoopHit(const char *cache, PacketPtr snoop,
                                  PacketPtr wb_pkt, bool respond,
                                  bool invalidate);

/** M005: return true when this one reader-L1D invalidate must be skipped. */
bool cacheFiM005SkipSnoop(const char *cache, PacketPtr pkt, CacheBlk *blk,
                          unsigned blk_size);

/** M006: choose a legal substitute victim among the same-set entries. */
CacheBlk *cacheFiM006Victim(const char *tags_name, BaseSetAssoc *tags,
                            Addr addr, CacheBlk *victim,
                            const std::vector<ReplaceableEntry *> &entries,
                            unsigned blk_size);

/** Record an eviction of a target line. */
void cacheFiNoteEvict(const char *cache, PacketPtr pkt, CacheBlk *blk,
                      unsigned blk_size);

/** M003: record whether an MSHR target was served from pkt or CacheBlk. */
void cacheFiOnMshrService(const char *cache, PacketPtr pkt, CacheBlk *blk,
                          bool from_blk, unsigned blk_size);

/** Commit / squash witnesses for the target instruction chain. */
bool cacheFiWantsCommit(Addr pc);
bool cacheFiWantsReg(Addr pc);
void cacheFiNoteCommit(ThreadID tid, Addr pc, uint64_t seq,
                       const std::string &disasm);
void cacheFiNoteRegWrite(o3::DynInst *inst, int idx, uint64_t val,
                         uint64_t old);
void cacheFiNoteSrcRead(o3::DynInst *inst, int idx, uint64_t val);
void cacheFiNoteStoreAccess(o3::DynInst *inst, Addr ea, Addr pea,
                            unsigned size);
void cacheFiNoteLoadAccess(o3::DynInst *inst, Addr ea, Addr pea,
                           unsigned size);
void cacheFiNoteInstCommit(o3::DynInst *inst);
void cacheFiNoteInstSquash(o3::DynInst *inst);
void cacheFiNoteLoadPacket(o3::DynInst *inst, PacketPtr pkt);
void cacheFiNoteSquash(ThreadID tid, uint64_t seq, const char *reason);

} // namespace gem5

#endif // __MEM_CACHE_CACHE_FI_HH__
