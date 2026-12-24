# ADR-007 — Versioned read-only verification API, view-backed RLS isolation, and bounded observability

## Status

Proposed (P6 / WAVE-08A; owner acceptance pending at G6).

## Context

Core P2–P5 established immutable report versions, compare-and-swap (CAS) pointer movements, and application-layer ingestion isolation (`T12`). P6 requires:
1. A public/consumer-facing read surface (`services/verification_api`) for immutable published reports, scope/coverage summaries, and operator-approved sanitized incident summaries without exposing unpublished candidates, raw source receipts, invoice lines, manifests, or write capability.
2. Database-enforced least privilege (`meterproof_read`) and PostgreSQL row-level security (RLS) without `FORCE ROW LEVEL SECURITY` on existing Core table owners or breaking frozen admission/CAS triggers.
3. Scoped demo UI and operational observability (trace join graph, Prometheus text metrics, optional `obs` profile) without adding unpinned dependencies, JS build chains, or unsupported continuous-streaming claims.

## Decision

1. **Separate read-only service (`services/verification_api`):** Run as a separate FastAPI process/port/Compose service under `/v1` and `/ui`, enforcing `GET`-only (`405` on every non-GET method). Project `published_read_report.v1` responses through a pure serializer `core.publication.publisher.serialize_published_report` shared with `read_report` so wire bytes remain identical without granting Core base-table privileges to the read API.
2. **Isolated read auth & single `public_demo` allowlist:** Authenticate bearer tokens against a dedicated `METERPROOF_VERIFICATION_API_CLIENTS_FILE` registry (`scope="read"` only) that `ingestion_api` never reads. Invalid credentials return `401` and never downgrade to anonymous. Anonymous access binds strictly to one runner-configured `METERPROOF_PUBLIC_DEMO_TENANT` verified in `meterproof_read_model.tenant_demo_settings` (`public_demo = true`, `SYNTHETIC` origin only); private/foreign resources return `404`.
3. **Owner-context security-barrier views + RLS (`0011`):** Create `meterproof_read_model` schema (preserving the Core `meterproof` table inventory) with `tenant_demo_settings`, `published_scope_summaries`, and `incident_summaries` (populated only by private operator runners using allowlisted sanitized fields). Create cluster-safe roles `meterproof_view_owner` (`NOLOGIN`, `NOSUPERUSER`, `NOBYPASSRLS`, no base-table ownership) and `meterproof_read` (`NOSUPERUSER`, `NOBYPASSRLS`, `NOINHERIT`, no role memberships, `SELECT` only on six `WITH (security_barrier = true)` views owned by `meterproof_view_owner`). Enable `SELECT` RLS for `meterproof_view_owner` on `report_versions`, `report_pointers`, `pointer_movements`, and the three `meterproof_read_model` tables, keyed on `NULLIF(current_setting('meterproof.tenant_id', true), '')` set per transaction via parameterized `set_config(..., true)`. Existing table owners (`meterproof_local`) are not subjected to `FORCE ROW LEVEL SECURITY`.
4. **Dependency-minimal UI and observability:** Render UI pages using Python stdlib `html.escape` with strict `Content-Security-Policy` headers (no JS toolchain and no `pyproject.toml`/`uv.lock` edits). In Phase 3 (WAVE-08B), emit Prometheus text exposition directly from bounded polling of existing PostgreSQL/Connect/Kafka/Flink APIs and add an optional digest-pinned `obs` profile (Prometheus + Grafana), leaving Core profiles (`db`, `cdc`, `stream`, `full`) independent of `obs`.

## Alternatives — weighted options debate

Weights sum to 100. Scores are 1–5 (5 is strongest); weighted score is `sum(weight × score) / 100`.

| Criterion | Weight | Why it matters | Option 0 | Option A | Option B |
|---|---:|---|---:|---:|---:|
| Least-privilege & tenant isolation | 30 | Prevent cross-tenant reads, privilege escalation, and write paths at both API and DB layers. | 1 | 5 | 2 |
| Core independence & write safety | 25 | Preserve frozen Core admission/CAS triggers, table inventory, and `read_report` byte parity. | 1 | 5 | 3 |
| Operational & dependency minimalism | 20 | Avoid unnecessary runtime dependencies, JS toolchains, or unpinned collectors. | 5 | 5 | 2 |
| Evidence honesty & topology disclosure | 15 | Separate non-billing diagnostic projections from published reports and disclose local-demo scope. | 1 | 5 | 4 |
| Reproducibility & local footprint | 10 | Fit within local Docker limits and run cleanly without `obs` or `dbt` in API+DB environments. | 5 | 4 | 2 |
| **Weighted total / 5** | **100** |  | **2.20** | **4.90** | **2.55** |

| Option | Summary | Pros | Cons / risks | Effort | Reversibility | Pre-mortem | Size | Cost to verify |
|---|---|---|---|---|---|---|---|---|
| 0 | Serve read routes from `ingestion_api` using the `meterproof_local` owner role | Zero new service or migration | Mixes write/read credentials, leaks Core base tables, and breaks ADR-003 isolation | Low | Two-way before external consumers | A bug in a read route writes or leaks raw `source_receipts` / `candidate_payloads` | S | T12 and DB grant checks fail immediately |
| A | Separate `verification_api`, `meterproof_read_model` security-barrier views owned by `meterproof_view_owner`, `meterproof_read` + RLS, escaped plain HTML, and bounded polling metrics | Strict read-only DB/API boundary, fail-closed RLS, zero new Python/JS deps, `read_report` byte equivalence | Requires careful role-attribute validation in `0011` and operator provisioning of ephemeral login credentials | Medium | Two-way via `0011` downgrade for DB-local objects | Stolen DB credentials for `meterproof_read` combined with arbitrary SQL could call `set_config` (documented limit; mitigates missing app predicates, not arbitrary SQL) | M | Migration smoke, view-parity, T12, RLS negative controls, and XSS/CSP UX tests |
| B | Separate API querying Core base tables directly + Jinja2 + `prometheus_client` + OTel collector | Familiar templates and SDKs | Grants base-table SELECT to API role, requires `uv.lock` edits, and increases container footprint | High | Two-way before release, harder once lock/infra expand | Base-table grants expose `verification_decisions` or `source_receipts` on query bug | L | Requires dependency audit, grant audit, and extra compose capacity |

## Consequences

- `verification_api` connects strictly as `meterproof_read` (`SET LOCAL TRANSACTION READ ONLY`) and cannot execute writes, `SET ROLE`, or base-table queries.
- `report_versions` and `pointer_movements` drive immutable version history and previous-version links without altering frozen Core schemas `0001`–`0010`.
- `incident_summaries` remain strictly non-billing (`published_eligible = false`, `UNPUBLISHED_NON_BILLING_EVIDENCE`), never conferring report publication.
- **Known RLS limit:** PostgreSQL session settings (`meterproof.tenant_id`) protect against missing or buggy application `WHERE` predicates (defense-in-depth at DB level); they do not defend against an attacker holding stolen `meterproof_read` DB credentials with arbitrary SQL execution privileges.

## Failure modes → evidence that will test them

- Non-GET write attempts on `verification_api` → `405` read-only invariant & negative control (`test_p6_verification_api.py`).
- Cross-tenant or anonymous access to private reports/incidents → `404` & `401` (`T12` read-API extension).
- Missing or cross-tenant `meterproof.tenant_id` session setting → 0 rows returned via RLS, plus disposable RLS-disabled control exposing planted foreign row (`test_p6_rls.py`).
- XSS / HTML injection or missing CSP in demo UI → escaped output + strict CSP assertions (`test_p6_verification_ui.py`).
- Cluster-unsafe role collision or populated-DB migration regression → `0011` validation refusal and populated/multi-DB tests (`test_p6_migration_0011.py` + `test_migration_smoke.py`).

## Invariants

Preserves `INV-01`–`INV-12`: read-only consumer isolation (`ADR-003`), two-profile honest disclosure (`ADR-004`), scoped `VERIFIED` semantics, and zero Core write authority for demo UI or future Atlas consumers.

## Reopen conditions

Reopen if `meterproof_read` requires additional read-model tables/views for Atlas (`A0+`), if an external deployment changes the connection-pooling/session-setting trust model, or if `obs` image digests in WAVE-08B cannot fit within the local Docker allocation.

## WAVE-08B Execution Note (P6.2 `obs` Profile)

- **Observed fit (`G16`):** Running the full Core stack plus optional `obs` profile (`prom/prometheus:v3.2.1@sha256:6927e0919a144aa7616fd0137d42f6b816de3af269ab065250859a62`, `414,927,369` bytes, Apache-2.0; and `grafana/grafana:11.5.2@sha256:8b37a2f028f164ce7b9889e1765b9d6ee23fec80f871d156fbf436d6198d32b7`, `744,312,662` bytes, AGPL-3.0 upstream operator-only local dashboard) totaled ~`1.58 GiB` across 7 project containers out of `7.61 GiB` Docker memory (`prometheus`: `22.85 MiB / 256 MiB`, `grafana`: `70.49 MiB / 256 MiB`).
- **Implementation fidelity:** `p6_exporter.py` emits Prometheus text exposition 0.0.4 using pure Python stdlib without adding `prometheus_client` or changing `pyproject.toml`/`uv.lock`. Operator DB metrics run as least-privilege role `meterproof_metrics` (`pg_read_all_stats` + `meterproof_obs.*` aggregate views only; zero access to `meterproof.source_receipts` or `meterproof_read_model.*`).
