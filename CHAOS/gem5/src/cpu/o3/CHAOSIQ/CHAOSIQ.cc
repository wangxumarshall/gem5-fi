#include "cpu/o3/CHAOSIQ/CHAOSIQ.hh"

#include "cpu/o3/cpu.hh"          // o3::CPU
#include "cpu/o3/inst_queue.hh"   // InstructionQueue
#include "sim/core.hh"
#include "cpu/o3/dyn_inst.hh"     // DynInst
#include "cpu/o3/regfile.hh"      // PhysRegFile, intPhysRegId (W5.10-11)
#include "cpu/reg_class.hh"       // IntRegClass (W5.10-11)
#include "arch/arm/pcstate.hh"    // ArmISA::PCState (W5.10-11 log lines)
#include "arch/generic/pcstate.hh"
#include "debug/CHAOSIQ.hh"
#include "sim/sim_exit.hh"
#include "params/CHAOSIQ.hh"
#include "cpu/o3/fu_pool.hh"
#include <algorithm>
#include <cstring>
#include <iomanip>
#include <sstream>

namespace gem5
{

    CHAOSIQ::CHAOSIQ(const CHAOSIQParams &p)
        : SimObject(p),
          cpu(p.cpu),
          fi_mode(stringToMode(p.mode)),
          probability(p.probability),
          first_clock(p.firstClock),
          last_clock(p.lastClock),
          phase_offset(p.phaseOffset),
          fault_mask(p.faultMask),
          max_faults(p.maxFaults),
          rng_seed(p.rngSeed),
          write_log(p.writeLog),
          sampleRunId(p.sampleRunId),
          modelId(p.modelId),
          contextId(p.contextId),
          timingId(p.timingId),
          faultId(p.faultId),
          faultEnabled(p.faultEnabled),
          traceEnabled(p.traceEnabled),
          traceBranch(p.traceBranch),
          traceLSU(p.traceLSU),
          traceFile(p.traceFile),
          m002DelayCycles(p.m002DelayCycles),
          m004NormalFuIndex(p.m004NormalFuIndex),
          m004SharedFuIndex(p.m004SharedFuIndex),
          targetPc(p.targetPc)
    {
        // W7.4 (D86-D91): the register-class scope — "int" keeps the W5
        // Int-IQ modes byte-identical; "vec" extends the same modes to the
        // FP/SIMD queue (VecRegClass rename domain). Unknown values are a
        // config error (loud, never a silent int fallback).
        if (p.targetClass == "int") {
            target_reg_class = IntRegClass;
        } else if (p.targetClass == "vec") {
            target_reg_class = VecRegClass;
        } else {
            panic("CHAOSIQ: unknown targetClass '%s' (int|vec)\n",
                  p.targetClass);
        }
        fp_only = p.fpOnly;
        if (probability > 0.0f) {
            log_stream = simout.create("iq_injections.log", false, true);
            if (!log_stream || !log_stream->stream())
                panic("CHAOSIQ: Could not open log file");
            rng.seed(rng_seed != 0 ? rng_seed : rd());
            // v1.1 Phase 8.2: fixed uniform skip (driver-provided,
            // chaos_event_sample.hh) overrides the legacy geometric(0.1)
            // draw; UINT64_MAX sentinel keeps legacy behavior.
            if (p.eventsToSkip != ~0ULL)
                events_to_skip = p.eventsToSkip;
            else {
                std::geometric_distribution<uint64_t> skip_dist(0.1);
                events_to_skip = skip_dist(rng);
            }
            count_only = p.countOnly;
        }
        if (isISUFormalMode() && p.eventsToSkip == ~0ULL) {
            // Formal ISU runs always use an explicit ordinal from the
            // fault-off golden pre-scan; default 0 means the first event.
            events_to_skip = 0;
        }
        if (traceEnabled) {
            trace_stream = simout.create(traceFile, false, true);
            if (!trace_stream || !trace_stream->stream())
                panic("CHAOSIQ: could not open ISU trace file '%s'\n",
                      traceFile);
        }
    }

    CHAOSIQ::~CHAOSIQ()
    {
        // v1.1 Phase 8.2 countOnlyMode: the driver's dry-run learns
        // N_eligible from this line (campaign.py parses the log).
        if (count_only && log_stream && log_stream->stream()) {
            *(log_stream->stream()) << "CHAOS_ELIGIBLE_COUNT=" << eligible_count
                << std::endl;
        }
    }

    CHAOSIQ::Mode
    CHAOSIQ::stringToMode(const std::string &s) {
        if (s == "src_ready_bitflip") return Mode::SrcReadyBitflip;
        if (s == "wake_phase") return Mode::WakePhase;
        // W5.10-W5.12 (ooo 04-design-matrix D47-D55, Int Dispatch/ROB):
        // the Int-IQ entry's ready bit (D47-D49), its source-tag field
        // (D50-D54) and the dispatch-port FU-class misroute (D55).
        if (s == "ready_early") return Mode::ReadyEarly;
        if (s == "ready_never") return Mode::ReadyNever;
        if (s == "ready_never_event") return Mode::ReadyNeverEvent;
        if (s == "tag_swap") return Mode::TagSwap;
        if (s == "tag_bitflip") return Mode::TagBitflip;
        if (s == "tag_bitflip2") return Mode::TagBitflip2;
        if (s == "tag_stuck") return Mode::TagStuck;
        if (s == "tag_stale_read") return Mode::TagStaleRead;
        if (s == "dispatch_misroute") return Mode::DispatchMisroute;
        if (s == "m001_ready_early_exact") return Mode::M001ReadyEarlyExact;
        if (s == "m002_wake_defer_4") return Mode::M002WakeDefer4;
        if (s == "m003_select_skip_one") return Mode::M003SelectSkipOne;
        if (s == "m004_fu_route") return Mode::M004FURoute;
        return Mode::WakeOmit;  // default / unknown
    }

    bool
    CHAOSIQ::inWindow() {
        // Frequency-correct: use the CPU's actual clock period for the
        // cycles->ticks conversion (C0 2GHz=500t/cyc, C2-KP 2.6GHz~385t/cyc).
        // The old *1000 assumed 1GHz and never opened the window on C2.
        if (!cpu) return false;
        auto *o3cpu = dynamic_cast<o3::CPU *>(cpu);
        if (!o3cpu) return false;
        Tick now = curTick();
        Tick period = o3cpu->clockPeriod();
        Tick f = first_clock * period;
        if (now < f) return false;
        if (last_clock != 0 && now > last_clock * period) return false;
        return true;
    }

    bool
    CHAOSIQ::shouldOmitWake(ThreadID tid, const o3::DynInstPtr &completed_inst)
    {
        if (fi_mode != Mode::WakeOmit) return false;
        if (!cpu || probability <= 0.0f) return false;
        if (max_faults != 0 && faults_injected_count >= max_faults) return false;
        if (!inWindow()) return false;
        // W7.4 D86 fpOnly: restrict eligibility to FP/SIMD completed
        // instructions (the "FP/SIMD 队列版" scoping) — placed BEFORE the
        // skip counter / RNG draw so non-FP events stay invisible to the
        // sampling discipline.
        if (fp_only && !isFpOpClass(completed_inst->opClass())) return false;
        // Sampling-bias fix (findings.md Phase 3.0): skip the first N
        // eligible wakeup events (N ~ geometric(0.1) from the seed).
        if (count_only) { ++eligible_count; return false; }
        if (events_to_skip > 0) {
            --events_to_skip;
            return false;
        }
        std::uniform_real_distribution<float> pd(0.0f, 1.0f);
        if (pd(rng) > probability) return false;

        // §2.5 wake_omit (F6): drop this wakeup broadcast. Dependents of the
        // completed inst stay not-ready (one missed wake) — models method3
        // timing-race phase shift / dropped-wake fault.
        faults_injected_count++;
        if (write_log) {
            *(log_stream->stream()) << "Tick: " << curTick()
                << ", Site: iq_wakeDependents, mode=wake_omit, tid=" << (int)tid
                << ", completed_sn=" << completed_inst->seqNum
                << ", phase_offset=" << phase_offset;
            if (fp_only)
                *(log_stream->stream()) << ", fp_only=1, op_class="
                    << enums::OpClassStrings[
                        static_cast<int>(completed_inst->opClass())];
            *(log_stream->stream())
                << ", faults_injected: " << faults_injected_count
                << std::endl;
        }
        return true;  // caller skips the wakeup broadcast
    }

    bool
    CHAOSIQ::shouldWrongSourceWake(ThreadID tid,
                                   const o3::DynInstPtr &completed_inst)
    {
        // §2.5 F5 src_ready_bitflip: gate ONLY. The dependency-graph surgery
        // (pop a not-ready dependent from a different chain, markSrcRegReady,
        // addIfReady) lives in InstructionQueue::wakeDependents — it owns
        // dependGraph/addIfReady/scoreboard and we don't want to expose them.
        if (fi_mode != Mode::SrcReadyBitflip) return false;
        if (!cpu || probability <= 0.0f) return false;
        if (max_faults != 0 && faults_injected_count >= max_faults) return false;
        if (!inWindow()) return false;
        if (!completed_inst) return false;
        // W7.4 D86 fpOnly (see shouldOmitWake): the trigger wake is
        // restricted to FP/SIMD producers. HONEST NOTE: the victim
        // (the not-ready dependent popped from a different chain by the
        // inst_queue surgery) is selected class-agnostically — the filter
        // biases the trigger, it does not guarantee the victim's class.
        if (fp_only && !isFpOpClass(completed_inst->opClass())) return false;

        // sampling-bias fix: skip on eligible completed-inst events
        if (count_only) { ++eligible_count; return false; }
        if (events_to_skip > 0) { --events_to_skip; return false; }
        std::uniform_real_distribution<float> pd(0.0f, 1.0f);
        if (pd(rng) > probability) return false;

        faults_injected_count++;
        if (write_log) {
            *(log_stream->stream()) << "Tick: " << curTick()
                << ", Site: iq_wakeDependents, mode=src_ready_bitflip"
                << ", tid=" << (int)tid
                << ", completed_sn=" << completed_inst->seqNum;
            if (fp_only)
                *(log_stream->stream()) << ", fp_only=1, op_class="
                    << enums::OpClassStrings[
                        static_cast<int>(completed_inst->opClass())];
            *(log_stream->stream())
                << ", faults_injected: " << faults_injected_count
                << std::endl;
        }
        return true;
    }

    bool
    CHAOSIQ::shouldDelayWake(ThreadID tid, const o3::DynInstPtr &completed_inst)
    {
        // §2.5 F6 wake_phase: gate. The caller (InstructionQueue) skips this
        // broadcast now and re-issues it after |phase_offset| cycles via its
        // own scheduled event. phase_offset <= 0 is a config error for this
        // mode (advance = wake in the past = no-op; documented E3 limit).
        if (fi_mode != Mode::WakePhase) return false;
        if (!cpu || probability <= 0.0f) return false;
        if (phase_offset <= 0) return false;  // delay only; advance not modeled
        if (max_faults != 0 && faults_injected_count >= max_faults) return false;
        if (!inWindow()) return false;
        if (!completed_inst) return false;
        // W7.4 D86 fpOnly (see shouldOmitWake).
        if (fp_only && !isFpOpClass(completed_inst->opClass())) return false;

        if (count_only) { ++eligible_count; return false; }
        if (events_to_skip > 0) { --events_to_skip; return false; }
        std::uniform_real_distribution<float> pd(0.0f, 1.0f);
        if (pd(rng) > probability) return false;

        faults_injected_count++;
        if (write_log) {
            *(log_stream->stream()) << "Tick: " << curTick()
                << ", Site: iq_wakeDependents, mode=wake_phase"
                << ", tid=" << (int)tid
                << ", completed_sn=" << completed_inst->seqNum
                << ", phase_offset=+" << phase_offset;
            if (fp_only)
                *(log_stream->stream()) << ", fp_only=1, op_class="
                    << enums::OpClassStrings[
                        static_cast<int>(completed_inst->opClass())];
            *(log_stream->stream())
                << ", faults_injected: " << faults_injected_count
                << std::endl;
        }
        return true;
    }

    // ------------------------------------------------------------------
    // W5.10-W5.12 (ooo 04-design-matrix D47-D55, Int Dispatch/ROB)

    bool
    CHAOSIQ::gateEligible()
    {
        // Shared per-event gate for the W5 insert/wake/issue-site hooks:
        // window + max_faults + the events_to_skip sampling discipline +
        // the probability draw (the existing CHAOSIQ house style).
        if (!cpu || probability <= 0.0f) return false;
        if (max_faults != 0 && faults_injected_count >= max_faults)
            return false;
        if (!inWindow()) return false;
        if (count_only) { ++eligible_count; return false; }
        if (events_to_skip > 0) { --events_to_skip; return false; }
        std::uniform_real_distribution<float> pd(0.0f, 1.0f);
        if (pd(rng) > probability) return false;
        return true;
    }

    // W7.4 class helpers (D86-D91): the tag-index domain and the
    // PhysRegId factory of the target register class. int = the W5
    // [0, numIntPhysRegs) domain / intPhysRegId; vec = [0,
    // numVecPhysRegs) / vecPhysRegId (regfile.hh:172-177).
    int
    CHAOSIQ::numTargetPhysRegs(o3::CPU *o3cpu)
    {
        return (int)(target_reg_class == IntRegClass
            ? o3cpu->physRegFile().numIntPhysRegs()
            : o3cpu->physRegFile().numVecPhysRegs());
    }

    PhysRegIdPtr
    CHAOSIQ::targetPhysRegId(o3::CPU *o3cpu, int idx)
    {
        return target_reg_class == IntRegClass
            ? o3cpu->physRegFile().intPhysRegId(idx)
            : o3cpu->physRegFile().vecPhysRegId(idx);
    }

    const char *
    CHAOSIQ::targetClassName()
    {
        return target_reg_class == IntRegClass ? "int" : "vec";
    }

    // W7.4 D86: the FP/SIMD opClass filter (Float* ∪ SimdFloat*, the
    // CHAOSFPU §2.6 isFpOpClass convention) — integer SIMD stays out of
    // the fpOnly scoping (documented, same caliber as W7.1's fpOnly).
    bool
    CHAOSIQ::isFpOpClass(OpClass oc)
    {
        return oc == FloatAddOp || oc == FloatCmpOp || oc == FloatCvtOp ||
               oc == FloatMultOp || oc == FloatMultAccOp || oc == FloatDivOp ||
               oc == FloatMiscOp || oc == FloatSqrtOp ||
               oc == SimdFloatAddOp || oc == SimdFloatAluOp ||
               oc == SimdFloatCmpOp || oc == SimdFloatCvtOp ||
               oc == SimdFloatMultOp || oc == SimdFloatMultAccOp ||
               oc == SimdFloatDivOp || oc == SimdFloatSqrtOp ||
               oc == SimdFloatMiscOp;
    }

    int
    CHAOSIQ::collectSrcSlots(const o3::DynInstPtr &inst,
                             std::vector<int> &slots)
    {
        // W5.10-11 Int-IQ scope / W7.4 FP-SIMD twin: the tag/ready fields
        // live on the TARGET-class source slots — IntRegClass ("int", the
        // W5 population) or VecRegClass ("vec" — scalar FP, FP SIMD AND
        // integer SIMD sources all rename onto VecRegClass on AArch64, so
        // the one vec class is the whole FP/SIMD queue population).
        slots.clear();
        for (int i = 0; i < (int)inst->numSrcRegs(); i++) {
            PhysRegIdPtr s = inst->renamedSrcIdx(i);
            if (!s) continue;
            if (s->classValue() != target_reg_class) continue;
            slots.push_back(i);
        }
        return (int)slots.size();
    }

    bool
    CHAOSIQ::maybeCorruptTag(ThreadID tid, const o3::DynInstPtr &inst)
    {
        // W5.11 D50-D54 (ooo 04-design-matrix R51-R55) / W7.4 D87-D91
        // (R88-R92, the FP/SIMD twins): corrupt ONE target-class source
        // TAG of the IQ entry as it is written (the hook sits in
        // InstructionQueue::insert BEFORE addToDependents, so the
        // dependency graph, the scoreboard check and the issue-time
        // operand read — DynInst::getRegOperand reads renamedSrcIdx,
        // dyn_inst.hh — all follow the corrupted tag: the entry WAITS FOR
        // and READS the wrong physreg, the faithful CAM-tag-mismatch
        // realization; no IQ-internal surgery needed). targetClass=vec
        // scopes the population to VecRegClass source tags (the FP/SIMD
        // queue: scalar FP + FP SIMD + integer SIMD, all renamed onto
        // VecRegClass) with the [0, numVecPhysRegs) tag domain.
        if (fi_mode != Mode::TagSwap && fi_mode != Mode::TagBitflip
                && fi_mode != Mode::TagBitflip2 && fi_mode != Mode::TagStuck
                && fi_mode != Mode::TagStaleRead)
            return false;
        if (!cpu) return false;
        auto *o3cpu = dynamic_cast<o3::CPU *>(cpu);
        if (!o3cpu) return false;
        // W5.10-11 Int-IQ scope / W7.4 FP-SIMD twin (D87-91): "int" keeps
        // the W5 population gate (FP/vector entries are NOT this unit's
        // population); "vec" scopes by the SLOT CLASS below instead — the
        // FP/SIMD queue population is exactly "has a VecRegClass source
        // tag" (scalar FP, FP SIMD and integer SIMD all rename onto
        // VecRegClass), so an entry with no vec-class src slot is
        // honestly skipped (no field), whatever its instruction class.
        if (target_reg_class == IntRegClass
                && (inst->isFloating() || inst->isVector()))
            return false;

        // bounded skip logging (an IQ insert fires per inst — a per-skip
        // line would flood the log)
        static thread_local uint64_t skip_logs = 0;

        // F5 tag_stuck: arming is the counted fault; the write-path mask
        // applies at the ARMED entry's single tag write (gem5 never
        // rewrites renamedSrcIdx while the entry is IQ-resident —
        // persistence = value permanence; noteTagWake logs the
        // wrong-chain consumption evidence).
        if (fi_mode == Mode::TagStuck) {
            if (!tag_stuck_armed) {
                std::vector<int> slots;
                int n = collectSrcSlots(inst, slots);
                if (n == 0) return false;   // arm on an entry WITH the field
                if (!gateEligible()) return false;
                int num_phys = numTargetPhysRegs(o3cpu);
                int nbits = 0; int tmp = num_phys;
                while (tmp > 1) { nbits++; tmp >>= 1; }
                if (nbits < 1) nbits = 1;
                tag_stuck_bit = fault_mask
                    ? (int)__builtin_ctzll(fault_mask) % nbits
                    : (int)(rng() % (unsigned)nbits);
                tag_stuck_polarity = (int)(rng() % 2);
                tag_stuck_slot = slots[(int)(rng() % (unsigned)n)];
                tag_stuck_sn = inst->seqNum;
                tag_stuck_armed = true;
                tag_stuck_wakes = 0;
                faults_injected_count++;
                if (write_log) {
                    *(log_stream->stream()) << "Tick: " << curTick()
                        << ", Site: iq_insert, mode=tag_stuck, ARMED"
                        << ", tid=" << (int)tid
                        << ", sn=" << tag_stuck_sn
                        << ", class=" << targetClassName()
                        << ", src_slot=" << tag_stuck_slot
                        << ", bit=" << tag_stuck_bit
                        << ", polarity=" << tag_stuck_polarity
                        << (tag_stuck_polarity ? " (stuck_at_one)"
                                               : " (stuck_at_zero)")
                        << ", write_path=iq_insert (the single write of an"
                           " entry's tag field — gem5 never rewrites"
                           " renamedSrcIdx while IQ-resident; persistence ="
                           " value permanence, wrong-chain consumption"
                           " logged at wake)"
                        << ", faults_injected: " << faults_injected_count
                        << std::endl;
                }
                // fall through: mask THIS entry's tag write now.
            }
            // The ARMED entry's single tag write gets the mask (for the
            // just-armed entry this IS that write; every later insert is
            // a different entry — no cell, no action).
            {
                if (inst->seqNum != tag_stuck_sn) return false;
                if (tag_stuck_slot >= (int)inst->numSrcRegs())
                    return false;
                PhysRegIdPtr cur = inst->renamedSrcIdx(tag_stuck_slot);
                if (!cur || cur->classValue() != target_reg_class)
                    return false;
                int written = cur->index();
                int num_phys = numTargetPhysRegs(o3cpu);
                int masked = tag_stuck_polarity
                    ? (written | (1 << tag_stuck_bit))
                    : (written & ~(1 << tag_stuck_bit));
                if (masked == written) {
                    if (write_log) {
                        *(log_stream->stream()) << "Tick: " << curTick()
                            << ", Site: iq_insert, mode=tag_stuck"
                            << ", tid=" << (int)tid
                            << ", sn=" << inst->seqNum
                            << ", class=" << targetClassName()
                            << ", src_slot=" << tag_stuck_slot
                            << ", write_tag=" << written
                            << ", stored_tag=" << masked
                            << " (bit " << tag_stuck_bit << " already at "
                            << tag_stuck_polarity
                            << ", no observable change)"
                            << ", faults_injected: "
                            << faults_injected_count << std::endl;
                    }
                    return true;
                }
                if (masked < 0 || masked >= num_phys) {
                    if (write_log) {
                        *(log_stream->stream()) << "Tick: " << curTick()
                            << ", Site: iq_insert, mode=tag_stuck"
                            << ", tid=" << (int)tid
                            << ", sn=" << inst->seqNum
                            << ", class=" << targetClassName()
                            << ", src_slot=" << tag_stuck_slot
                            << ", write_tag=" << written
                            << " — forced idx " << masked << " out of [0,"
                            << num_phys << ") (skipped this write, no clamp)"
                            << ", faults_injected: "
                            << faults_injected_count << std::endl;
                    }
                    return false;
                }
                inst->renameSrcReg(tag_stuck_slot,
                    targetPhysRegId(o3cpu, masked));
                if (write_log) {
                    *(log_stream->stream()) << "Tick: " << curTick()
                        << ", Site: iq_insert, mode=tag_stuck"
                        << ", tid=" << (int)tid
                        << ", sn=" << inst->seqNum
                        << ", class=" << targetClassName()
                        << ", src_slot=" << tag_stuck_slot
                        << ", write_tag=" << written
                        << ", stored_tag=" << masked
                        << ", bit=" << tag_stuck_bit << " forced to "
                        << tag_stuck_polarity
                        << ", hamming="
                        << __builtin_popcountll((uint64_t)written
                                                ^ (uint64_t)masked)
                        << ", faults_injected: " << faults_injected_count
                        << std::endl;
                }
                return true;
            }
        }

        std::vector<int> slots;
        int n = collectSrcSlots(inst, slots);
        if (n == 0) {
            if (write_log && skip_logs < 32) {
                ++skip_logs;
                *(log_stream->stream()) << "Tick: " << curTick()
                    << ", Site: iq_insert, tid=" << (int)tid
                    << ", sn=" << inst->seqNum
                    << " — entry has no " << targetClassName()
                    << " src tag (skipped, no field)"
                    << ", skip_log: " << skip_logs
                    << ", faults_injected: " << faults_injected_count
                    << std::endl;
            }
            return false;
        }
        if (!gateEligible()) return false;

        int slot = slots[(int)(rng() % (unsigned)n)];
        PhysRegIdPtr cur = inst->renamedSrcIdx(slot);
        int cur_idx = cur->index();
        int num_phys = numTargetPhysRegs(o3cpu);
        if (num_phys <= 1) return false;

        if (fi_mode == Mode::TagStaleRead) {
            // D54 (R55) / D91 (R92): at the slot-overwrite instant the tag
            // write silently FAILS — the slot retains the PREVIOUS
            // occupant's tag; the entry waits for / reads a long-retired,
            // unrelated physreg ("旧 tag 大概率仍指向一个存在的、有
            // 真实数据的物理寄存器"). HONEST APPROXIMATION: gem5's IQ has
            // no slot array — the previous occupant = the newest
            // issue-time departure (noteIqDeparture ring) with a
            // TARGET-class tag at the SAME slot index.
            // ROBUSTNESS (W7.4 fix, found by the nbody directed run):
            // DynInst's _srcIdx entries are POINTERS into array storage
            // that gem5 RECYCLES through the inst pool — a departed
            // micro-op's tag storage can be overwritten while our ring
            // still holds the DynInst ref (observed: a scanned "vec tag"
            // of index 60128 on the 48-entry vec pool; aliasing it gave a
            // dangling pointer and a PhysRegFile::getReg panic). Guards:
            // (1) the candidate index must lie in the legal [0, num_phys)
            // target domain — a garbage/dangling read is honestly skipped;
            // (2) the injected id is RECONSTRUCTED from the regfile's
            // permanent id table (targetPhysRegId) — never aliased from
            // the departed inst's recyclable pointer storage.
            int stale_idx = -1;
            uint64_t prev_sn = 0;
            for (auto it = tag_departed.rbegin();
                    it != tag_departed.rend(); ++it) {
                if ((*it)->seqNum == inst->seqNum) continue;
                if (slot >= (int)(*it)->numSrcRegs()) continue;
                PhysRegIdPtr s = (*it)->renamedSrcIdx(slot);
                if (!s || s->classValue() != target_reg_class) continue;
                int cand = s->index();
                if (cand < 0 || cand >= num_phys) continue;  // garbage tag
                stale_idx = cand;
                prev_sn = (*it)->seqNum;
                break;
            }
            if (stale_idx < 0 || stale_idx == cur_idx) {
                if (write_log && skip_logs < 32) {
                    ++skip_logs;
                    *(log_stream->stream()) << "Tick: " << curTick()
                        << ", Site: iq_insert, mode=tag_stale_read"
                        << ", tid=" << (int)tid
                        << ", sn=" << inst->seqNum
                        << ", class=" << targetClassName()
                        << ", src_slot=" << slot
                        << ", true_tag=" << cur_idx
                        << " — no departed occupant with a legal "
                        << targetClassName() << " tag at"
                           " this slot in the ring (skipped, no injection)"
                        << ", skip_log: " << skip_logs
                        << ", faults_injected: " << faults_injected_count
                        << std::endl;
                }
                return false;
            }
            inst->renameSrcReg(slot, targetPhysRegId(o3cpu, stale_idx));
            faults_injected_count++;
            if (write_log) {
                *(log_stream->stream()) << "Tick: " << curTick()
                    << ", Site: iq_insert, mode=tag_stale_read"
                    << ", tid=" << (int)tid
                    << ", sn=" << inst->seqNum
                    << ", class=" << targetClassName()
                    << ", src_slot=" << slot
                    << ", true_tag=" << cur_idx
                    << " (this slot's tag write SILENTLY FAILED)"
                    << ", stale_tag=" << stale_idx
                    << ", previous_occupant_sn=" << prev_sn
                    << ", approx=prev_issue_departure_same_slot (gem5 IQ"
                       " has no slot array — previous occupant = newest"
                       " issue-time departure with a "
                    << targetClassName() << " tag at the same"
                       " slot index, the D40 stale_departure pattern;"
                       " id reconstructed from the regfile table)"
                    << ", faults_injected: " << faults_injected_count
                    << std::endl;
            }
            return true;
        }

        int new_idx = -1;
        int log_b1 = -1, log_b2 = -1;
        if (fi_mode == Mode::TagSwap) {
            // D50 (R51) / D87 (R88): 换值 — the waiting tag becomes
            // ANOTHER physreg number of the target class (random legal
            // id, the RAT-A setEntry semantics). The new tag may be
            // in-flight (wrong producer wait) or already-written
            // (immediate stale read) — both the designed behaviors.
            do {
                new_idx = (int)(rng() % (unsigned)num_phys);
            } while (new_idx == cur_idx);
        } else {
            // D51/D52 / D88/D89: 1 / 2 distinct random bits of the
            // target-class tag index (the destid_bitflip domain policy:
            // bits of the tag field, out-of-range = honest skip, never
            // clamped).
            int nbits = 0; int tmp = num_phys;
            while (tmp > 1) { nbits++; tmp >>= 1; }
            if (nbits < 1) nbits = 1;
            if (fi_mode == Mode::TagBitflip) {
                int bit = fault_mask
                    ? (int)__builtin_ctzll(fault_mask) % nbits
                    : (int)(rng() % (unsigned)nbits);
                new_idx = cur_idx ^ (1 << bit);
                log_b1 = bit;
            } else {
                if (nbits < 2) return false;
                int b1 = 0, b2 = 0;
                if (__builtin_popcountll(fault_mask) >= 2) {
                    b1 = (int)__builtin_ctzll(fault_mask);
                    uint64_t rest = fault_mask & ~(1ULL << b1);
                    b2 = (int)__builtin_ctzll(rest);
                } else {
                    b1 = (int)(rng() % (unsigned)nbits);
                    b2 = (int)(rng() % (unsigned)(nbits - 1));
                    if (b2 >= b1) b2++;
                }
                if (b1 == b2 || b1 >= nbits || b2 >= nbits) return false;
                new_idx = cur_idx ^ (1 << b1) ^ (1 << b2);
                log_b1 = b1; log_b2 = b2;
            }
            if (new_idx < 0 || new_idx >= num_phys) {
                if (write_log && skip_logs < 32) {
                    ++skip_logs;
                    *(log_stream->stream()) << "Tick: " << curTick()
                        << ", Site: iq_insert, mode="
                        << (fi_mode == Mode::TagBitflip
                                ? "tag_bitflip" : "tag_bitflip2")
                        << ", tid=" << (int)tid
                        << ", sn=" << inst->seqNum
                        << ", class=" << targetClassName()
                        << ", old_tag=" << cur_idx
                        << " — flipped idx " << new_idx << " out of [0,"
                        << num_phys << ") (skipped, no clamp)"
                        << ", skip_log: " << skip_logs
                        << ", faults_injected: " << faults_injected_count
                        << std::endl;
                }
                return false;
            }
        }
        if (new_idx < 0 || new_idx == cur_idx || new_idx >= num_phys)
            return false;

        inst->renameSrcReg(slot, targetPhysRegId(o3cpu, new_idx));
        faults_injected_count++;
        if (write_log) {
            *(log_stream->stream()) << "Tick: " << curTick()
                << ", Site: iq_insert, mode="
                << (fi_mode == Mode::TagSwap ? "tag_swap"
                    : fi_mode == Mode::TagBitflip ? "tag_bitflip"
                    : "tag_bitflip2")
                << ", tid=" << (int)tid
                << ", sn=" << inst->seqNum
                << ", class=" << targetClassName()
                << ", tag_domain=[0," << num_phys << ")"
                << ", src_slot=" << slot
                << ", old_tag=" << cur_idx
                << ", new_tag=" << new_idx;
            if (fi_mode == Mode::TagBitflip || fi_mode == Mode::TagBitflip2) {
                *(log_stream->stream()) << ", bits=(" << log_b1;
                if (fi_mode == Mode::TagBitflip2)
                    *(log_stream->stream()) << "," << log_b2;
                *(log_stream->stream()) << ")"
                    << ", hamming="
                    << __builtin_popcountll((uint64_t)cur_idx
                                            ^ (uint64_t)new_idx);
            }
            *(log_stream->stream())
                << " (dependency wait AND operand read both follow the"
                   " corrupted tag — getRegOperand reads renamedSrcIdx)"
                << ", faults_injected: " << faults_injected_count
                << std::endl;
        }
        return true;
    }

    void
    CHAOSIQ::maybeReadyEarly(ThreadID tid, const o3::DynInstPtr &inst)
    {
        // W5.10 D47 (ooo 04-design-matrix R48, ready位·提前置位) / W7.4
        // D86 (R87, the FP/SIMD twin): force ONE not-yet-ready
        // TARGET-class source slot's ready bit at IQ entry — the entry
        // lies about its operand availability. The hook sits BEFORE
        // addToDependents: the per-slot bit keeps the entry OFF that
        // slot's dependency chain (no later wake can re-mark it — the
        // scheduleReadyInsts assert(iq) double-issue artifact is
        // impossible), while the incremented counter lets a
        // last-unready-slot entry reach the normal addIfReady at the end
        // of insert() THIS cycle — it issues and reads the physreg BEFORE
        // the producer's writeback lands (stale-PRF-value silent-SDC
        // family, same value source as the verified done_early /
        // src_ready_bitflip modes). D86's vec scope: the ready bit of a
        // VecRegClass source slot (scalar FP / SIMD operands).
        if (fi_mode != Mode::ReadyEarly) return;
        if (!cpu) return;
        // W5 Int-IQ population gate / W7.4 vec twin (see maybeCorruptTag:
        // "vec" scopes by slot class — the FP/SIMD queue population).
        if (target_reg_class == IntRegClass
                && (inst->isFloating() || inst->isVector()))
            return;

        std::vector<int> slots;
        int n = collectSrcSlots(inst, slots);
        if (n == 0) return;
        // only slots that are NOT ready yet (the lie has content)
        std::vector<int> unready;
        for (int i = 0; i < n; i++)
            if (!inst->readySrcIdx(slots[i])) unready.push_back(slots[i]);
        if (unready.empty()) return;   // fully ready already — nothing to lie about
        if (!gateEligible()) return;

        int slot = unready[(int)(rng() % (unsigned)unready.size())];
        int src_phys = inst->renamedSrcIdx(slot)->index();
        int old_ready = (int)inst->readyRegs;
        inst->markSrcRegReady(slot);   // per-slot bit + counter (+CanIssue)
        faults_injected_count++;
        if (write_log) {
            *(log_stream->stream()) << "Tick: " << curTick()
                << ", Site: iq_insert, mode=ready_early"
                << ", tid=" << (int)tid
                << ", sn=" << inst->seqNum
                << ", class=" << targetClassName()
                << ", pc=0x" << std::hex
                << inst->pcState().as<ArmISA::PCState>().pc() << std::dec
                << ", src_slot=" << slot
                << ", src_phys=" << src_phys
                << ", ready_regs " << old_ready << " -> "
                << (int)inst->readyRegs << " / "
                << (int)inst->numSrcRegs()
                << (inst->readyToIssue()
                        ? " (entry became issueable NOW — it will read the"
                          " physreg cell BEFORE the producer's writeback:"
                          " stale value, the 状态位撒谎 silent-SDC path)"
                        : " (one wake short — will issue one wake EARLY)")
                << ", faults_injected: " << faults_injected_count
                << std::endl;
        }
    }

    bool
    CHAOSIQ::shouldSuppressReadyMark(const o3::DynInstPtr &dep_inst,
                                     RegIndex producer_flat,
                                     unsigned iq_used, unsigned iq_cap)
    {
        // W5.10 D48/D49 (R49/R50, ready位·永不置位): the operand IS ready
        // (its producer completed — this wake carries the value's
        // availability) but the ready bit never sets: SUPPRESS this
        // markSrcRegReady. The pop already consumed the entry's only wake
        // for that slot, so the entry's readyRegs can never reach
        // numSrcRegs — it sits in the IQ forever, the in-order ROB head
        // blocks on it, the ROB/IQ fill (resource-exhaustion Timeout,
        // the free-list-leak family). D49 fires only when the IQ is
        // >80% full (iq_used*5 > iq_cap*4, the "约 51/64 项" gate).
        if (fi_mode != Mode::ReadyNever && fi_mode != Mode::ReadyNeverEvent)
            return false;
        if (!dep_inst || dep_inst->isSquashed()) return false;
        if (dep_inst->isFloating() || dep_inst->isVector()) return false;
        if (fi_mode == Mode::ReadyNeverEvent) {
            if (iq_cap == 0) return false;
            if (!((uint64_t)iq_used * 5 > (uint64_t)iq_cap * 4))
                return false;
        }
        if (!gateEligible()) return false;

        faults_injected_count++;
        if (write_log) {
            *(log_stream->stream()) << "Tick: " << curTick()
                << ", Site: iq_wakeDependents, mode="
                << (fi_mode == Mode::ReadyNever
                        ? "ready_never" : "ready_never_event")
                << ", tid=" << (int)dep_inst->threadNumber
                << ", sn=" << dep_inst->seqNum
                << ", pc=0x" << std::hex
                << dep_inst->pcState().as<ArmISA::PCState>().pc()
                << std::dec
                << ", producer_flat=" << (unsigned)producer_flat
                << ", markSrcRegReady SUPPRESSED (ready_regs stays "
                << (int)dep_inst->readyRegs << " / "
                << (int)dep_inst->numSrcRegs()
                << " — the wake was consumed; this entry is permanently"
                   " never-ready: it wedges the IQ/ROB -> Timeout)"
                << ", iq_occupancy=" << iq_used << "/" << iq_cap
                << (fi_mode == Mode::ReadyNeverEvent
                        ? " (event gate IQ>80% satisfied)" : "")
                << ", faults_injected: " << faults_injected_count
                << std::endl;
        }
        return true;
    }

    void
    CHAOSIQ::noteTagWake(const o3::DynInstPtr &dep_inst,
                         RegIndex chain_flat)
    {
        // D53 tag_stuck persistence evidence: the ARMED entry was woken
        // through a chain — its corrupted tag actually matched a
        // producer's broadcast ("该 IQ 项占用期间是否反复触发同一种
        // tag 匹配偏差"). Zero cost unless tag_stuck is armed.
        if (fi_mode != Mode::TagStuck || !tag_stuck_armed) return;
        if (!dep_inst || dep_inst->seqNum != tag_stuck_sn) return;
        tag_stuck_wakes++;
        if (write_log && tag_stuck_wakes <= 10) {
            *(log_stream->stream()) << "Tick: " << curTick()
                << ", Site: iq_wakeDependents, mode=tag_stuck"
                << ", STUCK_TAG_CONSUMED: armed entry sn=" << tag_stuck_sn
                << " woken via chain flat=" << (unsigned)chain_flat
                << " (the corrupted tag matched a producer broadcast)"
                << ", wrong_chain_wakes: " << tag_stuck_wakes
                << (tag_stuck_wakes == 10 ? " (logging capped)" : "")
                << ", faults_injected: " << faults_injected_count
                << std::endl;
        }
    }

    void
    CHAOSIQ::noteIqDeparture(const o3::DynInstPtr &inst)
    {
        // D54 previous-occupant ring: record issue-time IQ departures
        // (the non-mem clearInIQ site). Only maintained in tag_stale_read
        // runs — zero cost otherwise.
        if (fi_mode != Mode::TagStaleRead) return;
        tag_departed.push_back(inst);
        if (tag_departed.size() > 64)   // IQ capacity bound
            tag_departed.pop_front();
    }

    void
    CHAOSIQ::maybeMisrouteFU(const o3::DynInstPtr &issuing_inst,
                             OpClass &fu_class)
    {
        // W5.12 D55 (ooo 04-design-matrix R56, 分发端口选择逻辑·状态
        // 翻转): swap the FU-selection class between IntAlu and IntMult
        // (the design's binary ALU-vs-MDU judgment — 3 ALU + 1 MDU).
        // HONEST SCOPE (spike C, findings.md): the FU index only drives
        // latency / port / pipelining accounting — the executed VALUE
        // comes from inst->execute() (the StaticInst vtable, no FU
        // parameter) — so the misroute is a wrong-port / wrong-latency
        // effect with a CORRECT value. A semantically incompatible
        // target (the design's int-vs-float crash branch) has no gem5
        // realization: getUnit(FloatAdd) would happily hand out an FP
        // FU and the int op would still execute correctly, so that
        // branch is honestly NOT modeled (faking a NoCapableFU would be
        // inventing a crash gem5 cannot produce).
        if (fi_mode != Mode::DispatchMisroute) return;
        if (fu_class != IntAluOp && fu_class != IntMultOp) return;
        if (!gateEligible()) return;

        OpClass true_class = fu_class;
        fu_class = (true_class == IntAluOp) ? IntMultOp : IntAluOp;
        faults_injected_count++;
        if (write_log) {
            *(log_stream->stream()) << "Tick: " << curTick()
                << ", Site: iq_scheduleReadyInsts, mode=dispatch_misroute"
                << ", tid=" << (int)issuing_inst->threadNumber
                << ", sn=" << issuing_inst->seqNum
                << ", pc=0x" << std::hex
                << issuing_inst->pcState().as<ArmISA::PCState>().pc()
                << std::dec
                << ", true_fu_class="
                << (true_class == IntAluOp ? "IntAlu" : "IntMult")
                << ", routed_fu_class="
                << (fu_class == IntAluOp ? "IntAlu" : "IntMult")
                << " (wrong port + wrong latency for this µop; the VALUE"
                   " is still computed correctly — spike C: gem5's FU pick"
                   " is latency/port accounting only, 探索性近似口径)"
                << ", faults_injected: " << faults_injected_count
                << std::endl;
        }
    }

    // ==================================================================
    // ISU 5x3 formal experiment implementation.
    // ==================================================================

    ISUPendingWakeEvent::ISUPendingWakeEvent(
        CHAOSIQ *_owner, const o3::DynInstPtr &_consumer, int _srcIdx,
        uint64_t _physTag, uint64_t _epoch, uint64_t _eventId, Tick _dueTick)
        : Event(Default_Pri, AutoDelete), owner(_owner), consumer(_consumer),
          srcIdx(_srcIdx), physTag(_physTag), epoch(_epoch),
          eventId(_eventId), dueTick(_dueTick)
    {}

    void
    ISUPendingWakeEvent::process()
    {
        if (owner)
            owner->isuReleasePending(this);
    }

    uint64_t
    CHAOSIQ::nextEventId()
    {
        ++eventSeq;
        eventOrder = eventSeq;
        ++traceEvents;
        return eventSeq;
    }

    Tick
    CHAOSIQ::cpuPeriod() const
    {
        auto *o3cpu = dynamic_cast<o3::CPU *>(cpu);
        return o3cpu ? o3cpu->clockPeriod() : 1;
    }

    std::string
    CHAOSIQ::jsonEscape(const std::string &s) const
    {
        std::ostringstream out;
        for (char c : s) {
            switch (c) {
              case '"': out << "\\\""; break;
              case '\\': out << "\\\\"; break;
              case '\n': out << "\\n"; break;
              case '\r': out << "\\r"; break;
              case '\t': out << "\\t"; break;
              default:
                if ((unsigned char)c < 0x20) {
                    out << "\\u" << std::hex << std::setw(4)
                        << std::setfill('0') << (unsigned)c << std::dec;
                } else {
                    out << c;
                }
            }
        }
        return out.str();
    }

    std::string
    CHAOSIQ::opClassName(OpClass oc) const
    {
        if (oc < 0 || oc >= Num_OpClasses)
            return "Invalid";
        return enums::OpClassStrings[static_cast<int>(oc)];
    }

    std::string
    CHAOSIQ::instCommonJson(const o3::DynInstPtr &inst) const
    {
        std::ostringstream o;
        o << "\"sample_run_id\":\"" << jsonEscape(sampleRunId) << "\""
          << ",\"model_id\":\"" << jsonEscape(modelId) << "\""
          << ",\"context_id\":\"" << jsonEscape(contextId) << "\""
          << ",\"timing_id\":\"" << jsonEscape(timingId) << "\""
          << ",\"fault_id\":\"" << jsonEscape(faultId) << "\""
          << ",\"cpu\":" << (cpu ? 0 : -1)
          << ",\"thread\":" << (unsigned)inst->threadNumber
          << ",\"pc\":\"0x" << std::hex
          << inst->pcState().instAddr() << std::dec << "\""
          << ",\"dyn_inst_seq\":" << inst->seqNum
          << ",\"op_class\":\"" << opClassName(inst->opClass()) << "\""
          << ",\"mnemonic\":\""
          << jsonEscape(inst->staticInst->getName()) << "\""
          << ",\"tick\":" << curTick()
          << ",\"event_order\":" << eventOrder;
        return o.str();
    }

    std::string
    CHAOSIQ::regJson(const o3::DynInstPtr &inst, bool src) const
    {
        std::ostringstream o;
        const int n = src ? (int)inst->numSrcRegs() : (int)inst->numDestRegs();
        const char *prefix = src ? "src" : "dest";
        o << "\"logical_" << prefix << "\":[";
        for (int i = 0; i < n; ++i) {
            const RegId &r = src ? inst->srcRegIdx(i) : inst->destRegIdx(i);
            if (i) o << ",";
            o << "{\"idx\":" << (int)i
              << ",\"reg_index\":" << (int)r.index()
              << ",\"class\":\"" << r.className() << "\"}";
        }
        o << "],\"phys_" << prefix << "\":[";
        for (int i = 0; i < n; ++i) {
            PhysRegIdPtr r = src ? inst->renamedSrcIdx(i)
                                 : inst->renamedDestIdx(i);
            if (i) o << ",";
            if (!r) {
                o << "null";
            } else {
                o << "{\"idx\":" << i
                  << ",\"phys_index\":" << r->index()
                  << ",\"flat\":" << (uint64_t)r->flatIndex()
                  << ",\"class\":\"" << r->className() << "\"";
                if (src)
                    o << ",\"ready\":" << (inst->readySrcIdx(i) ? 1 : 0);
                o << "}";
            }
        }
        o << "]";
        if (src) {
            o << ",\"num_src\":" << (int)inst->numSrcRegs()
              << ",\"ready_regs\":" << (int)inst->readyRegs;
        }
        return o.str();
    }

    std::string
    CHAOSIQ::valueJson(const o3::DynInstPtr &inst, bool src, int idx) const
    {
        auto *o3cpu = dynamic_cast<o3::CPU *>(cpu);
        if (!o3cpu) return "null";
        PhysRegIdPtr r = src ? inst->renamedSrcIdx(idx)
                             : inst->renamedDestIdx(idx);
        if (!r) return "null";
        const RegClassType rc = r->classValue();
        if (rc == InvalidRegClass || rc == MiscRegClass ||
            rc == VecElemClass)
            return "null";
        std::ostringstream o;
        if (r->classValue() == IntRegClass) {
            RegVal v = o3cpu->getReg(r, inst->threadNumber);
            o << "{\"kind\":\"int64\",\"value\":\"0x"
              << std::hex << v << std::dec << "\"}";
        } else if (r->classValue() == FloatRegClass ||
                   r->classValue() == CCRegClass) {
            RegVal v = o3cpu->getReg(r, inst->threadNumber);
            o << "{\"kind\":\"scalar\",\"value\":\"0x"
              << std::hex << v << std::dec << "\"}";
        } else {
            std::array<uint8_t, 256> buf{};
            o3cpu->getReg(r, buf.data(), inst->threadNumber);
            uint64_t lo = 0, hi = 0;
            std::memcpy(&lo, buf.data(), 8);
            std::memcpy(&hi, buf.data() + 8, 8);
            o << "{\"kind\":\"vec\",\"lo64\":\"0x" << std::hex << lo
              << "\",\"hi64\":\"0x" << hi << std::dec << "\"}";
        }
        return o.str();
    }

    void
    CHAOSIQ::emitRaw(const std::string &json)
    {
        if (!trace_stream || !trace_stream->stream())
            return;
        *(trace_stream->stream()) << json << "\n";
        if ((traceEvents & 0x3ff) == 0)
            trace_stream->stream()->flush();
    }

    void
    CHAOSIQ::emitEvent(const char *type, const o3::DynInstPtr &inst,
                       const std::string &extra)
    {
        if (!traceEnabled || !inst)
            return;
        uint64_t id = nextEventId();
        lastEventBySeq[inst->seqNum] = id;
        std::ostringstream o;
        o << "{\"event_id\":" << id
          << ",\"event_type\":\"" << type << "\","
          << instCommonJson(inst) << ","
          << regJson(inst, true) << "," << regJson(inst, false);
        if (!extra.empty()) o << "," << extra;
        o << "}";
        emitRaw(o.str());
    }

    void
    CHAOSIQ::emitRunEvent(const char *type, const std::string &extra)
    {
        if (!traceEnabled)
            return;
        uint64_t id = nextEventId();
        std::ostringstream o;
        o << "{\"event_id\":" << id
          << ",\"event_type\":\"" << type << "\""
          << ",\"sample_run_id\":\"" << jsonEscape(sampleRunId) << "\""
          << ",\"model_id\":\"" << jsonEscape(modelId) << "\""
          << ",\"context_id\":\"" << jsonEscape(contextId) << "\""
          << ",\"timing_id\":\"" << jsonEscape(timingId) << "\""
          << ",\"fault_id\":\"" << jsonEscape(faultId) << "\""
          << ",\"tick\":" << curTick()
          << ",\"event_order\":" << eventOrder;
        if (!extra.empty()) o << "," << extra;
        o << "}";
        emitRaw(o.str());
    }

    void
    CHAOSIQ::isuOnInsert(ThreadID tid, const o3::DynInstPtr &inst)
    {
        if (!isISUFormalMode() || !inst)
            return;

        // Producer map update happens after the consumer eligibility test
        // below, but the destination tags are already final at this point.
        std::vector<std::pair<uint64_t, uint64_t>> newDests; // flat, epoch
        for (int i = 0; i < (int)inst->numDestRegs(); ++i) {
            PhysRegIdPtr d = inst->renamedDestIdx(i);
            if (!d || d->isAlwaysReady()) continue;
            uint64_t epoch = ++allocationEpoch;
            newDests.emplace_back(d->flatIndex(), epoch);
        }

        // Insert event (before any M001 mutation).
        std::ostringstream insExtra;
        insExtra << "\"parent_event_id\":0"
                 << ",\"iq_local_ready_before\":[";
        for (int i = 0; i < (int)inst->numSrcRegs(); ++i) {
            if (i) insExtra << ",";
            insExtra << (inst->readySrcIdx(i) ? 1 : 0);
        }
        insExtra << "],\"global_ready_before\":[";
        for (int i = 0; i < (int)inst->numSrcRegs(); ++i) {
            PhysRegIdPtr s = inst->renamedSrcIdx(i);
            if (i) insExtra << ",";
            insExtra << ((s && iq) ? (iq->scoreboardReady(s->flatIndex())
                                     ? 1 : 0) : 0);
        }
        insExtra << "],\"fault_enabled\":" << (faultEnabled ? 1 : 0)
                 << ",\"count_only\":" << (count_only ? 1 : 0);
        emitEvent("iq_insert", inst, insExtra.str());

        // M001 eligibility / mutation BEFORE addToDependents.
        if (isM001Mode()) {
            bool exactlyOne = false;
            int srcSlot = -1;
            int unreadyTotal = 0;
            for (int i = 0; i < (int)inst->numSrcRegs(); ++i) {
                PhysRegIdPtr s = inst->renamedSrcIdx(i);
                if (!s || s->isAlwaysReady()) continue;
                if (!inst->readySrcIdx(i)) {
                    ++unreadyTotal;
                    srcSlot = i;
                }
            }
            exactlyOne = (unreadyTotal == 1);
            PhysRegIdPtr s = (srcSlot >= 0) ? inst->renamedSrcIdx(srcSlot)
                                            : nullptr;
            bool pcMatch = (targetPc == 0 ||
                            inst->pcState().instAddr() == targetPc);
            bool intConsumer = pcMatch && (inst->opClass() == IntAluOp) &&
                               !inst->isFloating() && !inst->isVector() &&
                               !inst->isMemRef() && !inst->isControl();
            bool srcIsInt = s && s->classValue() == IntRegClass;
            bool notSquashed = !inst->isSquashed();
            bool globalNotReady = s && iq &&
                                  !iq->scoreboardReady(s->flatIndex());
            auto pit = (s ? producerByPhys.find(s->flatIndex())
                          : producerByPhys.end());
            bool producerInFlight = pit != producerByPhys.end() &&
                                    !pit->second.writtenBack;
            if (exactlyOne && intConsumer && srcIsInt && notSquashed &&
                globalNotReady && producerInFlight) {
                ++eligibleEvents;
                ++eligible_count;
                const ISUProducerInfo &pi = pit->second;
                std::ostringstream ev;
                ev << "\"parent_event_id\":"
                   << lastEventBySeq[inst->seqNum]
                   << ",\"eligible_event_id\":" << eventSeq
                   << ",\"eligible_ordinal\":" << eligibleEvents
                   << ",\"src_idx\":" << srcSlot
                   << ",\"phys_tag\":" << (uint64_t)s->flatIndex()
                   << ",\"logical_src_index\":"
                   << (int)inst->srcRegIdx(srcSlot).index()
                   << ",\"allocation_epoch\":" << pi.epoch
                   << ",\"producer_seq\":" << pi.seq
                   << ",\"producer_written_back\":"
                   << (pi.writtenBack ? 1 : 0)
                   << ",\"local_ready\":"
                   << (inst->readySrcIdx(srcSlot) ? 1 : 0)
                   << ",\"global_scoreboard_ready\":" << (globalNotReady ? 0 : 1)
                   << ",\"dependency_registered\":0"
                   << ",\"event_fingerprint\":\"m001:"
                   << inst->threadNumber << ":" << inst->seqNum << ":"
                   << srcSlot << ":" << s->flatIndex() << ":"
                   << pi.epoch << "\"";
                emitEvent("eligible_event", inst, ev.str());

                if ((count_only || !faultEnabled) && appliedCount == 0) {
                    // Control / golden pre-scan: no mutation.
                } else if (!count_only && faultEnabled && appliedCount == 0 &&
                           eligibleEvents == events_to_skip + 1) {
                    int beforeReady = (int)inst->readyRegs;
                    inst->markSrcRegReady(srcSlot);
                    m001TargetSeq = inst->seqNum;
                    m001TargetSrc = srcSlot;
                    m001ProducerSeq = pi.seq;
                    m001FaultEventId = eventSeq + 1;
                    ++appliedCount;
                    ++faults_injected_count;
                    std::ostringstream fi;
                    fi << "\"parent_event_id\":" << eventSeq
                       << ",\"fault_event_id\":" << m001FaultEventId
                       << ",\"eligible_ordinal\":" << eligibleEvents
                       << ",\"src_idx\":" << srcSlot
                       << ",\"phys_tag\":" << (uint64_t)s->flatIndex()
                       << ",\"allocation_epoch\":" << pi.epoch
                       << ",\"producer_seq\":" << pi.seq
                       << ",\"local_ready_before\":" << beforeReady
                       << ",\"local_ready_after\":"
                       << (int)inst->readyRegs
                       << ",\"num_src\":" << (int)inst->numSrcRegs()
                       << ",\"global_scoreboard_ready\":0"
                       << ",\"prf_modified\":0"
                       << ",\"mapping_modified\":0"
                       << ",\"mutation_count\":1";
                    emitEvent("fault_inject", inst, fi.str());
                }
            }
        }

        // Register this instruction's destinations as the current producers.
        for (auto &d : newDests) {
            ISUProducerInfo pi;
            pi.seq = inst->seqNum;
            pi.epoch = d.second;
            pi.insertTick = curTick();
            pi.insertEventId = lastEventBySeq[inst->seqNum];
            producerByPhys[d.first] = pi;
        }
    }

    void
    CHAOSIQ::isuNoteDependency(const o3::DynInstPtr &inst, int srcIdx,
                               bool localReady, bool globalReady)
    {
        if (!isISUFormalMode() || !traceEnabled || !inst) return;
        if (srcIdx < 0 || srcIdx >= (int)inst->numSrcRegs()) return;
        PhysRegIdPtr s = inst->renamedSrcIdx(srcIdx);
        std::ostringstream o;
        o << "\"parent_event_id\":"
          << (lastEventBySeq.count(inst->seqNum)
                ? lastEventBySeq[inst->seqNum] : 0)
          << ",\"src_idx\":" << srcIdx
          << ",\"phys_tag\":" << (s ? (uint64_t)s->flatIndex() : 0)
          << ",\"local_ready\":" << (localReady ? 1 : 0)
          << ",\"global_scoreboard_ready\":" << (globalReady ? 1 : 0)
          << ",\"dependency_registered\":"
          << ((!localReady && !globalReady) ? 1 : 0);
        emitEvent("dependency", inst, o.str());
    }

    bool
    CHAOSIQ::isuMaybeDeferWake(ThreadID tid, const o3::DynInstPtr &dep,
                               RegIndex destFlat)
    {
        if (!isM002Mode() || !dep) return false;
        if (dep->isSquashed() || dep->isIssued()) return false;

        int unready = 0, srcIdx = -1;
        for (int i = 0; i < (int)dep->numSrcRegs(); ++i) {
            PhysRegIdPtr s = dep->renamedSrcIdx(i);
            if (!s || s->isAlwaysReady()) continue;
            if (!dep->readySrcIdx(i)) {
                ++unready;
                srcIdx = i;
            }
        }
        if (unready != 1 || srcIdx < 0) return false;
        PhysRegIdPtr s = dep->renamedSrcIdx(srcIdx);
        if (!s || s->classValue() != VecRegClass) return false;
        if (!dep->isVector()) return false;
        if (targetPc != 0 && dep->pcState().instAddr() != targetPc)
            return false;
        if (s->flatIndex() != destFlat) return false;

        ++eligibleEvents;
        ++eligible_count;
        auto pit = producerByPhys.find(s->flatIndex());
        uint64_t producerSeq = pit != producerByPhys.end() ? pit->second.seq : 0;
        uint64_t producerEpoch = pit != producerByPhys.end()
                               ? pit->second.epoch : 0;
        std::ostringstream ev;
        ev << "\"parent_event_id\":"
           << (lastEventBySeq.count(dep->seqNum)
                 ? lastEventBySeq[dep->seqNum] : 0)
           << ",\"eligible_event_id\":" << eventSeq
           << ",\"eligible_ordinal\":" << eligibleEvents
           << ",\"producer_seq\":" << producerSeq
           << ",\"consumer_seq\":" << dep->seqNum
           << ",\"src_idx\":" << srcIdx
           << ",\"phys_tag\":" << (uint64_t)s->flatIndex()
           << ",\"allocation_epoch\":" << producerEpoch
           << ",\"global_ready_tick\":" << curTick()
           << ",\"local_ready\":0"
           << ",\"dependency_popped\":1"
           << ",\"event_fingerprint\":\"m002:"
           << tid << ":" << dep->seqNum << ":" << srcIdx << ":"
           << s->flatIndex() << ":" << producerEpoch << "\"";
        emitEvent("eligible_event", dep, ev.str());

        if ((count_only || !faultEnabled) || appliedCount > 0)
            return false;
        if (eligibleEvents != events_to_skip + 1)
            return false;

        uint64_t eid = eventSeq + 1;
        Tick due = curTick() + (Tick)m002DelayCycles * cpuPeriod();
        auto *pe = new ISUPendingWakeEvent(this, dep, srcIdx,
                                           s->flatIndex(), producerEpoch,
                                           eid, due);
        pendingWakes[eid] = pe;
        ++pendingCreated;
        ++appliedCount;
        ++faults_injected_count;
        schedule(pe, due);
        std::ostringstream fi;
        fi << "\"parent_event_id\":" << eventSeq
           << ",\"fault_event_id\":" << eid
           << ",\"eligible_ordinal\":" << eligibleEvents
           << ",\"producer_seq\":" << producerSeq
           << ",\"consumer_seq\":" << dep->seqNum
           << ",\"src_idx\":" << srcIdx
           << ",\"phys_tag\":" << (uint64_t)s->flatIndex()
           << ",\"allocation_epoch\":" << producerEpoch
           << ",\"global_ready_tick\":" << curTick()
           << ",\"pending_event_id\":" << eid
           << ",\"due_tick\":" << due
           << ",\"delay_cycles\":" << m002DelayCycles
           << ",\"mutation_count\":1";
        emitEvent("fault_inject", dep, fi.str());
        return true;
    }

    void
    CHAOSIQ::isuReleasePending(ISUPendingWakeEvent *ev)
    {
        if (!ev || ev->released || ev->cancelled) return;
        ev->released = true;
        ev->releaseTick = curTick();
        pendingWakes.erase(ev->eventId);

        std::ostringstream o;
        o << "\"parent_event_id\":" << ev->eventId
          << ",\"pending_event_id\":" << ev->eventId
          << ",\"due_tick\":" << ev->dueTick
          << ",\"release_tick\":" << curTick()
          << ",\"delay_ticks\":" << (curTick() - ev->dueTick)
          << ",\"physical_delay_cycles\":"
          << ((cpuPeriod() ? (curTick() - ev->dueTick) / cpuPeriod() : 0))
          << ",\"src_idx\":" << ev->srcIdx
          << ",\"phys_tag\":" << ev->physTag
          << ",\"allocation_epoch\":" << ev->epoch;
        if (!ev->consumer || ev->consumer->isSquashed()) {
            ev->cancelled = true;
            ++pendingCancelled;
            o << ",\"release_status\":\"cancelled_squashed\"";
            emitEvent("wake_release_cancel", ev->consumer, o.str());
            return;
        }
        if (ev->consumer->isIssued()) {
            ev->cancelled = true;
            ++pendingCancelled;
            o << ",\"release_status\":\"cancelled_already_issued\"";
            emitEvent("wake_release_cancel", ev->consumer, o.str());
            return;
        }
        ++pendingReleased;
        o << ",\"release_status\":\"released_once\"";
        emitEvent("wake_release", ev->consumer, o.str());
        if (iq)
            iq->wakePendingSrc(ev->consumer, ev->srcIdx);
    }

    void
    CHAOSIQ::isuCancelPending(ThreadID tid, InstSeqNum squashedSeqNum)
    {
        std::vector<ISUPendingWakeEvent *> to_cancel;
        for (auto &kv : pendingWakes) {
            auto *ev = kv.second;
            if (!ev || ev->released || ev->cancelled) continue;
            if (!ev->consumer) { to_cancel.push_back(ev); continue; }
            if (ev->consumer->threadNumber == tid &&
                ev->consumer->seqNum > squashedSeqNum) {
                to_cancel.push_back(ev);
            }
        }
        for (auto *ev : to_cancel) {
            ev->cancelled = true;
            if (ev->scheduled()) ev->squash();
            pendingWakes.erase(ev->eventId);
            ++pendingCancelled;
            std::ostringstream o;
            o << "\"parent_event_id\":" << ev->eventId
              << ",\"pending_event_id\":" << ev->eventId
              << ",\"due_tick\":" << ev->dueTick
              << ",\"cancel_tick\":" << curTick()
              << ",\"squashed_seq\":" << squashedSeqNum
              << ",\"src_idx\":" << ev->srcIdx
              << ",\"phys_tag\":" << ev->physTag
              << ",\"allocation_epoch\":" << ev->epoch
              << ",\"release_status\":\"cancelled_squash\"";
            emitEvent("wake_release_cancel", ev->consumer, o.str());
        }
    }

    bool
    CHAOSIQ::isuMaybeSkipLoad(const o3::DynInstPtr &inst,
                              unsigned totalIssued, unsigned totalWidth,
                              o3::FUPool *pool)
    {
        if (!isM003Mode() || !inst || !iq) return false;
        if (!inst->isLoad() || inst->isAtomic() || inst->isStore() ||
            inst->strictlyOrdered() || inst->isSquashed())
            return false;
        if (inst->opClass() != MemReadOp) return false;
        if (targetPc != 0 && inst->pcState().instAddr() != targetPc)
            return false;
        if (totalIssued >= totalWidth) return false;
        if (iq->memDepsFor(inst) != 0) return false;
        if (!pool || !pool->hasFreeUnit(inst->opClass())) return false;

        ++eligibleEvents;
        ++eligible_count;
        std::ostringstream ev;
        ev << "\"parent_event_id\":"
           << (lastEventBySeq.count(inst->seqNum)
                 ? lastEventBySeq[inst->seqNum] : 0)
           << ",\"eligible_event_id\":" << eventSeq
           << ",\"eligible_ordinal\":" << eligibleEvents
           << ",\"target_seq\":" << inst->seqNum
           << ",\"ready_class\":\"" << opClassName(inst->opClass()) << "\""
           << ",\"mem_dep\":0"
           << ",\"issue_budget_remaining\":" << (totalWidth - totalIssued)
           << ",\"fu_available\":1"
           << ",\"event_fingerprint\":\"m003:"
           << inst->threadNumber << ":" << inst->seqNum << "\"";
        emitEvent("eligible_event", inst, ev.str());

        if ((count_only || !faultEnabled) || appliedCount > 0)
            return false;
        if (eligibleEvents != events_to_skip + 1)
            return false;

        m003TargetSeq = inst->seqNum;
        m003SkipEventId = eventSeq + 1;
        m003ReselectLogged = false;
        ++appliedCount;
        ++faults_injected_count;
        std::ostringstream fi;
        fi << "\"parent_event_id\":" << eventSeq
           << ",\"fault_event_id\":" << m003SkipEventId
           << ",\"eligible_ordinal\":" << eligibleEvents
           << ",\"target_seq\":" << inst->seqNum
           << ",\"ready_class\":\"" << opClassName(inst->opClass()) << "\""
           << ",\"ready_queue_size\":"
           << iq->readyQueueSize(inst->opClass())
           << ",\"ready_top_seq\":" << iq->readyTopSeq(inst->opClass())
           << ",\"mem_dep\":0"
           << ",\"issue_budget_remaining\":" << (totalWidth - totalIssued)
           << ",\"fu_available\":1"
           << ",\"mutation_count\":1";
        emitEvent("fault_inject", inst, fi.str());
        return true;
    }

    void
    CHAOSIQ::isuNoteSkipAfter(const o3::DynInstPtr &inst,
                              unsigned readySize, uint64_t topSeq)
    {
        if (!isM003Mode() || !traceEnabled || !inst) return;
        std::ostringstream o;
        o << "\"parent_event_id\":" << m003SkipEventId
          << ",\"target_seq\":" << inst->seqNum
          << ",\"ready_queue_size_after\":" << readySize
          << ",\"ready_top_seq_after\":" << topSeq
          << ",\"queue_mutated\":0"
          << ",\"popped\":0,\"erased\":0"
          << ",\"issue_budget_consumed\":0"
          << ",\"fu_reserved\":0";
        emitEvent("select_skip", inst, o.str());
    }

    void
    CHAOSIQ::isuNoteReselectIssue(const o3::DynInstPtr &inst)
    {
        if (!isM003Mode() || !traceEnabled || !inst) return;
        if (m003TargetSeq != inst->seqNum || m003ReselectLogged) return;
        m003ReselectLogged = true;
        std::ostringstream o;
        o << "\"parent_event_id\":" << m003SkipEventId
          << ",\"target_seq\":" << inst->seqNum
          << ",\"same_dyninst_seq_reselected\":1"
          << ",\"tick\":" << curTick();
        emitEvent("select_reselect", inst, o.str());
    }

    void
    CHAOSIQ::isuMaybeRouteFU(const o3::DynInstPtr &inst, OpClass &fuClass,
                             o3::FUPool *pool, unsigned totalIssued,
                             unsigned totalWidth)
    {
        if (!isM004Mode() || !inst || !pool) return;
        if (fuClass != IntAluOp || inst->opClass() != IntAluOp) return;
        if (inst->isMemRef() || inst->isControl() || inst->isSquashed())
            return;
        if (targetPc != 0 && inst->pcState().instAddr() != targetPc)
            return;
        if (totalIssued >= totalWidth) return;
        if (!pool->hasFreeUnit(IntMultOp)) return;
        if (pool->peekUnit(IntAluOp) != m004NormalFuIndex) return;

        ++eligibleEvents;
        ++eligible_count;
        std::ostringstream ev;
        ev << "\"parent_event_id\":"
           << (lastEventBySeq.count(inst->seqNum)
                 ? lastEventBySeq[inst->seqNum] : 0)
           << ",\"eligible_event_id\":" << eventSeq
           << ",\"eligible_ordinal\":" << eligibleEvents
           << ",\"target_seq\":" << inst->seqNum
           << ",\"raw_op_class\":\"" << opClassName(inst->opClass()) << "\""
           << ",\"request_class_before\":\"" << opClassName(fuClass) << "\""
           << ",\"normal_fu_index\":" << m004NormalFuIndex
           << ",\"shared_fu_index\":" << m004SharedFuIndex
           << ",\"normal_fu_name\":\""
           << jsonEscape(pool->unitName(m004NormalFuIndex)) << "\""
           << ",\"shared_fu_name\":\""
           << jsonEscape(pool->unitName(m004SharedFuIndex)) << "\""
           << ",\"shared_available\":1"
           << ",\"event_fingerprint\":\"m004:"
           << inst->threadNumber << ":" << inst->seqNum << "\"";
        emitEvent("eligible_event", inst, ev.str());

        if ((count_only || !faultEnabled) || appliedCount > 0)
            return;
        if (eligibleEvents != events_to_skip + 1)
            return;

        OpClass before = fuClass;
        fuClass = IntMultOp;
        m004TargetSeq = inst->seqNum;
        m004RouteEventId = eventSeq + 1;
        ++appliedCount;
        ++faults_injected_count;
        std::ostringstream fi;
        fi << "\"parent_event_id\":" << eventSeq
           << ",\"fault_event_id\":" << m004RouteEventId
           << ",\"eligible_ordinal\":" << eligibleEvents
           << ",\"target_seq\":" << inst->seqNum
           << ",\"raw_op_class\":\"" << opClassName(inst->opClass()) << "\""
           << ",\"request_class_before\":\"" << opClassName(before) << "\""
           << ",\"request_class_after\":\"" << opClassName(fuClass) << "\""
           << ",\"normal_fu_index\":" << m004NormalFuIndex
           << ",\"shared_fu_index\":" << m004SharedFuIndex
           << ",\"mutation_count\":1";
        emitEvent("fault_inject", inst, fi.str());
    }

    void
    CHAOSIQ::isuNoteFUGrant(const o3::DynInstPtr &inst, OpClass rawOpClass,
                            OpClass requestClass, int fuIdx, Cycles opLatency,
                            bool pipelined, o3::FUPool *pool)
    {
        if (!isISUFormalMode() || !traceEnabled || !inst) return;
        std::ostringstream o;
        o << "\"parent_event_id\":"
          << (lastEventBySeq.count(inst->seqNum)
                ? lastEventBySeq[inst->seqNum] : 0)
          << ",\"target_seq\":" << inst->seqNum
          << ",\"raw_op_class\":\"" << opClassName(rawOpClass) << "\""
          << ",\"request_class\":\"" << opClassName(requestClass) << "\""
          << ",\"granted_fu_id\":" << fuIdx
          << ",\"granted_fu_name\":\""
          << jsonEscape(pool ? pool->unitName(fuIdx) : "N/A") << "\""
          << ",\"grant_valid\":" << (fuIdx >= 0 ? 1 : 0)
          << ",\"op_latency\":" << opLatency
          << ",\"pipelined\":" << (pipelined ? 1 : 0)
          << ",\"issue_tick\":" << curTick();
        emitEvent("fu_grant", inst, o.str());

        if (isM004Mode() && inst->seqNum == m004TargetSeq) {
            bool valid = (fuIdx == m004SharedFuIndex);
            if (valid) ++activationValid; else ++activationInvalid;
            std::ostringstream a;
            a << "\"parent_event_id\":" << m004RouteEventId
              << ",\"target_seq\":" << inst->seqNum
              << ",\"granted_fu_id\":" << fuIdx
              << ",\"granted_fu_name\":\""
              << jsonEscape(pool ? pool->unitName(fuIdx) : "N/A") << "\""
              << ",\"expected_shared_fu_id\":" << m004SharedFuIndex
              << ",\"actual_grant_is_shared\":" << (valid ? 1 : 0)
              << ",\"op_latency\":" << opLatency
              << ",\"pipelined\":" << (pipelined ? 1 : 0);
            emitEvent("m004_activation", inst, a.str());
        }
    }

    void
    CHAOSIQ::isuNoteFUComplete(const o3::DynInstPtr &inst, int fuIdx,
                               o3::FUPool *pool, bool free)
    {
        if (!isISUFormalMode() || !traceEnabled || !inst) return;
        std::ostringstream o;
        o << "\"parent_event_id\":"
          << (lastEventBySeq.count(inst->seqNum)
                ? lastEventBySeq[inst->seqNum] : 0)
          << ",\"target_seq\":" << inst->seqNum
          << ",\"granted_fu_id\":" << fuIdx
          << ",\"granted_fu_name\":\""
          << jsonEscape(pool ? pool->unitName(fuIdx) : "N/A") << "\""
          << ",\"complete_tick\":" << curTick()
          << ",\"free\":" << (free ? 1 : 0);
        emitEvent("fu_complete", inst, o.str());
    }

    void
    CHAOSIQ::isuNoteFUFree(const o3::DynInstPtr &inst, int fuIdx,
                           o3::FUPool *pool)
    {
        if (!isISUFormalMode() || !traceEnabled || !inst) return;
        std::ostringstream o;
        o << "\"parent_event_id\":"
          << (lastEventBySeq.count(inst->seqNum)
                ? lastEventBySeq[inst->seqNum] : 0)
          << ",\"target_seq\":" << inst->seqNum
          << ",\"granted_fu_id\":" << fuIdx
          << ",\"granted_fu_name\":\""
          << jsonEscape(pool ? pool->unitName(fuIdx) : "N/A") << "\""
          << ",\"free_tick\":" << curTick();
        emitEvent("fu_free", inst, o.str());
    }

    void
    CHAOSIQ::isuBeforeExecute(const o3::DynInstPtr &inst)
    {
        if (!isISUFormalMode() || !traceEnabled || !inst) return;
        std::ostringstream o;
        o << "\"parent_event_id\":"
          << (lastEventBySeq.count(inst->seqNum)
                ? lastEventBySeq[inst->seqNum] : 0)
          << ",\"target_seq\":" << inst->seqNum
          << ",\"execute_start_tick\":" << curTick()
          << ",\"src_values\":[";
        for (int i = 0; i < (int)inst->numSrcRegs(); ++i) {
            if (i) o << ",";
            o << valueJson(inst, true, i);
        }
        o << "]";
        if (isM001Mode() && inst->seqNum == m001TargetSeq &&
            m001TargetSrc >= 0 && m001TargetSrc < (int)inst->numSrcRegs()) {
            PhysRegIdPtr s = inst->renamedSrcIdx(m001TargetSrc);
            auto pit = s ? producerByPhys.find(s->flatIndex())
                         : producerByPhys.end();
            auto *tgtcpu = dynamic_cast<o3::CPU *>(cpu);
            if (tgtcpu && s && s->classValue() == IntRegClass) {
                m001SValue = tgtcpu->getReg(s, inst->threadNumber);
                m001SValid = true;
                m001ReadTick = curTick();
                m001ReadEventId = eventSeq + 1;
            }
            o << ",\"m001_actual_operand_S\":" << valueJson(inst, true, m001TargetSrc)
              << ",\"m001_operand_read_tick\":" << curTick()
              << ",\"m001_operand_read_event_id\":" << m001ReadEventId;
            if (pit != producerByPhys.end()) {
                o << ",\"producer_seq\":" << pit->second.seq
                  << ",\"producer_executed\":"
                  << (pit->second.executed ? 1 : 0)
                  << ",\"producer_execute_tick\":"
                  << pit->second.executeTick
                  << ",\"producer_writeback_tick\":"
                  << pit->second.writebackTick
                  << ",\"producer_written_back\":"
                  << (pit->second.writtenBack ? 1 : 0)
                  << ",\"allocation_epoch\":" << pit->second.epoch
                  << ",\"m001_producer_correct_P\":"
                  << (pit->second.scalarValid
                        ? ("\"0x" + ([&]{
                              std::ostringstream h; h << std::hex
                                  << pit->second.scalarValue; return h.str();
                          })() + "\"")
                        : "null");
                if (pit->second.scalarValid && s &&
                    s->classValue() == IntRegClass) {
                    auto *o3cpu = dynamic_cast<o3::CPU *>(cpu);
                    RegVal sv = o3cpu->getReg(s, inst->threadNumber);
                    o << ",\"m001_S_equals_P\":"
                      << (sv == pit->second.scalarValue ? 1 : 0);
                }
            }
        }
        emitEvent("operand_read", inst, o.str());
    }

    void
    CHAOSIQ::isuAfterExecute(const o3::DynInstPtr &inst)
    {
        if (!isISUFormalMode() || !traceEnabled || !inst) return;
        std::ostringstream o;
        o << "\"parent_event_id\":"
          << (lastEventBySeq.count(inst->seqNum)
                ? lastEventBySeq[inst->seqNum] : 0)
          << ",\"target_seq\":" << inst->seqNum
          << ",\"execute_done_tick\":" << curTick()
          << ",\"fault\":" << (inst->getFault() == NoFault ? 0 : 1)
          << ",\"dest_values\":[";
        for (int i = 0; i < (int)inst->numDestRegs(); ++i) {
            if (i) o << ",";
            o << valueJson(inst, false, i);
        }
        o << "]";
        emitEvent("execute_done", inst, o.str());
        if (isM001Mode() && inst->seqNum == m001TargetSeq &&
            inst->numDestRegs() > 0) {
            PhysRegIdPtr d0 = inst->renamedDestIdx(0);
            auto *o3cpu = dynamic_cast<o3::CPU *>(cpu);
            if (o3cpu && d0 && d0->classValue() == IntRegClass) {
                m001ResultValue = o3cpu->getReg(d0, inst->threadNumber);
                m001ResultValid = true;
            }
        }

        for (int i = 0; i < (int)inst->numDestRegs(); ++i) {
            PhysRegIdPtr d = inst->renamedDestIdx(i);
            if (!d || d->isAlwaysReady()) continue;
            auto it = producerByPhys.find(d->flatIndex());
            if (it != producerByPhys.end() && it->second.seq == inst->seqNum) {
                it->second.executed = true;
                it->second.executeTick = curTick();
                it->second.executeEventId = lastEventBySeq[inst->seqNum];
                if (d->classValue() == IntRegClass) {
                    auto *o3cpu = dynamic_cast<o3::CPU *>(cpu);
                    it->second.scalarValue =
                        o3cpu->getReg(d, inst->threadNumber);
                    it->second.scalarValid = true;
                } else {
                    auto *o3cpu = dynamic_cast<o3::CPU *>(cpu);
                    std::array<uint8_t, 256> buf{};
                    o3cpu->getReg(d, buf.data(), inst->threadNumber);
                    it->second.vecValue = buf;
                    it->second.vecValid = true;
                }
            }
        }
    }

    void
    CHAOSIQ::isuWriteback(const o3::DynInstPtr &inst)
    {
        if (!isISUFormalMode() || !inst) return;
        if (traceEnabled) {
            std::ostringstream o;
            o << "\"parent_event_id\":"
              << (lastEventBySeq.count(inst->seqNum)
                    ? lastEventBySeq[inst->seqNum] : 0)
              << ",\"target_seq\":" << inst->seqNum
              << ",\"writeback_tick\":" << curTick();
            emitEvent("writeback", inst, o.str());
        }
        for (int i = 0; i < (int)inst->numDestRegs(); ++i) {
            PhysRegIdPtr d = inst->renamedDestIdx(i);
            if (!d || d->isAlwaysReady()) continue;
            auto it = producerByPhys.find(d->flatIndex());
            if (it != producerByPhys.end() && it->second.seq == inst->seqNum) {
                it->second.writtenBack = true;
                it->second.writebackTick = curTick();
                it->second.writebackEventId = lastEventBySeq[inst->seqNum];
            }
        }
        if (isM001Mode() && inst->seqNum == m001ProducerSeq)
            emitM001Compare("producer_writeback");
    }

    void
    CHAOSIQ::isuCommit(const o3::DynInstPtr &inst)
    {
        if (!isISUFormalMode() || !traceEnabled || !inst) return;
        std::ostringstream o;
        o << "\"parent_event_id\":"
          << (lastEventBySeq.count(inst->seqNum)
                ? lastEventBySeq[inst->seqNum] : 0)
          << ",\"target_seq\":" << inst->seqNum
          << ",\"commit_tick\":" << curTick()
          << ",\"arch_state_visible\":1";
        emitEvent("commit", inst, o.str());
        if (isM001Mode() && inst->seqNum == m001TargetSeq)
            emitM001Compare("consumer_commit");
    }

    void
    CHAOSIQ::isuBranchResolve(const o3::DynInstPtr &branch, bool mispredicted,
                              const PCStateBase &predTarget,
                              const PCStateBase &actualTarget,
                              const PCStateBase &redirectTarget,
                              InstSeqNum squashedSeq)
    {
        if (!isISUFormalMode() || !traceEnabled || !traceBranch || !branch)
            return;
        std::ostringstream o;
        o << "\"parent_event_id\":"
          << (lastEventBySeq.count(branch->seqNum)
                ? lastEventBySeq[branch->seqNum] : 0)
          << ",\"branch_seq\":" << branch->seqNum
          << ",\"branch_pc\":\"0x" << std::hex
          << branch->pcState().instAddr() << std::dec << "\""
          << ",\"mispredicted\":" << (mispredicted ? 1 : 0)
          << ",\"pred_taken\":" << (branch->readPredTaken() ? 1 : 0)
          << ",\"actual_taken\":" << (branch->pcState().branching() ? 1 : 0)
          << ",\"pred_target\":\"0x" << std::hex
          << predTarget.instAddr() << std::dec << "\""
          << ",\"actual_target\":\"0x" << std::hex
          << actualTarget.instAddr() << std::dec << "\""
          << ",\"redirect_pc\":\"0x" << std::hex
          << redirectTarget.instAddr() << std::dec << "\""
          << ",\"squashed_seq\":" << squashedSeq
          << ",\"squash_tick\":" << curTick();
        emitEvent("branch_resolve", branch, o.str());
    }

    void
    CHAOSIQ::isuLSURequest(const o3::DynInstPtr &inst, bool isLoad,
                           Addr vaddr, unsigned size, unsigned flags)
    {
        if (!isISUFormalMode() || !traceEnabled || !traceLSU || !inst)
            return;
        std::ostringstream o;
        o << "\"parent_event_id\":"
          << (lastEventBySeq.count(inst->seqNum)
                ? lastEventBySeq[inst->seqNum] : 0)
          << ",\"lsu_stage\":\"request\""
          << ",\"is_load\":" << (isLoad ? 1 : 0)
          << ",\"vaddr\":\"0x" << std::hex << vaddr << std::dec << "\""
          << ",\"size\":" << size
          << ",\"flags\":" << flags
          << ",\"request_tick\":" << curTick();
        emitEvent("lsu_request", inst, o.str());
    }

    void
    CHAOSIQ::isuLSUExecute(const o3::DynInstPtr &inst, Addr vaddr, Addr paddr,
                           unsigned size)
    {
        if (!isISUFormalMode() || !traceEnabled || !traceLSU || !inst)
            return;
        std::ostringstream o;
        o << "\"parent_event_id\":"
          << (lastEventBySeq.count(inst->seqNum)
                ? lastEventBySeq[inst->seqNum] : 0)
          << ",\"lsu_stage\":\"execute_load\""
          << ",\"vaddr\":\"0x" << std::hex << vaddr << std::dec << "\""
          << ",\"paddr\":\"0x" << std::hex << paddr << std::dec << "\""
          << ",\"size\":" << size
          << ",\"execute_tick\":" << curTick();
        emitEvent("lsu_execute", inst, o.str());
    }

    void
    CHAOSIQ::isuLSUResponse(const o3::DynInstPtr &inst, Addr paddr,
                            unsigned size, bool isRead, bool writeback,
                            const uint8_t *data)
    {
        if (!isISUFormalMode() || !traceEnabled || !traceLSU || !inst)
            return;
        std::ostringstream o;
        o << "\"parent_event_id\":"
          << (lastEventBySeq.count(inst->seqNum)
                ? lastEventBySeq[inst->seqNum] : 0)
          << ",\"lsu_stage\":\"response\""
          << ",\"paddr\":\"0x" << std::hex << paddr << std::dec << "\""
          << ",\"size\":" << size
          << ",\"is_read\":" << (isRead ? 1 : 0)
          << ",\"writeback_to_reg\":" << (writeback ? 1 : 0)
          << ",\"response_tick\":" << curTick();
        if (data && isRead && size > 0) {
            o << ",\"data_hex\":\"";
            unsigned n = std::min<unsigned>(size, 16);
            for (unsigned i = 0; i < n; ++i) {
                static const char *hex = "0123456789abcdef";
                o << hex[(data[i] >> 4) & 0xf] << hex[data[i] & 0xf];
            }
            o << "\"";
        }
        emitEvent("lsu_response", inst, o.str());
    }

    void
    CHAOSIQ::isuLSUWriteback(const o3::DynInstPtr &inst, Addr paddr,
                             unsigned size, const uint8_t *data)
    {
        if (!isISUFormalMode() || !traceEnabled || !traceLSU || !inst)
            return;
        std::ostringstream o;
        o << "\"parent_event_id\":"
          << (lastEventBySeq.count(inst->seqNum)
                ? lastEventBySeq[inst->seqNum] : 0)
          << ",\"lsu_stage\":\"writeback\""
          << ",\"paddr\":\"0x" << std::hex << paddr << std::dec << "\""
          << ",\"size\":" << size
          << ",\"writeback_tick\":" << curTick();
        if (data && size > 0) {
            o << ",\"data_hex\":\"";
            unsigned n = std::min<unsigned>(size, 16);
            for (unsigned i = 0; i < n; ++i) {
                static const char *hex = "0123456789abcdef";
                o << hex[(data[i] >> 4) & 0xf] << hex[data[i] & 0xf];
            }
            o << "\"";
        }
        emitEvent("lsu_writeback", inst, o.str());
    }

    void
    CHAOSIQ::emitM001Compare(const char *site)
    {
        if (!isM001Mode() || m001CompareEmitted || !m001SValid)
            return;
        const ISUProducerInfo *pi = nullptr;
        for (auto &kv : producerByPhys) {
            if (kv.second.seq == m001ProducerSeq &&
                kv.second.scalarValid) {
                pi = &kv.second;
                break;
            }
        }
        if (!pi) return;
        m001CompareEmitted = true;
        std::ostringstream o;
        o << "\"parent_event_id\":" << m001ReadEventId
          << ",\"compare_site\":\"" << site << "\""
          << ",\"consumer_seq\":" << m001TargetSeq
          << ",\"producer_seq\":" << m001ProducerSeq
          << ",\"src_idx\":" << m001TargetSrc
          << ",\"actual_S\":\"0x" << std::hex << m001SValue << std::dec
          << "\",\"correct_P\":\"0x" << std::hex
          << pi->scalarValue << std::dec << "\""
          << ",\"s_equals_p\":" << (m001SValue == pi->scalarValue ? 1 : 0)
          << ",\"operand_read_tick\":" << m001ReadTick
          << ",\"operand_read_event_id\":" << m001ReadEventId
          << ",\"producer_execute_tick\":" << pi->executeTick
          << ",\"producer_writeback_tick\":" << pi->writebackTick
          << ",\"producer_writeback_event_id\":" << pi->writebackEventId
          << ",\"read_before_writeback\":"
          << ((pi->writebackTick == 0 || m001ReadTick < pi->writebackTick)
                ? 1 : 0)
          << ",\"consumer_result\":\"0x" << std::hex
          << (m001ResultValid ? m001ResultValue : 0) << std::dec << "\""
          << ",\"consumer_result_valid\":" << (m001ResultValid ? 1 : 0)
          << ",\"event_order\":" << eventOrder;
        emitRunEvent("m001_s_p_compare", o.str());
    }

    void
    CHAOSIQ::isuSquash(ThreadID tid, InstSeqNum squashedSeqNum)
    {
        if (!isISUFormalMode()) return;
        if (traceEnabled) {
            std::ostringstream o;
            o << "\"squashed_seq\":" << squashedSeqNum
              << ",\"thread\":" << (unsigned)tid
              << ",\"squash_tick\":" << curTick();
            emitRunEvent("squash", o.str());
        }
        isuCancelPending(tid, squashedSeqNum);
    }


    void
    CHAOSIQ::startup() {
        SimObject::startup();
        auto *o3cpu = dynamic_cast<o3::CPU *>(cpu);
        if (!o3cpu) {
            warn("CHAOSIQ: cpu is not an O3CPU; injector disabled.\n");
            return;
        }
        // SELF-ATTACH: IEW.instQueue.chaosIQ = this.
        o3cpu->o3IEW().instQueue.setChaosIQ(this);
        o3cpu->setChaosIQ(this);
        iq = &o3cpu->o3IEW().instQueue;
        if (traceEnabled) {
            std::ostringstream o;
            o << "\"fault_enabled\":" << (faultEnabled ? 1 : 0)
              << ",\"count_only\":" << (count_only ? 1 : 0)
              << ",\"events_to_skip\":" << events_to_skip
              << ",\"mode\":\"" << (int)fi_mode << "\""
              << ",\"trace_version\":\"isu-5x3-v1\"";
            emitRunEvent("run_start", o.str());
        }
        // v1.1 Phase 8.2: print CHAOS_ELIGIBLE_COUNT at sim exit (the
        // destructor may not run before gem5's exit path tears everything
        // down; the exit callback always fires).
        if (count_only || isISUFormalMode()) {
            registerExitCallback([this]() {
                for (auto &kv : pendingWakes) {
                    if (kv.second && !kv.second->released &&
                        !kv.second->cancelled) {
                        ++pendingDangling;
                    }
                }
                if (traceEnabled) {
                    std::ostringstream o;
                    o << "\"eligible_events\":" << eligibleEvents
                      << ",\"fault_applied_count\":" << appliedCount
                      << ",\"mutation_count\":" << appliedCount
                      << ",\"pending_created\":" << pendingCreated
                      << ",\"pending_released\":" << pendingReleased
                      << ",\"pending_cancelled\":" << pendingCancelled
                      << ",\"pending_dangling\":" << pendingDangling
                      << ",\"activation_valid\":" << activationValid
                      << ",\"activation_invalid\":" << activationInvalid;
                    emitRunEvent("run_end", o.str());
                    if (trace_stream && trace_stream->stream())
                        trace_stream->stream()->flush();
                }
                if (log_stream && log_stream->stream()) {
                    *(log_stream->stream()) << "CHAOS_ELIGIBLE_COUNT="
                        << eligibleEvents << std::endl;
                }
            });
        }
    }

} // namespace gem5
