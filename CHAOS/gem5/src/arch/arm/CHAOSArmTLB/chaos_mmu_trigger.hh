#ifndef __ARCH_ARM_CHAOS_MMU_TRIGGER_HH__
#define __ARCH_ARM_CHAOS_MMU_TRIGGER_HH__

// Keep the MMU branch's F5 outcome accounting separate from the
// LSU branch's ordinal trigger. Both use the common event registry.
#include "cpu/o3/chaos_lsu_trigger.hh"

namespace gem5
{

struct ChaosMmuTrigger
{
    ChaOSLsuTier tier;
    ChaOSLsuEvent f6_event = ChaOSLsuEvent::SqForward;
    uint64_t rng;
    uint64_t warmup_events = 0;   // eligible events skipped before arming
    uint64_t span_events   = 0;   // F0: uniform window size (0 = fire at warmup)

    // funnel (04 L0; activated lands in W3 — R2)
    uint64_t attempted = 0;
    uint64_t eligible  = 0;
    uint64_t injected  = 0;

    // [R6-F5-NOEFFECT] F5 永久卡死的 fire/outcome 分离计数。
    // F5 在 warm-up 后的每个 eligible event 上都会"发射"（fire），但只有真正
    // 改写注入状态的 fire 才算一次注入。`fires` 计发射机会，`no_effect` 计
    // 未写任何东西的发射，`outcomes_recorded` 让汇总能对"注入器漏报结果"
    // 发出响亮告警（必须 fires == injected + no_effect）。
    uint64_t fires = 0;
    uint64_t no_effect = 0;
    uint64_t outcomes_recorded = 0;
    // 该 tier 是否要求注入器逐次回报结果（仅 F5 路径置 true）
    bool require_outcome_accounting = false;

    // [LSU][OBS-3] eligible-event window diagnostics (B/E-class): tick of the
    // first / last eligible event — observation only, no semantic effect.
    uint64_t first_eligible_tick = 0;
    uint64_t last_eligible_tick  = 0;

  private:
    uint64_t next_fire = 0;       // eligible-count threshold (F1-F4)
    uint64_t burst_left = 0;      // F4: remaining burst shots (this shot incl.)
    uint64_t fired_at = 0;        // [R4-1-review-I2] F0: eligible count at fire
    bool spent  = false;          // F0/F6 fired once
    bool armed  = false;

    static constexpr uint64_t
    intervalEvents(ChaOSLsuTier t)
    {
        switch (t) {
          case ChaOSLsuTier::F1: return 1000000;
          case ChaOSLsuTier::F2: return  100000;
          case ChaOSLsuTier::F3: return   10000;
          case ChaOSLsuTier::F4: return  100000;   // burst trigger period
          default:               return       0;   // F0/F5/F6 not interval-based
        }
    }

    void
    scheduleNext(uint64_t from)
    {
        const uint64_t iv = intervalEvents(tier);
        rng = chaosSampleLCG(rng);
        next_fire = from + iv / 2 + rng % iv;      // mean ±50% (05 r3-r5)
    }

  public:
    ChaosMmuTrigger(ChaOSLsuTier t, uint64_t seed, uint64_t warmup,
                    uint64_t span, ChaOSLsuEvent ev = ChaOSLsuEvent::SqForward)
        : tier(t), f6_event(ev), rng(seed ? seed : 1),
          warmup_events(warmup), span_events(span)
    {
        // [R6-A-F5COUNT 2026-10-28] F5 separates the FIRE from the outcome:
        // onEligible() only ++fires, and the injector reports whether the
        // fault was actually written via noteOutcome(). Arm the exit-time
        // audit on every F5 trigger so an injector that forgets to report is
        // caught loudly instead of silently reading injected=0 (the
        // CHAOSAddrPath A03 defect this contract now pins down).
        require_outcome_accounting = (t == ChaOSLsuTier::F5);
    }

    // The injector calls this once per hook invocation (before any filter).
    void
    onAttempt()
    {
        ++attempted;
    }

    // The injector calls this when a candidate PASSED its eligibility filter
    // (target exists, window open, ...). Returns true => inject now.
    bool
    onEligible()
    {
        ++eligible;
        if (!first_eligible_tick) first_eligible_tick = curTick();
        last_eligible_tick = curTick();   // [LSU][OBS-3]
        switch (tier) {
          case ChaOSLsuTier::F5: {
              if (!armed && eligible > warmup_events) armed = true;
              if (!armed) return false;
              ++fires;        // 发射机会；是否写入了故障由注入器经
              return true;    // noteOutcome() 回报（见下）
          }
          case ChaOSLsuTier::F0: {
              if (spent) return false;
              if (!armed) {
                  armed = true;
                  const uint64_t span = span_events ? span_events : 1;
                  rng = chaosSampleLCG(rng);
                  next_fire = warmup_events + rng % span;
              }
              if (eligible >= next_fire) { spent = true; fired_at = eligible;
                                          ++injected; return true; }
              return false;
          }
          case ChaOSLsuTier::F1:
          case ChaOSLsuTier::F2:
          case ChaOSLsuTier::F3: {
              if (!armed) { armed = true; scheduleNext(warmup_events); }
              if (eligible < next_fire) return false;
              scheduleNext(next_fire);
              ++injected;
              return true;
          }
          case ChaOSLsuTier::F4: {
              if (burst_left) { --burst_left; ++injected; return true; }
              if (!armed) { armed = true; scheduleNext(warmup_events); }
              if (eligible < next_fire) return false;
              scheduleNext(next_fire);
              rng = chaosSampleLCG(rng);
              burst_left = 2 + rng % 3;   // 2-4 consecutive incl. this one
              --burst_left;               // this shot consumes one
              ++injected;
              return true;
          }
          case ChaOSLsuTier::F6:
              return false;               // F6 fires on the event, not here
        }
        return false;
    }

    // [R6-F5-NOEFFECT] 注入器对每一次从 onEligible()/onF6Event() 收到的
    // fire 回报"是否真的写入了故障"。`injected` 因此对**所有** tier 都保持
    // 头文件里声明的语义："fault written"。
    void
    noteOutcome(bool effective)
    {
        ++outcomes_recorded;
        if (effective) ++injected; else ++no_effect;
    }

    // The F6 event source calls this when the configured event occurs.
    // Returns true => inject at this event, once ever.
    // book_attempt — two caller shapes, [MDSPEC][R4-5.1-review-I1]:
    //   true (default): the W1 thunk sites (CHAOSAddrPath/CHAOSPrefetch
    //     f6Thunk) have no attempt stream at the event-notification site —
    //     there the event occurrence IS the attempt, so it is booked here
    //     (pinned by tests/chaos_lsu_trigger_test.cc "100 stream + 1
    //     event"). The same-invocation double-count is impossible there:
    //     onF6Event() runs in the thunk, not inside a hook call that
    //     already did onAttempt().
    //   false: a hook-based caller that ALREADY counted this invocation via
    //     onAttempt() (CHAOSCache mshr_merge: the merge hook itself is the
    //     attempt stream). Booking attempted again here would count the
    //     firing hook invocation twice.
    bool
    onF6Event(bool book_attempt = true)
    {
        if (tier != ChaOSLsuTier::F6 || spent) return false;
        spent = true;
        if (book_attempt) ++attempted;
        ++eligible; ++injected;
        if (!first_eligible_tick) first_eligible_tick = curTick();
        last_eligible_tick = curTick();   // [LSU][OBS-3]
        return true;
    }

    // End-of-run summary (the injector's exit callback prints this).
    void
    summary(const char *injector) const
    {
        // [R6-PHYSBIT] fires/no_effect are F5-only concepts; for every other
        // tier `injected` is still incremented at fire time, so printing
        // fires=0 would read as "0 fires but N injections". Print n/a instead.
        char fires_buf[24], noeff_buf[24];
        if (tier == ChaOSLsuTier::F5) {
            snprintf(fires_buf, sizeof fires_buf, "%lu", (unsigned long)fires);
            snprintf(noeff_buf, sizeof noeff_buf, "%lu", (unsigned long)no_effect);
        } else {
            snprintf(fires_buf, sizeof fires_buf, "n/a");
            snprintf(noeff_buf, sizeof noeff_buf, "n/a");
        }
        printf("CHAOS_LSU_TRIGGER: injector=%s tier=F%d attempted=%lu "
               "eligible=%lu injected=%lu first_eligible_tick=%lu "
               "last_eligible_tick=%lu fires=%s no_effect=%s "
               "(activated=W3-L0-layer)\n",
               injector, static_cast<int>(tier),
               (unsigned long)attempted, (unsigned long)eligible,
               (unsigned long)injected,
               (unsigned long)first_eligible_tick,
               (unsigned long)last_eligible_tick,
               fires_buf, noeff_buf);
        chaosLsuF6EventsReport();   // [LSU][OBS-1] event-supply observation

        // [MDSPEC][R4-1-review-I2] LOUD F0 span diagnostics — the two
        // silent failure modes of a static span vs. the workload's real
        // eligible stream (the S01 root cause class). Printed right after
        // the summary line so it lands in the same stdout log the campaign
        // captures; NEVER buried:
        //   SPAN_UNREACHABLE — the hook fired (attempted>0) but the F0 draw
        //     landed beyond the observed eligible stream → injected=0
        //     (span larger than the stream, or the stream truncated).
        //   EARLY_BIAS — an injection happened AND the observed eligible
        //     stream ran past the draw window [warmup, warmup+span). Two
        //     readings, honestly both named: (a) span UNDER-COVERS the
        //     golden (uninjected) eligible stream — golden events beyond
        //     the window were unreachable, the "fires, looks healthy" bias
        //     mode; (b) span == the measured golden size and the injected
        //     FAULT ITSELF extended the stream (post-injection events) —
        //     not a sampling bias. fired_at (= eligible count at fire,
        //     always ≤ warmup+span-1) + the uninjected golden measurement
        //     adjudicate: excess events all post-date fired_at.
        if (tier == ChaOSLsuTier::F0) {
            const uint64_t eff_span = span_events ? span_events : 1;
            const uint64_t draw_end = warmup_events + eff_span;
            if (attempted > 0 && injected == 0)
                printf("CHAOS_LSU_TRIGGER_ALARM: injector=%s "
                       "mode=SPAN_UNREACHABLE attempted=%lu eligible=%lu "
                       "injected=%lu draw_next_fire=%lu span=%lu warmup=%lu "
                       "(F0 draw never landed inside the observed eligible "
                       "stream; no injection though the hook fired)\n",
                       injector, (unsigned long)attempted,
                       (unsigned long)eligible, (unsigned long)injected,
                       (unsigned long)next_fire,
                       (unsigned long)span_events,
                       (unsigned long)warmup_events);
            else if (injected > 0 && eligible >= draw_end)
                printf("CHAOS_LSU_TRIGGER_ALARM: injector=%s mode=EARLY_BIAS "
                       "attempted=%lu eligible=%lu injected=%lu fired_at=%lu "
                       "span=%lu warmup=%lu (observed eligible ran past the "
                       "F0 draw window [%lu,%lu): span under-covers the "
                       "golden stream = silent early bias, OR span == "
                       "measured golden and the fault extended the stream "
                       "past fired_at — adjudicate vs the uninjected golden "
                       "measurement)\n",
                       injector, (unsigned long)attempted,
                       (unsigned long)eligible, (unsigned long)injected,
                       (unsigned long)fired_at,
                       (unsigned long)span_events,
                       (unsigned long)warmup_events,
                       (unsigned long)warmup_events,
                       (unsigned long)(draw_end - 1));
        }

        // [R6-F5-NOEFFECT] F5 的发射必须 100% 被回报；漏一条即会让汇总与
        // stats / 注入日志三方对不上。响亮点名，绝不静默。
        if (require_outcome_accounting && tier == ChaOSLsuTier::F5
                && outcomes_recorded != fires)
            printf("CHAOS_LSU_TRIGGER_ALARM: injector=%s "
                   "mode=F5_UNREPORTED_OUTCOME fires=%lu "
                   "outcomes_recorded=%lu injected=%lu no_effect=%lu "
                   "(injector did not report every F5 fire's outcome; the "
                   "fire accounting is incomplete)\n",
                   injector, (unsigned long)fires,
                   (unsigned long)outcomes_recorded,
                   (unsigned long)injected, (unsigned long)no_effect);
    }
};

} // namespace gem5

#endif
