# G1 gate receipt — unsigned draft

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
| P1.1 app instrumentation and L1–L4 | Checkpoint PASS; 9 successful generation IDs linked to logical and attempt IDs; 3 L3 outcomes remain unknown. | `docs/gates/G1/P1.1_receipt.md` |
| P1.2 generation metadata and unknown register | Checkpoint PASS; 9 metadata records with provider-stated total_cost 0; L5 unresolved after four 404s. | `docs/gates/G1/P1.2_receipt.md` |
| P1.3 frozen fixtures and hand-derived expected outputs | Checkpoint PASS; F1-S/F2-S plus unchanged SYNTHETIC F3. | `docs/gates/G1/P1.3_receipt.md` |
| P1.4 independent SQL/Python replay | Checkpoint PASS; five candidate rows EQUAL; M1–M5 outcomes recorded. | `docs/gates/G1/P1.4_receipt.md` and `tests/fixtures/p1_sandbox/spike_reports/` |

## Limitations and open items

- No non-zero provider cost evidence; free-tier-only observations do not establish paid cost behavior.
- Three P1.1 L3 timeout attempts remain UNKNOWN_PROVIDER_OUTCOME; L5 has no provider receipt.
- F3 remains SYNTHETIC and does not establish real invoice agreement.
- P1.4 equivalence is bounded to single-tenant fixtures; cross-tenant/source identifier collisions were not exercised.
- The first two 401 sessions have no before/after usage readings. A1-5(e) remains unevidenced; missing values are not zero.
- Advisor gate review and owner decision are pending.

## Wave hygiene and claims audit

- Root installed hygiene checker: exit 0; 428 tracked files, no forbidden files, no session-scoped ops files, and zero filesystem artifacts.
- Runner-authorized repo-hygiene reviewer: PASS; its pre-staging installed-checker run found 428 tracked files and zero filesystem artifacts. The reviewer read `ai-agent-workspace-pack/repo-hygiene-team/SKILL.md` first and found no credential, auth-header, email, prompt/completion, or unsanitized provider data in tracked files. `infra/compose/.env.example` is the only `.env.*` path and is the exact RISK-0012 placeholder exception; its contents are placeholders. The reviewer used the installed checker with the external Python 3.13.2 interpreter after a `uv` launch was blocked by its cache path. No Git repair or file change was attempted by the reviewer.
- Pinned Gitleaks full-history scan: exit 0; 47 commits scanned, no leaks. Pinned working-tree scan: exit 0; approximately 2.51 MB scanned, no leaks. Image digest is pinned in `docs/architecture/TOOLCHAIN_PINS.md`.
- Whole-wave WAVE-01 §2.7 claims audit: exit 0, 28 matching lines classified below. A temporary external negative control matched; it was removed and `Test-Path` returned false.

| Changed path / lines | Classification | Result |
|---|---|---|
| `docs/milestones/core/P0.md:35`, `P1.md:40`, `P2.md:35`, runner `WAVE-03-04_RUN_TO_G2_CODEX.md:67` | Release requirements and executor review rule. | Requirements, not observed product outcomes. |
| `docs/adr/ADR_002_SOURCE_MANIFEST.md:22,33`, `ADR_004_TWO_DEPLOYMENT_PROFILES.md:40`, `ADR_005_OUTBOX_CDC_AND_TRANSPORT_IDENTITY.md:38`, `ADR_006_TOOLCHAIN_AND_VERSION_PINS.md:40`, `docs/contracts/FIELD_ORIGIN_MAP.md:12`, `docs/ops/reviews/G0_GATE_REVIEW.md:49` | Design caveats and explicit boundaries on what local/source evidence can establish. | Qualified design language. |
| `docs/gates/G1/P1.1_receipt.md:122,164,169–171` | P1.1 scoped limitations, historical audit entries, and audit-process text. | Explicitly bounded; no unsupported outcome claim. |
| `docs/gates/G1/P1.2_receipt.md:118,122,126,128,130,132` | P1.2 observed-ID scope, limitations, and audit-process text. | Explicitly bounded; no account-level cost inference. |
| `docs/gates/G1/P1.3_receipt.md:110` | P1.3 captured-ID limitation and synthetic invoice scope. | Historical/qualified evidence boundary. |
| `tests/fixtures/p1_sandbox/P1.3_F1-S.json:44` | Fixture note limits coverage to linked IDs in that fixture. | Scope-bound fixture metadata. |
| `ai-agent-workspace-pack/_agent_ops/IMPLEMENTATION_LOG.md:710,716,791,929` | Historical P0.3 design and audit-process notes. | Pre-existing history; not P1 behavior. |

No owner decision, recommendation, or gate PASS is present. The owner block below remains blank.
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
## Wave hygiene and claims audit

- Root installed hygiene checker: exit 0; 428 tracked files checked at the P1.4 close, no forbidden files, no session-scoped ops files, and zero filesystem artifacts. The B1 packet was also reviewed by the runner-authorized repo-hygiene reviewer, PASS.
- The hygiene reviewer first read `ai-agent-workspace-pack/repo-hygiene-team/SKILL.md`. Content scan found no credentials, auth headers, emails, prompts/completions, or unsanitized provider payloads in the reviewed packet/fixtures. `infra/compose/.env.example` is the only `.env.*` path; it is the exact RISK-0012 placeholder exception and contains placeholders. The pack-source checker lacks this exception; the installed checker with the exact-path exception passed. The reviewer used the existing external Python 3.13.2 interpreter after its `uv` launch was blocked by the sandboxed cache path.
- Pinned Gitleaks full-history scan: exit 0; 47 commits scanned, no leaks. Pinned working-tree scan: exit 0; approximately 2.51 MB scanned, no leaks. Image digest is recorded in `docs/architecture/TOOLCHAIN_PINS.md`.
- Whole-wave WAVE-01 §2.7 claims audit over all changed paths since base `26bb764` plus the B1 packet: exit 0 with 28 matching lines classified below. A temporary external negative control matched and was removed; no control file remains.

| Paths / lines | Classification | Action |
|---|---|---|
| `docs/milestones/core/P0.md:35`, `P1.md:40`, `P2.md:35`, `docs/ops/prompts/WAVE-03-04_RUN_TO_G2_CODEX.md:67` | Milestone and executor acceptance requirements. | Requirement text, not observed product outcomes. |
| ADR-002 lines 22,33; ADR-004 line 40; ADR-005 line 38; ADR-006 line 40; FIELD_ORIGIN_MAP line 12; G0_GATE_REVIEW line 49 | Architecture caveats and source-boundary statements. | Design context; not runtime evidence. |
| P1.1 receipt lines 122,164,169–171 | P1.1 evidence limits and prior audit notes. | Qualified/historical. |
| P1.2 receipt lines 118,122,126,128,130,132 | P1.2 observed-ID scope and prior audit/negative-control notes. | Qualified/historical. |
| P1.3 receipt line 110; P1.3 F1-S fixture line 44 | Captured-ID and fixture-scope notes. | Scope-bound evidence. |
| IMPLEMENTATION_LOG.md lines 710,716,791,929 | Historical P0.3 design and audit-process notes. | Pre-existing history; not P1 product outcomes. |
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
