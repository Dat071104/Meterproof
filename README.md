# METERPROOF

Failure-aware data reconciliation for AI usage, provider spend and customer charges, with independent batch/stream verification, deterministic replay and evidence-backed release gates.

> **Status:** local demo; no public deployment; Flink lab on demand (`v3.4`). Core `P0`–`P6` passed their respective gates ([`docs/gates/`](docs/gates/)); `P7` (`G7`) hardening, reproduction packaging, and benchmark preregistration are `IN_PROGRESS`. Every claim in this repository is backed by an executed gate receipt in [`docs/gates/`](docs/gates/) or it is not claimed.

## Local Demo & Operations Disclosure

- **Deployment boundary:** Runs strictly on the local Docker workstation (`SYNTHETIC` demo data by default; zero public cloud deployment, zero public DNS/TLS ingress, zero paid external API/model calls, USD 0).
- **On-demand cluster lab:** The PostgreSQL WAL -> Debezium -> Kafka -> Flink shadow pipeline (`--profile full`) and optional Prometheus/Grafana stack (`--profile obs`) run on demand locally for verification and replay drills, while the isolated local demo stack (`infra/compose/compose.p6-demo.yaml`) serves SQL/dbt-seeded immutable reports read-only through `verification_api`.
- **Operations & runbooks:** [`docs/ops/OPERATIONS_MANUAL.md`](docs/ops/OPERATIONS_MANUAL.md) and [`docs/ops/runbooks/`](docs/ops/runbooks/).

## What it is

METERPROOF verifies AI-app usage and billing from three evidence sources (owner application, provider generation records, invoice/export) through two independently implemented paths:

- **SQL/dbt batch** reference on PostgreSQL
- **PostgreSQL WAL → Debezium → Kafka → Flink (Java)** streaming shadow

Both are compared on a **source-consistent cut** against an **independent pure-Python oracle**. A result is `VERIFIED` only inside an explicitly covered scope; missing or unattributable evidence yields `INCOMPLETE` or `UNDETERMINED`, never a silent zero. Reports are immutable and published through a CAS-fenced pointer.

## Products

| Track | Milestones | Scope |
|---|---|---|
| Core | P0–P7 | Evidence model, durable ingestion, temporal replay, CDC/Flink shadow, differential verifier, fault lab T01–T12, MP-004 incident |
| Lite | L0–L3 | Local-first CLI/SDK/GitHub Action over the same contracts, no cluster required |
| Atlas | A0–A5 | Read-only governed analytics and evidence-grounded AI incident analyst |
| Adoption | U0–U2 | Problem validation, onboarding, repeat-usage evidence |

## Start here

- Project authority and reading order: [`docs/METERPROOF_START_HERE.md`](docs/METERPROOF_START_HERE.md)
- Reproduce locally (tier-by-tier from a clean clone): [`docs/REPRODUCE.md`](docs/REPRODUCE.md)
- Gate & test evidence index: [`docs/evidence/TEST_EVIDENCE_INDEX.md`](docs/evidence/TEST_EVIDENCE_INDEX.md)
- Current status and resume point: [`docs/ops/PROJECT_STATUS.md`](docs/ops/PROJECT_STATUS.md)
- Architecture, ERD, and lineage: [`docs/architecture/ARCHITECTURE_DECISIONS.md`](docs/architecture/ARCHITECTURE_DECISIONS.md), [`docs/architecture/ERD.md`](docs/architecture/ERD.md), [`docs/architecture/LINEAGE_AND_TRACE.md`](docs/architecture/LINEAGE_AND_TRACE.md)
- Milestones and gates: [`docs/milestones/MILESTONE_INDEX.md`](docs/milestones/MILESTONE_INDEX.md)
- How the AI advisor/executor workflow runs: [`docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md`](docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md)

## License

License: Apache-2.0 (see LICENSE). Third-party components keep their own licenses.
