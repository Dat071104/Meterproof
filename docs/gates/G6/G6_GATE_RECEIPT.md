# G6 Gate Receipt — P6 Local Demo, Observability, and Security

Status: PASS (owner signed: Dat, 2026-12-08; reviewed head `a96de3d`; final tested source FIX4 `0a9c38f`; full C3 202/0/0 at `0f6c094`; healthy JAR `cbafb8fa…`)

Advisor gate review: READY_FOR_OWNER_SIGNOFF, `docs/ops/reviews/G6_GATE_REVIEW.md`. Drafted unsigned by the executor; the owner decision in the Owner block is the gate approval. Sections below that say `PENDING_OWNER_SIGNOFF`, `IN_PROGRESS`, "owner decision pending", "C1 stays OPEN" or "advisor review pending" are historical snapshots from before signoff. By owner decision (N1 Option A) the 256 KiB checkpoint/query WAL cost stays an empirical reservation: the SEC-13 claim is narrowed, not proven.

## WAVE-08B FIX4 current disposition (2026-12-08)

**M1 CLOSED within the measured caller interval; M2 CLOSED; N1 PENDING for the empirical checkpoint/query reservation.** Tested source `0a9c38f766246b079b416269b1db6a196e4296b5`. Two fresh healthy Phase 3 WAL runs completed with fresh-cut recovery and recorded headroom. Full Phase 3 process completed native0. The 256 KiB checkpoint/query allowance remains empirical and PENDING; no universal WAL/disk worst-case bound is claimed. Earlier FIX3 timing failures remain historical evidence, superseded only by executed FIX4 observations.

The verifier traversed all 8 runbooks: 34 steps PASSED, 0 PENDING, 0 FAILED. Dependent observations: WAL-3 PASSED, CONN-5 PASSED, FLINK-2 PASSED, FLINK-7 PASSED, DLQ-3 PASSED, RVC-4 PASSED. Current-job evidence, if passed, is an actual healthy CandidateJob and its checkpoint REST response. SEC-13 live tests include the positive N1 case and small-budget refusal; native0. N2-N5 and R2/R5/R6/R7 retain their reviewed scope.

M1 propagates the one absolute deadline through optional metrics-role setup, container checks and HTTP alert waits. Compose startup/teardown are excluded; setup, pressure/alerts, invalidation and fresh-cut recovery share 120 s. Async exporter observation owns no caller wait; late read-only HTTP responses are discarded. N1 uses validated 225-row/973,898-byte reservations and fresh post-batch resource samples (k=1), subtracting every intervening reservation before admission. All numerical caps and recovery/alert assertions are unchanged. These controls cover the isolated fixture, not arbitrary writers or hard real-time OS scheduling.

Evidence: `wave08/wave08b/fix4/`. Offline414 and CI-path Ruff/format/Mypy native0. Complete Compose lifecycle C4 brackets rehash every historical file and ledger, 0 diffs. Project-only teardown leaves no project containers/volumes; dataforge is healthy/untouched. Full C3 is not required by the scoped tools/tests/docs exception; FIX1 202/0/0 at `0f6c0942507a070c6a5c98b67bdcffa84c903965` remains historical only.

P6 IN_PROGRESS; G6 PENDING_OWNER_SIGNOFF. Release boxes, owner block and all C1 decisions remain blank; C1 stays OPEN. USD0; no provider/key/cloud calls, openrouter.env read, host JDK, new image pulls, push, merge or signoff. See `docs/gates/G6/WAVE-08B_FIX4_receipt.md` for exact commands, bindings and limits.


**Gate status: PASS** (owner signed: Dat, 2026-12-08)
**P6 status: PASS**
**Origin:** SYNTHETIC
**Cost cap:** USD 0
**Deployment scope:** local demo only; no public deployment; Flink lab on demand.

The executor drafted this evidence packet unsigned. The matrix records what was executed, at which source SHA, and the remaining limits. The gate decision is the owner's alone and is recorded in the Owner block.

## Tested source and evidence roots

| Evidence group | Tested source SHA | Evidence |
|---|---|---|
| P6.1 / WAVE-08A FIX3 | `647bf93b41bcd11035e47b0b7107b9e9dbb2ba85` | `P6.1_receipt.md`, WAVE-08A reviews and external `wave08/fix3/` |
| P6.3 non-observability controls / WAVE-08A FIX3 | `647bf93b41bcd11035e47b0b7107b9e9dbb2ba85` | `P6.3_receipt.md`, threat model, security matrix and external `wave08/fix3/` |
| P6.2 / SEC-13 | `ede634f6a2de6578c474a2af72f0bf510b1d1bd8` | Prior Phase 3 baseline (superseded in FIX1 below) |
| P6.4 local demo / C3 full writer suite (Phase 4) | `e4951010e720e22a5cb9c2020f91c3c09e840e84` | Prior Phase 4 baseline (superseded in FIX1 below) |
| Amendment 1 E2E helper (Phase 4) | `44abd842b47f593d528cd2e02481b0d2b853c809` | Amendment 1, causal mutation (retained in `P6.3_receipt.md`) |
| WAVE-08B FIX1 (`F01`–`F11`, C1/C3/demo-obs) | `0f6c0942507a070c6a5c98b67bdcffa84c903965` | `P6.2_receipt.md`, `P6.3_receipt.md`, `P6.4_receipt.md`, `BASE_IMAGE_CVE_DISPOSITION.md`, external `wave08/wave08b/fix1/` |
| WAVE-08B FIX2 (`R1`–`R7`, P6.2/SEC-13/claims/F10) | `fae1bf6a2b65a577c6bc4e50e52e91513df6acfd` | `P6.2_receipt.md`, `P6.3_receipt.md`, `P6.4_receipt.md`, external `wave08/wave08b/fix2/` |
| FIX3 FPW attempt / partial acceptance | `520f4b285c509f26aec7f8c493e74bed2818bfcd` | `WAVE-08B_FIX3_receipt.md`; historical; superseded by FIX4 |
| WAVE-08B FIX4 (`M1`, `M2`, N1 healthy acceptance) | `0a9c38f766246b079b416269b1db6a196e4296b5` | `WAVE-08B_FIX4_receipt.md` and external `wave08/wave08b/fix4/` |

The ten `fix(p6.2)` commits in Phase 3 exceeded the planned three-round budget and are recorded as advisor-ratified (`docs/ops/prompts/WAVE-08B_FIX1.md`). The `.gitleaks.toml` single-path/single-name allowlist at `0f6c094` (`^tools/meterproof/p6_phase3_drills\.py$` AND `^MeterproofApi429Rate$`) is recorded as **advisor-ratified (WAVE-08B FIX2 R7)**. WAVE-08B FIX2 addressed `R1`–`R7` (historical FIX3 checkpoint; superseded by FIX4: dependent observations completed, N1 empirical reservation PENDING, N3 closed) at `fae1bf6a2b65a577c6bc4e50e52e91513df6acfd` (full C3 rerun not required since all code changes stayed inside `tools/meterproof/p6_*`, P6 tests, and docs; FIX1 C3 `202/0/0`, P2/MP-004 E2E, and demo `--profile obs` remain bound at `0f6c0942507a070c6a5c98b67bdcffa84c903965`).

## P6 card crosswalk

| P6 card item | Evidence and command | Expected / observed | Negative control | Status / limitation |
|---|---|---|---|---|
| P6.1 Build / inspect | `P6.1_receipt.md`; read-only `verification_api`, allowlisted approved incident projections and published versions | Separate authenticated read surface, no ingestion/import route; public-demo tenant is runner-configured and SYNTHETIC-only | 405 writes, invalid-credential no-downgrade, anonymous-private 404, canary/path/prompt controls | Evidence recorded at `647bf93`; no public deployment is claimed |
| P6.1 Artifacts | `/ui`, `/v1`, OpenAPI contract, CSP, UX/security tests; `P6.1_receipt.md` | UI and contract artifacts present; escaped dynamic content | Malicious HTML and no-write-form controls | Evidence recorded; advisor review pending |
| P6.1 Verification | Auth/RLS integration and API tests in `P6.1_receipt.md` | No anonymous write, arbitrary import, or cross-tenant read in tested scope | Real PostgreSQL own/foreign/missing/invalid/anonymous controls | Application and DB-role scope only; does not prove resistance to stolen DB credentials |
| P6.1 Receipt | `P6.1_receipt.md`; validate-receipt hash result in WAVE-08B execution report | R9 provenance fields and Git-object bindings | Hashes read from `git show 647bf93:<path>` | Advisor review pending |
| P6.2 Build / inspect | `P6.2_receipt.md`; bounded metric/log route labels (`F01`), cut-bound `p6_trace` (`F02`), `p6_exporter` (`F05`/`F10`/`R6`), `p6_load` (`F07`), `p6_wal_drill` (`F03`/`R1`/`R2`), `p6_runbook_verify` (`F06`/`R3`) | Trace graph binds sealed cut & P5 proof; 12 lag observations (`min=0, max=3`); admission-checked WAL drill (`<= 128 MiB`, `<= 120s`, paused DML `<= 1 MiB`, switch `<= wal_segment_size` `16,777,216` B); exported-snapshot + `pgoutput` fresh-cut recovery (`22,526` rows) | Missing DB emits unavailable (no zero dip); role + writer-membership collision fails closed; 10,000 adversarial routes collapse to `unmatched`; small WAL budget refuses pre-op & persists series; missing-row/zero-msg recovery fails | Tested code SHA `fae1bf6a2b65a577c6bc4e50e52e91513df6acfd`; finite `SYNTHETIC` sample |
| P6.2 Artifacts | Optional digest-pinned `obs` profile, dashboard, alert rules, load output and 8 runbooks (`credential_rotation.md` separates provisioning/rotation) | All artifacts present; metrics use declared origin/denominator/time metadata | Wrong-expression rule does not fire; append-only DLQ rows are preserved | No uptime/SLO or external comparison claim |
| P6.2 Verification | Live PostgreSQL/Compose, 3 recovery trials, 10 Prometheus alert drills + 10 mutated causal controls, step-level 8-runbook verifier, live obs/WAL tests | 10/10 alerts fired/resolved; 7/8 runbooks all steps `PASSED` (`teardown` `3/4` `PASSED`, `TD-2` demo-stack teardown `PENDING` in Phase 3 lab); JSON assertions validated; 6-target credential rotation (`old ok -> rotate/reload -> old rejected & new ok`); `9 passed` live obs/WAL | 10/10 mutated alert causal controls failed expected firing; PG outage omitted DB metrics; `SlotLostError` refusal; missing-row/zero-message recovery refusal; live `p6_writer_probe` membership collision refusal | Exact measurements and limitations are in `P6.2_receipt.md` |
| P6.2 Receipt | `P6.2_receipt.md`; validator run at its tested source SHA | R9 provenance, `advisor-ratified (WAVE-08B FIX2 R7)` `.gitleaks.toml`, and external artifact hashes recorded | Hash comparison against Git objects and external bytes | Advisor review pending |
| P6.3 Build / inspect | `P6.3_receipt.md`; security tests, backup/restore, Gitleaks (`311` commits), dependency scan, SEC-13 (`R1`/`R2`/`R3`/`R6`) | Auth, RLS, malicious inputs, rate/size, restore, secrets, admission-checked WAL + fresh-cut recovery, and role/membership controls executed | Failing-first/causal controls recorded in subphase receipts | Base-image CVEs are explicitly OPEN in the C1 inventory and owner-disposition table below |
| P6.3 Artifacts | `THREAT_MODEL.md`, `SECURITY_MATRIX.md`, backup/restore runner and receipt | Threat boundaries, controls, tests and evidence mapped | Corrupt/altered restore and role/ACL controls | Logical DB/report recovery only |
| P6.3 Verification | `tests/integration/test_p5_t12_auth.py`, `tests/integration/test_p6_verification_api.py`, `tests/security/test_p6_hardening.py`, Linux C2 rerun | T12, no key collection, and Linux coverage/F05 controls executed; Linux run 21 passed | Cross-tenant, provider-key, malicious CSV, real commit failure and two-writer controls | No provider data or real key used; see `P6.3_receipt.md` |
| P6.3 Receipt | `P6.3_receipt.md`; validator run at its original tested source SHA | R9 fields; SEC-13 and Amendment 1 lifecycle note added | Role-reset mutation fails as expected | Advisor review pending |
| P6.4 Build / inspect | `P6.4_receipt.md`; pinned local demo; `python -B` release runner | SQL/dbt seeded two admitted SYNTHETIC versions; streaming lab remained stopped | Runtime egress boundary exercised | Local demo only; no public deploy |
| P6.4 Artifacts | `P6.4_receipt.md`, `OPERATIONS_MANUAL.md`, local release notes, CVE inventory | Deployment receipt and operating instructions present | Claims audit negative control | C1 residual risks remain open |
| P6.4 Verification | Release N/N-1 health, report reads, pointer bytes, DB positive control, host-sentinel negative control, teardown | Both versions healthy; report history/pointer unchanged; allowed DB reached; outside endpoint blocked in both live versions | Host listener positively reachable from host, not from the live demo container | Does not prove public deployment or pointer rollback behavior |
| P6.4 Receipt | `P6.4_receipt.md`; source SHA recorded per assertion | R9 command, input, expected, observed, negative-control and limitation fields | Git-object and external artifact hashes validated separately at each tested source SHA | Advisor review pending |

## F11 release-item crosswalk

| Release item | Evidence | Result / limitation |
|---|---|---|
| Local demo contains SQL/dbt reference, `--profile obs`, and published SYNTHETIC reports | `fix1/demo-obs/p6-demo-release-summary.json`; `P6.4_receipt.md` | Two admitted reports; Prometheus target `verify-api:9101` UP + Grafana `meterproof-p6-overview` loaded; only SYNTHETIC data |
| Full CDC/Flink lab remains separate and on demand | `compose.yaml`, ADR-004, `OPERATIONS_MANUAL.md` | Lab is not part of the isolated demo runtime |
| Health/readiness | `/healthz` and `/readyz` in release summary at both image versions | HTTP 200, release versions 0.1.1 and 0.1.0 |
| Rollback N to N-1 | `demo-rollback-up.log`, summary pointer/history rows | Application rollback only; report bytes, pointer and history unchanged |
| USD 0 and runtime egress isolation | DB positive control, public-IP probes, host-controlled endpoint probes from both live release versions | DB is reachable; external/host sentinel is blocked; no cloud/provider resources or credentials used |
| Teardown | `demo-teardown.log`, `final-teardown.log`, live C4 diff | Owned demo containers/volume/network removed; no METERPROOF containers remain; `dataforge-postgres` untouched |
| Public claims match deployment posture | README, UI, operations manual, `test_p6_claims_audit.py` (`15 passed`, `static-checks/claims-audit.log`) | “local demo; no public deployment; Flink lab on demand”; `_CLAUSE_BOUNDARY` negation-scope guard rejects unsupported affirmative claims after `but`/`however`/`;`/`.` even with valid disclosures |
| Base-image vulnerability disposition | `BASE_IMAGE_CVE_DISPOSITION.md`, `SECURITY_MATRIX.md`, runtime inspection (`f09-runtime-details.log`), upstream pull check (`f09-image-pull.log`), Trivy scans | All 174 rows across 4 digests + rebuilt `verify-api:0.1.1` mapped to runtime-evidenced equivalence groups + explicit `libxml2`/`ssl` unknowns (`0` `UNPROVEN`); no newer upstream digest for `postgres:18` / `python:3.13-slim`, pins unchanged; see C1 owner-disposition table below |

## INV-01..INV-12 claims crosswalk (G19)

| Invariant | P6 evidence mapping | Claim limit |
|---|---|---|
| INV-01 stable logical request and distinct provider attempts | Existing P2/P5 receipts and C3 full regression; synthetic demo publishes only the declared sample | No new global attempt-completeness claim |
| INV-02 confirmed provider spend sums attempts | Existing P5 evidence; C3 full writer regression; demo report is synthetic and scoped | No provider account completeness claim |
| INV-03 customer billable logical units use pinned success rule | Existing P5 receipts and full writer regression | API presents admitted output and does not calculate billing facts |
| INV-04 genuine timeout without attributable generation is unknown | Existing P5 evidence; MP-004 E2E smoke and C3 regression | No timeout is inferred free or billed from an aggregate |
| INV-05 money uses fixed-point USD and explicit policy/time rules | Existing contract/P5 evidence; C3; synthetic local demo report | Values apply only to the declared test scope |
| INV-06 source coverage, observation window, origin and exceptions are mandatory | P6.1 read-model summaries, P6.2 trace/load, C3 and demo release evidence | Coverage is explicit and scope-bound; never global completeness |
| INV-07 SQL/Flink comparison requires aligned frozen scope, policy, corrections and sink evidence | C3 uses full `cdc` + `stream` profiles, SQL DSN and healthy JAR | Regression pass is tied to its tested source and input cut; no general exactly-once claim |
| INV-08 immutable versions and CAS prevent stale overwrite | Existing P5 publication receipts; P6.4 report pointer/history unchanged on application rollback | Application rollback was exercised; report-pointer rollback was not claimed |
| INV-09 oracle independent from production transformation with mutation detection | Existing P5 oracle/mutation receipts and C3 full writer regression | No broader accuracy guarantee beyond tested synthetic cases |
| INV-10 tenant isolation, authenticated private writes, sanitized read-only demo, no management-key leakage | P6.1/P6.3 PostgreSQL tests, T12, key-prohibition control and verification API tests | RLS setting protects against missing predicates, not stolen DB credentials |
| INV-11 Lite local audit limitations | Lite/Atlas are out of scope; no Lite reliability or provider completeness claim appears in P6.4 UI/README/manual | Lite is not built or verified by this wave |
| INV-12 Atlas read-only/abstain policy and no Core hash/verdict change | Atlas is not built in this wave; the API remains read-only and no LLM call is used | No Atlas grounding/non-interference evidence is claimed here |

## C1 residual-risk disposition (owner decided 2026-12-08)

Per `docs/security/BASE_IMAGE_CVE_DISPOSITION.md`, `docker pull postgres:18` and `docker pull python:3.13-slim` (`wave08/wave08b/fix1/f09-image-pull.log`) found **no newer upstream digest** for the P6.4 local-demo base tags; all four image digests (`postgres:18.7@sha256:eb63372c...`, `python:3.13.9-slim@sha256:326df678...`, `postgres:18@sha256:64c8b0d3...`, `python:3.13-slim@sha256:168d3a5d...`) remain pinned unchanged, and all 174 HIGH/CRITICAL per-CVE rows remain `OPEN` with zero silent waivers.

**Owner disposition (Dat, 2026-12-08): every group as proposed.** Accept `EQ-PG-KRB5`, `EQ-PY-PIP-VENDORED`, `EQ-OS-PERL-SQLITE` and `EQ-OS-UNUSED-UTILS`. Defer `EQ-PG-GOSU-STDLIB`, `EQ-PG-SSL` / `EQ-PY-SSL`, `EQ-PG-LIBXML2` and `EQ-OS-COMPRESS`, with the remediation triggers in the proposed-action column. Nothing was remediated. The scanner rows remain open findings under an explicit owner disposition, not silent waivers.

| EQ group or image | Evidence path | Explicit unknowns | Proposed action | Owner decision |
|---|---|---|---|---|
| `EQ-PG-GOSU-STDLIB` (`postgres:18.7`, `postgres:18`) | `docs/security/BASE_IMAGE_CVE_DISPOSITION.md`; `fix1/f09-runtime-details.log` (`ps -ef`, `/usr/local/bin/gosu` startup-only) | Cannot clear scanner alert until upstream `postgres` ships `gosu` built on Go `>=1.26.10` / `1.27.3` | **defer** (upstream `gosu` rebuild; accept for local-only demo) | **defer**, as proposed (Dat, 2026-12-08) |
| `EQ-PG-SSL` / `EQ-PY-SSL` (`postgres:18.7`, `postgres:18`, `python:3.13.9-slim`, `python:3.13-slim`, `verify-api:0.1.1`) | `docs/security/BASE_IMAGE_CVE_DISPOSITION.md`; `fix1/f09-runtime-details.log` (`SHOW ssl=off`, plain HTTP `:8001` only) | Activates if an operator later enables PostgreSQL `ssl=on`, TLS listener, or QUIC client | **defer** (local plain-HTTP/loopback only; **remediate** before any TLS exposure) | **defer**, as proposed; remediate before any TLS exposure (Dat, 2026-12-08) |
| `EQ-PG-KRB5` (`postgres:18.7` lab pin only) | `docs/security/BASE_IMAGE_CVE_DISPOSITION.md`; `fix1/f09-runtime-details.log` (absent keytab; already patched `deb13u2` in `postgres:18`) | Activates only if Kerberos keytabs and GSSAPI `pg_hba` auth are enabled | **accept** (for local lab `postgres:18.7`; already patched in demo `postgres:18`) | **accept**, as proposed (Dat, 2026-12-08) |
| `EQ-PG-LIBXML2` (`postgres:18.7`, `postgres:18`; incl. CRITICAL `CVE-2026-6653`) | `docs/security/BASE_IMAGE_CVE_DISPOSITION.md`; `fix1/f09-runtime-details.log` (`ldd` links `libxml2.so.2`; fixed view queries only) | Reachable if future code or an authenticated DB session invokes SQL XML functions (`xmlparse`, `xpath`) on untrusted XML; no Debian 13 fix yet | **defer** (no upstream Debian fix; keep `meterproof_read` view-only & no SQL XML; **remediate** when upstream patch lands) | **defer**, as proposed; no SQL XML; remediate when the upstream patch lands (Dat, 2026-12-08) |
| `EQ-PY-PIP-VENDORED` (`python:3.13.9-slim`, `python:3.13-slim`, `verify-api:0.1.1`) | `docs/security/BASE_IMAGE_CVE_DISPOSITION.md`; `fix1/f09-runtime-details.log` (`find_spec`=`False`, `sys.modules` absent); `fix1/f09-trivy/verify-api-011.json` (`0` app dep CVEs) | Build-time `pip` runs only during offline/trusted image build; runtime worker never invokes `pip` | **accept** (for local demo; optionally strip `pip`/`ensurepip` in future hardened runtime stage) | **accept**, as proposed (Dat, 2026-12-08) |
| `EQ-OS-PERL-SQLITE` (`postgres:18.7`, `postgres:18`, `python:3.13.9-slim`, `python:3.13-slim`, `verify-api:0.1.1`) | `docs/security/BASE_IMAGE_CVE_DISPOSITION.md`; `fix1/f09-runtime-details.log` (`shared_preload_libraries` empty; absent from `ldd`/`PROC_MAPS_SO`) | Ad-hoc operator CLI use of `perl` or `sqlite3` FTS5 inside a container shell | **accept** (for local demo/lab with trusted operator shell access) | **accept**, as proposed (Dat, 2026-12-08) |
| `EQ-OS-COMPRESS` (`postgres:18.7`, `postgres:18`, `python:3.13.9-slim`, `python:3.13-slim`, `verify-api:0.1.1`) | `docs/security/BASE_IMAGE_CVE_DISPOSITION.md`; `fix1/f09-runtime-details.log` (`libzstd`/`libz` linked; API bounded JSON `413` + operator CSV only) | Exposure if future features decode untrusted compressed archives/streams | **defer** (remediate via base rebuild when upstream Debian fixes land) | **defer**, as proposed; remediate via base rebuild when Debian fixes land (Dat, 2026-12-08) |
| `EQ-OS-UNUSED-UTILS` (`postgres:18.7`, `postgres:18`, `python:3.13.9-slim`, `python:3.13-slim`, `verify-api:0.1.1`) | `docs/security/BASE_IMAGE_CVE_DISPOSITION.md`; `fix1/f09-runtime-details.log` (`ps -ef` PID 1 `postgres`/`python`, unprivileged users) | Assumes container shell access remains restricted to trusted operators | **accept** (for local-only demo/lab) | **accept**, as proposed (Dat, 2026-12-08) |

## Release boxes (owner/advisor only)

- [x] All P6.1–P6.4 receipts and tested source bindings reviewed.
- [x] C1 residual base-image CVEs accepted or remediated by an owner-directed action (owner disposition 2026-12-08: 4 accept, 4 defer with remediation triggers; none remediated).
- [x] Negative/failure paths, limitations, cost and scope reviewed.
- [x] Advisor gate review recorded.
- [x] G6 owner signoff recorded.

## Owner block

- **Decision:** PASS
- **Owner:** Dat (Đạt Nguyễn)
- **Signature:** recorded by the advisor (Claude Code) on Dat's explicit instruction "N1 chọn A, C1 đồng ý theo đề xuất , làm tối ưu cho tôi là được, go", and on Dat's confirmation of the advisor's proposed option "PASS + CI + merge (Recommended)" (2026-12-08)
- **Date:** 2026-12-08
- **Signed source:** `a96de3d12e05450be5ecfd701e9527c5f2237083` (reviewed head; advisor records `f5bd58f`, `4b46b60`), branch `p6/wave-08-p6`. Final tested source: FIX4 `0a9c38f766246b079b416269b1db6a196e4296b5`. Full C3 202/0/0 at `0f6c0942507a070c6a5c98b67bdcffa84c903965`.
- **N1:** Option A. The narrowed SEC-13 claim is accepted for this local SYNTHETIC scope. Per-batch, switch, total, time and disk bounds are admission-enforced. The 256 KiB checkpoint/query cost stays an empirical reservation and is recorded as narrowed, not proven.
- **C1:** every equivalence group as proposed in the table above.
- **Ratified:** the Phase 3 round-budget deviation (10 rounds against a planned 3; a process deviation only) and the `.gitleaks.toml` single-path/single-name allowlist (WAVE-08B FIX2 R7).
- **Conditions:** none. Signed with the known limits in `docs/ops/reviews/G6_GATE_REVIEW.md`:
  - local SYNTHETIC demo and lab; VERIFIED applies only to declared sealed scopes;
  - restore covers logical DB/report recovery only; transport is at-least-once with idempotent effects;
  - WAL bounds cover the drill fixture only; lag is offset-derived at phase boundaries;
  - crash recovery of a coverage reservation is operator-driven;
  - remote CI runs on push;
  - process deviations are disclosed.

**RESUME_POINT:** G6 signed PASS by Dat on 2026-12-08. The next milestone needs a new owner-authorized order.
