ADVISOR GATE REVIEW — G4 (P4 real CDC/Flink candidate path) — READY_FOR_OWNER_SIGNOFF

Reviewed: branch `p4/wave-06-p4.1-p4.4` @ `46c93ff` (recovery code `7dba908`; Java/JAR from FIX1) vs main @ `4f5b8a8`.
Advisor, 2026-12-04. Never signed by the advisor; `docs/gates/G4/G4_GATE_RECEIPT.md` status untouched (IN_PROGRESS,
owner block blank, release boxes unchecked).

## Subphase reviews
| Subphase | Review | Receipt |
|---|---|---|
| P4.1 | APPROVE (`WAVE-06_REVIEW.md`, FIX3 section) | `docs/gates/G4/P4.1_receipt.md` |
| P4.2 | APPROVE | `docs/gates/G4/P4.2_receipt.md` |
| P4.3 | APPROVE (FIX1 re-review) | `docs/gates/G4/P4.3_receipt.md` |
| P4.4 | APPROVE (FIX1 re-review) | `docs/gates/G4/P4.4_receipt.md` |
Fix rounds (all executed, failing-first): `WAVE-06_FIX1_F1..F4_receipt.md`, `WAVE-06_FIX2_receipt.md`,
`WAVE-06_FIX3_receipt.md`. Independent co-advisor reviews (Sol xhigh, fresh, read-only):
`D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-06_COADVISOR_REVIEW.md`, `WAVE-06_FIX1_COADVISOR_REVIEW.md`,
`WAVE-06_FIX2_COADVISOR_REVIEW.md`, `WAVE-06_FIX3_COADVISOR_REVIEW.md` (final: 0 BLOCKER / 0 MAJOR / 0 MINOR).

## Release-gate checklist (P4 card) with evidence
- All subphases reviewed with real source/artifact-bound evidence: final JAR
  `d2e05ee64e88af731d9585824a296fb7945fe10d634a71e3ba5b3b8f1c9e7d88` (Java/POM tree `5105481e…`), descriptor
  `2297a1fb…`, manifest `ade633ed…`, bundle `b3cf91bb…`; real PG 18.7 -> Debezium 3.7.1 -> Kafka 4.3.2 -> Flink 2.2.1
  -> isolated JDBC; T01, T03 (TaskManager SIGKILL after E beyond C0), T04 both orders, T10 x3 and both terminal-crash
  boundaries all EQUAL on the final JAR (`.meterproof/wave06/fix1-final-jar/`). Latest clean-stack regression at
  FIX3: 127 integration (0 skipped), 1 P2 E2E, 237 offline (`.meterproof/wave06/fix3-regression/commands.json`).
  Advisor re-ran offline + CI-equivalent static set at `46c93ff`: all exit 0.
- Negative/failure paths: R1 slot loss refused on the public setup/deploy path, retired cut/descriptor refused
  including lost/empty/other-path ledgers; R2 repeated/conflicting terminal receipt and completion file; R3 causal
  idempotency-disabled control passes without crash and fails with the crash (old corruption mutant excluded); R4
  tenant/vector mismatches block before comparison. Each has failing-before evidence and a causal mutant.
- Independence and frozen scope: Java candidate path shares no reducer with SQL/dbt or the oracle; migrations
  0001-0008, `core/`, `independent_oracle/`, v1 contracts unchanged vs main; new migrations 0009 (P4.1) and 0010
  (terminal identity) only. replay_manifest.v1 and the P2 bundle unchanged.
- Security, cost, scope: USD 0; no host JDK, provider/key/cloud call, push or merge; pinned gitleaks history/tree 0
  with synthetic negative 1; claims audit 0 with negative 1; project-only teardown, dataforge-postgres untouched.
  Human review: the owner's signoff below.

## Known limits the owner signs with
- Finite SYNTHETIC local lab only; EQUAL is independent-computation agreement on the declared cut, not provider or
  global completeness. At-least-once transport with idempotent effects; no end-to-end exactly-once claim.
- Unbounded state TTL and cross-version checkpoint recovery are unproven; final JAR archive bytes are not
  reproducible (entry payloads are). The cut-retirement ledger is a local single-writer control: deliberate owner
  replacement of control state and distributed fencing are out of scope; the ledger must be retained with evidence.
- Remote GitHub CI has not run on this branch (local CI-equivalent only); it runs on push.
- MINOR carry-overs to P5 (no G4 impact): `p4_cdc.py` 923 lines; 5 long Java lines; space-stripped prose in parts of
  the packet/receipts; packet crosswalk shows historical T04 counts beside the final ones (final governs); plus the
  two G3 MINOR follow-ups already carried.
- Executors: WAVE-06 and FIX1/FIX2 by GPT-6.1 Sol medium; FIX3 by GPT-6.1 Sol xhigh as hard-bug fixer after two
  executor attempts on R1; every round reviewed by a separate fresh Sol xhigh session and by the advisor.

## Only the owner can
1. Sign G4 (PASS / CONDITIONAL / NO-GO) in `docs/gates/G4/G4_GATE_RECEIPT.md` "Owner decision".
2. Authorize merging `p4/wave-06-p4.1-p4.4` into main and pushing (this also triggers remote CI).
3. Authorize the next wave (P5 needs G4 signed).

Verdict: READY_FOR_OWNER_SIGNOFF.
