# Apache Flink operations playground review

Studied 2026-12-03 at commit `6115f8e6d083b1b69f7c82b19d5723a90aed95a1` (latest operations-playground path commit returned by GitHub API). License: Apache-2.0, confirmed in the [pinned LICENSE](https://github.com/apache/flink-playgrounds/blob/6115f8e6d083b1b69f7c82b19d5723a90aed95a1/LICENSE). Study occurred during P4.3 verification; no upstream implementation was copied.

The [pinned Compose example](https://github.com/apache/flink-playgrounds/blob/6115f8e6d083b1b69f7c82b19d5723a90aed95a1/operations-playground/docker-compose.yaml) uses separate managers and shared storage. Its Flink 1.16/Java 11 versions are historical examples, not compatibility evidence for this project. Keep METERPROOF's unchanged 2.2.1/Java17 pins.

| Component | Lesson | METERPROOF decision | Evidence |
|---|---|---|---|
| Shared Flink storage | Managers need the same checkpoint location | Existing host bind at one Linux URI | D11 fix evidence and P4.3 crash captures |
| Operational failure recovery | Inspect state rather than assume recovery | Completed C0, durable JDBC marker, actual TaskManager kill, reread audit, completed final checkpoint | external wave06/p43-crash-* |

No custom playground images, application code, or old configuration API were adopted. This study proves neither source completeness nor external sink atomicity; METERPROOF's own live tests must establish those boundaries. Maintenance was not certified beyond the observed repository/path metadata. No dependency or pin changed.
