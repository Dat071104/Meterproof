# Scoped report rollback

Only Core's authorized writer may move pointers. Read the current pointer and
pointer_version for (tenant_id,scope,billing_period_id,origin). Review an existing
older report of that same key, its declared coverage and manifest.

Call core.publication.publisher.rollback_report in READ COMMITTED with the
reviewed target_version and expected_version. The database checks same scope and
strictly older published_at. The CAS increments pointer_version and appends a
pointer_movements row in one transaction. Historical reports are never edited.

STALE_PUBLICATION means nothing was changed. Re-read and review current state
before a separately authorized retry; never refresh a computed candidate's fence.
A current/newer target is denied. After success, read_report must reproduce the
historical bytes; inspect the audit row and incremented fence. Old fences stay
stale after rollback.

For new publication, begin_execution captures the fence while PENDING, before
RUNNING/dbt computation. Finalize immutable candidate and coverage evidence,
then publish. Missing coverage, mismatched provenance, a non-VERIFIED decision
or SQL/oracle disagreement denies publication atomically.

Hashes/LSN attest sealed scope integrity, never provider completeness. SQL/Flink
comparability remains P4. Atlas has no publication write authority.
