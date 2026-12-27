# core/policy_spec — module boundary (PLANNED, NOT IMPLEMENTED)

**Milestone:** P0–P3 · **Ownership:** Immutable versioned billing policy specification.

**Non-negotiable:** Store human-reviewed semantics, rounding and policy effective ranges. SQL/dbt and Flink MUST independently implement, not import a shared executable reducer.

**Verification responsibility:** manual truth tables + oracle mutants.

This marker defines the module ownership and import boundary. Keep cross-module dependencies aligned with docs/architecture/REPOSITORY_STRUCTURE.md.
