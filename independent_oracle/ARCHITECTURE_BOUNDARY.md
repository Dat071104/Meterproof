# independent_oracle — module boundary (PLANNED, NOT IMPLEMENTED)

**Milestone:** P1–P5 · **Ownership:** Small pure-Python manually reviewed reference specification.

**Non-negotiable:** Must not import production transformation functions or call dbt/Flink runtime. Independent truth tables and adversarial mutation checks.

**Verification responsibility:** T02/T06/T11.

This marker defines the module ownership and import boundary. Keep cross-module dependencies aligned with docs/architecture/REPOSITORY_STRUCTURE.md.
