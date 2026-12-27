# services/durable_worker — module boundary (PLANNED, NOT IMPLEMENTED)

**Milestone:** P2 · **Ownership:** Durable job leases, retries and DLQ.

**Non-negotiable:** Use persistent queue/leased jobs, bounded retry and idempotent effects; never untracked serverless background threads as the guarantee.

**Verification responsibility:** tests/integration + crash-before-ack.

This marker defines the module ownership and import boundary. Keep cross-module dependencies aligned with docs/architecture/REPOSITORY_STRUCTURE.md.
