# G1 gate receipt — owner CONDITIONAL_GO recorded

| Field | Value |
|---|---|
| Gate | G1 — P1 real-provider technical spike |
| Status | **CONDITIONAL_GO** |
| Evidence base | P1.1–P1.4 receipts: `docs/gates/G1/P1.1_receipt.md` through `docs/gates/G1/P1.4_receipt.md`; executor readiness check: `docs/gates/G1/G1_READINESS_SELF_CHECK.md`; decision evidence: `docs/gates/G1/SPIKE_DECISION.md`. |
| Branch / head | `p1/wave-03-p1.1-g1`; P1.4 close commit `78c5fcd`; unsigned B1 packet commit `d5522fd`; B1 self-check commit `29ed43d`. |
| Cost / request use | USD 0 provider-stated generation metadata observed for nine linked generations; account-level usage delta zero only for sessions with readings. Request use 47/150. The two early 401 sessions have unknown usage deltas. |
| Origin / scope | Bounded SANDBOX provider observations and fixtures; F3 is SYNTHETIC. No account-wide provider coverage or real-invoice agreement claim. |
| G2 | UNSIGNED. |

## Gate evidence

| P1 evidence | Result | Source |
|---|---|---|
| P1.1 app instrumentation and L1–L4 | Checkpoint passed — advisor APPROVE (WAVE-03_REVIEW); 9 successful generation IDs linked to logical and attempt IDs; 3 L3 outcomes remain unknown. | `docs/gates/G1/P1.1_receipt.md` |
| P1.2 generation metadata and unknown register | Checkpoint passed — advisor APPROVE (WAVE-03_REVIEW); 9 metadata records with provider-stated total_cost 0; L5 unresolved after four 404s. | `docs/gates/G1/P1.2_receipt.md` |
| P1.3 frozen fixtures and hand-derived expected outputs | Checkpoint passed — advisor APPROVE (WAVE-03_REVIEW); F1-S/F2-S plus unchanged SYNTHETIC F3. | `docs/gates/G1/P1.3_receipt.md` |
| P1.4 independent SQL/Python replay | Checkpoint passed — advisor APPROVE (WAVE-03_REVIEW); five candidate rows EQUAL; M1–M5 outcomes recorded. | `docs/gates/G1/P1.4_receipt.md` and `tests/fixtures/p1_sandbox/spike_reports/` |

## Limitations and open items

- No non-zero provider cost evidence; free-tier-only observations do not establish paid cost behavior.
- Three P1.1 L3 timeout attempts remain UNKNOWN_PROVIDER_OUTCOME; L5 has no provider receipt.
- F3 remains SYNTHETIC and does not establish real invoice agreement.
- P1.4 equivalence is bounded to single-tenant fixtures; cross-tenant/source identifier collisions were not exercised.
- The first two 401 sessions have no before/after usage readings. A1-5(e) remains unevidenced; missing values are not zero.
- Owner CONDITIONAL_GO is recorded below. **History note (DEC-0019, owner, 2026-12-02):** The G1 condition "non-zero provider cost evidence (paid run or owner export)" now applies before G3 signoff instead of before P3. The condition remains OPEN in the G3 packet; this wave makes no provider calls.

## Wave hygiene and claims audit

- Installed repository hygiene checker after B1 docs were staged: exit 0; 431 tracked files, no forbidden files, no session-scoped ops files, and zero filesystem artifacts.
- Runner-authorized repo-hygiene reviewer: PASS; its pre-staging checker found 428 tracked files and zero filesystem artifacts. It found no credentials, auth headers, emails, prompt/completion text, or unsanitized provider payload. `infra/compose/.env.example` is the only `.env.*` path; it is the exact RISK-0012 placeholder exception and contains placeholders. The pack-source checker lacks that exception; the installed checker passed.
- Reviewer read list: root `AGENTS.md`, pack `ai-agent-workspace-pack/AGENTS.md`, `ai-agent-workspace-pack/repo-hygiene-team/SKILL.md`, `GIT_SAFETY_RULES.md`, `PUBLIC_REPO_HYGIENE_CHECKLIST.md`, WAVE-03 order/amendment, `.gitignore`, both hygiene-checker copies, the four G1 packet/receipt files, sanitized fixture/report files, and `infra/compose/.env.example`.
- Gitleaks full-history scan: exit 0; 48 commits and approximately 2.46 MB scanned, no leaks. Working-tree scan: exit 0; approximately 2.52 MB scanned, no leaks. The image digest is pinned in `docs/architecture/TOOLCHAIN_PINS.md`.
- WAVE-01 §2.7 claims audit over all changed wave paths since 26bb764 plus the B1 packet: exit 0 with 28 matches classified below. A temporary external negative control matched and was removed; no control file remains. The three new G1 packet files did not match the audit pattern.

| Paths / lines | Classification | Action |
|---|---|---|
| `docs/milestones/core/P0.md:35`, `P1.md:40`, `P2.md:35`, `docs/ops/prompts/WAVE-03-04_RUN_TO_G2_CODEX.md:67` | Milestone and executor acceptance requirements. | Requirement text, not observed product outcomes. |
| ADR-002 lines 22,33; ADR-004 line 40; ADR-005 line 38; ADR-006 line 40; FIELD_ORIGIN_MAP line 12; G0_GATE_REVIEW line 49 | Architecture caveats and source-boundary statements. | Design context; not runtime evidence. |
| P1.1 receipt lines 122,164,169–171 | P1.1 evidence limits and prior audit notes. | Qualified/historical. |
| P1.2 receipt lines 118,122,126,128,130,132 | P1.2 observed-ID scope and prior audit/negative-control notes. | Qualified/historical. |
| P1.3 receipt line 110; P1.3 F1-S fixture line 44 | Captured-ID and fixture-scope notes. | Scope-bound evidence. |
| IMPLEMENTATION_LOG.md lines 710,716,791,929 | Historical P0.3 design and audit-process notes. | Pre-existing history; not P1 product outcomes. |

2026-12-02 FIX2 record reconciliation: final B1 counts are 431 tracked files / 48 commits; earlier 428 / 47 readings and their repeated section were superseded.

## Owner block — CONDITIONAL_GO recorded from owner reply

| Field | Owner entry |
|---|---|
| Name | Dat |
| Date | 2026-11-22 |
| Decision | CONDITIONAL_GO |
| Conditions (verbatim) | non-zero provider cost evidence (paid run or owner export) before P3; conditions do not block P2 |
| Recorded by | recorded by the executor from the owner's chat reply |
| Signature |  |

The CONDITIONAL_GO above is the owner decision recorded by the executor; no PASS is inferred. P1.5 decision evidence is recorded; the final G1 PASS release checkbox remains unchecked pending advisor review and owner signoff. G2 remains unsigned.

## G1 condition evidence (G1C)

2026-12-02: [G1C receipt](G1C_receipt.md) records an authentication preflight STOP
(GET account usage returned HTTP 401). No chat requests were dispatched;
non-zero provider cost evidence remains unavailable. G1 status is unchanged.


## G1 condition evidence (G1C)

See [G1C receipt](G1C_receipt.md), 2026-12-02 resume. Authentication succeeded;
the conservative six-request estimate exceeded USD 0.02 and stopped dispatch.
No non-zero provider cost evidence; condition remains open. Owner status unchanged.


## G1 condition evidence (G1C) - clarified pass

2026-12-02: [G1C receipt](G1C_receipt.md) records condition evidence recorded: three paid generations, provider total USD 0.00000099, final account delta equal. Free control metadata resolved at zero; two controls returned 429. Owner status/signoff unchanged.

## Owner decision — G1 condition CLOSED (2026-12-02)

| Field | Value |
|---|---|
| Condition | "non-zero provider cost evidence (paid run or owner export)" — moved to before G3 signoff by DEC-0019 |
| Decision | **CLOSED** by the owner (Dat), 2026-12-02 |
| Evidence | [G1C receipt](G1C_receipt.md); advisor review `docs/ops/reviews/G1C_REVIEW.md` (APPROVE) |
| Basis | Three paid SANDBOX generations (`mistralai/mistral-nemo`), provider-stated USD 3.3e-7 each, total USD 0.00000099 = final account usage delta; one free control at USD 0; spend within the owner's USD 0.10 cap |
| Scope limits | SANDBOX, synthetic prompt, spike-runner linkage only (not Core-ingested receipts); no account-wide coverage claim |

Recorded by the advisor at the owner's explicit instruction (reply to the closure question: proceed in the optimal
way). The G1 Status row stays **CONDITIONAL_GO** as originally signed; its only condition is now closed, so it no
longer blocks G3 signoff. A change of the Status value itself remains the owner's.
