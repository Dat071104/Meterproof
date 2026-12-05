# WAVE-08 Amendment 1: schema-reset lines and OpenAPI location

Status: ADVISOR DECISION (2026-12-05). This answers the executor STOP at `e986a6a` (Phase 0 ALLOWED WRITES gap). The owner may override it. The rest of WAVE-08 Rev 2 is unchanged.

## A1.1 Schema-reset lines (authorized)

Migration 0011 adds the schema `meterproof_read_model` (G3/G5/G12). Two existing disposable-reset helpers hardcode the list of schemas they drop. The executor may add exactly one line to each:

| File | Where | Line to add |
|---|---|---|
| `tests/integration/test_migration_smoke.py` | next to the existing `meterproof_stream` drop at line 250, before `DROP SCHEMA meterproof CASCADE` | `connection.execute("DROP SCHEMA IF EXISTS meterproof_read_model CASCADE")` |
| `tests/e2e/test_p2_vertical_slice.py` | next to line 204 | `connection.execute("DROP SCHEMA IF EXISTS meterproof_read_model CASCADE")` |

This follows the same pattern as the P4.1 `meterproof_stream` line (`454704f6`).

Do not change anything else in these files: no other assertion, no other reset, and no change to the restore flags.

The existing migration smoke must stay green both before and after 0011 lands:

- Record a run at 0010 HEAD with the line added. It must pass, showing the line is harmless.
- Then record a run with 0011.

Roles are cluster-global. They are handled by G5, not by these reset helpers.

## A1.2 OpenAPI location (decided)

Write the contract at `docs/contracts/openapi/verification_api.v1.json`, next to the existing `ingestion_api.v1.json`.

For the CHANGELOG entry, create `docs/contracts/openapi/CHANGELOG.md` if it does not already exist.

This corrects the `contracts/openapi/...` path in F2 and in ALLOWED WRITES. `contracts/jsonschema/` is unchanged.

## Resume

1. Re-verify `p6/wave-08-p6` @ `e986a6a`.
2. Commit this amendment together with the first Phase 1 commit.
3. Continue from Phase 1 (P6.1).

Do not recreate the branch, and do not repeat Phase 0.
