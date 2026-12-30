# midterm-check evidence validation hardening

## Goal
Close the three Codex-reported evidence-validation loopholes (IDU consumer_retire,
MMU propagation chain, MMU control trace) by hardening `CHAOS/gem5/midterm/smoke.py`,
adding `midterm/test_evidence_validation.py`, and re-running positive + negative
checks plus the 30-run regression. Python/validation only; no C++ changes.

## Tasks
- [x] Harden `smoke.py`: shared safe readers, config/role checks, injection
      counting per unit, strict IDU M001 chain (eligible -> inject -> inst_built
      -> qualified -> rename -> retire -> consumer_rename -> consumer_retire,
      semantic ADD->SUB and value relation, masked ordinal=1 logic),
      strict MMU M08 chain and clean-retry masked logic, baseline/control/inject/
      masked evidence requirements, PASS/FAIL/INCOMPLETE diagnostics.
- [x] Add `test_evidence_validation.py`: 40+ single-condition negative tests on
      independent derived copies, positive tests, structured CSV, nonzero exit.
- [x] Run negative + positive suites; fix until all pass.
- [x] Offline revalidation of `regression/full-1/` and 30-run real regression
      in `regression/validation-hardening-<timestamp>/`.
- [x] Deliverables in `deliverables_validation_hardening/`, SHA256SUMS, commit.
