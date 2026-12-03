WORK ORDER — WAVE-06 FIX2 (residual R1: fresh CDC recovery must retire the old cut/descriptor)

Base: branch `p4/wave-06-p4.1-p4.4` @ `609991a`. Same branch, local commits only. Parent orders
`WAVE-06_P4.1-P4.4_CODEX.md` and `WAVE-06_FIX1_CODEX.md` (ALLOWED WRITES, FROZEN, STOP IF, GIT AND COST) still apply.
Review source: `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-06_FIX1_COADVISOR_REVIEW.md` and the
"Re-review of FIX1" section of `docs/ops/reviews/WAVE-06_REVIEW.md`. F2, F3, F4 and the final-JAR evidence are
ACCEPTED: do not touch Java, the JAR, F2/F3/F4 code or their evidence.

Problem: `tools/meterproof/p4_cdc.py:169-203` `initialize_fresh_cdc_cut` accepts any non-blank `new_cut_id` (even an
existing descriptor SHA), records no retirement and returns the literal `old_cut_invalidated=True`; neither the resume
guard nor the handshake preflight (`p4_handshake.py`) consumes it, so an old descriptor still preflights EQUAL.

G1 — make invalidation real and enforced, smallest durable design:
- Fresh recovery takes the identity being retired (old cut id and old descriptor SHA-256, or what the descriptor
  already binds) and records a durable retirement plus a new recovery generation (e.g. a small table in a NEW
  migration `0011`; 0001-0010 stay frozen). It refuses when `new_cut_id` equals a retired/old identity.
- The live resume path (setup/deploy guard) and the comparison preflight reject any descriptor/cut that is retired
  for that connector namespace: BLOCKED / NOT_COMPARABLE (typed error), never EQUAL/DIFFERENT. A newly sealed
  descriptor for the new generation is accepted.
- `old_cut_invalidated` is derived from the recorded retirement, not a constant. Historical artifacts are preserved.
- Acceptance, failing-first: a test through the SAME public entry points seals an old descriptor, performs explicit
  fresh recovery, is refused when reusing the old binding, and is accepted with a newly sealed one; it fails on
  `609991a` (reproduce first) and fails again if the retirement check is removed. Update the scratch drill to prove
  rejection of the old descriptor instead of asserting the constant. Two evidence-based attempts, then STOP.

Then: P4.1 live CDC suite; re-evaluate the nine saved final-JAR scenarios through the updated preflight (all must
stay EQUAL, none retired); full integration + P2 E2E + offline; CI-scoped ruff/format/mypy, overlay, ADR, hygiene;
gitleaks dir+git; claims audit. Evidence under `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave06\fix2-*`. Repo-map
refresh `--stage` before the code commit; explicit paths only. Update the P4.1 receipt, G4_READINESS_SELF_CHECK and
the unsigned G4 packet (status IN_PROGRESS, owner blank), append "## WAVE-06 FIX2" to WAVE-06_EXECUTION_REPORT.md
with failing-before | commit | passing-after | evidence and set Result READY_FOR_REVIEW. Write report prose with
normal spacing. First commit this order and the review section as-is (`docs(advisor): WAVE-06 FIX1 re-review and
FIX2 order`). Teardown project resources only; dataforge-postgres untouched.

Limits: USD 0, local Docker, memory budget per parent order, no host JDK, no Maven unless a Java change is proven
necessary (then STOP and ask), no push/merge/gate signoff, no provider/key/cloud calls, never read openrouter.env
or any key file. Do not end your turn after a checkpoint. Never block on your self-reported model name.
