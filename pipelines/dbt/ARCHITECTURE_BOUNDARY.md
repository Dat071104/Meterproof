# pipelines/dbt — module boundary (PLANNED, NOT IMPLEMENTED)

**Milestone:** P2–P5 · **Ownership:** Independent SQL/dbt reference transformations.

**Non-negotiable:** Build typed raw→staging→intermediate→facts→report candidate; cannot call Flink or independent oracle implementation.

**Verification responsibility:** dbt model/relationship tests + T02/T06.

This marker defines the module ownership and import boundary. Keep cross-module dependencies aligned with docs/architecture/REPOSITORY_STRUCTURE.md.
