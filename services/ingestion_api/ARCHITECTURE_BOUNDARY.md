# services/ingestion_api — module boundary (PLANNED, NOT IMPLEMENTED)

**Milestone:** P2 · **Ownership:** Private authenticated receipt ingestion.

**Non-negotiable:** May write Postgres intents/attempts/source receipts and transactional outbox only. Derive tenant from auth; validate source and immutable event IDs; never accept management secrets from pilot users.

**Verification responsibility:** tests/contracts + tests/integration + T01/T12.

This marker defines the module ownership and import boundary. Keep cross-module dependencies aligned with docs/architecture/REPOSITORY_STRUCTURE.md.
