# WAVE-07A Amendment 2 — admission time is not a cut-membership criterion (advisor, 2026-12-04)

Answers the executor STOP at `495aedd` (wave07/p51-admission-time-semantic-stop.json; P5_SEMANTICS_NOTE.md
"Unsettled admission-time edge").

Decision: INCLUSION. A receipt present and admitted in the sealed snapshot with
`first_observed_at <= as_known_at < admitted_at` belongs in the computation.
Basis: DOMAIN_SPEC_v1.md:42 defines cut membership only by `first_observed_at <= as_known_at`; the sealed
manifest/bundle (freeze_manifest + sealed snapshot) is the authoritative, reproducible membership of a cut, and the
P4 addendum's "admitted" means "admitted in the sealed snapshot", not "admitted before as_known_at". The extra
`admitted_at <= as_known_at` filter in the G4 Java artifact is not a v1 rule; SQL/dbt and the oracle are correct
on this point. Introducing an admission-time cutoff would be a new semantic (v2 + ADR + owner), out of scope.

Actions (D5 applies unchanged):
1. Write this rule into docs/contracts/P5_SEMANTICS_NOTE.md, replacing the "Unsettled admission-time edge" section.
2. Java correction, failing-first, from the written note only (no dbt/oracle reading): membership comes from the
   sealed manifest/sidecar plus `first_observed_at <= as_known_at`; remove the admitted_at cutoff. Add a manual
   fixture case for this edge. The corrected JAR is the new healthy P5 JAR; per D5 rerun on it T01, T03, T04 (both
   orders), T10 x3 and both terminal-recovery boundaries in Phase 3 as new evidence. G4 artifacts stay historical.
3. Do not move the fixture cut to avoid the case; keep the failing live evidence as the failing-before record.
4. Record a RISK: receipts in flight at as_known_at are included if they are admitted before the seal; the seal
   time is part of the cut identity (bundle digest), so reproducibility holds per sealed bundle, not per
   as_known_at alone.

Commit this file unchanged with the next records/code commit; continue P5.1 acceptance, then Phases 2-4.
