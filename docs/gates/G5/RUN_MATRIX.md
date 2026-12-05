# P5.3 T01–T12 Execution Run Matrix (WAVE-07B E8)

- **Current Freeze Commit (v5, WAVE-07B FIX1):** `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` (`64e9cdd`, restores legacy `finalize_execution` verdict byte-for-byte to `ca68f2d` + strict F4 `T12` causal control; `finalize_p5_execution` and all SQL/Java/tool code unchanged from Freeze v3 `2a4a2c7`, `wave07b/freeze-hashes-v5.json`)
- **Prior Freeze Commits Preserved:** `eae41194a4366f0841081946a6024766e3ab48cc` (`eae4119`, v1), `0e4d74a3395c04d96c5e5f5320ff89a24400382e` (`0e4d74a`), `8804c7479b9f0942af14fe14843b17aa06ff0b75` (`8804c74`, v2), `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` (`2a4a2c7`, v3), `20c7ea0e4657bc96d88a81315d437c5c76a707bf` (`20c7ea0`, v4 Amendment 1)
- **Healthy Flink JAR (post-`F-07B-1`):** `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f` (`D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/java-postcut-after/meterproof-flink-candidate-0.1.0.jar`)
- **R6 Binding Proof (reused rows):** `D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/r6-reuse-proof.json`

| Row | Tier | Selector | Count | Exit | Duration (s) | Binding SHA | Fresh / Reused | Receipt |
|---|---|---|---:|---:|---:|---|---|---|
| T01 | CDC+Flink | `p5_tmatrix --row T01` | 1 | 0 | 105.809 | `2a4a2c7` | reused (R6 proof) | [T01_receipt.md](T01_receipt.md) |
| T02 | CDC+Flink+SQL+Oracle+DB | `p5_tmatrix --row T02` | 1 | 0 | 196.231 | `2a4a2c7` | reused (R6 proof) | [T02_receipt.md](T02_receipt.md) |
| T03 | CDC+Flink+Crash+Causal | `p5_tmatrix --row T03` | 3 | 0 | 310.96 | `2a4a2c7` | reused (R6 proof) | [T03_receipt.md](T03_receipt.md) |
| T04 | CDC+Flink+Watermark | `p5_tmatrix --row T04` | 2 | 0 | 310.124 | `2a4a2c7` | reused (R6 proof) | [T04_receipt.md](T04_receipt.md) |
| T05 | DB+Temporal | `p5_tmatrix --row T05` | 1 | 0 | 110.482 | `64e9cdd` | fresh at freeze v5 | [T05_receipt.md](T05_receipt.md) |
| T06 | SQL+Mutation+Oracle+DB | `p5_tmatrix --row T06` | 4 | 0 | 389.37 | `2a4a2c7` | reused (R6 proof) | [T06_receipt.md](T06_receipt.md) |
| T07 | Flink+Mutation+DB | `p5_tmatrix --row T07` | 3 | 0 | 423.692 | `2a4a2c7` | reused (R6 proof) | [T07_receipt.md](T07_receipt.md) |
| T08 | DB+Fixture+Oracle | `p5_tmatrix --row T08` | 2 | 0 | 37.723 | `64e9cdd` | fresh at freeze v5 | [T08_receipt.md](T08_receipt.md) |
| T09 | DB+Concurrency | `p5_tmatrix --row T09` | 2 | 0 | 39.172 | `64e9cdd` | fresh at freeze v5 | [T09_receipt.md](T09_receipt.md) |
| T10 | SQL+Flink+Replay | `p5_tmatrix --row T10` | 6 | 0 | 333.408 | `2a4a2c7` | reused (R6 proof) | [T10_receipt.md](T10_receipt.md) |
| T11 | Meta+Mutation | `p5_tmatrix --row T11` | 4 | 0 | 4.09 | `eae4119` | reused (R6 proof) | [T11_receipt.md](T11_receipt.md) |
| T12 | Security+API+DB | `p5_tmatrix --row T12` | 6 | 0 | 2.611 | `64e9cdd` | fresh at freeze v5 | [T12_receipt.md](T12_receipt.md) |

## Additional Required Controls (`2a4a2c7` -> Freeze v5 `64e9cdd`)

- **Terminal Fault Boundaries (`after-db`, `after-file` at `2a4a2c7` / JAR `cbafb8fa...`):** `2/2` `EQUAL`, `sink_commit_receipts=1` (`73.864s`, `73.532s`), `wave07b/tmatrix-final/terminal-boundaries.json` (R6 compatible at `64e9cdd`).
- **13-Case Manual Three-Way Parity (`2a4a2c7` / JAR `cbafb8fa...`):** `12` `$0.05` + `1` `$0.025` (`13/13`) `SQL == Flink == Oracle == manual-expected` `EQUAL`, `wave07b/manual-13-threeway-parity.json` (R6 compatible at `64e9cdd`).
- **MP-004 Freeze Reproduction (`229f132` -> `2a4a2c7` / JAR `cbafb8fa...`):** `Run 1` == `Run 2` == `Freeze v3` (`wave07b/mp004-freeze-reproduction.json`; R6 compatible at `64e9cdd`).
- **Freeze v5 (`64e9cdd`) Re-Verification (F1 / F2 / F4):**
  - `offline-contracts-unit`: `302 passed, 1 warning in 14.39s` (`wave07b/phase4-v5/offline-contracts-unit.log`, includes 2 new F1 legacy-finalizer regressions).
  - `f1-p5-controls` (`test_p5_admission`, `test_p5_verify_wrapper`, `test_p5_t08_evidence`): `19 passed in 52.48s` (`wave07b/phase4-v5/f1-p5-controls.log`).
  - `f1-legacy-finalizer` (`test_p3_publication`, `test_fix1_*`, `test_fix2_*`, `test_fix3_*`): `21 passed in 531.98s` (`wave07b/phase4-v5/f1-legacy-finalizer.log`).
  - `full-integration` (`METERPROOF_SQL_DSN` set): `165 passed, 0 failed, 0 skipped in 1538.67s` (`wave07b/phase4-v5/full-integration.log`).
