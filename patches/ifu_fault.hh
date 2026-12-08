/*
 * IFU directed fault injection + propagation trace interface.
 *
 * Four frozen fault models (M001-M004) injected at audited O3 fetch-stage
 * sites.  The controller is configured entirely from the environment so
 * the same gem5.opt binary runs golden/control/fault samples.
 */

#ifndef __CPU_O3_IFU_FAULT_HH__
#define __CPU_O3_IFU_FAULT_HH__

#include <cstdint>
#include <deque>

#include "base/types.hh"

namespace gem5
{

class PCStateBase;

namespace o3
{
class DynInst;
}

namespace ifu
{

struct M002Token
{
    bool active = false;
    uint64_t event_id = 0;
    unsigned offset = 0;
    uint32_t old4b = 0;
    uint32_t new4b = 0;
    uint64_t segment_base = 0;
    uint64_t prev_base = 0;
    uint64_t prev_epoch = 0;
};

struct M003Token
{
    bool substituted = false;
    unsigned target_offset = 0;
    unsigned donor_offset = 0;
    uint32_t target_word = 0;
    uint32_t donor_word = 0;
    uint64_t segment_base = 0;
    uint64_t event_id = 0;
};

/* Called once per fetched instruction immediately after buildInst(). */
void noteBuildInst(o3::DynInst *d);

/* M001: local sequential next-PC selection.  Returns the (possibly
 * mutated) next PC; may modify next_pc in place when the selected
 * ordinal is reached. */
bool m001MaybeSkip(ThreadID tid, o3::DynInst *d, Addr anchor_pc,
                   PCStateBase &next_pc, bool victim_younger_in_queue,
                   unsigned fetch_queue_size);

/* M002: Fetch Buffer fill history and single-slot retention. */
M002Token m002BeforeFill(ThreadID tid, Addr segment_base,
                         const uint8_t *packet_words,
                         const uint8_t *old_buffer,
                         uint64_t request_id, Addr request_va,
                         Addr request_pa);
void m002AfterFill(ThreadID tid, const M002Token &token,
                   uint8_t *new_buffer);
void noteAcceptedSegment(ThreadID tid, Addr segment_base,
                         const uint8_t *buffer);

/* M003: decoder 4B source selection.  Returns source offset in bytes
 * (target offset unless the selected fault event substitutes donor). */
unsigned m003DonorOffset(Addr segment_base);
M003Token m003Select(ThreadID tid, Addr logical_pc, Addr segment_base,
                     const uint8_t *buffer, unsigned blk_offset,
                     unsigned inst_size, unsigned target_off,
                     unsigned donor_off);

/* Observe the word actually copied into the decoder. */
void noteDecoderWord(ThreadID tid, Addr logical_pc, Addr segment_base,
                     uint32_t word, unsigned source_offset,
                     const M003Token &m3);

/* M004: gate a FetchQueue head delivery.  Returns false while the head
 * must be held; true when the normal publish/pop path may run. */
bool m004HeadGate(ThreadID tid, o3::DynInst *head, Tick due_tick,
                  unsigned queue_depth, bool decode_ready);

/* M004: pending hold cancelled by squash / thread switch. */
void m004Cancel(ThreadID tid, const char *reason);

/* Lifecycle notifications. */
void noteFetchSquash(ThreadID tid);
void noteDecodeReceive(o3::DynInst *d);

/* Record a speculative DynInst that a branch redirect clears from the
 * fetch/decode front end before it could ever reach the ROB.  Called for
 * every instruction removed by CPU::removeInstsUntil/removeInstsNotInROB,
 * the authoritative point where front-end-only DynInsts (decoded but never
 * renamed) are dropped.  `branch_seq` is the squashing branch's seqNum. */
void noteDecodeSquash(ThreadID tid, uint64_t seq, Addr pc, uint64_t branch_seq,
                      const char *reason);

} // namespace ifu
} // namespace gem5

#endif // __CPU_O3_IFU_FAULT_HH__
