/*
 * CHAOSIDUFI — O3 IDU (Instruction Decode Unit) deterministic single-shot
 * fault injector and causal propagation tracer.
 *
 * Five frozen fault models (Excel 3.最终5模型矩阵):
 *   M001 ADD_LEAF_TO_SUB            target ADD's private decode product is
 *                                   built as SubXSReg instead of AddXSReg.
 *   M002 ARCH_SRC_RN_SUBSTITUTE     private StaticInst Rn srcRegIdx X11 -> X13.
 *   M003 LDP_WB_UOP_IMM_PLUS8       post-index LDP writeback uop imm d -> d+8.
 *   M004 DECODE_FALSE_SERIALIZE_BEFORE  target DynInst SerializeBefore
 *                                   false -> true right before Decode publishes
 *                                   to Rename.
 *   M005 FALSE_UNKNOWN64_NOP        legal NOP (0xd503201f) -> private
 *                                   Unknown64 (UndefinedInstruction); FS EL1.
 *
 * M001/M002/M003/M005 hook fetch.cc right after dec_ptr->decode(); M004 hooks
 * decode.cc before the toRename publish. All mutations act on PRIVATE objects
 * (fresh decodeChaos product or direct constructor) so the shared
 * defaultCache / shared StaticInst / shared macro-uop objects are never
 * polluted.
 *
 * Trace is JSONL with causal ids (FaultID/EventID/ParentEventID/PC/seq/tick).
 * In addition to decode-side evidence, the tracer follows the target's
 * destination physical register(s) through Rename (consumer edges), records
 * commit values, ROB squash of the target and (M005) the precise fault and
 * actual ESR/ELR/VBAR/vector PC. Missing edges are left UNOBSERVED, never
 * inferred.
 */

#ifndef __CPU_O3_CHAOS_IDU_FI_HH__
#define __CPU_O3_CHAOS_IDU_FI_HH__

#include <fstream>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <vector>

#include "cpu/inst_seq.hh"
#include "cpu/reg_class.hh"
#include "cpu/static_inst_fwd.hh"
#include "params/CHAOSIDUFI.hh"
#include "sim/sim_object.hh"
#include "cpu/base.hh"

namespace gem5 { namespace o3 { class CPU; } }
namespace gem5 { namespace o3 { class DynInst; } }
namespace gem5 { class InstDecoder; }

namespace gem5
{

class CHAOSIDUFI : public SimObject
{
  public:
    CHAOSIDUFI(const CHAOSIDUFIParams &p);
    ~CHAOSIDUFI();

    void startup() override;

    // fetch.cc hook (M001/M002/M003/M005). Returns the replacement private
    // StaticInstPtr (nullptr = keep the original decode).
    StaticInstPtr maybeInject(StaticInstPtr orig, InstDecoder *dec, Addr pc);

    // fetch.cc, right after buildInst() wraps the (possibly replaced)
    // StaticInst into a DynInst — join the real seqNum to the pending
    // injection / eligible event and enumerate macroop microops.
    void noteBuildInst(const o3::DynInst *inst);

    // decode.cc hook (M004) right before the target DynInst is published to
    // Rename. May setSerializeBefore() on the target once.
    void maybeSerializeBefore(o3::DynInst *inst);

    // rename.cc hooks (M004): SerializeStall enter/exit of the target.
    // Non-const: DynInst::isTempSerializeBefore() is non-const in this tree.
    void noteRenameSerialize(o3::DynInst *inst, bool entered);

    // rename.cc hook: RAT evidence for the target, plus consumer edges for
    // the target's destination physical register(s).
    void noteRename(const o3::DynInst *inst);

    // commit.cc hook: retire evidence (destination physical values, proving
    // the same dynamic instance was not squashed).
    void noteCommitRetire(const o3::DynInst *inst);

    // commit.cc fault path: precise fault delivered at commit.
    void noteCommitFault(const o3::DynInst *inst, const std::string &fault);

    // commit.cc, right after cpu->trap(): snapshot the actual architectural
    // exception state (vector PC, ESR/ELR/VBAR/SPSR/EL) for M005.
    void noteTrapTaken(const o3::DynInst *inst);

    // rob.cc: the target lies in the squashed seq range and never retired.
    void noteRobSquash(InstSeqNum squashNum);

  private:
    BaseCPU *cpu = nullptr;
    o3::CPU *o3cpu = nullptr;

    bool enabled = false;      // hook active (count + trace); true iff model
                               // != "NONE"
    bool mutate = false;       // true = apply the single mutation; false =
                               // count-only (eligible events still traced)
    std::string model;
    std::string sampleRunID;
    std::string contextID;
    std::string timingID;
    uint64_t targetOrdinal = 0;   // 0 = count-only
    uint64_t targetPC = 0;
    std::string traceFile;

    std::ofstream tstream;
    uint64_t eventId = 0;
    uint64_t eligibleCount = 0;
    uint64_t injectedCount = 0;

    // Single-shot injection state.
    StaticInstPtr injectedRepl;   // private replacement (macroop for M003)
    InstSeqNum targetSeq = 0;     // first built DynInst of the target
    bool haveTargetSeq = false;
    uint64_t injectEventId = 0;
    uint64_t eligibleEventId = 0;
    bool pendingEligible = false; // eligible event awaiting its DynInst seq
    uint64_t pendingEligibleEvent = 0;
    unsigned pendingEligibleOrdinal = 0;
    // Every eligible decode event's DynInst seq -> (event id, decode ordinal),
    // used to emit eligible_qualified when the instance actually reaches
    // Rename (wrong-path speculative decodes never do).
    std::map<InstSeqNum, std::pair<uint64_t, unsigned>> eligibleBySeq;
    std::set<InstSeqNum> qualifiedAtRename;  // emitted eligible_qualified

    // Macroop uop enumeration (M003).
    std::map<InstSeqNum, uint64_t> uopSeq;   // uop DynInst seq -> event id
    unsigned uopOrder = 0;                   // 0-based within the macro
    bool macroComplete = false;

    // Data-propagation taint: physical registers produced by the target and
    // its consumers, restricted to integer regs and matching arch indices.
    struct TaintNode
    {
        int phys;
        int arch;
        uint64_t parentEvent;
        int depth;
        bool consumed = false;   // a downstream DynInst read this version
    };
    std::vector<TaintNode> taint;
    std::set<InstSeqNum> consumedSeq;        // consumer DynInsts already traced
    std::map<InstSeqNum, uint64_t> tracked;  // target/uop/consumer seq -> event

    bool targetRetired = false;
    bool targetSquashed = false;
    bool faultDelivered = false;

    // M004 stall lifetime.
    bool inStall = false;
    uint64_t stallEnterTick = 0;

    void emit(const std::string &type, uint64_t parentId, uint64_t pc,
              uint64_t seq, uint32_t rawWord, const std::string &extra);
    bool isTargetPc(Addr pc) const;
    void appendRegs(const o3::DynInst *inst, std::ostringstream &os) const;
    void appendStaticRegs(const StaticInstPtr &si, std::ostringstream &os) const;
    void emitMacroStructure(const StaticInstPtr &macro, uint64_t parentId,
                            uint64_t pc, uint32_t rawWord,
                            const std::string &prefix);
};

} // namespace gem5

#endif // __CPU_O3_CHAOS_IDU_FI_HH__
