# Project Context Card / The ngu canh du an

## Project Name

`METERPROOF` (contract revision v3.4)

## One-Paragraph Summary

English: Failure-aware, evidence-aware verification of AI-app usage, provider spend and customer charges. Three evidence sources (owner app, provider generation records, invoice/export) are processed by two independent engines (SQL/dbt batch; PostgreSQL WAL → Debezium → Kafka → Flink Java shadow), compared on a source-consistent cut against an independent pure-Python oracle, and published as immutable, CAS-fenced report versions. Extensions: Lite (local CLI/SDK/GitHub Action), Atlas (read-only analytics + grounded AI analyst), Adoption (real user evidence). Portfolio target: middle-level data engineering rigor proven by executed evidence.

Vietnamese: Kiem chung usage AI, chi phi provider va tien tinh khach hang tu 3 nguon bang chung, qua 2 engine doc lap (SQL/dbt va CDC→Kafka→Flink) cong voi oracle Python doc lap; ket qua chi VERIFIED trong pham vi co du bang chung; bao cao bat bien, publish bang CAS.

## Current Phase / State

P0 / G0 is `PASS`, signed by owner Dat on 2026-11-21; ADR-001..006 are accepted. P1 / G1 is `IN_PROGRESS` on `p1/wave-03-p1.1-g1`, based on `main` @ `26bb764`; Step 0 closeout Commit B `d3e22e0` is complete. P1.1 offline code is at `e2dd3cd`/`aad1499`; Amendment 01 is `5cc589d`, stop packet `ac43061`, A1-1 guard `03fddaf`, and generation-source sanitizer fix `97fdecb`. The owner corrected the missing `sk-or-` prefix; the amended live session completed L1–L4 at 32/150 with unchanged account usage and 9 documented header-sourced generation IDs. Three L3 attempts remain UNKNOWN_PROVIDER_OUTCOME. A1-1 tester and full P1.1 tester passed. The sanitized snapshot is ready for commit. RISK-0014 is closed and RISK-0015 mitigated by A1-1/live evidence. The earlier owner G1 decision is WITHDRAWN; at B2 apply A1-5 or otherwise pause with the exact forms. Provider policy remains USD 0/free-only, 150-call cap (DEC-0014). Authoritative status: `docs/ops/PROJECT_STATUS.md`.

## Tech Stack

- Language: Python 3.13 (`uv`, dbt-core 1.11.17 / dbt-postgres 1.11.0, mypy 1.19.1); Java for Flink (JDK 17 toolchain; host JDK 23 is not supported by Flink), SQL
- Framework: FastAPI + Pydantic + Alembic; dbt Core; Flink DataStream; Debezium/Kafka Connect
- Runtime: Docker Compose local lab (host Docker 29.9.3, Windows 11)
- Database: PostgreSQL (logical WAL, ≥14), Kafka; DuckDB/SQLite for Lite
- Test tools: pytest, dbt tests, Testcontainers where justified, fault drills T01–T12

## Architecture

Write plane → dual processing (SQL/dbt, Flink) → verification plane (comparator + oracle + coverage) → immutable reports + CAS pointer → read-only API (Core UI, Atlas). Lite is local and separate. Canonical: `docs/architecture/ARCHITECTURE_DECISIONS.md`, `docs/architecture/SOURCE_CUT_PROTOCOL.md`, `docs/architecture/REPOSITORY_STRUCTURE.md`.

## Business Rules & Acceptance Criteria

Canonical: `docs/contracts/DOMAIN_AND_EVIDENCE_CONTRACT.md` (INV-01..INV-12), `docs/experiments/EXPERIMENT_AND_FAULT_MATRIX.md` (T01–T12, MP-004).

- Rule: provider spend sums attempts, not logical requests -> Accept when: F1 fixture yields 2 charged attempts, 1 billable request.
- Rule: timeout without generation ID is unknown -> Accept when: F2 is never VERIFIED and never zero-cost.
- Rule: SQL vs Flink compared only on equal source cut -> Accept when: unequal cut yields NOT_COMPARABLE, not MISMATCH.
- Decision axes (DEC-0008): only EQUAL permits VERIFIED or MISMATCH; DIFFERENT, NOT_COMPARABLE and ERROR permit only INCOMPLETE or UNDETERMINED, and a DIFFERENT candidate requires a failure slice.
- Rule: stale publisher never wins -> Accept when: T09 concurrent CAS test blocks the stale writer.

## Key Decisions

- DEC-0001 repo layout (repo at `Meterproof/`, source pack kept outside); DEC-0002 advisor/executor split; DEC-0003 just-in-time OSS study; DEC-0004 validator status rule; DEC-0007 overlay installer retired after first import. See `DECISION_LOG.md`.

## Current Branch / Commit

- Branch: `p1/wave-03-p1.1-g1`, based on `main` @ `26bb764`; advisor order commit `d724a60`; Step 0 closeout commit `d3e22e0`; P1.1 code commit `e2dd3cd`; usage-reporting fix `aad1499`.
- WAVE-01 evidence base: Commit A2 `231d9d72e1ed8c5e6879d00b061c21c1bb1c770c`; Commit C `2c935d6f1f215e125143e9a3f65c4e2426bace63`; Commit D `a75fdba4bf956d6ea601df1e284829d6a74fc951`.

## How to Run

```bash
python tools/meterproof/validate_overlay.py
python ai-agent-workspace-pack/_agent_ops/tools/session_start.py --root .
```

## How to Test

```bash
uv sync --locked --all-groups
uv run --locked pytest tests/contracts tests/unit -q
uv run --locked python tools/meterproof/validate_overlay.py
```

## Known Risks

See `RISK_REGISTER.md` (toolchain/mypy compatibility, Docker memory, G1 provider correlation, scope size, public repo hygiene, licensing).

## Next Step

P1.1 is checkpoint-verified and ready for its snapshot/receipt commit. Next, P1.2 looks up each of the 9 documented generation IDs and runs L5 under the key checks and 150-call cap; do not infer per-attempt cost from aggregate usage. Continue through P1.4 and B1. At B2, apply A1-5 only if all criteria have evidence; otherwise pause for the exact runner forms. G2 remains unsigned.

## Do Not Do

- Mark any gate/test PASS without executed evidence; edit pack-managed files; push/merge as an agent; paid API or cloud calls without an approved cap; share one transformation reducer between SQL, Flink and the oracle.

## Last Verified Commit

`97fdecb — A1-1 and generation-source sanitizer committed; 41 scoped tests, Ruff, format, mypy, validator, hygiene, Gitleaks, and full P1.1 tester pass. P1.1 live session completed at 32/150, key usage delta 0, 9 header-sourced generation IDs, 3 unknown timeouts. Snapshot/receipt commit is pending; G1 remains in progress and withdrawn until B2/A1-5.`

## Last Updated

`2026-11-21`
