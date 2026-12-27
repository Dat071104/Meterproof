# pipelines/debezium — module boundary (PLANNED, NOT IMPLEMENTED)

**Milestone:** P4 · **Ownership:** Real PostgreSQL WAL CDC connector config.

**Non-negotiable:** Logical replication, snapshot/stream consistency, Kafka Connect/slot/offset and retention; no polling fake CDC.

**Verification responsibility:** live CDC restart + WAL/offset receipts.

This marker defines the module ownership and import boundary. Keep cross-module dependencies aligned with docs/architecture/REPOSITORY_STRUCTURE.md.
