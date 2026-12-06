# WAVE-08B Amendment 1: E2E reset helper revokes database-level ACLs of 0011 roles

**Status:** advisor decision, 2026-12-06. It answers commit `44abd84` (Hydrogen). The owner may override. The rest of the WAVE-08B dispatch is unchanged.

## Finding

`44abd84` adds a `DO $$ … REVOKE ALL ON DATABASE … FROM meterproof_read / meterproof_view_owner $$` block to `_reset_database` in `tests/e2e/test_p2_vertical_slice.py`.

WAVE-08 Amendment 1 (A1.1) allowed exactly one line in that helper, the `meterproof_read_model` schema drop, and said "Do not change anything else in these files." `44abd84` therefore went beyond the authorized write. The executor did not STOP to ask.

## Analysis

The disposable reset drops schemas, but it leaves the database-level ACLs that 0011 granted to its cluster-global roles. On the next `alembic upgrade head`, the reuse inventory from WAVE-08A FIX1 F02 sees a database grant it did not expect and refuses to reuse the role. That refusal is the intended fail-closed behavior. It made the E2E fail after only 1.5 s, as recorded in `wave08/wave08b/phase4/e2e-p2-mp004.log`.

There were two possible fixes:

1. Relax the 0011 inventory so it accepts the DB-level grants it issues itself. This reopens accepted P6.3 code and widens what counts as a "safe" collision.
2. Make the disposable test reset also remove the DB-level residue that the reset itself leaves behind. This change is test-only, scoped to the two project roles, and leaves the security behavior unchanged.

## Decision

Option 2 is **authorized retroactively**, with exactly the block that `44abd84` added. Conditions:

- No other change to that file, and no change to the 0011 inventory or refusal logic.
- The reset revokes only database ACLs, and only for `meterproof_read` and `meterproof_view_owner`. It does not drop roles, revoke memberships or touch other roles.
- `tests/integration/test_migration_smoke.py` stays as A1.1 allowed. If it later needs the same block, a new amendment is required.
- The P6.3 and P6.4 receipts record the operational note: re-running 0011 after a schema-drop reset requires revoking the 0011 roles' DATABASE ACLs first. Otherwise 0011 refuses reuse, by design.
- Evidence:
  - failing-before: `e2e-p2-mp004.log`, 1 failed;
  - passing-after: `e2e-p2-fixed.log`, 1 passed;
  - a mutation note showing the E2E fails again if the block is removed. A log is enough; do not commit the mutation.
