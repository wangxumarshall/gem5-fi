/*
 * CHAOSIDUFI.cc — IDU deterministic single-shot fault injector + causal
 * propagation tracer.
 *
 * See CHAOSIDUFI.hh for the model semantics. Every mutation acts on a
 * PRIVATE object (fresh decodeChaos product / direct constructor) so the
 * shared decoder defaultCache, shared StaticInst and shared macro-uop objects
 * are never modified (Excel rule: no shared-object pollution).
 */

#include <cstdint>
#include <cstring>
#include <memory>
#include <sstream>
#include <string>

#include "cpu/o3/CHAOSIDU/CHAOSIDUFI.hh"

#include "arch/arm/decoder.hh"          // ArmISA::Decoder, decodeChaos
#include "arch/arm/generated/decoder.hh" // ArmISAInst::SubXSReg/Unknown64
#include "arch/arm/insts/static_inst.hh" // ArmStaticInst::asBytes/getEMI
#include "arch/arm/regs/int.hh"          // int_reg::X*
#include "arch/arm/regs/misc.hh"         // MISCREG_ESR_EL1 / ELR_EL1 ...
#include "arch/arm/types.hh"             // ExtMachInst, ArmShiftType
#include "cpu/o3/cpu.hh"
#include "cpu/o3/dyn_inst.hh"
#include "cpu/o3/regfile.hh"
#include "cpu/thread_context.hh"
#include "sim/cur_tick.hh"
#include "base/output.hh"

namespace gem5
{

using namespace ArmISA;
using namespace ArmISAInst;

// Frozen target instruction words (Excel 3.最终5模型矩阵).
static constexpr uint32_t kTargetAddWord  = 0x8b0c016a;  // ADD X10,X11,X12
static constexpr uint32_t kTargetNopWord  = 0xd503201f;  // A64 NOP (HINT #0)

// Integer arch register indices used by the frozen models.
static constexpr int kArchX9  = 9;   // M003 LDP base/writeback
static constexpr int kArchX10 = 10;  // M001/M002 destination
static constexpr int kArchX11 = 11;  // M002 decoded Rn
static constexpr int kArchX13 = 13;  // M002 substituted Rn

static inline std::string
boolStr(bool b)
{
    return b ? "true" : "false";
}

CHAOSIDUFI::CHAOSIDUFI(const CHAOSIDUFIParams &p)
    : SimObject(p),
      cpu(p.cpu),
      enabled(p.model != "NONE"),
      mutate(p.mutationEnabled),
      model(p.model),
      sampleRunID(p.sampleRunID),
      contextID(p.contextID),
      timingID(p.timingID),
      targetOrdinal(p.targetOrdinal),
      targetPC(p.targetPC),
      traceFile(p.traceFile)
{
    if (!traceFile.empty()) {
        tstream.open(traceFile, std::ios::out | std::ios::trunc);
        if (!tstream.is_open())
            warn("CHAOSIDUFI: cannot open trace file %s\n", traceFile.c_str());
    }
}

CHAOSIDUFI::~CHAOSIDUFI()
{
    if (tstream.is_open())
        tstream.close();
}

void
CHAOSIDUFI::startup()
{
    SimObject::startup();
    o3cpu = dynamic_cast<o3::CPU *>(cpu);
    if (!o3cpu) {
        warn("CHAOSIDUFI: cpu is not an O3CPU; injector disabled.\n");
        enabled = false;
        return;
    }
    o3cpu->setChaosIDU(this);

    std::ostringstream e;
    e << "\"model\":\"" << model << "\""
      << ",\"context\":\"" << contextID << "\""
      << ",\"timing\":\"" << timingID << "\""
      << ",\"sample\":\"" << sampleRunID << "\""
      << ",\"target_pc\":" << targetPC
      << ",\"target_ordinal\":" << targetOrdinal
      << ",\"mutation_enabled\":" << boolStr(mutate);
    emit("run_start", 0, targetPC, 0, 0, e.str());
}

bool
CHAOSIDUFI::isTargetPc(Addr pc) const
{
    return (targetPC == 0) || (pc == targetPC);
}

void
CHAOSIDUFI::emit(const std::string &type, uint64_t parentId, uint64_t pc,
                 uint64_t seq, uint32_t rawWord, const std::string &extra)
{
    ++eventId;
    if (!tstream.is_open())
        return;
    tstream << "{"
            << "\"event_id\":" << eventId
            << ",\"parent_event_id\":" << parentId
            << ",\"type\":\"" << type << "\""
            << ",\"model\":\"" << model << "\""
            << ",\"context\":\"" << contextID << "\""
            << ",\"timing\":\"" << timingID << "\""
            << ",\"sample\":\"" << sampleRunID << "\""
            << ",\"tick\":" << curTick()
            << ",\"pc\":" << pc
            << ",\"seq\":" << seq
            << ",\"raw_word\":" << rawWord;
    if (!extra.empty()) {
        // Callers may pass fragments that already begin with a separator
        // (appendRegs/appendStaticRegs); normalize to exactly one comma.
        const char *p = extra.c_str();
        while (*p == ',')
            ++p;
        tstream << "," << p;
    }
    tstream << "}\n";
    tstream.flush();
}

void
CHAOSIDUFI::appendStaticRegs(const StaticInstPtr &si, std::ostringstream &os) const
{
    os << ",\"num_src\":" << (int)si->numSrcRegs()
       << ",\"num_dst\":" << (int)si->numDestRegs()
       << ",\"src_arch\":[";
    for (int i = 0; i < si->numSrcRegs(); ++i)
        os << (i ? "," : "") << si->srcRegIdx(i).index();
    os << "],\"dst_arch\":[";
    for (int i = 0; i < si->numDestRegs(); ++i)
        os << (i ? "," : "") << si->destRegIdx(i).index();
    os << "]";
}

void
CHAOSIDUFI::appendRegs(const o3::DynInst *inst, std::ostringstream &os) const
{
    os << ",\"num_src\":" << (int)inst->numSrcRegs()
       << ",\"num_dst\":" << (int)inst->numDestRegs();
    for (int i = 0; i < inst->numSrcRegs(); ++i) {
        const RegId &arch = inst->srcRegIdx(i);
        PhysRegIdPtr phys = inst->renamedSrcIdx(i);
        os << ",\"src" << i << "_arch\":" << arch.index()
           << ",\"src" << i << "_phys\":" << (phys ? phys->index() : -1);
        // Only read the INT physical register file; other classes (or the
        // invalid sentinel) are recorded as UNOBSERVED instead of crashing.
        if (phys && phys->classValue() == IntRegClass) {
            os << ",\"src" << i << "_value\":"
               << o3cpu->physRegFile().getReg(phys);
        } else if (phys) {
            warn("CHAOSIDUFI: non-int source phys (seq=%llu pc=%#x slot=%d "
                 "arch=%d class=%d)\n", (unsigned long long)inst->seqNum,
                 (unsigned)inst->pcState().instAddr(), i, arch.index(),
                 (int)phys->classValue());
            os << ",\"src" << i << "_value\":\"UNOBSERVED_NON_INT\""
               << ",\"src" << i << "_class\":" << phys->classValue();
        }
    }
    for (int i = 0; i < inst->numDestRegs(); ++i) {
        const RegId &arch = inst->destRegIdx(i);
        PhysRegIdPtr phys = inst->renamedDestIdx(i);
        os << ",\"dst" << i << "_arch\":" << arch.index()
           << ",\"dst" << i << "_phys\":" << (phys ? phys->index() : -1);
    }
}

void
CHAOSIDUFI::emitMacroStructure(const StaticInstPtr &macro, uint64_t parentId,
                               uint64_t pc, uint32_t rawWord,
                               const std::string &prefix)
{
    if (!macro || !macro->isMacroop())
        return;
    std::vector<std::string> uops;
    for (unsigned i = 0; i < 32; ++i) {
        StaticInstPtr u = macro->fetchMicroop(i);
        std::ostringstream uo;
        uo << "{\"uop_order\":" << i
           << ",\"uop_name\":\"" << u->getName() << "\""
           << ",\"first\":" << boolStr(u->isFirstMicroop())
           << ",\"last\":" << boolStr(u->isLastMicroop())
           << ",\"delayed_commit\":" << boolStr(u->isDelayedCommit());
        appendStaticRegs(u, uo);
        uo << "}";
        uops.push_back(uo.str());
        if (u->isLastMicroop())
            break;
    }
    std::ostringstream e;
    e << "\"uop_count\":" << uops.size()
      << ",\"" << prefix << "_uops\":[";
    for (size_t i = 0; i < uops.size(); ++i)
        e << (i ? "," : "") << uops[i];
    e << "]";
    emit(prefix + "_structure", parentId, pc, 0, rawWord, e.str());
}

// ---------------------------------------------------------------------------
// fetch.cc hook — M001 / M002 / M003 / M005
// ---------------------------------------------------------------------------
StaticInstPtr
CHAOSIDUFI::maybeInject(StaticInstPtr orig, InstDecoder *dec, Addr pc)
{
    if (!enabled || !o3cpu || !orig)
        return nullptr;
    // NOTE: do not stop counting after the single-shot injection — the
    // eligible-event sequence must stay complete for post-run audit.

    // Pull the full 8-byte ExtMachInst back out of the decoded StaticInst.
    uint8_t buf[8];
    if (orig->asBytes(buf, sizeof(buf)) != 8)
        return nullptr;
    uint64_t raw = 0;
    std::memcpy(&raw, buf, 8);
    ExtMachInst emi;
    emi = raw;

    const uint32_t enc = emi.instBits;
    if (emi.thumb || !emi.aarch64)
        return nullptr;                 // AArch64 only

    auto *arm_dec = dynamic_cast<ArmISA::Decoder *>(dec);
    if (!arm_dec)
        return nullptr;

    bool eligible = false;
    std::string nom_leaf;               // normal leaf (mnemonic/class)
    int64_t ldp_imm = 0;                // M003: decoded writeback immediate d

    if (model == "M001" || model == "M002") {
        if (enc == kTargetAddWord && isTargetPc(pc) && !orig->isMacroop()) {
            eligible = true;
            nom_leaf = orig->getName();
        }
    } else if (model == "M003") {
        // post-index (type bits[24:23] == 0b01) load/store pair macroop.
        bool post_index = ((enc >> 23) & 0x3) == 0x1;
        if (orig->isMacroop() && post_index && isTargetPc(pc)) {
            eligible = true;
            nom_leaf = orig->getName();
            int64_t imm7 = (enc >> 15) & 0x7f;
            if (imm7 & 0x40)
                imm7 -= 0x80;
            ldp_imm = imm7 * 8;
        }
    } else if (model == "M005") {
        if (enc == kTargetNopWord && isTargetPc(pc) && !orig->isMacroop()) {
            eligible = true;
            nom_leaf = orig->getName();
        }
    }

    if (!eligible)
        return nullptr;

    ++eligibleCount;
    std::ostringstream e;
    e << "\"ordinal\":" << eligibleCount
      << ",\"normal_leaf\":\"" << nom_leaf << "\""
      << ",\"is_macroop\":" << boolStr(orig->isMacroop());
    if (model == "M003")
        e << ",\"ldp_wb_imm\":" << ldp_imm
          << ",\"post_index\":true";
    emit("eligible", 0, pc, 0, enc, e.str());
    eligibleEventId = eventId;
    pendingEligible = true;
    pendingEligibleEvent = eventId;
    pendingEligibleOrdinal = (unsigned)eligibleCount;

    // Count-only: record the normal macro expansion, do not mutate.
    if (model == "M003")
        emitMacroStructure(orig, eligibleEventId, pc, enc, "normal_macro");

    if (!mutate || targetOrdinal == 0)
        return nullptr;
    if (injectedCount > 0)
        return nullptr;
    if (eligibleCount != targetOrdinal)
        return nullptr;

    // ---- perform the single mutation ----
    StaticInstPtr repl;
    std::string act_leaf;
    std::ostringstream extra;

    extra << "\"normal_leaf\":\"" << nom_leaf << "\""
          << ",\"cache_bypassed\":true";

    if (model == "M001") {
        // decodeAddSub ADD branch -> private SubXSReg (raw word unchanged).
        RegIndex rd = enc & 0x1f;
        RegIndex rn = (enc >> 5) & 0x1f;
        RegIndex rm = (enc >> 16) & 0x1f;
        int32_t shiftAmt = (int32_t)((enc >> 10) & 0x3f);
        ArmShiftType shiftType = (ArmShiftType)((enc >> 22) & 0x3);
        repl = StaticInstPtr(new SubXSReg(emi, rd, rn, rm,
                                          shiftAmt, shiftType));
        act_leaf = repl->getName();
        extra << ",\"construction\":\"direct_ctor\""
              << ",\"decoded_leaf\":\"AddXSReg\""
              << ",\"cc_form\":false"
              << ",\"nzcv_write\":false"
              << ",\"rd\":" << (int)rd
              << ",\"rn\":" << (int)rn
              << ",\"rm\":" << (int)rm
              << ",\"shift_amt\":" << shiftAmt
              << ",\"shift_type\":" << (int)shiftType
              << ",\"sf\":1,\"s_bit\":0";
    } else if (model == "M002") {
        // Private AddXSReg via decodeChaos, then Rn srcRegIdx X11 -> X13.
        StaticInstPtr priv = arm_dec->decodeChaos(emi);
        if (priv && !priv->isMacroop()) {
            int rn_slot = -1;
            for (int i = 0; i < priv->numSrcRegs(); ++i) {
                if (priv->srcRegIdx(i).index() == kArchX11) {
                    rn_slot = i;
                    break;
                }
            }
            if (rn_slot >= 0) {
                const int orig_arch = priv->srcRegIdx(rn_slot).index();
                priv->setSrcRegIdx(rn_slot, int_reg::X13);
                repl = priv;
                act_leaf = priv->getName();
                extra << ",\"construction\":\"decodeChaos_private\""
                      << ",\"decoded_rn\":" << orig_arch
                      << ",\"mutated_src_slot\":" << rn_slot
                      << ",\"mutated_src_arch\":" << kArchX13
                      << ",\"rat_touched\":false"
                      << ",\"prf_touched\":false";
            }
        }
    } else if (model == "M003") {
        // imm7 += 1  => writeback uop immediate d -> d+8 (private macroop).
        ExtMachInst new_emi = emi;
        new_emi.instBits = enc + (1u << 15);
        StaticInstPtr priv = arm_dec->decodeChaos(new_emi);
        if (priv && priv->isMacroop()) {
            repl = priv;
            act_leaf = priv->getName();
            extra << ",\"construction\":\"decodeChaos_private\""
                  << ",\"mutated_word\":" << new_emi.instBits
                  << ",\"wb_imm_before\":" << ldp_imm
                  << ",\"wb_imm_after\":" << (ldp_imm + 8)
                  << ",\"load_pair_unchanged\":true";
            emitMacroStructure(repl, eligibleEventId, pc, new_emi.instBits,
                               "fault_macro");
        }
    } else if (model == "M005") {
        // legal NOP -> private Unknown64 (raw word unchanged).
        repl = StaticInstPtr(new Unknown64(emi));
        act_leaf = repl->getName();
        extra << ",\"construction\":\"direct_ctor\""
              << ",\"decoded_class\":\"NOP\""
              << ",\"fault_class\":\"Unknown64\""
              << ",\"is_invalid\":true";
    }

    if (!repl)
        return nullptr;

    injectedRepl = repl;
    extra << ",\"actual_leaf\":\"" << act_leaf << "\""
          << ",\"orig_inst_ptr\":" << (uintptr_t)orig.get()
          << ",\"repl_inst_ptr\":" << (uintptr_t)repl.get()
          << ",\"op_class\":" << (int)repl->opClass()
          << ",\"orig_op_class\":" << (int)orig->opClass();
    appendStaticRegs(repl, extra);

    ++injectedCount;
    emit("inject", eligibleEventId, pc, 0, enc, extra.str());
    injectEventId = eventId;
    return repl;
}

// ---------------------------------------------------------------------------
// fetch.cc noteBuildInst — join the real seqNum, enumerate macroop microops.
// ---------------------------------------------------------------------------
void
CHAOSIDUFI::noteBuildInst(const o3::DynInst *inst)
{
    if (!enabled || !inst)
        return;

    // Every eligible decode event gets its DynInst seq joined (count-only too).
    if (pendingEligible) {
        std::ostringstream e;
        e << "\"microop\":" << boolStr(inst->isMicroop())
          << ",\"static_name\":\"" << inst->staticInst->getName() << "\"";
        emit("eligible_built", pendingEligibleEvent, inst->pcState().instAddr(),
             inst->seqNum, (uint32_t)inst->staticInst->getEMI(), e.str());
        eligibleBySeq[inst->seqNum] =
            std::make_pair(pendingEligibleEvent, pendingEligibleOrdinal);
        pendingEligible = false;
    }

    if (injectEventId == 0)
        return;

    if (injectedRepl && injectedRepl->isMacroop()) {
        if (!inst->macroop || inst->macroop != injectedRepl)
            return;
        if (macroComplete)
            return;
        std::ostringstream e;
        e << "\"uop_order\":" << uopOrder
          << ",\"uop_name\":\"" << inst->staticInst->getName() << "\""
          << ",\"first\":" << boolStr(inst->staticInst->isFirstMicroop())
          << ",\"last\":" << boolStr(inst->staticInst->isLastMicroop())
          << ",\"delayed_commit\":"
          << boolStr(inst->staticInst->isDelayedCommit());
        appendStaticRegs(inst->staticInst, e);
        emit("uop_build", injectEventId, inst->pcState().instAddr(),
             inst->seqNum, (uint32_t)inst->staticInst->getEMI(), e.str());
        uopSeq[inst->seqNum] = eventId;
        tracked[inst->seqNum] = eventId;
        if (!haveTargetSeq) {
            targetSeq = inst->seqNum;
            haveTargetSeq = true;
        }
        ++uopOrder;
        if (inst->staticInst->isLastMicroop())
            macroComplete = true;
        return;
    }

    if (haveTargetSeq)
        return;
    haveTargetSeq = true;
    targetSeq = inst->seqNum;
    tracked[targetSeq] = injectEventId;
    emit("inst_built", injectEventId, inst->pcState().instAddr(),
         inst->seqNum, (uint32_t)inst->staticInst->getEMI(), "");
}

// ---------------------------------------------------------------------------
// decode.cc hook — M004 (SerializeBefore)
// ---------------------------------------------------------------------------
void
CHAOSIDUFI::maybeSerializeBefore(o3::DynInst *inst)
{
    if (!enabled || !o3cpu || !inst || model != "M004")
        return;

    uint32_t enc = static_cast<uint32_t>(inst->staticInst->getEMI());
    if (enc != kTargetAddWord)
        return;
    if (!isTargetPc(inst->pcState().instAddr()))
        return;
    if (inst->isSquashed())
        return;
    if (inst->isSerializeBefore())
        return;                        // original flag must be false

    const unsigned olderRob = o3cpu->o3ROB().numInstsInROB;
    const bool robEmpty = o3cpu->o3ROB().isEmpty(inst->threadNumber);
    if (olderRob == 0) {
        // Frozen eligibility (20_Timing_Pilots / 17_Context_5x5): the target
        // must have a real older DynInst in the ROB at Decode publish.
        std::ostringstream ne;
        ne << "\"eligible\":false,\"older_rob_entries\":0"
           << ",\"rob_empty\":true";
        emit("decode_publish", 0, inst->pcState().instAddr(),
             inst->seqNum, enc, ne.str());
        return;
    }

    ++eligibleCount;
    std::ostringstream e;
    e << "\"ordinal\":" << eligibleCount
      << ",\"eligible\":true"
      << ",\"serialize_before_before\":false"
      << ",\"older_rob_entries\":" << olderRob
      << ",\"rob_empty\":" << boolStr(robEmpty)
      << ",\"squashed\":false";
    emit("decode_publish", 0, inst->pcState().instAddr(),
         inst->seqNum, enc, e.str());
    eligibleEventId = eventId;
    eligibleBySeq[inst->seqNum] =
        std::make_pair(eligibleEventId, (unsigned)eligibleCount);

    if (!mutate || targetOrdinal == 0 || injectedCount > 0)
        return;
    if (eligibleCount != targetOrdinal)
        return;

    inst->setSerializeBefore();
    ++injectedCount;
    targetSeq = inst->seqNum;
    haveTargetSeq = true;
    tracked[targetSeq] = 0;            // patched to injectEventId below
    std::ostringstream i;
    i << "\"ordinal\":" << eligibleCount
      << ",\"serialize_before_before\":false"
      << ",\"serialize_before_after\":true"
      << ",\"older_rob_entries\":" << olderRob
      << ",\"rob_empty\":" << boolStr(robEmpty);
    emit("inject", eligibleEventId, inst->pcState().instAddr(),
         inst->seqNum, enc, i.str());
    injectEventId = eventId;
    tracked[targetSeq] = injectEventId;
}

// ---------------------------------------------------------------------------
// rename.cc hook — M004 SerializeStall enter/exit
// ---------------------------------------------------------------------------
void
CHAOSIDUFI::noteRenameSerialize(o3::DynInst *inst, bool entered)
{
    if (!enabled || !inst)
        return;
    if (inst->seqNum != targetSeq)
        return;
    uint32_t enc = static_cast<uint32_t>(inst->staticInst->getEMI());
    std::ostringstream e;
    if (entered) {
        inStall = true;
        stallEnterTick = curTick();
        e << "\"rename_state\":\"SerializeStall\""
          << ",\"older_rob_entries\":" << o3cpu->o3ROB().numInstsInROB
          << ",\"rob_empty\":"
          << boolStr(o3cpu->o3ROB().isEmpty(inst->threadNumber))
          << ",\"serialize_before_flag\":"
          << boolStr(inst->isSerializeBefore())
          << ",\"temporary\":"
          << boolStr(inst->isTempSerializeBefore());
        emit("rename_serialize_enter", injectEventId,
             inst->pcState().instAddr(), inst->seqNum, enc, e.str());
    } else {
        uint64_t dur = inStall ? (curTick() - stallEnterTick) : 0;
        inStall = false;
        e << "\"rename_state\":\"Unblocking\""
          << ",\"release_tick\":" << curTick()
          << ",\"stall_duration_ticks\":" << dur
          << ",\"rob_empty\":"
          << boolStr(o3cpu->o3ROB().isEmpty(inst->threadNumber));
        emit("rename_serialize_exit", injectEventId,
             inst->pcState().instAddr(), inst->seqNum, enc, e.str());
    }
}

// ---------------------------------------------------------------------------
// rename.cc hook — target RAT evidence + consumer edges
// ---------------------------------------------------------------------------
void
CHAOSIDUFI::noteRename(const o3::DynInst *inst)
{
    if (!enabled || !inst)
        return;

    const uint32_t enc = static_cast<uint32_t>(inst->staticInst->getEMI());

    // --- qualification: the decoded instance actually reached Rename ---
    auto q = eligibleBySeq.find(inst->seqNum);
    if (q != eligibleBySeq.end() && !qualifiedAtRename.count(inst->seqNum)) {
        std::ostringstream qe;
        qe << "\"eligible_ordinal\":" << q->second.second
           << ",\"qualified\":true";
        emit("eligible_qualified", q->second.first,
             inst->pcState().instAddr(), inst->seqNum, enc, qe.str());
        qualifiedAtRename.insert(inst->seqNum);
    }

    // --- target (or one of its macroop microops) ---
    auto it = tracked.find(inst->seqNum);
    if (it != tracked.end()) {
        std::ostringstream e;
        appendRegs(inst, e);
        if (model == "M002") {
            e << ",\"rnu_input\":\"mutated_srcRegIdx\""
              << ",\"rat_lookup\":\"normal\"";
        }
        if (model == "M004") {
            e << ",\"decode_serialize_flag\":true"
              << ",\"rename_received_flag\":true";
        }
        emit(model == "M002" ? "rename_rat" : "rename_target",
             it->second, inst->pcState().instAddr(), inst->seqNum, enc,
             e.str());

        // Seed the taint with the model's faulty destination register.
        int wantArch = -1;
        if (model == "M001" || model == "M002")
            wantArch = kArchX10;
        else if (model == "M003")
            wantArch = kArchX9;       // writeback microop writes the base
        if (wantArch >= 0) {
            for (int i = 0; i < inst->numDestRegs(); ++i) {
                if (inst->destRegIdx(i).index() != wantArch)
                    continue;
                PhysRegIdPtr phys = inst->renamedDestIdx(i);
                if (!phys)
                    continue;
                bool have = false;
                for (auto &t : taint)
                    if (t.phys == phys->index() && t.arch == wantArch)
                        have = true;
                if (!have)
                    taint.push_back({phys->index(), wantArch,
                                     it->second, 0});
            }
        }
        return;
    }

    // --- consumers (data models only) ---
    if (model != "M001" && model != "M002" && model != "M003")
        return;
    if (!haveTargetSeq || inst->seqNum <= targetSeq)
        return;
    if (consumedSeq.count(inst->seqNum))
        return;
    if (taint.empty())
        return;

    // WAW cover/correction: a younger DynInst overwrites the tainted
    // architectural register with a new physical version WITHOUT reading the
    // faulty version. Record it and drop that taint branch so later readers
    // are not falsely attributed to the injected value.
    for (int j = 0; j < inst->numDestRegs(); ++j) {
        const int darch = inst->destRegIdx(j).index();
        PhysRegIdPtr dp = inst->renamedDestIdx(j);
        if (!dp)
            continue;
        bool reads_tainted = false;
        for (int i = 0; i < inst->numSrcRegs(); ++i) {
            PhysRegIdPtr sp = inst->renamedSrcIdx(i);
            if (!sp)
                continue;
            for (const auto &t : taint)
                if (t.phys == sp->index() && t.arch == inst->srcRegIdx(i).index())
                    reads_tainted = true;
        }
        for (auto t = taint.begin(); t != taint.end();) {
            if (t->arch != darch) {
                ++t;
                continue;
            }
            if (reads_tainted) {
                // Read-modify-write consumes the tainted version; the normal
                // consumer path below records the edge.
                ++t;
                continue;
            }
            if (t->consumed) {
                // Already read: this WAW ends the branch but is not a
                // correction-before-read.
                t = taint.erase(t);
                continue;
            }
            std::ostringstream oe;
            oe << "\"overwrite_arch\":" << darch
               << ",\"new_phys\":" << dp->index()
               << ",\"old_phys\":" << t->phys
               << ",\"taint_parent_event\":" << t->parentEvent
               << ",\"overwrite_static\":\""
               << inst->staticInst->getName() << "\""
               << ",\"corrected_before_read\":true";
            emit("overwrite_waw", t->parentEvent,
                 inst->pcState().instAddr(), inst->seqNum, enc, oe.str());
            t = taint.erase(t);
        }
    }

    if (taint.empty())
        return;

    for (int i = 0; i < inst->numSrcRegs(); ++i) {
        const RegId &arch = inst->srcRegIdx(i);
        PhysRegIdPtr phys = inst->renamedSrcIdx(i);
        if (!phys)
            continue;
        for (auto &t : taint) {
            if (t.phys != phys->index() || t.arch != arch.index())
                continue;
            t.consumed = true;
            // This DynInst reads the physical version produced by the
            // target (or by an already-tainted consumer).
            consumedSeq.insert(inst->seqNum);

            std::ostringstream e;
            e << "\"consumer_src_slot\":" << i
              << ",\"consumer_src_arch\":" << arch.index()
              << ",\"consumer_src_phys\":" << phys->index()
              << ",\"taint_parent_event\":" << t.parentEvent
              << ",\"depth\":" << (t.depth + 1)
              << ",\"consumer_static\":\""
              << inst->staticInst->getName() << "\"";
            appendRegs(inst, e);
            emit("consumer_rename", t.parentEvent,
                 inst->pcState().instAddr(), inst->seqNum, enc, e.str());

            tracked[inst->seqNum] = eventId;
            if (t.depth < 8) {
                for (int j = 0; j < inst->numDestRegs(); ++j) {
                    PhysRegIdPtr dp = inst->renamedDestIdx(j);
                    if (!dp)
                        continue;
                    taint.push_back({dp->index(),
                                     inst->destRegIdx(j).index(),
                                     eventId, t.depth + 1});
                }
            }
            return;
        }
    }
}

// ---------------------------------------------------------------------------
// commit.cc hook — retire evidence; prune taint on physical register free.
// ---------------------------------------------------------------------------
void
CHAOSIDUFI::noteCommitRetire(const o3::DynInst *inst)
{
    if (!enabled || !inst)
        return;

    // An eligible decode event whose DynInst actually retires is the
    // strictest "qualified dynamic instance" for percentile selection.
    auto er = eligibleBySeq.find(inst->seqNum);
    if (er != eligibleBySeq.end()) {
        std::ostringstream ee;
        ee << "\"eligible_ordinal\":" << er->second.second
           << ",\"retired\":true";
        // Record the committed register values for the eligible dynamic
        // instance in BOTH count-only and injected runs. This lets the
        // control run prove the architectural value of the same ordinal/seq
        // without relying on the injected run's own retire event.
        appendRegs(inst, ee);
        for (int i = 0; i < inst->numDestRegs(); ++i) {
            PhysRegIdPtr dest = inst->renamedDestIdx(i);
            if (dest && dest->classValue() == IntRegClass) {
                ee << ",\"dst" << i << "_value\":"
                   << o3cpu->physRegFile().getReg(dest);
            } else if (dest) {
                ee << ",\"dst" << i << "_value\":\"UNOBSERVED_NON_INT\"";
            }
        }
        emit("eligible_retired", er->second.first,
             inst->pcState().instAddr(), inst->seqNum,
             (uint32_t)inst->staticInst->getEMI(), ee.str());
        eligibleBySeq.erase(er);
    }

    auto it = tracked.find(inst->seqNum);
    if (it == tracked.end())
        return;

    const uint32_t enc = static_cast<uint32_t>(inst->staticInst->getEMI());
    std::ostringstream e;
    appendRegs(inst, e);
    for (int i = 0; i < inst->numDestRegs(); ++i) {
        PhysRegIdPtr dest = inst->renamedDestIdx(i);
        if (dest && dest->classValue() == IntRegClass) {
            e << ",\"dst" << i << "_value\":"
              << o3cpu->physRegFile().getReg(dest);
        } else if (dest) {
            e << ",\"dst" << i << "_value\":\"UNOBSERVED_NON_INT\"";
        }
    }
    e << ",\"retired\":true";
    const bool isTarget = (inst->seqNum == targetSeq);
    const bool isTargetUop = uopSeq.count(inst->seqNum) > 0;
    if (isTarget)
        e << ",\"is_target\":true";
    if (isTargetUop)
        e << ",\"is_target_uop\":true";
    emit(isTarget ? "retire"
                  : (isTargetUop ? "target_uop_retire" : "consumer_retire"),
         it->second, inst->pcState().instAddr(), inst->seqNum, enc, e.str());

    if (isTarget)
        targetRetired = true;

    // NOTE: do NOT drop taint at retire.  A consumer can be renamed long
    // after its producer commits (front-end stall/re-fetch), and the physical
    // register still holds the produced value until a younger writer
    // reallocates it.  Taint branches end at an arch WAW overwrite instead.
}

// ---------------------------------------------------------------------------
// commit.cc fault path — precise fault at commit.
// ---------------------------------------------------------------------------
void
CHAOSIDUFI::noteCommitFault(const o3::DynInst *inst, const std::string &fault)
{
    if (!enabled || !inst)
        return;
    if (!haveTargetSeq || inst->seqNum != targetSeq)
        return;
    std::ostringstream e;
    e << "\"fault\":\"" << fault << "\""
      << ",\"commit_delivery\":\"precise\""
      << ",\"is_target\":true";
    emit("commit_fault", injectEventId, inst->pcState().instAddr(),
         inst->seqNum, (uint32_t)inst->staticInst->getEMI(), e.str());
    faultDelivered = true;
}

// ---------------------------------------------------------------------------
// commit.cc, after cpu->trap() — actual architectural exception state.
// ---------------------------------------------------------------------------
void
CHAOSIDUFI::noteTrapTaken(const o3::DynInst *inst)
{
    if (!enabled || !o3cpu || !inst)
        return;
    if (!haveTargetSeq || inst->seqNum != targetSeq)
        return;

    ThreadContext *tc = o3cpu->getContext(inst->threadNumber);
    if (!tc)
        return;
    const RegVal esr = tc->readMiscReg(MISCREG_ESR_EL1);
    const RegVal elr = tc->readMiscReg(MISCREG_ELR_EL1);
    const RegVal vbar = tc->readMiscReg(MISCREG_VBAR_EL1);
    const RegVal spsr = tc->readMiscReg(MISCREG_SPSR_EL1);
    const Addr vectorPc = tc->pcState().instAddr();

    std::ostringstream e;
    e << "\"vector_pc\":" << vectorPc
      << ",\"esr_el1\":" << esr
      << ",\"esr_ec\":" << ((esr >> 26) & 0x3f)
      << ",\"esr_iss\":" << (esr & 0x1ffffff)
      << ",\"elr_el1\":" << elr
      << ",\"vbar_el1\":" << vbar
      << ",\"spsr_el1\":" << spsr
      << ",\"el_from_spsr\":" << (spsr & 0xf)
      << ",\"trap_delivered\":true";
    emit("trap_taken", injectEventId, inst->pcState().instAddr(),
         inst->seqNum, (uint32_t)inst->staticInst->getEMI(), e.str());
}

// ---------------------------------------------------------------------------
// rob.cc hook — target squashed before commit.
// ---------------------------------------------------------------------------
void
CHAOSIDUFI::noteRobSquash(InstSeqNum squashNum)
{
    if (!enabled || !haveTargetSeq || targetRetired || targetSquashed)
        return;
    if (targetSeq <= squashNum)
        return;
    targetSquashed = true;
    std::ostringstream e;
    e << "\"squash_boundary_seq\":" << squashNum
      << ",\"target_not_retired\":" << boolStr(!targetRetired)
      << ",\"after_precise_fault\":" << boolStr(faultDelivered)
      << ",\"error_entered_arch_state\":false";
    emit("squash", injectEventId, targetPC, targetSeq, 0, e.str());
}

} // namespace gem5
