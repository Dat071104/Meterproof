# P5.3 T01–T12 Execution Run Matrix (WAVE-07B E8)

- **Current Freeze Commit (v4, test-only):** `20c7ea0e4657bc96d88a81315d437c5c76a707bf` (`20c7ea0`, Amendment 1; all executable code/SQL/Java/tools byte-identical to v3 `2a4a2c70586eb9c881dfd978f98e2f1d527647e3`, `wave07b/freeze-hashes-v4.json`)
- **Executable Freeze v3 Commit:** `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` (`2a4a2c7`, successor freeze v3 under `F-07B-1`)
- **Prior Freeze Commits Preserved:** `eae41194a4366f0841081946a6024766e3ab48cc` (`eae4119`), `0e4d74a3395c04d96c5e5f5320ff89a24400382e` (`0e4d74a`), `8804c7479b9f0942af14fe14843b17aa06ff0b75` (`8804c74`)
- **Healthy Flink JAR (post-`F-07B-1`):** `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f` (`D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/java-postcut-after/meterproof-flink-candidate-0.1.0.jar`)
- **R6 Binding Proof (reused rows):** `D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/r6-reuse-proof.json`

| Row | Tier | Selector | Count | Exit | Duration (s) | Binding SHA | Fresh / Reused | Receipt |
|---|---|---|---:|---:|---:|---|---|---|
| T01 | CDC+Flink | `p5_tmatrix --row T01` | 1 | 0 | 105.809 | `2a4a2c7` | fresh at freeze | [T01_receipt.md](T01_receipt.md) |
| T02 | CDC+Flink+SQL+Oracle+DB | `p5_tmatrix --row T02` | 1 | 0 | 196.231 | `2a4a2c7` | fresh at freeze | [T02_receipt.md](T02_receipt.md) |
| T03 | CDC+Flink+Crash+Causal | `p5_tmatrix --row T03` | 3 | 0 | 310.96 | `2a4a2c7` | fresh at freeze | [T03_receipt.md](T03_receipt.md) |
| T04 | CDC+Flink+Watermark | `p5_tmatrix --row T04` | 2 | 0 | 310.124 | `2a4a2c7` | fresh at freeze | [T04_receipt.md](T04_receipt.md) |
| T05 | DB+Temporal | `p5_tmatrix --row T05` | 1 | 0 | 92.819 | `2a4a2c7` | fresh at freeze | [T05_receipt.md](T05_receipt.md) |
| T06 | SQL+Mutation+Oracle+DB | `p5_tmatrix --row T06` | 4 | 0 | 389.37 | `2a4a2c7` | fresh at freeze | [T06_receipt.md](T06_receipt.md) |
| T07 | Flink+Mutation+DB | `p5_tmatrix --row T07` | 3 | 0 | 423.692 | `2a4a2c7` | fresh at freeze | [T07_receipt.md](T07_receipt.md) |
| T08 | DB+Fixture+Oracle | `p5_tmatrix --row T08` | 2 | 0 | 39.613 | `eae4119` | reused (R6 proof) | [T08_receipt.md](T08_receipt.md) |
| T09 | DB+Concurrency | `p5_tmatrix --row T09` | 2 | 0 | 43.112 | `eae4119` | reused (R6 proof) | [T09_receipt.md](T09_receipt.md) |
| T10 | SQL+Flink+Replay | `p5_tmatrix --row T10` | 6 | 0 | 333.408 | `2a4a2c7` | fresh at freeze | [T10_receipt.md](T10_receipt.md) |
| T11 | Meta+Mutation | `p5_tmatrix --row T11` | 4 | 0 | 4.09 | `eae4119` | reused (R6 proof) | [T11_receipt.md](T11_receipt.md) |
| T12 | Security+API+DB | `p5_tmatrix --row T12` | 6 | 0 | 4.292 | `eae4119` | reused (R6 proof) | [T12_receipt.md](T12_receipt.md) |

## Additional Required Controls at Freeze v3 (`2a4a2c7` / JAR `cbafb8fa...`)

- **Terminal Fault Boundaries (`after-db`, `after-file`):** `2/2` `EQUAL`, `sink_commit_receipts=1` (`73.864s`, `73.532s`), `wave07b/tmatrix-final/terminal-boundaries.json`.
- **13-Case Manual Three-Way Parity:** `12` `$0.05` + `1` `$0.025` (`13/13`) `SQL == Flink == Oracle == manual-expected` `EQUAL`, `wave07b/manual-13-threeway-parity.json`.
- **MP-004 Freeze Reproduction:** `Run 1` (`229f132`) == `Run 2` (`229f132`) == `Freeze v3` (`2a4a2c7`, JAR `cbafb8fa...`) (`wave07b/mp004-freeze-reproduction.json`).
- **Amendment 1 & Freeze v4 Affected Rerun (`20c7ea0`):** Full integration suite (`wave07b/phase4-v4/full-integration.log`, `METERPROOF_SQL_DSN` set) exited `0` (`165 passed, 0 failed, 0 skipped in 2203.95s`); `wave07b/amendment1/oracle-crosscheck.json` confirmed identical 4-item `source_exclusions` across dbt and `independent_oracle`.
