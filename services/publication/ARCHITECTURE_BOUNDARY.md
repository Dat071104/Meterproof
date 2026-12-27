# services/publication — module boundary (PLANNED, NOT IMPLEMENTED)

**Milestone:** P3 · **Ownership:** Authoritative versioned CAS publication writer.

**Non-negotiable:** Only Core owns immutable report versions and publication pointer; transaction/fencing prevents stale writer; support rollback-pointer without erasing old versions.

**Verification responsibility:** tests/integration + T05/T09.

This marker defines the module ownership and import boundary. Keep cross-module dependencies aligned with docs/architecture/REPOSITORY_STRUCTURE.md.
