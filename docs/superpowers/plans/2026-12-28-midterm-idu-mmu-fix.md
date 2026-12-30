# midterm-check IDU/MMU P2 fixes

## Goal
Fix IDU M001 representative evidence (select a committed dynamic decode instance) and MMU M08 summary semantics (distinguish state vs result consumption and masked retry), then regress all 13 units with one rebuilt ARM gem5.opt. No push.

## Tasks
- [x] IDU: calibrate inject ordinal from control trace; keep ordinal=1 masked evidence; strengthen smoke checks.
- [x] MMU: track corrupted request result by fault_id/translation_id/request_id/PA/parent chain; add result_consumed/architectural_commit/consumer counts; classify clean retry as masked.
- [x] MMU tests: baseline, control, M08 ordinal1 masked-by-retry, M08 ordinal2 consumed.
- [x] Rebuild ARM gem5.opt (must include both changes).
- [x] Full 28-run regression + verify raw events, one injection, no cross-unit interference.
- [x] Produce deliverables, patch, SHA256SUMS, review guide.
