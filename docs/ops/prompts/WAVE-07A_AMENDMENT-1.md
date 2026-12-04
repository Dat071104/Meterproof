# WAVE-07A Amendment 1 — D3/D10 import boundary (advisor, 2026-12-04)

Answers the executor STOP at `c27a78c` (wave07/phase0-d3-boundary-stop.json).

D3/D10 "Core never imports tools/ or independent_oracle" applies to NEW P5 code only: the new modules under
core/comparator/ and the new P5 finalization entry point in core/publication/verification.py (and anything they
import transitively that is new in WAVE-07A). The existing imports in core/replay/isolated.py:25-26 and
core/replay/seal_snapshot.py:15 (tools.meterproof.export_candidate / freeze_manifest) are grandfathered: core/replay
stays FROZEN and is not refactored in this wave. Record the grandfathered imports as a known boundary debt (RISK
entry; candidate for a separate reviewed refactor). Add one offline test that fails if a new P5 module under
core/comparator/ or the P5 publication entry point imports tools.* or independent_oracle.*.

Everything else in WAVE-07A is unchanged. Commit this file unchanged with the next records/code commit; continue
Phase 1 from RESUME_POINT (no Phase 0 repeat).
