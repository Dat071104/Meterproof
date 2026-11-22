# G1 readiness self-check — executor evidence summary

| Field | Value |
|---|---|
| Date | 2026-11-22 |
| Branch / source | `p1/wave-03-p1.1-g1`; P1.4 close commit `78c5fcd`; B1 packet commit `d5522fd`; B1 self-check commit `29ed43d`; G0 base `main` at `26bb764`. |
| Status | Executor evidence summary only. No recommendation and no G1 decision are made here. G1 remains unsigned. |
| Request use | 47 / 150; 103 remaining. No provider request in P1.3 or P1.4. |

## P1 subphase evidence and self-review

| Subphase | Receipt | Self-review summary | Verification rounds |
|---|---|---|---|
| P1.1 | `docs/gates/G1/P1.1_receipt.md` | S1–S8 in receipt; generation ID source and logical/attempt links recorded; three timeouts remain UNKNOWN_PROVIDER_OUTCOME; full P1.1 tester PASS, 41 tests. | Four P1.1 live-checkpoint rounds; A1-1 baseline/post-fix evidence is also in the receipt. |
| P1.2 | `docs/gates/G1/P1.2_receipt.md` | S1–S8 in receipt; 9/9 metadata records contain provider-stated zero cost; three L3 timeouts and L5 remain unresolved; tester PASS, 65 tests. | One formal verification round. |
| P1.3 | `docs/gates/G1/P1.3_receipt.md` | S1–S8 in receipt; F1-S/F2-S and unchanged SYNTHETIC F3 truth tables pinned; tester PASS, 72 tests. | One verification round. |
| P1.4 | `docs/gates/G1/P1.4_receipt.md` | S1–S8 in receipt; SQL/Oracle replay, reports/digests, M1–M5, scope limitations recorded; tester PASS. Root suite 91 tests; tester offline suite 88 tests. | Two root verification rounds plus independent tester checkpoint. |

## Acceptance boxes: evidence path by box

| Subphase | Acceptance box | Evidence path(s) |
|---|---|---|
| P1.1 | Build / inspect | `services/spike_app/`, `tests/integration/test_spike_app.py`, `docs/gates/G1/P1.1_receipt.md` |
| P1.1 | Artifacts | `tests/fixtures/p1_sandbox/p1.1_app_observations.json`, `docs/contracts/FIELD_ORIGIN_MAP.md`, `docs/architecture/PROVIDER_KEY_POLICY.md` |
| P1.1 | Verification | `docs/gates/G1/P1.1_receipt.md` key readings/L1–L4 results; `tests/integration/test_spike_app.py` intent, ack, and timeout controls |
| P1.1 | Evidence receipt | `docs/gates/G1/P1.1_receipt.md` |
| P1.2 | Build / inspect | `services/spike_app/provider_evidence.py`, `docs/gates/G1/P1.2_receipt.md`, `tests/fixtures/p1_sandbox/provider_evidence_snapshot.json` |
| P1.2 | Artifacts | `tests/fixtures/p1_sandbox/provider_evidence_snapshot.json`, `coverage_manifest.json`, `unknown_register.json`, `MANIFEST.sha256` |
| P1.2 | Verification | `tests/unit/test_provider_evidence.py`, `tests/unit/test_p1_2_sanitized_artifacts.py`, `docs/gates/G1/P1.2_receipt.md` |
| P1.2 | Evidence receipt | `docs/gates/G1/P1.2_receipt.md` |
| P1.3 | Build / inspect | F1-S/F2-S fixtures and unchanged P0.2 F3 input listed in `tests/fixtures/p1_sandbox/p1.3_manifest.json` |
| P1.3 | Artifacts | `tests/fixtures/p1_sandbox/p1.3_manifest.json`, `P1.3_MANIFEST.sha256`, and the three `expected_P1.3_*.json` files |
| P1.3 | Verification | `tests/contracts/test_p1_3_fixture_set.py`; source-before-engine commit order (`abf988f` before `f13b6b1`/`11ff1b7`); `docs/gates/G1/P1.3_receipt.md` |
| P1.3 | Evidence receipt | `docs/gates/G1/P1.3_receipt.md` |
| P1.4 | Build / inspect | `independent_oracle/oracle.py`, `pipelines/sql_spike/reducer.sql`, `tools/meterproof/p1_spike.py` |
| P1.4 | Artifacts | Five schema-valid reports and paired digests under `tests/fixtures/p1_sandbox/spike_reports/`; raw outputs are external and referenced by `docs/gates/G1/P1.4_receipt.md` |
| P1.4 | Verification | `tests/unit/test_oracle_import_guard.py`, `tests/unit/test_oracle_replay.py`, `tests/unit/test_p1_spike.py`, `tests/integration/test_sql_spike_round_half_even.py`, and M1–M5 results in P1.4 receipt |
| P1.4 | Evidence receipt | `docs/gates/G1/P1.4_receipt.md` |

## Four P1 release-gate items

| Item | Evidence | State |
|---|---|---|
| All P1 subphases have real executed evidence linked to this source version. | P1.1–P1.4 receipts and the committed P1.4 reports/digests. P1.5 is the owner decision step and is pending. | Technical evidence is present; P1.5/G1 decision is OWNER. |
| Negative/failure paths are reported and unsupported claims are withheld. | P1.1 N-P1-a..g and live unknowns; P1.3 schema/manifest controls; P1.4 M1–M5; receipts limit the scope of provider/invoice claims. | EVIDENCED for P1.1–P1.4. |
| Security, cost, and scope checks plus agent and human review are recorded. | Installed hygiene checker and repo-hygiene reviewer PASS; pinned history/working-tree Gitleaks and claims audit; independent P1 testers; USD 0/free-only scope and receipt limitations. | Executor/agent evidence recorded; advisor and owner review are OWNER. |
| G1 receipt is PASS with authorized reviewer and owner signoff. | `docs/gates/G1/G1_GATE_RECEIPT.md` is an unsigned IN_PROGRESS draft with blank owner block. | OWNER. |

## Request budget and key-usage readings

| Session | Request use | Key usage before | Key usage after | Delta state |
|---|---:|---:|---:|---|
| First `/api/v1/key` preflight (HTTP 401) | 1 / 150 | unavailable | unavailable | UNDETERMINED |
| Second `/api/v1/key` retry (HTTP 401) | 2 / 150 | unavailable | unavailable | UNDETERMINED |
| Successful free-model preflight | 5 / 150 | 0.252502529 | 0.252502529 | zero observed |
| P1.1 L1–L4 live session | 32 / 150 | 0.252502529 | 0.252502529 | zero observed |
| P1.2 generation lookup session | 47 / 150 | 0.252502529 | 0.252502529 | zero observed |
| P1.3/P1.4 | 47 / 150 | N/A | N/A | no provider requests |

Budget status: 47 of 150 requests used; 103 remain. Successful sessions with readings show no usage delta. The two 401 sessions are not counted as zero-delta sessions.

## Amendment 01 A1-5 criteria

| Criterion | Evidence | Result |
|---|---|---|
| (a) P1.1–P1.4 receipts, self-review tables, and tester PASS | The four receipts above; each contains S1–S8 and verification rounds; independent testers recorded. | MET |
| (b) Live chat success with documented generation ID linked to logical and attempt IDs | P1.1 sanitized observations and receipt record nine documented `X-Generation-Id` successes and links. | MET |
| (c) Timeout remains UNDETERMINED | P1.1/P1.2 unknown register and F2-S; three L3 attempts have no generation ID or provider receipt. | MET |
| (d) M1–M5 caught with W3-D11 controls | P1.4 receipt, external raw mutation receipts, and `tests/unit/test_oracle_import_guard.py`. | MET |
| (e) Key usage delta zero across every live session and requests at or below 150 | Requests are 47/150 and later successful sessions show delta zero; the first two 401 sessions lack readings, so their deltas are UNDETERMINED. | **NOT MET — owner evidence required** |

Because (e) is not met, the executor does not apply the A1-5 pre-decision. B2 must pause for the owner’s exact G1 reply.

## Evidence summary by owner option

This section summarizes evidence without recommending or selecting an option.

- HUMAN_GO: support includes documented generation-ID correlation and completed P1.1–P1.4 checks. Limitations include no non-zero provider cost, three L3 unknowns, L5 404, synthetic F3, single-tenant P1.4 scope, and the two 401 sessions with unknown usage deltas.
- CONDITIONAL_GO: a concrete candidate condition is non-zero provider-cost evidence (paid run or owner export) before P3, with the condition not blocking P2. The criteria for the executor pre-decision are not all met because (e) remains unknown.
- NO_GO / pivot to owner-export CLI: an export could resolve unknown provider usage without depending on generation lookup; current evidence also demonstrates a bounded correlation path. The owner decides whether the pivot is preferable.

**Executor recommendation:** none. **G1 decision:** blank, owner only.

## B1 self-review and verification round

| Check | Evidence / outcome |
|---|---|
| S1 Scope | B1 writes only the G1 decision draft, unsigned gate receipt, readiness self-check, and status/handoff records. No P2 code or decision field is written. |
| S2 Evidence realism | All figures and statuses link to P1.1–P1.4 receipts and raw reports; missing 401 usage readings remain UNDETERMINED. |
| S3 Invariants | A1-5(e) is NOT MET; no executor pre-decision is applied. G1 remains unsigned. |
| S4 Independence | P1.4 tester and repo-hygiene reviewer are read-only; their roles, skill files, and PASS results are recorded. |
| S5 Claims | Whole-wave WAVE-01 §2.7 audit is recorded in G1_GATE_RECEIPT.md; all matches are classified. |
| S6 Hygiene | Installed repo hygiene checker, full-history Gitleaks, and working-tree Gitleaks results are recorded in G1_GATE_RECEIPT.md. |
| S7 Records | SPIKE_DECISION, G1_GATE_RECEIPT, this self-check, P1 card, PROJECT_STATUS, risk register, and _agent_ops resume records are updated. |
| S8 Reproducibility | No new runtime work in B1; all evidence derives from committed P1.1–P1.4 outputs. |

| Round | Root acceptance and self-review | Independent reviewers | Result |
|---|---|---|---|
| 1 | Root assembled B1 packet, request/cost table, criteria map, whole-wave claims audit, Gitleaks, hygiene, and diff checks. | Repo-hygiene reviewer PASS; P1.4 tester PASS. | PASS; one criterion (e) remains unmet, requiring B2 owner pause. |

## Additional broad diagnostics

The prescribed P1 source/test-scoped Ruff check, format check, and mypy check passed; the full 91-test suite passed. Additional root-wide diagnostics were broader than the P1 scope: `ruff check .` exited 1 with 147 findings, `ruff format --check .` exited 1 with 36 files marked for reformatting, and a mypy invocation that included the existing `tests/contracts/test_p1_3_fixture_set.py` exited 1 with 20 errors in that file (untyped jsonschema import and object-typed fixture data). The P1-scoped Ruff/format and mypy commands pass; no unrelated pack, infrastructure, or P1.3 contract-test changes were made. These wider baseline findings are disclosed for advisor review and do not alter the P1.4 fixture evidence.
## Closure check

Command: `python ai-agent-workspace-pack/_agent_ops/tools/closure_check.py --root . --compact --since 78c5fcd` — exit 0; three of seven ops rows were detected as updated: IMPLEMENTATION_LOG.md, PROJECT_CONTEXT_CARD.md, and RISK_REGISTER.md. Four open rows were manually resolved:

| Row | Resolution |
|---|---|
| CURRENT_TASK.md | Session-scoped and gitignored; read and confirmed it records B2 as the next step and the A1-5(e) gate gap. |
| SESSION_BRIEF.md | Session-scoped and gitignored; read and confirmed current branch, B1 commits, request use, and B2 pause. |
| DECISION_LOG.md | No new decision was made; the owner G1 decision remains blank, so no decision entry is appropriate. |
| REPO_MAP.md | No project code changed after P1.4 close commit 78c5fcd; the map was refreshed after the root comparator was staged and is current for that code. |
## Next step

B1 packet d5522fd and self-check 29ed43d are committed. Stop at B2 and request the owner’s fresh G1 decision using the runner’s four exact forms. Do not start Phase C/WAVE-04 until the owner replies or A1-5 all pass with evidence.
