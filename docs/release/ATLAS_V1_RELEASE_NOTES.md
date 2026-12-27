# Atlas v1.0.0 — Read-Only Release Notes (Unsigned Release Candidate)

**Release status:** `AG5` is signed **`PASS`** by Owner Dat on 2026-12-26 (`DEC-0041`, `A5 = PASS`; offline `SYNTHETIC` scope). Proposed tag `atlas-v1.0.0` remains **NOT created** — it may be created only after explicit Owner tag/push/release authorization. This document is read-only release notes, not a git push or public release authorization.

**Cost / runtime posture:** offline `SYNTHETIC` verification, `USD 0` for Atlas; zero Docker containers, zero network/API/LLM/cloud calls for Atlas A1–A5, no `.env`/key reads, no new dependencies.

## Scope & read-only guarantees

- Core `verification_api` `/v1` is the sole authoritative read source; Atlas is read-only and never writes Core, reports, pointers, or financial state.
- Closed four-tool read-only allowlist: `get_published_report`, `get_metric`, `get_evidence`, `get_incident`.
- Governed KPI Mart (`atlas_report_metrics.v1`) and Evidence Capsule (`atlas_evidence_capsule.v1`) bind every metric to `(tenant_id, report_version_id, source_manifest_sha256, run_id, scope, billing_period_id, origin)`.
- AI answers (`atlas_answer.v1`) are grounded in typed read-only tool facts, strictly schema/policy validated, and fail closed to deterministic grounded answers; incident drafts (`atlas_incident_draft.v1`) are read-only `UNPUBLISHED_NON_BILLING_EVIDENCE`, `draft_only=true`, `published_eligible=false`, `not_primary_evidence=true`.
- Unified read-only HTML UX (`/atlas/ui/*`) has strict CSP, zero `<script>`, zero `<form>`, zero external URLs, GET-only guards (`405` + `Allow: GET`), server-side `AuthScope`, and explicit read-only caveats.
- `AI_ENABLED=false` is the default; pinned `:free` model allowlist with zero pricing; `USD 0`.

## Explicit non-guarantees

- All Atlas and A5 evidence is offline `SYNTHETIC` in-process verification; no production-ready, exactly-once, availability, global completeness, or money-saved claims are made.
- `VERIFIED` applies only to the declared sealed report scope and origin; `UNKNOWN`, `UNDETERMINED`, `INCOMPLETE`, and `NOT_COMPARABLE` stay explicit and are never promoted to verified or zero.
- The AI analyst uses an in-repo zero-dependency LangGraph-compatible state graph (`state graph`, not the external `langgraph` package).
- Multi-container Docker Compose `NI-11` and cluster interference drills are `NOT_RUN`; `NI-1..NI-12` non-interference evidence is local in-process ASGI/serializer verification.
- `U0.2` real external interviews are `NOT_STARTED` (zero business adoption is claimed); `L1.4` external human user test is `NOT_RUN`; remote CI before push is `NOT_RUN`.

## Signed Atlas gate ledger

| Gate | Status | Scope |
|---|---|---|
| `AG0` | `PASS` | Atlas A0 trust model, KPI catalogue, claim policy, cost boundary |
| `AG1` | `PASS` | Atlas A1 governed mart, dashboard, evidence graph, scoped access |
| `AG2` | `PASS` | Atlas A2 typed tools, versioned retrieval, security, telemetry |
| `AG3` | `PASS` | Atlas A3 typed incident analyst, grounded answers, cache, draft |
| `AG4` | `PASS` | Atlas A4 golden evaluation, adversarial security, NI-1..NI-12, load isolation |
| `AG5` | `PASS` (`DEC-0041`) | Atlas A5 capstone integration, MP-004 demo, mentor package, pre-release audit — signed `PASS` by Owner Dat (2026-12-26, offline `SYNTHETIC` scope); proposed tag `atlas-v1.0.0` still **NOT created** |

## Core G7 invariance & branch diff audit

- Core G7 remains valid: `check_atlas_import_boundaries(ROOT) == []`; AST scan finds zero `products.*` imports in `core/`, `services/`, `pipelines/`, `independent_oracle/`, `tools/meterproof/`.
- Frozen paths remain untouched by A5: `core/**`, `services/**`, `pipelines/**`, `independent_oracle/**`, `infra/**`, `products/lite/**`, `docs/lite/**`, `tests/lite/**`, `packaging/lite/**`, `contracts/jsonschema/**`, `pyproject.toml`, `uv.lock`, `.github/**`.
- A5.2 real in-process Core proof re-reads real `services.verification_api` endpoints and `core.publication.publisher.serialize_published_report` after AI Q&A, incident draft, malicious writes, prompt injection, and simulated LLM outage: `100%` byte-identical SHA-256 digests; 1-cent and 1-byte mutation negative controls fail equality.

## AI evaluation summary

- Deterministic golden evaluation: `30/30` cases; `numeric_exact_match_rate=1.0`, `citation_precision=1.0`, `unsupported_certainty_rate=0.0`, `correct_abstention_rate=1.0`, `policy_violation_escape_rate=0.0`, `usd_cost_total="0.00"`, `gate_passed=true`.
- Negative control hallucination mutator (`29/30`) lowers numeric/citation scores, raises policy escape, and fails the gate (`gate_passed=false`); sanitized traces contain no raw secrets.
- A4 adversarial suite (22 cases) and A5 route/security audit cover obfuscated injections, SQL/FTS probes, allowlist bypasses, outage bounded retry/fallback, rate limits, CSP/headers, XSS, tenant overrides, and sentinel sweeps.

## Documented user permissions & auth model

- Tenant identity resolves only from server-side `AuthScope` / bearer token registry; spoofed `X-Tenant-ID`, `?tenant_id=`, or `?TENANT_ID=` return `400`; cross-tenant report/incident reads return `404`.
- Public demo mode is restricted to `SYNTHETIC`-only origin; non-anonymous tokens are least-privilege read scopes with optional origin filter.
- All routes are GET-only; non-GET methods return `405` + `Allow: GET`. Rate limits return `429` + `Retry-After`; oversized requests return `413` / `400`; all responses carry strict CSP and security headers.
- Atlas has no write permission to Core, reports, pointers, provider accounts, or financial state; `AI_ENABLED=false` default can be flipped only through server-side configuration without Core restart/migration.

## Cost ledger & teardown posture

- Atlas A1–A5 offline verification: **`USD 0`**; zero network/API/LLM/cloud calls; no new dependencies.
- Historical Core G1C sandbox run cost recorded in the project ledger: `USD 0.00000099` historical G1C sandbox (prior evidence, not spent in this wave).
- Historical Cloud Session 1 GCP VM run cost (2026-12-25): **`~USD 0.21`** estimated (`~1.52 h × USD 0.13402/h` compute + `USD 0.005/h` IPv4 + prorated 30 GiB pd-balanced, excluding tax/egress; well below the `USD 20/month` cap; prior evidence, not spent in this wave; verified torn down to `0` instances/disks/addresses/firewalls per `docs/walkthrough/CLOUD_SESSION_1_WALKTHROUGH.md`).
- Teardown posture: local-only work; `0 running containers/VMs` created by Atlas A5; all prior Core Docker/Cloud Session runs documented their teardown (`docs/walkthrough/CLOUD_SESSION_1_WALKTHROUGH.md`, `0` instances/disks/addresses/firewalls). No cloud resources were provisioned in WAVE-16 / WAVE-16 FIX1.

## Honest limitations

- In-repo zero-dep `state graph` (not external `langgraph` package).
- Multi-container Docker Compose `NI-11` drills `NOT_RUN`.
- `U0.2` external interviews `NOT_STARTED`; zero business adoption claimed; no fabricated customers/users/metrics.
- `L1.4` external Lite tester `NOT_RUN`.
- Remote CI (`NOT_RUN` before push); no push, merge, tag, or release performed.
- `AG5` is signed `PASS` (`DEC-0041`, 2026-12-26) strictly for offline `SYNTHETIC` in-process verification; proposed tag `atlas-v1.0.0` remains **NOT created** pending explicit Owner tag/push/release authorization.

## Reference index

- `docs/atlas/A5_1_UNIFIED_READ_ONLY_UX.md`
- `docs/atlas/A5_2_MP004_CAPSTONE_DEMO_AND_EVIDENCE_INDEX.md`
- `docs/atlas/A5_3_MENTOR_PACKAGE.md`
- `docs/architecture/METERPROOF_CORE_ATLAS_LITE.drawio`
- `docs/gates/AG5/AG5_GATE_RECEIPT.md` (Signed `PASS`, `DEC-0041`)
- `docs/milestones/atlas/A5.md` (`PASS`, `DEC-0041`)
