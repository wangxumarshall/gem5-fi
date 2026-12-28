/*
 * Copyright (c) 2010-2014, 2017-2021, 2025 Arm Limited
 * Copyright (c) 2013 Advanced Micro Devices, Inc.
 * All rights reserved
 *
 * The license below extends only to copyright in the software and shall
 * not be construed as granting a license to any other intellectual
 * property including but not limited to intellectual property relating
 * to a hardware implementation of the functionality of the software
 * licensed hereunder.  You may use the software subject to the license
 * terms below provided that you ensure that this notice is replicated
 * unmodified and in its entirety in all distributions of the software,
 * modified or unmodified, in source code or in binary form.
 *
 * Copyright (c) 2004-2006 The Regents of The University of Michigan
 * All rights reserved.
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted provided that the following conditions are
 * met: redistributions of source code must retain the above copyright
 * notice, this list of conditions and the following disclaimer;
 * redistributions in binary form must reproduce the above copyright
 * notice, this list of conditions and the following disclaimer in the
 * documentation and/or other materials provided with the distribution;
 * neither the name of the copyright holders nor the names of its
 * contributors may be used to endorse or promote products derived from
 * this software without specific prior written permission.
 *
 * THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
 * "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
 * LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR
 * A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
 * OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
 * SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
 * LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
 * DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
 * THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
 * (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
 * OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
 */

#include "cpu/o3/MMUPropagation/MMUPropagation.hh"
#include <vector>

#include "cpu/o3/lsq_unit.hh"
#include "cpu/o3/CHAOSIQ/CHAOSIQ.hh"

#include "arch/generic/debugfaults.hh"
#include "base/str.hh"
#include "cpu/checker/cpu.hh"
#include "cpu/o3/CHAOSLSQFwd/CHAOSLSQFwd.hh"
#include "cpu/o3/chaos_lsu_trigger.hh"  // LSU W2 F6 event source (SqForward)
#include "cpu/o3/CHAOSL1DForward/CHAOSL1DForward.hh"  // §2.7 post-check escape
#include "cpu/o3/CHAOSMD04/CHAOSMD04.hh"  // MD04 dependency-violation miss
#include "cpu/o3/CHAOSLQ04/CHAOSLQ04.hh"  // LQ04 lifetime fault injector (v3.2.10)
#include "cpu/o3/CHAOSLQ04/lq04_rules.hh"  // LQ04 pure eligibility/ordinal rules
#include "cpu/o3/CHAOSPropagation/CHAOSPropagation.hh"  // [LSU][OBS-L3] L3 hooks
#include "cpu/o3/CHAOSROBFault/CHAOSROBFault.hh"  // round-3 M005 LSQ victim obs
#include "cpu/o3/dyn_inst.hh"
#include "mem/cache/cache_fi.hh"
#include "cpu/o3/limits.hh"
#include "cpu/o3/lsq.hh"
#include "debug/Activity.hh"
#include "debug/HtmCpu.hh"
#include "debug/IEW.hh"
#include "debug/LSQUnit.hh"
#include "mem/packet.hh"
#include "mem/request.hh"

namespace gem5
{

namespace o3
{

LSQUnit::WritebackEvent::WritebackEvent(const DynInstPtr &_inst,
        PacketPtr _pkt, LSQUnit *lsq_ptr)
    : Event(Default_Pri, AutoDelete),
      inst(_inst), pkt(_pkt), lsqPtr(lsq_ptr)
{
    assert(_inst->savedRequest);
    _inst->savedRequest->writebackScheduled();
}

void
LSQUnit::WritebackEvent::process()
{
    assert(!lsqPtr->cpu->switchedOut());

    lsqPtr->writeback(inst, pkt);

    assert(inst->savedRequest);
    inst->savedRequest->writebackDone();
    delete pkt;
}

const char *
LSQUnit::WritebackEvent::description() const
{
    return "Store writeback";
}

bool
LSQUnit::recvTimingResp(PacketPtr pkt)
{
    LSQRequest *request = dynamic_cast<LSQRequest*>(pkt->senderState);
    assert(request != nullptr);
    bool ret = true;
    /* Check that the request is still alive before any further action. */
    if (!request->isReleased()) {
        ret = request->recvTimingResp(pkt);
    }
    return ret;
}

void
LSQUnit::completeDataAccess(PacketPtr pkt)
{
    LSQRequest *request = dynamic_cast<LSQRequest *>(pkt->senderState);
    DynInstPtr inst = request->instruction();

    // LQ04 (LSU v3.2.10): response-side probe for the injected target. The
    // response is bound by pkt->senderState and never reads the LQ entry;
    // this records what the entry ACTUALLY holds when the response arrives
    // (expected inside the corrupt window: valid=0, request=nullptr). A
    // squashed request is released before reaching this function; the guard
    // keeps the probe off a potentially reused lqIdx.
    if (!inst->isSquashed() && cpu->chaosLQ04 && inst->isLoad() &&
        cpu->chaosLQ04->isTarget(inst->seqNum, inst->lqIdx,
                                 inst->lqEntryGeneration)) {
        LQEntry &e = loadQueue[inst->lqIdx];
        if (cpu->chaosPropagation) {
            const std::string lq04_probe =
                std::string("valid_at_response=") + (e.valid() ? "1" : "0")
                + ";request_present_at_response="
                + (e.hasRequest() ? "1" : "0");
            cpu->chaosPropagation->noteLQLifecycle(
                inst->seqNum, inst->lqIdx, inst->lqEntryGeneration,
                "response_probe", lq04_probe.c_str());
        }
    }

    // hardware transactional memory
    // sanity check
    if (pkt->isHtmTransactional() && !inst->isSquashed()) {
        assert(inst->getHtmTransactionUid() == pkt->getHtmTransactionUid());
    }

    // if in a HTM transaction, it's possible
    // to abort within the cache hierarchy.
    // This is signalled back to the processor
    // through responses to memory requests.
    if (pkt->htmTransactionFailedInCache()) {
        // cannot do this for write requests because
        // they cannot tolerate faults
        const HtmCacheFailure htm_rc =
            pkt->getHtmTransactionFailedInCacheRC();
        if (pkt->isWrite()) {
            DPRINTF(HtmCpu,
                "store notification (ignored) of HTM transaction failure "
                "in cache - addr=0x%lx - rc=%s - htmUid=%d\n",
                pkt->getAddr(), htmFailureToStr(htm_rc),
                pkt->getHtmTransactionUid());
        } else {
            HtmFailureFaultCause fail_reason =
                HtmFailureFaultCause::INVALID;

            if (htm_rc == HtmCacheFailure::FAIL_SELF) {
                fail_reason = HtmFailureFaultCause::SIZE;
            } else if (htm_rc == HtmCacheFailure::FAIL_REMOTE) {
                fail_reason = HtmFailureFaultCause::MEMORY;
            } else if (htm_rc == HtmCacheFailure::FAIL_OTHER) {
                // these are likely loads that were issued out of order
                // they are faulted here, but it's unlikely that these will
                // ever reach the commit head.
                fail_reason = HtmFailureFaultCause::OTHER;
            } else {
                panic("HTM error - unhandled return code from cache (%s)",
                      htmFailureToStr(htm_rc));
            }

            inst->fault =
            std::make_shared<GenericHtmFailureFault>(
                inst->getHtmTransactionUid(),
                fail_reason);

            DPRINTF(HtmCpu,
                "load notification of HTM transaction failure "
                "in cache - pc=%s - addr=0x%lx - "
                "rc=%u - htmUid=%d\n",
                inst->pcState(), pkt->getAddr(),
                htmFailureToStr(htm_rc), pkt->getHtmTransactionUid());
        }
    }

    cpu->ppDataAccessComplete->notify(std::make_pair(inst, pkt));

    assert(!cpu->switchedOut());
    if (!inst->isSquashed()) {
        if (request->needWBToRegister()) {
            // Only loads, store conditionals and atomics perform the writeback
            // after receving the response from the memory
            assert(inst->isLoad() || inst->isStoreConditional() ||
                   inst->isAtomic());

            // hardware transactional memory
            if (pkt->htmTransactionFailedInCache()) {
                request->mainPacket()->setHtmTransactionFailedInCache(
                    pkt->getHtmTransactionFailedInCacheRC() );
            }

            // §2.7 CHAOSL1DForward: post-check escape — corrupt the load
            // response data AFTER L1D read (model: ECC checked & passed)
            // and BEFORE writeback to the register. nullptr = no injection.
            std::vector<uint8_t> lp01_before;
            uint64_t lp01_mask = 0;
            bool lp01_injected = false;
            if (cpu->chaosL1DFwd) {
                lp01_injected = cpu->chaosL1DFwd->maybeCorrupt(
                    inst.get(), request->mainPacket(), inst->isLoad(),
                    cpu->chaosPropagation ? &lp01_before : nullptr,
                    cpu->chaosPropagation ? &lp01_mask : nullptr);
            }
            if (lp01_injected && cpu->chaosPropagation) {
                cpu->chaosPropagation->noteL1DForwardInjection(
                    inst.get(), request->mainPacket(),
                    request->needWBToRegister(), lp01_before.data(),
                    (unsigned)lp01_before.size(), lp01_mask,
                    cpu->chaosL1DFwd->lastEligibleOrdinal());
            }

            // [LSU][OBS-L3] response node: AFTER the post-check injector, so
            // resp/taint data is what writeback actually delivers. nullptr =
            // no tracer.
            if (cpu->chaosPropagation)
                cpu->chaosPropagation->noteMemResponse(
                    inst.get(), pkt, request->needWBToRegister());

            if (auto *mp = MMUPropagation::instance())
                mp->mmuNoteMemResponse(inst.get(), pkt);
            if (cpu->chaosIQ) {
                PacketPtr wpkt = request->mainPacket();
                const uint8_t *wdata =
                    (wpkt && wpkt->hasData()) ? wpkt->getPtr<uint8_t>()
                                              : nullptr;
                cpu->chaosIQ->isuLSUResponse(
                    inst, wpkt ? wpkt->getAddr() : 0,
                    wpkt ? wpkt->getSize() : 0,
                    wpkt ? wpkt->isRead() : false,
                    request->needWBToRegister(), wdata);
            }
            writeback(inst, request->mainPacket());
            if (cpu->chaosIQ) {
                PacketPtr wpkt = request->mainPacket();
                const uint8_t *wdata =
                    (wpkt && wpkt->hasData()) ? wpkt->getPtr<uint8_t>()
                                              : nullptr;
                cpu->chaosIQ->isuLSUWriteback(
                    inst, wpkt ? wpkt->getAddr() : 0,
                    wpkt ? wpkt->getSize() : 0, wdata);
            }
            if (cpu->chaosPropagation) {
                if (lp01_injected)
                    cpu->chaosPropagation->noteL1DForwardWriteback(inst.get());
                else
                    cpu->chaosPropagation->noteChainWriteback(inst.get());
            }
            if (inst->isStore() || inst->isAtomic()) {
                request->writebackDone();
                completeStore(request->instruction()->sqIt);
            }
        } else if (inst->isStore()) {
            // This is a regular store (i.e., not store conditionals and
            // atomics), so it can complete without writing back
            if (cpu->chaosPropagation)
                cpu->chaosPropagation->noteMemResponse(
                    inst.get(), pkt, request->needWBToRegister());
            completeStore(request->instruction()->sqIt);
        }
    }
}

LSQUnit::LSQUnit(uint32_t lqEntries, uint32_t sqEntries)
    : lsqID(-1), storeQueue(sqEntries), loadQueue(lqEntries),
      storesToWB(0),
      htmStarts(0), htmStops(0),
      lastRetiredHtmUid(0),
      cacheBlockMask(0), stalled(false),
      isStoreBlocked(false), storeInFlight(false), stats(nullptr)
{
}

void
LSQUnit::init(CPU *cpu_ptr, IEW *iew_ptr, const BaseO3CPUParams &params,
        LSQ *lsq_ptr, unsigned id)
{
    lsqID = id;

    cpu = cpu_ptr;
    iewStage = iew_ptr;

    lsq = lsq_ptr;

    cpu->addStatGroup(csprintf("lsq%i", lsqID).c_str(), &stats);

    DPRINTF(LSQUnit, "Creating LSQUnit%i object.\n",lsqID);

    depCheckShift = params.LSQDepCheckShift;
    checkLoads = params.LSQCheckLoads;
    needsTSO = params.needsTSO;

    resetState();
}


void
LSQUnit::resetState()
{
    storesToWB = 0;

    // hardware transactional memory
    // nesting depth
    htmStarts = htmStops = 0;

    storeWBIt = storeQueue.begin();

    retryPkt = NULL;
    memDepViolator = NULL;

    stalled = false;

    cacheBlockMask = ~(cpu->cacheLineSize() - 1);
}

std::string
LSQUnit::name() const
{
    if (MaxThreads == 1) {
        return iewStage->name() + ".lsq";
    } else {
        return iewStage->name() + ".lsq.thread" + std::to_string(lsqID);
    }
}

LSQUnit::LSQUnitStats::LSQUnitStats(statistics::Group *parent)
    : statistics::Group(parent),
      ADD_STAT(forwLoads, statistics::units::Count::get(),
               "Number of loads that had data forwarded from stores"),
      ADD_STAT(squashedLoads, statistics::units::Count::get(),
               "Number of loads squashed"),
      ADD_STAT(ignoredResponses, statistics::units::Count::get(),
               "Number of memory responses ignored because the instruction is "
               "squashed"),
      ADD_STAT(memOrderViolation, statistics::units::Count::get(),
               "Number of memory ordering violations"),
      ADD_STAT(squashedStores, statistics::units::Count::get(),
               "Number of stores squashed"),
      ADD_STAT(rescheduledLoads, statistics::units::Count::get(),
               "Number of loads that were rescheduled"),
      ADD_STAT(blockedByCache, statistics::units::Count::get(),
               "Number of times an access to memory failed due to the cache "
               "being blocked"),
      ADD_STAT(loadToUse, statistics::units::Cycle::get(),
               "Distribution of cycle latency between the "
               "first time a load is issued and its completion"),
      ADD_STAT(addedLoadsAndStores, statistics::units::Count::get(),
               "Number of loads and stores written to the Load Store Queue"),
      ADD_STAT(lqAvgOccupancy, statistics::units::Ratio::get(),
               "Average LQ Occupancy (UsedSlots/TotalSlots)"),
      ADD_STAT(sqAvgOccupancy, statistics::units::Ratio::get(),
               "Average SQ Occupancy (UsedSlots/TotalSlots)")
{
    loadToUse
        .init(0, 299, 10)
        .flags(statistics::nozero);

    lqAvgOccupancy.precision(2);

    sqAvgOccupancy.precision(2);
}

void
LSQUnit::setDcachePort(RequestPort *dcache_port)
{
    dcachePort = dcache_port;
}

void
LSQUnit::drainSanityCheck() const
{
    for (int i = 0; i < loadQueue.capacity(); ++i)
        assert(!loadQueue[i].valid() || loadQueue[i].lq04Corrupt());

    assert(storesToWB == 0);
    assert(!retryPkt);
}

void
LSQUnit::takeOverFrom()
{
    resetState();
}

void
LSQUnit::insert(const DynInstPtr &inst)
{
    assert(inst->isMemRef());

    assert(inst->isLoad() || inst->isStore() || inst->isAtomic());

    if (inst->isLoad()) {
        insertLoad(inst);
    } else {
        insertStore(inst);
    }

    inst->setInLSQ();
}

void
LSQUnit::insertLoad(const DynInstPtr &load_inst)
{
    assert(!loadQueue.full());
    assert(loadQueue.size() < loadQueue.capacity());
    ++stats.addedLoadsAndStores;

    DPRINTF(LSQUnit, "Inserting load PC %s, idx:%i [sn:%lli]\n",
            load_inst->pcState(), loadQueue.tail(), load_inst->seqNum);

    /* Grow the queue. */
    loadQueue.advance_tail();

    load_inst->sqIt = storeQueue.end();

    assert(!loadQueue.back().valid());
    loadQueue.back().set(load_inst);
    load_inst->lqEntryGeneration = ++lqEntryGeneration;
    load_inst->lqIdx = loadQueue.tail();
    if (cpu->chaosPropagation) {
        const bool reused = lq_last_alloc.count((uint32_t)load_inst->lqIdx) != 0;
        cpu->chaosPropagation->noteLQLifecycle(
            load_inst->seqNum, load_inst->lqIdx, load_inst->lqEntryGeneration,
            reused ? "reuse" : "alloc", "insert");
        lq_last_alloc[(uint32_t)load_inst->lqIdx] = load_inst->seqNum;
    }
    assert(load_inst->lqIdx > 0);
    load_inst->lqIt = loadQueue.getIterator(load_inst->lqIdx);

    stats.lqAvgOccupancy = queueOccupancy(loadQueue);

    // hardware transactional memory
    // transactional state and nesting depth must be tracked
    // in the in-order part of the core.
    if (load_inst->isHtmStart()) {
        htmStarts++;
        DPRINTF(HtmCpu, ">> htmStarts++ (%d) : htmStops (%d)\n",
                htmStarts, htmStops);

        const int htm_depth = htmStarts - htmStops;
        const auto& htm_cpt = cpu->tcBase(lsqID)->getHtmCheckpointPtr();
        auto htm_uid = htm_cpt->getHtmUid();

        // for debugging purposes
        if (!load_inst->inHtmTransactionalState()) {
            htm_uid = htm_cpt->newHtmUid();
            DPRINTF(HtmCpu, "generating new htmUid=%u\n", htm_uid);
            if (htm_depth != 1) {
                DPRINTF(HtmCpu,
                    "unusual HTM transactional depth (%d)"
                    " possibly caused by mispeculation - htmUid=%u\n",
                    htm_depth, htm_uid);
            }
        }
        load_inst->setHtmTransactionalState(htm_uid, htm_depth);
    }

    if (load_inst->isHtmStop()) {
        htmStops++;
        DPRINTF(HtmCpu, ">> htmStarts (%d) : htmStops++ (%d)\n",
                htmStarts, htmStops);

        if (htmStops==1 && htmStarts==0) {
            DPRINTF(HtmCpu,
            "htmStops==1 && htmStarts==0. "
            "This generally shouldn't happen "
            "(unless due to misspeculation)\n");
        }
    }
}

void
LSQUnit::insertStore(const DynInstPtr& store_inst)
{
    // Make sure it is not full before inserting an instruction.
    assert(!storeQueue.full());
    assert(storeQueue.size() < storeQueue.capacity());
    ++stats.addedLoadsAndStores;

    DPRINTF(LSQUnit, "Inserting store PC %s, idx:%i [sn:%lli]\n",
            store_inst->pcState(), storeQueue.tail(), store_inst->seqNum);
    storeQueue.advance_tail();

    store_inst->sqIdx = storeQueue.tail();
    store_inst->sqIt = storeQueue.getIterator(store_inst->sqIdx);

    store_inst->lqIdx = loadQueue.tail() + 1;
    assert(store_inst->lqIdx > 0);
    store_inst->lqIt = loadQueue.end();

    storeQueue.back().set(store_inst);
    store_inst->sqEntryGeneration = ++sqEntryGeneration;
    if (cpu->chaosPropagation) {
        const bool reused = sq_last_alloc.count((uint32_t)store_inst->sqIdx) != 0;
        cpu->chaosPropagation->noteSQLifecycle(
            store_inst->seqNum, store_inst->sqIdx, store_inst->sqEntryGeneration,
            reused ? "reuse" : "alloc", "insert");
        sq_last_alloc[(uint32_t)store_inst->sqIdx] = store_inst->seqNum;
    }

    stats.sqAvgOccupancy = queueOccupancy(storeQueue);
}

DynInstPtr
LSQUnit::getMemDepViolator()
{
    DynInstPtr temp = memDepViolator;

    memDepViolator = NULL;

    return temp;
}

unsigned
LSQUnit::numFreeLoadEntries()
{
        DPRINTF(LSQUnit, "LQ size: %d, #loads occupied: %d\n",
                loadQueue.capacity(), loadQueue.size());
        return loadQueue.capacity() - loadQueue.size();
}

unsigned
LSQUnit::numFreeStoreEntries()
{
        DPRINTF(LSQUnit, "SQ size: %d, #stores occupied: %d\n",
                storeQueue.capacity(), storeQueue.size());
        return storeQueue.capacity() - storeQueue.size();

 }

void
LSQUnit::checkSnoop(PacketPtr pkt)
{
    // Should only ever get invalidations in here
    assert(pkt->isInvalidate());

    DPRINTF(LSQUnit, "Got snoop for address %#x\n", pkt->getAddr());

    for (int x = 0; x < cpu->numContexts(); x++) {
        gem5::ThreadContext *tc = cpu->getContext(x);
        bool no_squash = cpu->thread[x]->noSquashFromTC;
        cpu->thread[x]->noSquashFromTC = true;
        tc->getIsaPtr()->handleLockedSnoop(pkt, cacheBlockMask);
        cpu->thread[x]->noSquashFromTC = no_squash;
    }

    if (loadQueue.empty())
        return;

    auto iter = loadQueue.begin();

    Addr invalidate_addr = pkt->getAddr() & cacheBlockMask;

    DynInstPtr ld_inst = iter->instruction();
    assert(ld_inst);
    LSQRequest *request = iter->request();

    // Check that this snoop didn't just invalidate our lock flag
    if (ld_inst->effAddrValid() && request &&
        request->isCacheBlockHit(invalidate_addr, cacheBlockMask)
        && ld_inst->memReqFlags & Request::LLSC) {
        ld_inst->tcBase()->getIsaPtr()->handleLockedSnoopHit(ld_inst.get());
    }

    bool force_squash = false;

    while (++iter != loadQueue.end()) {
        ld_inst = iter->instruction();
        assert(ld_inst);
        request = iter->request();
        if (!ld_inst->effAddrValid() || ld_inst->strictlyOrdered() || !request)
            continue;

        DPRINTF(LSQUnit, "-- inst [sn:%lli] to pktAddr:%#x\n",
                    ld_inst->seqNum, invalidate_addr);

        if (force_squash ||
            request->isCacheBlockHit(invalidate_addr, cacheBlockMask)) {
            if (needsTSO) {
                // If we have a TSO system, as all loads must be ordered with
                // all other loads, this load as well as *all* subsequent loads
                // need to be squashed to prevent possible load reordering.
                force_squash = true;
            }
            if (ld_inst->possibleLoadViolation() || force_squash) {
                DPRINTF(LSQUnit, "Conflicting load at addr %#x [sn:%lli]\n",
                        pkt->getAddr(), ld_inst->seqNum);

                // Mark the load for re-execution
                ld_inst->fault = std::make_shared<ReExec>();
                request->setStateToFault();
            } else {
                DPRINTF(LSQUnit, "HitExternal Snoop for addr %#x [sn:%lli]\n",
                        pkt->getAddr(), ld_inst->seqNum);

                // Make sure that we don't lose a snoop hitting a LOCKED
                // address since the LOCK* flags don't get updated until
                // commit.
                if (ld_inst->memReqFlags & Request::LLSC) {
                    ld_inst->tcBase()->getIsaPtr()->
                        handleLockedSnoopHit(ld_inst.get());
                }

                // If a older load checks this and it's true
                // then we might have missed the snoop
                // in which case we need to invalidate to be sure
                ld_inst->hitExternalSnoop(true);
            }
        }
    }
    return;
}

Fault
LSQUnit::checkViolations(typename LoadQueue::iterator& loadIt,
        const DynInstPtr& inst)
{
    Addr inst_eff_addr1 = inst->effAddr >> depCheckShift;
    Addr inst_eff_addr2 = (inst->effAddr + inst->effSize - 1) >> depCheckShift;

    /** @todo in theory you only need to check an instruction that has executed
     * however, there isn't a good way in the pipeline at the moment to check
     * all instructions that will execute before the store writes back. Thus,
     * like the implementation that came before it, we're overly conservative.
     */
    while (loadIt != loadQueue.end()) {
        DynInstPtr ld_inst = loadIt->instruction();
        if (!ld_inst->effAddrValid() || ld_inst->strictlyOrdered()) {
            ++loadIt;
            continue;
        }

        Addr ld_eff_addr1 = ld_inst->effAddr >> depCheckShift;
        Addr ld_eff_addr2 =
            (ld_inst->effAddr + ld_inst->effSize - 1) >> depCheckShift;

        // LSU W5 L03: violation-detection metadata corruption — flip a bit
        // in the comparison address, creating a false violation (extra
        // squash/replay) or suppressing a real one (missed ordering
        // violation). The ACTUAL load/store addresses are untouched; only
        // the violation-check view is corrupted.
        if (cpu->lsqFwd && cpu->lsqFwd->violationCorrupt(ld_eff_addr1)) {
            DPRINTF(LSQUnit, "CHAOSLSQFwd L03: violation addr corrupted to "
                    "%#x (orig view of [sn:%lli])\n",
                    ld_eff_addr1, ld_inst->seqNum);
        }

        if (inst_eff_addr2 >= ld_eff_addr1 && inst_eff_addr1 <= ld_eff_addr2) {
            if (inst->isLoad()) {
                // If this load is to the same block as an external snoop
                // invalidate that we've observed then the load needs to be
                // squashed as it could have newer data
                if (ld_inst->hitExternalSnoop()) {
                    if (!memDepViolator ||
                            ld_inst->seqNum < memDepViolator->seqNum) {
                        DPRINTF(LSQUnit, "Detected fault with inst [sn:%lli] "
                                "and [sn:%lli] at address %#x\n",
                                inst->seqNum, ld_inst->seqNum, ld_eff_addr1);
                        memDepViolator = ld_inst;

                        ++stats.memOrderViolation;

                        return std::make_shared<GenericISA::M5PanicFault>(
                            "Detected fault with inst [sn:%lli] and "
                            "[sn:%lli] at address %#x\n",
                            inst->seqNum, ld_inst->seqNum, ld_eff_addr1);
                    }
                }

                // Otherwise, mark the load has a possible load violation and
                // if we see a snoop before it's commited, we need to squash
                ld_inst->possibleLoadViolation(true);
                DPRINTF(LSQUnit, "Found possible load violation at addr: %#x"
                        " between instructions [sn:%lli] and [sn:%lli]\n",
                        inst_eff_addr1, inst->seqNum, ld_inst->seqNum);
            } else {
                // MD04: suppress ONE real 8-byte store->younger-load
                // violation (MD04-ELIG-v1: real byte overlap AND the same
                // shifted-range predicate used by this function). The
                // younger load keeps its stale data and may commit it. Only
                // the report is skipped; no address/size changes.
                // `load_complete` records whether the response was already
                // consumed (trace late-binding boundary).
                if (cpu->chaosMD04) {
                    const bool load_complete =
                        loadIt->request() && loadIt->request()->isComplete();
                    if (cpu->chaosMD04->maybeSkipViolation(
                            ld_inst.get(), inst.get(), load_complete,
                            depCheckShift,
                            loadIt->request() ? loadIt->request()->mainReq()
                                              : RequestPtr())) {
                        DPRINTF(LSQUnit, "CHAOSMD04: suppressed violation "
                                "load [sn:%lli] store [sn:%lli] addr %#x\n",
                                ld_inst->seqNum, inst->seqNum, ld_eff_addr1);
                        break;
                    }
                }
                // A load/store incorrectly passed this store.
                // Check if we already have a violator, or if it's newer
                // squash and refetch.
                if (memDepViolator && ld_inst->seqNum > memDepViolator->seqNum)
                    break;

                DPRINTF(LSQUnit, "Detected fault with inst [sn:%lli] and "
                        "[sn:%lli] at address %#x\n",
                        inst->seqNum, ld_inst->seqNum, ld_eff_addr1);
                memDepViolator = ld_inst;

                ++stats.memOrderViolation;

                return std::make_shared<GenericISA::M5PanicFault>(
                    "Detected fault with "
                    "inst [sn:%lli] and [sn:%lli] at address %#x\n",
                    inst->seqNum, ld_inst->seqNum, ld_eff_addr1);
            }
        }

        ++loadIt;
    }
    return NoFault;
}




Fault
LSQUnit::executeLoad(const DynInstPtr &inst)
{
    // Execute a specific load.
    ++inst->executionAttemptId;
    Fault load_fault = NoFault;

    DPRINTF(LSQUnit, "Executing load PC %s, [sn:%lli]\n",
            inst->pcState(), inst->seqNum);

    assert(!inst->isSquashed());

    if (inst->isExecuted()) {
        DPRINTF(LSQUnit, "Load [sn:%lli] already executed\n", inst->seqNum);
        return NoFault;
    }

    load_fault = inst->initiateAcc();
    if (cpu->chaosIQ)
        cpu->chaosIQ->isuLSUExecute(inst, inst->effAddr, inst->physEffAddr,
                                    inst->effSize);

    if (load_fault == NoFault && !inst->readMemAccPredicate()) {
        assert(inst->readPredicate());
        inst->setExecuted();
        inst->completeAcc(nullptr);
        iewStage->instToCommit(inst);
        iewStage->activityThisCycle();
        return NoFault;
    }

    if (inst->isTranslationDelayed() && load_fault == NoFault)
        return load_fault;

    if (load_fault != NoFault && inst->translationCompleted() &&
            inst->savedRequest->isPartialFault()
            && !inst->savedRequest->isComplete()) {
        assert(inst->savedRequest->isSplit());
        // If we have a partial fault where the mem access is not complete yet
        // then the cache must have been blocked. This load will be re-executed
        // when the cache gets unblocked. We will handle the fault when the
        // mem access is complete.
        return NoFault;
    }

    // If the instruction faulted or predicated false, then we need to send it
    // along to commit without the instruction completing.
    if (load_fault != NoFault || !inst->readPredicate()) {
        // Send this instruction to commit, also make sure iew stage
        // realizes there is activity.  Mark it as executed unless it
        // is a strictly ordered load that needs to hit the head of
        // commit.
        if (!inst->readPredicate())
            inst->forwardOldRegs();
        DPRINTF(LSQUnit, "Load [sn:%lli] not executed from %s\n",
                inst->seqNum,
                (load_fault != NoFault ? "fault" : "predication"));
        if (!(inst->hasRequest() && inst->strictlyOrdered()) ||
            inst->isAtCommit()) {
            inst->setExecuted();
        }
        iewStage->instToCommit(inst);
        iewStage->activityThisCycle();
    } else {
        if (inst->effAddrValid()) {
            auto it = inst->lqIt;
            ++it;

            // LQ04 (LSU v3.2.10): a violation fault must still return
            // immediately (the load is replayed); a clean check falls
            // through to the injection point at the function tail. The
            // returned fault is unchanged on both paths.
            if (checkLoads) {
                Fault viol_fault = checkViolations(it, inst);
                if (viol_fault != NoFault)
                    return viol_fault;
            }
        }
    }

    // LQ04 (LSU v3.2.10): the injection point, at the end of a successful
    // executeLoad round. The entry is live and owns its just-issued request
    // (LSQRequest::install ran inside initiateAcc); the ordinal-selected
    // target moves valid/request into the LQEntry side channel — visibly
    // valid=0, request=nullptr — until its commit/squash boundary
    // (LSQUnit::lq04Restore). No pop, no early free/reuse; the returned
    // fault, the response binding (pkt->senderState) and the data are
    // untouched. The whole block is inert unless CHAOSLQ04 is mounted.
    if (cpu->chaosLQ04 && load_fault == NoFault && inst->isLoad()) {
        LQEntry &e = loadQueue[inst->lqIdx];
        if (chaos_lq04::isEligible(e.valid(), e.hasRequest(),
                                   inst->isSquashed(),
                                   inst->isExecuted())) {
            LSQRequest *req = e.request();
            const uint64_t rid = req->req(0)->getReqInstSeqNum();
            if (cpu->chaosLQ04->maybeSelect(
                    inst->seqNum, inst->pcState().instAddr(), inst->lqIdx,
                    inst->lqEntryGeneration, inst->executionAttemptId,
                    inst->effAddr, inst->effSize, rid,
                    inst->isDataPrefetch() || inst->isInstPrefetch())) {
                const uint64_t occ = loadQueue.size();
                e.corruptLifetime();
                if (cpu->chaosPropagation)
                    cpu->chaosPropagation->noteLQ04Injection(
                        inst.get(), inst->lqIdx, inst->lqEntryGeneration,
                        rid, inst->effAddr, inst->effSize, occ,
                        loadQueue.size(), cpu->chaosLQ04->eligibleCount(),
                        cpu->chaosLQ04->eventOrdinal(),
                        cpu->chaosLQ04->injectedCount(),
                        inst->executionAttemptId, inst->replayGeneration);
            }
        }
    }

    return load_fault;
}

Fault
LSQUnit::executeStore(const DynInstPtr &store_inst)
{
    ++store_inst->executionAttemptId;
    // Make sure that a store exists.
    assert(storeQueue.size() != 0);

    ssize_t store_idx = store_inst->sqIdx;

    DPRINTF(LSQUnit, "Executing store PC %s [sn:%lli]\n",
            store_inst->pcState(), store_inst->seqNum);

    assert(!store_inst->isSquashed());

    // Check the recently completed loads to see if any match this store's
    // address.  If so, then we have a memory ordering violation.
    typename LoadQueue::iterator loadIt = store_inst->lqIt;

    Fault store_fault = store_inst->initiateAcc();

    if (store_inst->isTranslationDelayed() &&
        store_fault == NoFault)
        return store_fault;

    if (!store_inst->readPredicate()) {
        DPRINTF(LSQUnit, "Store [sn:%lli] not executed from predication\n",
                store_inst->seqNum);
        store_inst->forwardOldRegs();
        return store_fault;
    }

    if (storeQueue[store_idx].size() == 0) {
        DPRINTF(LSQUnit,"Fault on Store PC %s, [sn:%lli], Size = 0\n",
                store_inst->pcState(), store_inst->seqNum);

        if (store_inst->isAtomic()) {
            // If the instruction faulted, then we need to send it along
            // to commit without the instruction completing.
            if (!(store_inst->hasRequest() && store_inst->strictlyOrdered()) ||
                store_inst->isAtCommit()) {
                store_inst->setExecuted();
            }
            iewStage->instToCommit(store_inst);
            iewStage->activityThisCycle();
        }

        return store_fault;
    }

    assert(store_fault == NoFault);

    // SQ03: one-shot premature _canWB for the selected real store. The
    // paired storesToWB increment keeps writebackStores/completeStore
    // balanced; address, size and data are untouched. SC/atomic stores have
    // their own canWB path and are excluded.
    if (cpu->lsqFwd && !storeQueue[store_idx].canWB() &&
        !store_inst->isStoreConditional() && !store_inst->isAtomic()) {
        const bool canwb_before = storeQueue[store_idx].canWB();
        const uint64_t stores_before = storesToWB;
        if (cpu->lsqFwd->maybeSetCanWB(store_inst->seqNum, store_idx,
                                       store_inst->sqEntryGeneration)) {
            storeQueue[store_idx].canWB() = true;
            ++storesToWB;
            if (cpu->chaosPropagation) {
                cpu->chaosPropagation->noteSQ03Injection(
                    store_inst->seqNum,
                    store_inst->pcState().instAddr(),
                    store_inst->effAddr, store_inst->effSize,
                    store_idx, store_inst->sqEntryGeneration,
                    canwb_before, true, stores_before, storesToWB,
                    curTick(), cpu->lsqFwd->sq03LastEligible(),
                    cpu->lsqFwd->injectorSeed());
            }
            DPRINTF(LSQUnit, "CHAOS SQ03: set _canWB early for [sn:%lli] idx %d\n",
                    store_inst->seqNum, (int)store_idx);
        }
    }

    if (store_inst->isStoreConditional() || store_inst->isAtomic()) {
        // Store conditionals and Atomics need to set themselves as able to
        // writeback if we haven't had a fault by here.
        storeQueue[store_idx].canWB() = true;

        ++storesToWB;
    }

    return checkViolations(loadIt, store_inst);

}

// LQ04: restore a corrupted entry's lifetime at its commit/squash boundary.
// The stashed request moves back to _request and the entry becomes valid
// again, so the normal clear()/freeLSQEntry() path runs unchanged. No-op
// for entries that were never corrupted.
void
LSQUnit::lq04Restore(LQEntry& entry, const char* reason)
{
    const DynInstPtr& inst = entry.instruction();
    // LQ04: both observers are target-gated (noteRestore filters by the
    // stored LQ entry identity; only a corrupted entry reaches this
    // function at all), so non-target entries stay unlogged.
    if (cpu->chaosLQ04)
        cpu->chaosLQ04->noteRestore(inst->seqNum, inst->lqIdx,
                                    inst->lqEntryGeneration, reason);
    if (cpu->chaosPropagation) {
        cpu->chaosPropagation->noteLQLifecycle(
            inst->seqNum, inst->lqIdx, inst->lqEntryGeneration,
            "restore", reason);
    }
    entry.restoreLifetime();
}

void
LSQUnit::commitLoad()
{
    if (loadQueue.front().lq04Corrupt())
        lq04Restore(loadQueue.front(), "commit");
    assert(loadQueue.front().valid());

    DynInstPtr inst = loadQueue.front().instruction();

    DPRINTF(LSQUnit, "Committing head load instruction, PC %s\n",
            inst->pcState());

    // Update histogram with memory latency from load
    // Only take latency from load demand that where issued and did not fault
    if (!inst->isInstPrefetch() && !inst->isDataPrefetch()
            && inst->firstIssue != -1
            && inst->lastWakeDependents != -1) {
        stats.loadToUse.sample(cpu->ticksToCycles(
                    inst->lastWakeDependents - inst->firstIssue));
    }

    if (cpu->chaosPropagation)
        cpu->chaosPropagation->noteLQLifecycle(
            inst->seqNum, inst->lqIdx, inst->lqEntryGeneration, "free", "commit");
    loadQueue.front().clear();
    loadQueue.pop_front();

    stats.lqAvgOccupancy = queueOccupancy(loadQueue);
}

void
LSQUnit::commitLoads(InstSeqNum &youngest_inst)
{
    // LQ04: the head may still be visibly invalid when the fault window has
    // not closed yet; commitLoad() restores it before its own valid() check.
    assert(loadQueue.size() == 0 || loadQueue.front().valid()
            || loadQueue.front().lq04Corrupt());

    while (loadQueue.size() != 0 && loadQueue.front().instruction()->seqNum
            <= youngest_inst) {
        commitLoad();
    }
}

void
LSQUnit::commitStores(InstSeqNum &youngest_inst)
{
    assert(storeQueue.size() == 0 || storeQueue.front().valid());

    /* Forward iterate the store queue (age order). */
    for (auto& x : storeQueue) {
        assert(x.valid());
        // Mark any stores that are now committed and have not yet
        // been marked as able to write back.
        if (!x.canWB()) {
            if (x.instruction()->seqNum > youngest_inst) {
                break;
            }
            DPRINTF(LSQUnit, "Marking store as able to write back, PC "
                    "%s [sn:%lli]\n",
                    x.instruction()->pcState(),
                    x.instruction()->seqNum);

            x.canWB() = true;

            ++storesToWB;
            if (cpu->lsqFwd)
                cpu->lsqFwd->maybeSelectSP05(
                    x.instruction()->seqNum, x.instruction()->sqIdx,
                    x.instruction()->sqEntryGeneration, x.size(),
                    x.instruction()->isDataPrefetch());
        }
    }
}

void
LSQUnit::writebackBlockedStore()
{
    assert(isStoreBlocked);
    storeWBIt->request()->sendPacketToCache();
    if (storeWBIt->request()->isSent()){
        storePostSend();
    }
}

void
LSQUnit::writebackStores()
{
    if (isStoreBlocked) {
        DPRINTF(LSQUnit, "Writing back  blocked store\n");
        writebackBlockedStore();
    }

    while (storesToWB > 0 &&
           storeWBIt.dereferenceable() &&
           storeWBIt->valid() &&
           storeWBIt->canWB() &&
           ((!needsTSO) || (!storeInFlight)) &&
           lsq->cachePortAvailable(false)) {

        if (isStoreBlocked) {
            DPRINTF(LSQUnit, "Unable to write back any more stores, cache"
                    " is blocked!\n");
            break;
        }

        // Store didn't write any data so no need to write it back to
        // memory.
        if (storeWBIt->size() == 0) {
            /* It is important that the preincrement happens at (or before)
             * the call, as the the code of completeStore checks
             * storeWBIt. */
            completeStore(storeWBIt++);
            continue;
        }

        if (storeWBIt->instruction()->isDataPrefetch()) {
            storeWBIt++;
            continue;
        }

        assert(storeWBIt->hasRequest());
        assert(!storeWBIt->committed());

        DynInstPtr inst = storeWBIt->instruction();
        LSQRequest* request = storeWBIt->request();

        // SP05 (v3.2.9): complete the selected store before its cache write
        // is sent. The real completeStore() keeps the storesToWB decrement
        // paired; skipping the send prevents a later response from calling
        // completeStore a second time.
        if (cpu->lsqFwd && !request->isSent() &&
            cpu->lsqFwd->maybeCompleteSP05(inst->seqNum, inst->sqIdx,
                                           inst->sqEntryGeneration, false)) {
            DPRINTF(LSQUnit, "CHAOSLSQFwd SP05: completing [sn:%lli] before "
                    "writeback\n", inst->seqNum);
            // v3.3.3 (L-A05): the injection tick is NOT a commit tick. The
            // real architectural commit was captured by noteCommit
            // (commit_stage_capture); capture the fields needed by the
            // post-completion writeback-suppressed record before
            // completeStore() may clear the store-queue entry/request.
            const Tick sp05_tick = curTick();
            const uint64_t sp05_stores_before = (uint64_t)storesToWB;
            const bool sp05_sent_before = request->isSent();
            const uint64_t sp05_seq = inst->seqNum;
            const uint64_t sp05_pc = inst->pcState().instAddr();
            const Addr sp05_addr = inst->effAddr;
            const unsigned sp05_size = request->mainReq()->getSize();
            const uint64_t sp05_sq_idx = inst->sqIdx;
            const uint64_t sp05_sq_gen = inst->sqEntryGeneration;
            if (cpu->chaosPropagation)
                cpu->chaosPropagation->noteSP05Injection(
                    sp05_seq, sp05_pc, sp05_addr,
                    sp05_size, sp05_sq_idx, sp05_sq_gen, false, true,
                    sp05_stores_before,
                    (uint64_t)(sp05_stores_before - 1), sp05_tick,
                    cpu->lsqFwd->sp05Eligible(),
                    reinterpret_cast<const uint8_t *>(storeWBIt->data()),
                    request->_size);
            completeStore(storeWBIt);
            // [V3.3.3][SP05] Independent negative evidence: the entry
            // entered the writeback stage but the cache write was suppressed
            // before sendPacketToCache(). This is not a writeback event.
            if (cpu->chaosPropagation)
                cpu->chaosPropagation->noteSP05WritebackSuppressed(
                    sp05_seq, sp05_pc, sp05_addr, sp05_size, sp05_sq_idx,
                    sp05_sq_gen, true, sp05_sent_before, false, false, true,
                    0, sp05_stores_before, (uint64_t)storesToWB, curTick());
            if (!storeQueue.empty())
                storeWBIt++;
            else
                storeWBIt = storeQueue.end();
            continue;
        }

        // Process store conditionals or store release after all previous
        // stores are completed
        if ((request->mainReq()->isLLSC() ||
             request->mainReq()->isRelease()) &&
             (storeWBIt.idx() != storeQueue.head())) {
            DPRINTF(LSQUnit, "Store idx:%i PC:%s to Addr:%#x "
                "[sn:%lli] is %s%s and not head of the queue\n",
                storeWBIt.idx(), inst->pcState(),
                request->mainReq()->getPaddr(), inst->seqNum,
                request->mainReq()->isLLSC() ? "SC" : "",
                request->mainReq()->isRelease() ? "/Release" : "");
            break;
        }

        storeWBIt->committed() = true;

        assert(!inst->memData);
        inst->memData = new uint8_t[request->_size];

        if (storeWBIt->isAllZeros())
            memset(inst->memData, 0, request->_size);
        else
            memcpy(inst->memData, storeWBIt->data(), request->_size);

        request->buildPackets();

        // [DA04/SQ01][LSU v3.2.4] real SQ drain: the request (with its final
        // byte-enable) is about to leave for the cache. Record the store's
        // writeback with the SQ entry identity and data hash.
        if (cpu->chaosPropagation) {
            const RequestPtr &mr = request->mainReq();
            if (mr && mr->hasVaddr()) {
                cpu->chaosPropagation->noteStoreWriteback(
                    inst->seqNum, storeWBIt.idx(), inst->sqEntryGeneration,
                    mr->getVaddr(), request->_size,
                    mr->getByteEnable(),
                    reinterpret_cast<const uint8_t *>(storeWBIt->data()));
                cpu->chaosPropagation->noteSQ03Writeback(
                    inst->seqNum, curTick());
            }
        }

        DPRINTF(LSQUnit, "D-Cache: Writing back store idx:%i PC:%s "
                "to Addr:%#x, data:%#x [sn:%lli]\n",
                storeWBIt.idx(), inst->pcState(),
                request->mainReq()->getPaddr(), (int)*(inst->memData),
                inst->seqNum);

        // @todo: Remove this SC hack once the memory system handles it.
        if (inst->isStoreConditional()) {
            // Disable recording the result temporarily.  Writing to
            // misc regs normally updates the result, but this is not
            // the desired behavior when handling store conditionals.
            inst->recordResult(false);
            bool success = inst->tcBase()->getIsaPtr()->handleLockedWrite(
                    inst.get(), request->mainReq(), cacheBlockMask);
            inst->recordResult(true);
            request->packetSent();

            if (!success) {
                request->complete();
                // Instantly complete this store.
                DPRINTF(LSQUnit, "Store conditional [sn:%lli] failed.  "
                        "Instantly completing it.\n",
                        inst->seqNum);
                PacketPtr new_pkt = new Packet(*request->packet());
                WritebackEvent *wb = new WritebackEvent(inst,
                        new_pkt, this);
                cpu->schedule(wb, curTick() + 1);
                completeStore(storeWBIt);
                if (!storeQueue.empty())
                    storeWBIt++;
                else
                    storeWBIt = storeQueue.end();
                continue;
            }
        }

        if (request->mainReq()->isLocalAccess()) {
            assert(!inst->isStoreConditional());
            assert(!inst->inHtmTransactionalState());
            gem5::ThreadContext *thread = cpu->tcBase(lsqID);
            PacketPtr main_pkt = new Packet(request->mainReq(),
                                            MemCmd::WriteReq);
            main_pkt->dataStatic(inst->memData);
            request->mainReq()->localAccessor(thread, main_pkt);
            delete main_pkt;
            completeStore(storeWBIt);
            storeWBIt++;
            continue;
        }
        /* Send to cache */
        request->sendPacketToCache();

        /* If successful, do the post send */
        if (request->isSent()) {
            storePostSend();
        } else {
            DPRINTF(LSQUnit, "D-Cache became blocked when writing [sn:%lli], "
                    "will retry later\n",
                    inst->seqNum);
        }
    }
    assert(storesToWB >= 0);
}

void
LSQUnit::squash(const InstSeqNum &squashed_num)
{
    DPRINTF(LSQUnit, "Squashing until [sn:%lli]!"
            "(Loads:%i Stores:%i)\n", squashed_num, loadQueue.size(),
            storeQueue.size());

    while (loadQueue.size() != 0 &&
            loadQueue.back().instruction()->seqNum > squashed_num) {
        DPRINTF(LSQUnit,"Load Instruction PC %s squashed, "
                "[sn:%lli]\n",
                loadQueue.back().instruction()->pcState(),
                loadQueue.back().instruction()->seqNum);

        if (isStalled() && loadQueue.tail() == stallingLoadIdx) {
            stalled = false;
            stallingStoreIsn = 0;
            stallingLoadIdx = 0;
        }

        // hardware transactional memory
        // Squashing instructions can alter the transaction nesting depth
        // and must be corrected before fetching resumes.
        if (loadQueue.back().instruction()->isHtmStart())
        {
            htmStarts = (--htmStarts < 0) ? 0 : htmStarts;
            DPRINTF(HtmCpu, ">> htmStarts-- (%d) : htmStops (%d)\n",
              htmStarts, htmStops);
        }
        if (loadQueue.back().instruction()->isHtmStop())
        {
            htmStops = (--htmStops < 0) ? 0 : htmStops;
            DPRINTF(HtmCpu, ">> htmStarts (%d) : htmStops-- (%d)\n",
              htmStarts, htmStops);
        }
        if (loadQueue.back().lq04Corrupt())
            lq04Restore(loadQueue.back(), "squash");
        if (cpu->chaosPropagation) {
            cpu->chaosPropagation->noteSquash(
                loadQueue.back().instruction().get(), "lsq_squash",
                squashed_num);
            cpu->chaosPropagation->noteLQLifecycle(
                loadQueue.back().instruction()->seqNum,
                loadQueue.back().instruction()->lqIdx,
                loadQueue.back().instruction()->lqEntryGeneration,
                "free", "squash");
        }
        // Clear the smart pointer to make sure it is decremented.

        // ROB-M005 (round-3): passive per-victim record (read-only).
        if (cpu->chaosROBFault) {
            cpu->chaosROBFault->observeM005Squash(
                "lsq", lsqID, squashed_num, "inst",
                loadQueue.back().instruction().get());
        }

        loadQueue.back().instruction()->setSquashed();
        // [R6-A2/TERMINAL] The load is really being discarded: if it carries
        // an injected fault, emit the true squash containment event before
        // the entry (and its DynInst) is released.
        if (MMUPropagation::instance()) {
            MMUPropagation::instance()->noteSquashDiscarded(
                loadQueue.back().instruction().get(), true,
                "load_queue_uncommitted");
            // [MMU-TRACE v1] Real squash witness for a traced request.
            MMUPropagation::instance()->mmuNoteSquash(
                loadQueue.back().instruction().get());
        }
        loadQueue.back().clear();

        loadQueue.pop_back();
        ++stats.squashedLoads;
    }

    stats.lqAvgOccupancy = queueOccupancy(loadQueue);

    // hardware transactional memory
    // scan load queue (from oldest to youngest) for most recent valid htmUid
    auto scan_it = loadQueue.begin();
    uint64_t in_flight_uid = 0;
    while (scan_it != loadQueue.end()) {
        if (scan_it->instruction()->isHtmStart() &&
            !scan_it->instruction()->isSquashed()) {
            in_flight_uid = scan_it->instruction()->getHtmTransactionUid();
            DPRINTF(HtmCpu, "loadQueue[%d]: found valid HtmStart htmUid=%u\n",
                scan_it._idx, in_flight_uid);
        }
        scan_it++;
    }
    // If there's a HtmStart in the pipeline then use its htmUid,
    // otherwise use the most recently committed uid
    const auto& htm_cpt = cpu->tcBase(lsqID)->getHtmCheckpointPtr();
    if (htm_cpt) {
        const uint64_t old_local_htm_uid = htm_cpt->getHtmUid();
        uint64_t new_local_htm_uid;
        if (in_flight_uid > 0)
            new_local_htm_uid = in_flight_uid;
        else
            new_local_htm_uid = lastRetiredHtmUid;

        if (old_local_htm_uid != new_local_htm_uid) {
            DPRINTF(HtmCpu, "flush: lastRetiredHtmUid=%u\n",
                lastRetiredHtmUid);
            DPRINTF(HtmCpu, "flush: resetting localHtmUid=%u\n",
                new_local_htm_uid);

            htm_cpt->setHtmUid(new_local_htm_uid);
        }
    }

    if (memDepViolator && squashed_num < memDepViolator->seqNum) {
        memDepViolator = NULL;
    }

    while (storeQueue.size() != 0 &&
           storeQueue.back().instruction()->seqNum > squashed_num) {
        // Instructions marked as can WB are already committed.
        if (storeQueue.back().canWB()) {
            break;
        }

        DPRINTF(LSQUnit,"Store Instruction PC %s squashed, "
                "idx:%i [sn:%lli]\n",
                storeQueue.back().instruction()->pcState(),
                storeQueue.tail(), storeQueue.back().instruction()->seqNum);

        // I don't think this can happen.  It should have been cleared
        // by the stalling load.
        if (isStalled() &&
            storeQueue.back().instruction()->seqNum == stallingStoreIsn) {
            panic("Is stalled should have been cleared by stalling load!\n");
            stalled = false;
            stallingStoreIsn = 0;
        }

        if (cpu->chaosPropagation) {
            cpu->chaosPropagation->noteSquash(
                storeQueue.back().instruction().get(), "lsq_squash",
                squashed_num);
            cpu->chaosPropagation->noteSQLifecycle(
                storeQueue.back().instruction()->seqNum,
                storeQueue.back().instruction()->sqIdx,
                storeQueue.back().instruction()->sqEntryGeneration,
                "free", "squash");
        }
        // Clear the smart pointer to make sure it is decremented.

        // ROB-M005 (round-3): passive per-victim record (read-only).
        if (cpu->chaosROBFault) {
            cpu->chaosROBFault->observeM005Squash(
                "lsq", lsqID, squashed_num, "inst",
                storeQueue.back().instruction().get());
        }

        storeQueue.back().instruction()->setSquashed();
        // [R6-A2/TERMINAL] Same true-discard containment for stores that
        // never reached canWB (not committed, not architecturally visible).
        if (MMUPropagation::instance()) {
            MMUPropagation::instance()->noteSquashDiscarded(
                storeQueue.back().instruction().get(), false,
                "store_queue_uncommitted");
            // [MMU-TRACE v1] Real squash witness for a traced request.
            MMUPropagation::instance()->mmuNoteSquash(
                storeQueue.back().instruction().get());
        }

        // Must delete request now that it wasn't handed off to
        // memory.  This is quite ugly.  @todo: Figure out the proper
        // place to really handle request deletes.
        storeQueue.back().clear();

        storeQueue.pop_back();
        ++stats.squashedStores;
    }
    stats.sqAvgOccupancy = queueOccupancy(storeQueue);
}

uint64_t
LSQUnit::getLatestHtmUid() const
{
    const auto& htm_cpt = cpu->tcBase(lsqID)->getHtmCheckpointPtr();
    return htm_cpt->getHtmUid();
}

void
LSQUnit::storePostSend()
{
    if (isStalled() &&
        storeWBIt->instruction()->seqNum == stallingStoreIsn) {
        DPRINTF(LSQUnit, "Unstalling, stalling store [sn:%lli] "
                "load idx:%li\n",
                stallingStoreIsn, stallingLoadIdx);
        stalled = false;
        stallingStoreIsn = 0;
        iewStage->replayMemInst(loadQueue[stallingLoadIdx].instruction());
    }

    if (!storeWBIt->instruction()->isStoreConditional()) {
        // The store is basically completed at this time. This
        // only works so long as the checker doesn't try to
        // verify the value in memory for stores.
        storeWBIt->instruction()->setCompleted();

        if (cpu->checker) {
            cpu->checker->verify(storeWBIt->instruction());
        }
    }

    if (needsTSO) {
        storeInFlight = true;
    }

    storeWBIt++;
}

void
LSQUnit::writeback(const DynInstPtr &inst, PacketPtr pkt)
{
    iewStage->wakeCPU();

    // Squashed instructions do not need to complete their access.
    if (inst->isSquashed()) {
        assert (!inst->isStore() || inst->isStoreConditional());
        ++stats.ignoredResponses;
        return;
    }

    if (!inst->isExecuted()) {
        inst->setExecuted();

        if (inst->fault == NoFault) {
            // Complete access to copy data to proper place.
            cacheFiNoteLoadPacket(inst.get(), pkt);
            inst->completeAcc(pkt);
        } else {
            // If the instruction has an outstanding fault, we cannot complete
            // the access as this discards the current fault.

            // If we have an outstanding fault, the fault should only be of
            // type ReExec or - in case of a SplitRequest - a partial
            // translation fault

            // Unless it's a hardware transactional memory fault
            auto htm_fault = std::dynamic_pointer_cast<
                GenericHtmFailureFault>(inst->fault);

            if (!htm_fault) {
                assert(dynamic_cast<ReExec*>(inst->fault.get()) != nullptr ||
                       inst->savedRequest->isPartialFault());

            } else if (!pkt->htmTransactionFailedInCache()) {
                // Situation in which the instruction has a hardware
                // transactional memory fault but not the packet itself. This
                // can occur with ldp_uop microops since access is spread over
                // multiple packets.
                DPRINTF(HtmCpu,
                        "%s writeback with HTM failure fault, "
                        "however, completing packet is not aware of "
                        "transaction failure. cause=%s htmUid=%u\n",
                        inst->staticInst->getName(),
                        htmFailureToStr(htm_fault->getHtmFailureFaultCause()),
                        htm_fault->getHtmUid());
            }

            DPRINTF(LSQUnit, "Not completing instruction [sn:%lli] access "
                    "due to pending fault.\n", inst->seqNum);
        }
    }

    // FW05: a forwarded load reaches writeback without a memory response,
    // so completeDataAccess did not emit its register writeback. The tracer
    // emits it here from the PRF (pending_chain_wb is empty for this path).
    if (cpu->chaosPropagation && inst->isLoad())
        cpu->chaosPropagation->noteChainWriteback(inst.get());

    // [MMU-TRACE v1] Register-writeback observation for traced MMU
    // requests (after completeAcc, before the instruction is queued to
    // commit). Observation only.
    if (MMUPropagation::instance())
        MMUPropagation::instance()->mmuNoteWriteback(inst.get());

    // Need to insert instruction into queue to commit
    iewStage->instToCommit(inst);

    iewStage->activityThisCycle();

    // see if this load changed the PC
    iewStage->checkMisprediction(inst);
}

void
LSQUnit::completeStore(typename StoreQueue::iterator store_idx)
{
    assert(store_idx->valid());
    const bool sp05_canwb_before = store_idx->canWB();
    const bool sp05_completed_before = store_idx->completed();
    const int sp05_stw_before = storesToWB;
    store_idx->completed() = true;
    --storesToWB;
    // A bit conservative because a store completion may not free up entries,
    // but hopefully avoids two store completions in one cycle from making
    // the CPU tick twice.
    cpu->wakeCPU();
    cpu->activityThisCycle();

    /* We 'need' a copy here because we may clear the entry from the
     * store queue. */
    DynInstPtr store_inst = store_idx->instruction();
    if (cpu->chaosPropagation) {
        cpu->chaosPropagation->noteSQLifecycle(
            store_inst->seqNum, store_inst->sqIdx,
            store_inst->sqEntryGeneration, "free", "complete");
        cpu->chaosPropagation->noteSQ03Complete(
            store_inst->seqNum, curTick());
    }
    if (store_idx == storeQueue.begin()) {
        do {
            storeQueue.front().clear();
            storeQueue.pop_front();
        } while (storeQueue.front().completed() &&
                 !storeQueue.empty());

        iewStage->updateLSQNextCycle = true;
    }

    stats.sqAvgOccupancy = queueOccupancy(storeQueue);

    DPRINTF(LSQUnit, "Completing store [sn:%lli], idx:%i, store head "
            "idx:%i\n",
            store_inst->seqNum, store_idx.idx() - 1, storeQueue.head() - 1);

    store_inst->storeTick = curTick() - store_inst->fetchTick;

    if (isStalled() &&
        store_inst->seqNum == stallingStoreIsn) {
        DPRINTF(LSQUnit, "Unstalling, stalling store [sn:%lli] "
                "load idx:%li\n",
                stallingStoreIsn, stallingLoadIdx);
        stalled = false;
        stallingStoreIsn = 0;
        iewStage->replayMemInst(loadQueue[stallingLoadIdx].instruction());
    }

    store_inst->setCompleted();

    if (cpu->chaosPropagation && cpu->lsqFwd &&
        cpu->lsqFwd->consumeSP05Trace(store_inst->seqNum))
        cpu->chaosPropagation->noteSP05Complete(
            store_inst->seqNum, store_inst->sqIdx, store_inst->sqEntryGeneration,
            sp05_canwb_before, sp05_completed_before,
            (uint64_t)sp05_stw_before, (uint64_t)storesToWB, false, curTick());

    if (needsTSO) {
        storeInFlight = false;
    }

    // Tell the checker we've completed this instruction.  Some stores
    // may get reported twice to the checker, but the checker can
    // handle that case.
    // Store conditionals cannot be sent to the checker yet, they have
    // to update the misc registers first which should take place
    // when they commit
    if (cpu->checker &&  !store_inst->isStoreConditional()) {
        cpu->checker->verify(store_inst);
    }
}

bool
LSQUnit::trySendPacket(bool isLoad, PacketPtr data_pkt)
{
    bool ret = true;
    bool cache_got_blocked = false;

    LSQRequest *request = dynamic_cast<LSQRequest*>(data_pkt->senderState);

    if (!lsq->cacheBlocked() &&
        lsq->cachePortAvailable(isLoad)) {
        if (!dcachePort->sendTimingReq(data_pkt)) {
            ret = false;
            cache_got_blocked = true;
        }
    } else {
        ret = false;
    }

    if (ret) {
        if (!isLoad) {
            isStoreBlocked = false;
        }
        lsq->cachePortBusy(isLoad);
        request->packetSent();
    } else {
        if (cache_got_blocked) {
            lsq->cacheBlocked(true);
            ++stats.blockedByCache;
        }
        if (!isLoad) {
            assert(request == storeWBIt->request());
            isStoreBlocked = true;
        }
        request->packetNotSent();
    }
    DPRINTF(LSQUnit, "Memory request (pkt: %s) from inst [sn:%llu] was"
            " %ssent (cache is blocked: %d, cache_got_blocked: %d)\n",
            data_pkt->print(), request->instruction()->seqNum,
            ret ? "": "not ", lsq->cacheBlocked(), cache_got_blocked);
    return ret;
}

void
LSQUnit::startStaleTranslationFlush()
{
    DPRINTF(LSQUnit, "Unit %p marking stale translations %d %d\n", this,
        storeQueue.size(), loadQueue.size());
    for (auto& entry : storeQueue) {
        if (entry.valid() && entry.hasRequest())
            entry.request()->markAsStaleTranslation();
    }
    for (auto& entry : loadQueue) {
        if (entry.valid() && entry.hasRequest())
            entry.request()->markAsStaleTranslation();
    }
}

bool
LSQUnit::checkStaleTranslations() const
{
    DPRINTF(LSQUnit, "Unit %p checking stale translations\n", this);
    for (auto& entry : storeQueue) {
        if (entry.valid() && entry.hasRequest()
            && entry.request()->hasStaleTranslation())
            return true;
    }
    for (auto& entry : loadQueue) {
        if (entry.valid() && entry.hasRequest()
            && entry.request()->hasStaleTranslation())
            return true;
    }
    DPRINTF(LSQUnit, "Unit %p found no stale translations\n", this);
    return false;
}

void
LSQUnit::recvRetry()
{
    if (isStoreBlocked) {
        DPRINTF(LSQUnit, "Receiving retry: blocked store\n");
        writebackBlockedStore();
    }
}

void
LSQUnit::dumpInsts() const
{
    cprintf("Load store queue: Dumping instructions.\n");
    cprintf("Load queue size: %i\n", loadQueue.size());
    cprintf("Load queue: ");

    for (const auto& e: loadQueue) {
        const DynInstPtr &inst(e.instruction());
        cprintf("%s.[sn:%llu] ", inst->pcState(), inst->seqNum);
    }
    cprintf("\n");

    cprintf("Store queue size: %i\n", storeQueue.size());
    cprintf("Store queue: ");

    for (const auto& e: storeQueue) {
        const DynInstPtr &inst(e.instruction());
        cprintf("%s.[sn:%llu] ", inst->pcState(), inst->seqNum);
    }

    cprintf("\n");
}

void LSQUnit::schedule(Event& ev, Tick when) { cpu->schedule(ev, when); }

BaseMMU *LSQUnit::getMMUPtr() { return cpu->mmu; }

unsigned int
LSQUnit::cacheLineSize()
{
    return cpu->cacheLineSize();
}

Fault
LSQUnit::read(LSQRequest *request, ssize_t load_idx)
{
    LQEntry& load_entry = loadQueue[load_idx];
    const DynInstPtr& load_inst = load_entry.instruction();

    load_entry.setRequest(request);
    assert(load_inst);

    assert(!load_inst->isExecuted());

    // Make sure this isn't a strictly ordered load
    // A bit of a hackish way to get strictly ordered accesses to work
    // only if they're at the head of the LSQ and are ready to commit
    // (at the head of the ROB too).

    if (request->mainReq()->isStrictlyOrdered() &&
        (load_idx != loadQueue.head() || !load_inst->isAtCommit())) {
        // Tell IQ/mem dep unit that this instruction will need to be
        // rescheduled eventually
        ++load_inst->replayGeneration;
        if (cpu->chaosPropagation)
            cpu->chaosPropagation->noteReplay(load_inst.get(),
                                              "strictly_ordered_load");
        iewStage->rescheduleMemInst(load_inst);
        load_inst->clearIssued();
        load_inst->effAddrValid(false);
        ++stats.rescheduledLoads;
        DPRINTF(LSQUnit, "Strictly ordered load [sn:%lli] PC %s\n",
                load_inst->seqNum, load_inst->pcState());

        // Must delete request now that it wasn't handed off to
        // memory.  This is quite ugly.  @todo: Figure out the proper
        // place to really handle request deletes.
        load_entry.setRequest(nullptr);
        request->discard();
        return std::make_shared<GenericISA::M5PanicFault>(
            "Strictly ordered load [sn:%llx] PC %s\n",
            load_inst->seqNum, load_inst->pcState());
    }

    DPRINTF(LSQUnit, "Read called, load idx: %i, store idx: %i, "
            "storeHead: %i addr: %#x%s\n",
            load_idx - 1, load_inst->sqIt._idx, storeQueue.head() - 1,
            request->mainReq()->getPaddr(), request->isSplit() ? " split" :
            "");

    if (request->mainReq()->isLLSC()) {
        // Disable recording the result temporarily.  Writing to misc
        // regs normally updates the result, but this is not the
        // desired behavior when handling store conditionals.
        load_inst->recordResult(false);
        load_inst->tcBase()->getIsaPtr()->handleLockedRead(load_inst.get(),
                request->mainReq());
        load_inst->recordResult(true);
    }

    if (request->mainReq()->isLocalAccess()) {
        assert(!load_inst->memData);
        load_inst->memData = new uint8_t[MaxDataBytes];

        gem5::ThreadContext *thread = cpu->tcBase(lsqID);
        PacketPtr main_pkt = new Packet(request->mainReq(), MemCmd::ReadReq);

        main_pkt->dataStatic(load_inst->memData);

        Cycles delay = request->mainReq()->localAccessor(thread, main_pkt);

        WritebackEvent *wb = new WritebackEvent(load_inst, main_pkt, this);
        cpu->schedule(wb, cpu->clockEdge(delay));
        return NoFault;
    }

    // Check the SQ for any previous stores that might lead to forwarding
    auto store_it = load_inst->sqIt;
    assert (store_it >= storeWBIt);
    // End once we've reached the top of the LSQ
    while (store_it != storeWBIt && !load_inst->isDataPrefetch()) {
        // Move the index to one younger
        store_it--;
        assert(store_it->valid());
        assert(store_it->instruction()->seqNum < load_inst->seqNum);
        int store_size = store_it->size();

        // Cache maintenance instructions go down via the store
        // path but they carry no data and they shouldn't be
        // considered for forwarding
        if (store_size != 0 && !store_it->instruction()->strictlyOrdered() &&
            !(store_it->request()->mainReq() &&
              store_it->request()->mainReq()->isCacheMaintenance())) {
            assert(store_it->instruction()->effAddrValid());

            // Check if the store data is within the lower and upper bounds of
            // addresses that the request needs.
            auto req_s = request->mainReq()->getVaddr();
            auto req_e = req_s + request->mainReq()->getSize();
            auto st_s = store_it->instruction()->effAddr;
            auto st_e = st_s + store_size;

            bool store_has_lower_limit = req_s >= st_s;
            bool store_has_upper_limit = req_e <= st_e;
            bool lower_load_has_store_part = req_s < st_e;
            bool upper_load_has_store_part = req_e > st_s;

            auto coverage = AddrRangeCoverage::NoAddrRangeCoverage;

            // If the store entry is not atomic (atomic does not have valid
            // data), the store has all of the data needed, and
            // the load is not LLSC, then
            // we can forward data from the store to the load
            if (!store_it->instruction()->isAtomic() &&
                store_has_lower_limit && store_has_upper_limit &&
                !request->mainReq()->isLLSC()) {

                const auto& store_req = store_it->request()->mainReq();
                coverage = store_req->isMasked() ?
                    AddrRangeCoverage::PartialAddrRangeCoverage :
                    AddrRangeCoverage::FullAddrRangeCoverage;
            } else if (
                // This is the partial store-load forwarding case where a store
                // has only part of the load's data and the load isn't LLSC
                (!request->mainReq()->isLLSC() &&
                 ((store_has_lower_limit && lower_load_has_store_part) ||
                  (store_has_upper_limit && upper_load_has_store_part) ||
                  (lower_load_has_store_part && upper_load_has_store_part))) ||
                // The load is LLSC, and the store has all or part of the
                // load's data
                (request->mainReq()->isLLSC() &&
                 ((store_has_lower_limit || upper_load_has_store_part) &&
                  (store_has_upper_limit || lower_load_has_store_part))) ||
                // The store entry is atomic and has all or part of the load's
                // data
                (store_it->instruction()->isAtomic() &&
                 ((store_has_lower_limit || upper_load_has_store_part) &&
                  (store_has_upper_limit || lower_load_has_store_part)))) {

                coverage = AddrRangeCoverage::PartialAddrRangeCoverage;
            }

            if (coverage == AddrRangeCoverage::FullAddrRangeCoverage) {
                // FW02 (LSU v3.2 F6): a real full-coverage older-store /
                // younger-load pair is the trigger. On the one-shot fire,
                // skip this forwarding match and fall through to the normal
                // memory access instead. This is a conditional false miss;
                // no forwarded bytes are mutated.
                if (cpu->lsqFwd &&
                    cpu->lsqFwd->maybeSuppressForwarding(
                        load_inst->seqNum, store_it->instruction()->seqNum,
                        request->mainReq()->getVaddr(),
                        request->mainReq()->getSize())) {
                    DPRINTF(LSQUnit,
                            "FW02 suppressed forwarding for load [sn:%lli] "
                            "from store [sn:%lli]\n",
                            load_inst->seqNum,
                            store_it->instruction()->seqNum);
                    if (cpu->chaosPropagation) {
                        cpu->chaosPropagation->noteForwarding(
                            cpu->lsqFwd->lastFwdPtag(),
                            load_inst->seqNum,
                            store_it->instruction()->seqNum,
                            request->mainReq()->getVaddr(),
                            request->mainReq()->getSize(),
                            (const uint8_t *)store_it->data(),
                            store_it->size(), nullptr, 0, true, true);
                    }
                    break;
                }
                // Get shift amount for offset into the store's data.
                int shift_amt = request->mainReq()->getVaddr() -
                    store_it->instruction()->effAddr;

                // Allocate memory if this is the first time a load is issued.
                if (!load_inst->memData) {
                    load_inst->memData =
                        new uint8_t[request->mainReq()->getSize()];
                }
                if (store_it->isAllZeros())
                    memset(load_inst->memData, 0,
                            request->mainReq()->getSize());
                else {
                    // §2.4 fwd_source_sub (F5, Phase 4.2 — method1
                    // wrong-source forwarding): give the injector a chance
                    // to copy from an OLDER SQ entry instead of the true
                    // source. Scan further down (older) the SQ for the first
                    // entry with data; if none exists the injector gets
                    // alt_src=nullptr and declines (no eligible event).
                    bool substituted = false;
                    if (cpu->lsqFwd) {
                        const SQEntry *alt = nullptr;
                        auto alt_it = store_it;
                        while (alt_it != storeWBIt) {
                            alt_it--;
                            if (alt_it->size() != 0 && !alt_it->isAllZeros()
                                && alt_it->data()) {
                                alt = &(*alt_it);
                                break;
                            }
                        }
                        if (cpu->lsqFwd->fw05Mode()) {
                            DPRINTF(LSQUnit, "CHAOSLSQFwd FW05 probe: load "
                                    "[sn:%lli] true [sn:%lli] alt=%s\n",
                                    load_inst->seqNum,
                                    store_it->instruction()->seqNum,
                                    alt ? "yes" : "no");
                        }
                        if (alt) {
                            // FW05 (v3.2.7): strict single wrong-source
                            // substitution. The nearest older store with
                            // data is the candidate; the rule requires it
                            // to cover the whole load and to hold different
                            // bytes (no multi-store splice).
                            substituted =
                                cpu->lsqFwd->maybeSubstituteFW05(
                                    load_inst->memData,
                                    request->mainReq()->getSize(),
                                    request->mainReq()->getVaddr(),
                                    load_inst->seqNum,
                                    load_inst->pcState().instAddr(),
                                    store_it->instruction()->seqNum,
                                    store_it->instruction()->effAddr,
                                    store_it->size(),
                                    (const uint8_t *)store_it->data(),
                                    alt->instruction()->seqNum,
                                    alt->instruction()->effAddr,
                                    alt->size(),
                                    (const uint8_t *)alt->data(),
                                    store_it->instruction()->sqIdx,
                                    store_it->instruction()->sqEntryGeneration,
                                    load_inst->lqIdx,
                                    load_inst->lqEntryGeneration,
                                    load_inst->executionAttemptId);
                            if (!substituted) {
                                substituted =
                                    cpu->lsqFwd->maybeSubstituteSource(
                                        load_inst->memData,
                                        (const uint8_t *)(store_it->data())
                                            + shift_amt,
                                        request->mainReq()->getSize(),
                                        (const uint8_t *)(alt->data()),
                                        alt->size(),
                                        request->mainReq()->getVaddr());
                            }
                        }
                    }
                    if (!substituted)
                        memcpy(load_inst->memData,
                            store_it->data() + shift_amt,
                            request->mainReq()->getSize());
                }

                // CHAOSLSQFwd: optionally corrupt the just-forwarded data,
                // modeling store-buffer forwarding-path corruption (the
                // reproduce-method2 v3 mechanism on core 179). Hot-path:
                // when no injector is attached (lsqFwd==nullptr) or its
                // probability is 0, corrupt() returns immediately.
                if (cpu->lsqFwd) {
                    cpu->lsqFwd->corrupt(load_inst->memData,
                                         request->mainReq()->getSize(),
                                         request->mainReq()->getVaddr());
                }
                if (cpu->chaosPropagation) {
                    cpu->chaosPropagation->noteForwarding(
                        0, load_inst->seqNum,
                        store_it->instruction()->seqNum,
                        request->mainReq()->getVaddr(),
                        request->mainReq()->getSize(),
                        (const uint8_t *)store_it->data(), store_it->size(),
                        load_inst->memData,
                        request->mainReq()->getSize(), false, false);
                }

                // LSU W2 F6 event source (09 §2.1 map): a store-to-load
                // forward just happened. Single-consumer notify; the F6
                // injector (if any) decides whether to fire at this event.
                chaosLsuF6Observe(ChaOSLsuEvent::SqForward);

                DPRINTF(LSQUnit, "Forwarding from store idx %i to load to "
                        "addr %#x\n", store_it._idx,
                        request->mainReq()->getVaddr());

                PacketPtr data_pkt = new Packet(request->mainReq(),
                        MemCmd::ReadReq);
                data_pkt->dataStatic(load_inst->memData);

                // hardware transactional memory
                // Store to load forwarding within a transaction
                // This should be okay because the store will be sent to
                // the memory subsystem and subsequently get added to the
                // write set of the transaction. The write set has a stronger
                // property than the read set, so the load doesn't necessarily
                // have to be there.
                assert(!request->mainReq()->isHTMCmd());
                if (load_inst->inHtmTransactionalState()) {
                    assert (!storeQueue[store_it._idx].completed());
                    assert (
                        storeQueue[store_it._idx].instruction()->
                          inHtmTransactionalState());
                    assert (
                        load_inst->getHtmTransactionUid() ==
                        storeQueue[store_it._idx].instruction()->
                          getHtmTransactionUid());
                    data_pkt->setHtmTransactional(
                        load_inst->getHtmTransactionUid());
                    DPRINTF(HtmCpu, "HTM LD (ST2LDF) "
                      "pc=0x%lx - vaddr=0x%lx - "
                      "paddr=0x%lx - htmUid=%u\n",
                      load_inst->pcState().instAddr(),
                      data_pkt->req->hasVaddr() ?
                        data_pkt->req->getVaddr() : 0lu,
                      data_pkt->getAddr(),
                      load_inst->getHtmTransactionUid());
                }

                if (request->isAnyOutstandingRequest()) {
                    assert(request->_numOutstandingPackets > 0);
                    // There are memory requests packets in flight already.
                    // This may happen if the store was not complete the
                    // first time this load got executed. Signal the senderSate
                    // that response packets should be discarded.
                    request->discard();
                    // Avoid checking snoops on this discarded request.
                    load_entry.setRequest(nullptr);
                }

                WritebackEvent *wb = new WritebackEvent(load_inst, data_pkt,
                        this);

                // We'll say this has a 1 cycle load-store forwarding latency
                // for now.
                // @todo: Need to make this a parameter.
                // §2.4 F6 phase_offset (Phase 4.7 — the REAL method3
                // forward-path phase proxy): the injector may delay this
                // forward's writeback by N CPU cycles (a forward-timing
                // race — the consumer's read window vs the writeback's
                // landing). Nullptr / no-fire / other modes = Cycles(0),
                // identical to the original curTick() schedule.
                Cycles fwd_delay(0);
                if (cpu->lsqFwd) {
                    fwd_delay = cpu->lsqFwd->maybeDelayForward(
                        request->mainReq()->getVaddr(),
                        request->mainReq()->getSize());
                }
                cpu->schedule(wb, curTick() +
                              fwd_delay * cpu->clockPeriod());

                // Don't need to do anything special for split loads.
                ++stats.forwLoads;

                return NoFault;
            } else if (
                    coverage == AddrRangeCoverage::PartialAddrRangeCoverage) {
                // If it's already been written back, then don't worry about
                // stalling on it.
                if (store_it->completed()) {
                    panic("Should not check one of these");
                    continue;
                }

                // Must stall load and force it to retry, so long as it's the
                // oldest load that needs to do so.
                if (!stalled ||
                    (stalled &&
                     load_inst->seqNum <
                     loadQueue[stallingLoadIdx].instruction()->seqNum)) {
                    stalled = true;
                    stallingStoreIsn = store_it->instruction()->seqNum;
                    stallingLoadIdx = load_idx;
                }

                // Tell IQ/mem dep unit that this instruction will need to be
                // rescheduled eventually
                ++load_inst->replayGeneration;
                if (cpu->chaosPropagation)
                    cpu->chaosPropagation->noteReplay(
                        load_inst.get(), "partial_forward_mismatch");
                // RP01 (LSU v3.2.12): the ordinal-selected eligible event
                // skips exactly this reschedule call. Everything else in
                // the branch is untouched: the stall record above, the
                // ++replayGeneration, clearIssued(), effAddrValid(false),
                // request->discard(), load_entry.setRequest(nullptr) and
                // the NoFault return below. Wake-up audit (task-14): no
                // other path re-issues the skipped load — the store-
                // completion replayMemInst only drains instsToReplay,
                // which this call alone feeds.
                if (!(cpu->lsqFwd &&
                      cpu->lsqFwd->maybeSkipPartialReplay(
                          load_inst->seqNum, load_inst->lqIdx,
                          load_inst->lqEntryGeneration,
                          store_it->instruction()->seqNum,
                          load_inst->replayGeneration,
                          load_inst->pcState().instAddr()))) {
                    iewStage->rescheduleMemInst(load_inst);
                }
                load_inst->clearIssued();
                load_inst->effAddrValid(false);
                ++stats.rescheduledLoads;

                // Do not generate a writeback event as this instruction is not
                // complete.
                DPRINTF(LSQUnit, "Load-store forwarding mis-match. "
                        "Store idx %i to load addr %#x\n",
                        store_it._idx, request->mainReq()->getVaddr());

                // Must discard the request.
                request->discard();
                load_entry.setRequest(nullptr);
                return NoFault;
            }
        }
    }

    // If there's no forwarding case, then go access memory
    DPRINTF(LSQUnit, "Doing memory access for inst [sn:%lli] PC %s\n",
            load_inst->seqNum, load_inst->pcState());

    // Allocate memory if this is the first time a load is issued.
    if (!load_inst->memData) {
        load_inst->memData = new uint8_t[request->mainReq()->getSize()];
    }


    // hardware transactional memory
    if (request->mainReq()->isHTMCmd()) {
        // this is a simple sanity check
        // the Ruby cache controller will set
        // memData to 0x0ul if successful.
        *load_inst->memData = (uint64_t) 0x1ull;
    }

    // For now, load throughput is constrained by the number of
    // load FUs only, and loads do not consume a cache port (only
    // stores do).
    // @todo We should account for cache port contention
    // and arbitrate between loads and stores.

    // if we the cache is not blocked, do cache access
    // if the request is not sent and cache is unblocked
    // then put the instruction into retry queue so we do not need
    // an exta cycle to re-issue and execute
    request->buildPackets();
    request->sendPacketToCache();
    if (!request->isSent()) {
        if (!lsq->cacheBlocked()) {
            iewStage->retryMemInst(load_inst);
       } else {
            iewStage->blockMemInst(load_inst);
       }
    }

    return NoFault;
}

Fault
LSQUnit::write(LSQRequest *request, uint8_t *data, ssize_t store_idx)
{
    assert(storeQueue[store_idx].valid());

    DPRINTF(LSQUnit, "Doing write to store idx %i, addr %#x | storeHead:%i "
            "[sn:%llu]\n",
            store_idx - 1, request->req()->getPaddr(), storeQueue.head() - 1,
            storeQueue[store_idx].instruction()->seqNum);

    storeQueue[store_idx].setRequest(request);
    unsigned size = request->_size;
    storeQueue[store_idx].size() = size;
    bool store_no_data =
        request->mainReq()->getFlags() & Request::STORE_NO_DATA;
    storeQueue[store_idx].isAllZeros() = store_no_data;
    assert(size <= SQEntry::DataSize || store_no_data);

    // copy data into the storeQueue only if the store request has valid data
    if (!(request->req()->getFlags() & Request::CACHE_BLOCK_ZERO) &&
        !request->req()->isCacheMaintenance() &&
        !request->req()->isAtomic())
        memcpy(storeQueue[store_idx].data(), data, size);

    // SQ01 (LSU v3.2.3): corrupt the SQ entry's byte0 after the copy, before
    // forwarding/writeback can consume it. Data-only: the entry, request and
    // all SQ state stay intact.
    if (cpu->lsqFwd && !(request->req()->getFlags() & Request::CACHE_BLOCK_ZERO)
            && !request->req()->isCacheMaintenance()
            && !request->req()->isAtomic()) {
        const DynInstPtr &store_inst = storeQueue[store_idx].instruction();
        if (store_inst) {
            cpu->lsqFwd->maybeCorruptStoreData(
                reinterpret_cast<uint8_t *>(storeQueue[store_idx].data()),
                size, request->mainReq()->getVaddr(), store_inst->seqNum,
                store_inst->sqIdx, store_inst->sqEntryGeneration);
        }
    }

    // This function only writes the data to the store queue, so no fault
    // can happen here.
    return NoFault;
}

InstSeqNum
LSQUnit::getLoadHeadSeqNum()
{
    if (loadQueue.front().valid())
        return loadQueue.front().instruction()->seqNum;
    else
        return 0;
}

// [LSU][STRICT-E2E] Read-only RP01 observability.  Scans the LQ for the
// dynamic instruction and reports its entry state.  Nothing is mutated and
// the entry is never moved/freed here.
bool
LSQUnit::chaosLoadState(InstSeqNum seq, bool &valid, bool &has_request,
                        bool &outstanding, bool &lq04_corrupt,
                        uint64_t &generation, unsigned &size, Addr &addr)
{
    for (int i = 0; i < loadQueue.size(); ++i) {
        LQEntry &e = loadQueue[i];
        if (!e.instruction() || e.instruction()->seqNum != seq)
            continue;
        valid = e.valid();
        has_request = e.hasRequest();
        outstanding = e.hasRequest() && e.request() &&
                      e.request()->isAnyOutstandingRequest();
        lq04_corrupt = e.lq04Corrupt();
        generation = e.instruction()->lqEntryGeneration;
        size = e.size();
        addr = e.instruction()->effAddr;
        return true;
    }
    return false;
}

InstSeqNum
LSQUnit::getStoreHeadSeqNum()
{
    if (storeQueue.front().valid())
        return storeQueue.front().instruction()->seqNum;
    else
        return 0;
}

} // namespace o3
} // namespace gem5
