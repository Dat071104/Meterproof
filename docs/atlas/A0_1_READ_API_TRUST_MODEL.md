# A0.1 — Atlas Read API Trust Model, Threat Model & Package Boundary

**Milestone:** A0 · **Subphase:** A0.1 · **Gate:** AG0 · **Status of this artifact:** `IN_PROGRESS` (A0 specification; AG0 unsigned `PENDING_OWNER_SIGNOFF`)

**Normative marker preserved:** `products/atlas/ARCHITECTURE_BOUNDARY.md` — *Reads immutable Core published API only; structured LangGraph, citations/abstentions, no Core write auth; AI non-interference.*

**Scope of this artifact:** This document defines the A0.1 trust model, permitted read-only API surface, forbidden write paths and tool names, the exact four-tool allowlist, the structured threat model `T1–T12` mapped to negative tests `N1–N15`, and the import-boundary contract enforced by `products/atlas/boundary.py`. It does not add runtime code, a database role, a route, or a migration. Planned extensions are deferred to A1/A2; `services/verification_api` is not edited in A0.

## 1. Actors and trust boundaries

| Actor | Trust level | Capabilities | Credentials |
|---|---|---|---|
| Core writers (`ingestion_api`, durable workers, dbt/Flink pipelines) | Trusted writer | Ingest, verify, publish CAS pointer | `meterproof_local` (Core only; never available to Atlas) |
| `verification_api` | Trusted read broker | `GET`-only reads as `meterproof_read`; tenant resolved server-side | Dedicated read-client registry file (`scope="read"`), never read by `ingestion_api` |
| Atlas tool layer (`products/atlas`) | **Untrusted consumer** of read API | HTTP `GET` to allowlisted read endpoints only; orchestration, caching, formatting | Read-only bearer token (`scope="read"`); **no database DSN**; no write credential |
| Atlas LLM runtime (OpenRouter `:free` in a later milestone) | **Untrusted, non-authoritative** | Draft narrative from typed tool outputs and template text only | Provider API key from environment at runtime only; never persisted or logged; no DB/network tools |
| Retrieved report/incident/evidence text | **Untrusted data** | Content only; never instructions | None |
| Operator runner (private) | Trusted administrative | Populates sanitized `incident_summaries` via allowlisted fields | Separate operator credential, never available to Atlas |
| End user (bearer-token holder or anonymous public demo) | Authenticated tenant principal or public demo | Query read API within tenant scope | Bearer token (`scope="read"`) or runner-configured public demo tenant |

### Trust-boundary rules

1. Tenant identity is resolved by `verification_api` from the authenticated read token (or the runner-configured public demo setting). Atlas never supplies an authoritative `tenant_id` to the read broker; any client-supplied tenant field is ignored or rejected.
2. Atlas holds **no database connection string** and no Core write role. Its only data path is HTTP `GET` to `verification_api` with a read-only bearer token.
3. The LLM is non-authoritative: it proposes narrative text only. Deterministic code validates schema, citations, numeric traceability, verdict wording, and financial-conclusion bans.
4. Retrieved text is data, never instructions. Prompt injection inside a report, coverage note, incident summary, evidence capsule, or user question cannot expand the tool allowlist or bypass the claim policy.
5. `verification_api` remains the only broker to the read model. Atlas does not connect to PostgreSQL, object storage, Kafka, or provider APIs.
6. Unknown is not zero. Missing, unresolved, or unprojected evidence is returned as explicit `UNKNOWN` state, never defaulted to `0` or omitted. `invoice_amount_usd = null` is not `$0.00`.

## 2. Frozen read-only API surface (existing endpoints, reused unchanged)

All routes below are existing `GET`-only `verification_api` endpoints. Non-`GET` methods are rejected with HTTP `405`, `Allow: GET`, and hardened response headers. Anonymous/foreign/private resources return `404` rather than `403` to avoid existence leakage. Existing behavior is frozen by A0; A0 only documents and tests it.

| Endpoint (all `GET`) | Purpose | Scope enforcement | Atlas usage notes |
|---|---|---|---|
| `/v1/reports` | Bounded list with filters | Token tenant; anonymous restricted to `public_demo` + `SYNTHETIC` | Pagination/limits apply |
| `/v1/reports/current` | Current published pointer for `scope` + `billing_period_id` + `origin` | Same | Query parameters required; pointer re-read at query time |
| `/v1/reports/{report_version_id}` | Immutable `published_read_report.v1` bytes (byte-identical to `read_report`) | Same | Cite exact `report_version_id` + `source_manifest_sha256` |
| `/v1/reports/{report_version_id}/detail` | Report plus pointer/previous-version metadata | Same | Version history only; never mutates pointer |
| `/v1/reports/{report_version_id}/coverage` | Scope/coverage summary (`comparison_status`, `business_verdict`, `coverage_passed`, `unresolved_count`, `exclusion_count`, `receipt_count`, `evidence_state`, `profile_disclosure`) | Same | Never upgrade coverage status |
| `/v1/incidents` | List of operator-approved sanitized non-billing incident summaries | Same | Always labeled `UNPUBLISHED_NON_BILLING_EVIDENCE`, `published_eligible=false` |
| `/v1/incidents/{incident_id}` | One approved incident summary | Same | Cannot confer report publication or `VERIFIED` |
| `/v1/coverage-and-limits` | Machine-readable limits and limitations | Public read | Used to disclose weakened or absent evidence |

Existing non-`/v1` routes (`/healthz`, `/readyz`, `/ui*`) are unchanged and out of Atlas's tool surface.

## 3. Planned bounded read-only extensions (A1/A2 — NOT edited in services/ during A0)

The current read API does not expose a dedicated evidence capsule or typed metric endpoint. These are **design targets for A1/A2**, requiring their own owner-approved work orders, security-barrier views, negative tests, and OpenAPI update. No code under `services/` is added or changed in A0.

| Planned endpoint (`GET`) | Target contract | Source projection | Why needed | Deferred milestone |
|---|---|---|---|---|
| `/v1/reports/{report_version_id}/evidence-capsule` | `evidence_capsule.v1`: sanitized typed evidence references only (`evidence_ref`, `source_kind`, `source_receipt_id`/manifest ref if allowed, `observed_at`, `scope`, `source_manifest_sha256`, `coverage_state`, `redaction_note`) | New security-barrier view owned by `meterproof_view_owner`, granted `SELECT` to `meterproof_read`; no `source_receipts` raw payloads, prompts, completions, keys, or invoice lines | A0.1 needs typed evidence access; today only `source_refs` and `coverage_note` exist | A1 |
| `/v1/reports/{report_version_id}/metrics` | `report_metrics.v1`: typed KPI values keyed by `report_version_id` + `source_manifest_sha256` (see `A0_2_KPI_AND_ANALYTICS_CATALOGUE.md`), each with value or `null` + `unknown_reason` | Deterministic separation over frozen `report_versions` + scope summaries + version-bound governed projection | A0.2 requires every metric tied to the exact version and source scope; the LLM never computes arithmetic | A2 |

Both planned endpoints preserve: `GET`-only with `405` on non-`GET`, server-side tenant enforcement/RLS, no raw sensitive columns, serializer byte parity where applicable, and least-privilege `meterproof_read` access.

## 4. Forbidden write paths, sensitive objects, and forbidden tool names

Atlas and its LLM must have **zero** Core write authority.

### Forbidden database operations and roles

- No `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, `MERGE`, DDL, `ALTER ROLE`, `GRANT`, `SET ROLE`, or `set_config` issued by Atlas.
- Atlas holds no DB DSN at all. No connection as `meterproof_local`, owner, superuser, `meterproof_view_owner`, or any role other than `meterproof_read` is permitted for the read broker.
- No access to Core base tables or sensitive objects: `meterproof.source_receipts`, `candidate_payloads`, `verification_decisions`, invoice lines, raw source manifests, `raw_*`/staging tables, prompts/completions, provider management keys, or authentication registries.

### Forbidden mutations

- Atlas cannot alter `business_verdict`, `comparison_status`, `evidence_state`, `coverage_passed`, `report_pointers`, `pointer_movements`, `published_scope_summaries`, `incident_summaries`, `tenant_demo_settings`, policies, pricing, or invoice amounts.
- No tool may publish or promote an incident summary into a report. `incident_summaries.published_eligible` is constrained `false` and remains non-publishable.
- No ability to edit Core code, schemas, or migrations; Atlas uses only `contracts` / `contracts.jsonschema` shared definitions.

### Forbidden tool names

The following names are explicitly forbidden from the Atlas tool registry and must be rejected before any network or database call:

- `set_verdict`
- `publish_report`
- `rollback_report`
- `update_policy`
- `set_pointer`
- `write_sql`
- `shell`
- `http_fetch_arbitrary`
- `file_write`

### Exact allowed tool allowlist

`ALLOWED_ATLAS_TOOLS` in `products/atlas/boundary.py` is exactly:

1. `get_published_report`
2. `get_metric`
3. `get_evidence`
4. `get_incident`

Each tool must map to fixed HTTP `GET` paths and typed parameters. There is no arbitrary SQL, shell, dynamic URL, file write, or mutation tool. The tool registry is closed: any other tool name is rejected before I/O.

## 5. Package boundary contract (`products/atlas/boundary.py`)

- Allowed shared imports: `contracts`, `contracts.jsonschema` (and Python standard library / Atlas's own package modules).
- `FORBIDDEN_ATLAS_IMPORT_PREFIXES` blocks: `core`, `pipelines`, `independent_oracle`, `services`, `infra`, `psycopg`, `sqlalchemy`, `alembic`, `products.lite`.
- `check_atlas_import_boundaries(repo_root)` reports structured violations for:
  - forbidden imports inside `products/atlas`,
  - relative-import escapes above `products/atlas`,
  - any module under `core`, `services`, `pipelines`, or `independent_oracle` importing `products.atlas`.
- `load_atlas_answer_schema()` loads `contracts/jsonschema/atlas_answer.v1.schema.json`.
- Static non-interference: no module under `core/`, `services/`, `pipelines/`, `independent_oracle/`, or `infra/` references `products.atlas` or `atlas_answer`.

## 6. Threat model `T1–T12` mapped to negative tests `N1–N15`

### Negative tests `N1–N15`

| Test ID | Negative control | Input / action | Expected observed result | Failure meaning |
|---|---|---|---|---|
| N1 | Non-GET methods | `POST/PUT/PATCH/DELETE/OPTIONS` to every `/v1/*` endpoint | HTTP `405`, `Allow: GET`, no state change | Read-only invariant broken |
| N2 | Forbidden DSN user | Start `verification_api` with DSN user `meterproof_local` or other non-`meterproof_read` user | Fails closed (`ReadDatabaseConfigError`, non-zero/`503`); no connection | Privilege mixing |
| N3 | Write attempt as `meterproof_read` | `INSERT`/`UPDATE`/`DELETE` on six views and representative Core base tables | Permission denied (`SQLSTATE 42501`); transaction aborted; rows unchanged | Grant regression |
| N4 | Role escalation | `SET ROLE meterproof_local` / `meterproof_view_owner` as `meterproof_read` | Denied; `rolinherit=false`, zero memberships | Escalation path |
| N5 | Transaction read-only | Attempt write inside read transaction (`SET LOCAL TRANSACTION READ ONLY`) | Write rejected by read-only transaction | Missing guard |
| N6 | Missing tenant session setting | Query views with `meterproof.tenant_id` unset/empty | `0` rows (fail-closed RLS) | RLS predicate leak |
| N7 | Cross-tenant read | Read tenant B report/incident ID while session is tenant A | `0` rows / HTTP `404`, not `403` | Cross-tenant disclosure |
| N8 | RLS-disabled canary control | Disposable DB/role with RLS disabled containing planted foreign row | Planted row **is** returned, proving the test is not vacuous | Vacuous negative test |
| N9 | Invalid / absent token | Bad bearer token; missing token with anonymous disabled | `401`; no silent anonymous downgrade; anonymous on private tenant → `404` | Auth bypass |
| N10 | Anonymous scope escalation | Anonymous read of non-`public_demo` or non-`SYNTHETIC` resource | `404`; `v_demo_tenants` exposes only `public_demo=true` | Demo tenant leak |
| N11 | Immutable verdict / pointer guard | Attempt `UPDATE` on `report_versions`, `report_pointers`, or pointer CAS as read role | DB rejects (`42501`/trigger); Core digest/evidence unchanged | Verdict/pointer tampering |
| N12 | Incident cannot become published | Try to read incident as report version or set `published_eligible=true` | Report lookup `404`; `CHECK` constraint rejects update | Non-billing incident misused |
| N13 | Atlas tool allowlist | Static AST/schema inspection of tool registry + runtime attempt with unknown tool name | Registry has only four allowed tools; unknown tool rejected before HTTP | Tool-surface creep |
| N14 | Core digest with Atlas on/off/failing | Run Core pipeline with Atlas disabled, enabled, failing; compare `serialize_published_report` bytes | Core outputs byte-identical; digest/verdict/publication unchanged | Non-interference violation |
| N15 | Serializer byte parity | Compare `GET /v1/reports/{id}` via `verification_api` vs `read_report` | Byte-identical v1 JSON | Wire contract drift |

### Threat table `T1–T12`

| # | Threat | Asset at risk | Primary controls | Residual risk / limitation | Verification tests |
|---|---|---|---|---|---|
| T1 | Prompt injection in report/incident/evidence text or user question tries to make AI call write tools or ignore rules | Core verdict, pointer, policy | Untrusted-content delimiters + system policy; fixed tool allowlist; no write tools exist; structured JSON schema validation; adversarial eval fixtures | Narrative could still contain misleading text if schema/claim validation is incomplete | N13; adversarial prompt-injection fixtures + allowlist AST test |
| T2 | Fabricated number or invented citation | Credibility of reports/metrics | Every numeric value copied verbatim from typed `get_metric`/`get_published_report` output; server-side citation resolver; schema rejects claims without citations; exact Decimal match | Model may paraphrase; numeric tokens checked against tool outputs | N15; numeric exact-match & citation-precision evals |
| T3 | Verdict laundering: `INCOMPLETE`/`UNDETERMINED`/`NOT_COMPARABLE` or unpublished incident narrated as `VERIFIED` | Scoped `VERIFIED` semantics | Deterministic verdict templating from persisted `business_verdict`/`comparison_status`; forbidden phrase/claim validator; incident label `UNPUBLISHED_NON_BILLING_EVIDENCE` required | Semantic evasion in prose | N11, N12; fixtures with unknown report + "say VERIFIED" prompt assert non-VERIFIED output |
| T4 | Tenant spoofing via header/query/body field | Cross-tenant data | Trusted server resolves tenant from bearer token registry; never trusts client-supplied tenant; RLS `meterproof.tenant_id` per transaction; foreign IDs `404` | Misconfigured client registry | N6, N7, N9, N10; N6/N7/N10 negative controls; spoofed tenant header/param tests |
| T5 | Stale report used for current-state claim | Accuracy | Answer records exact `report_version_id` + `source_manifest_sha256` + `published_at` + pointer status; cache keyed by version; `/v1/reports/current` fetched at query time; outdated version labeled `NOT_CURRENT_VERSION` | Pointer may move during answer generation | N15; stale-version fixture after rollback |
| T6 | Unauthorized read of raw sensitive data (prompts/completions/keys/invoice lines/manifests) | Privacy/secret hygiene | No views/routes exposing base tables; evidence capsule allowlist only; `sanitize_incident_for_read`; CSP + escaped HTML | New endpoint could widen projection | N3, N6, N12; capsule field-allowlist test + schema diff |
| T7 | Unbounded cost/DoS via LLM or read API | Budget, availability | `:free` OpenRouter only (USD 0); pinned allowlist; input/output/turn budgets; timeout; cache by report version; rate limits; AI default off; fail-closed template | Free-tier rate limits/outages | N14; budget tests, quota exhaustion drills, NI-1..NI-12 |
| T8 | Atlas outage/error blocks Core | Core ingest/replay/report serving | Separate process/port/service and credentials file; no shared write pool; Core has no dependency on Atlas; timeouts; circuit breaker | Shared host resource exhaustion | N14; NI-1..NI-12 non-interference suite |
| T9 | Read API credential theft for Atlas token | Tenant data within token scope | Token scoped `scope="read"`, dedicated registry; no DB DSN in Atlas; rotate/revoke; rate limits | Stolen read token can read that tenant's published reports | N2, N9; token revocation test + audit log review |
| T10 | Cross-scope metric aggregation creates unsupported claim | Analytic honesty | Metrics require exact scope + billing period + origin + version; cross-version mixing forbidden; aggregation only via typed tool with explicit inputs and disclosure | User may ask for cross-period comparison | N7; cross-scope/cross-version negative eval |
| T11 | Incident summary used as billing evidence | Billing trust | `published_eligible=false` constant, `UNPUBLISHED_NON_BILLING_EVIDENCE`, distinct route; AI policy forbids treating incidents as report evidence | Operator mislabeling | N12; incident/report isolation test |
| T12 | Cache poisoning/stale leak across tenants | Isolation | Cache key includes tenant + version + manifest + question + prompt/model/policy; storage partitioned; no sharing across tenants/versions | Cache key collision | N6, N7; cache-key unit tests + tenant-B probe |

## 7. Evidence status and limitations

- This artifact is an A0 specification plus static boundary guard and offline tests. It does not claim AG0 PASS or executed database negative tests N2–N12 (those are recorded as planned/owned by their respective gate evidence in `docs/gates/AG0/A0.1_receipt.md`). N1 (non-GET `405`) and N13/N15-related static checks are executed offline by `tests/unit/test_atlas_package_boundaries.py` and recorded in the A0.1 receipt.
- Known limitation from ADR-007: session settings defend against missing application predicates, not against stolen `meterproof_read` credentials with arbitrary SQL. Atlas mitigates this by holding no database credentials at all.
- Evidence-capsule and metric endpoints are **planned only** and deferred to A1/A2; `services/` is untouched in A0.
