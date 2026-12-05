# T11 Evidence Receipt — Isolated Comparator and Oracle Meta-Mutants

Status: IN_PROGRESS - evidence complete; advisor review pending

| Field | Observed value |
|---|---|
| Row / Gate / Tier | `T11` / `G5 / P5.3` / `Meta+Mutation` |
| Fresh or reused | reused from `eae41194a4366f0841081946a6024766e3ab48cc`, binding proof: `wave07b/r6-reuse-proof.json` (comparator, oracle, `mutants.json`, `p5_mutation_support.py` all byte-identical at `2a4a2c70586eb9c881dfd978f98e2f1d527647e3`) |
| Origin | `SYNTHETIC` |
| Freeze SHA & artifact hashes | `eae41194a4366f0841081946a6024766e3ab48cc` ; `p5_diff.py` `5ea727fdcf0d9133481167abd13bc98d05fab6dd9bdb0e6b5ced2cb803445506`, `oracle.py` `4f580f8f4d2c60d31d13c5c117e6922c3b6e5f7fab16086c6acfb9c3dc131baf` identical at `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` |
| Command & exit code | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T11 --output-dir .../tmatrix-final --wave-root .../wave07b` -> exit `0` (`4.09s`, 4 item(s), skips: `0`) |
| Seed / input | 4 Python meta-mutants (`comparator-ignore-money`, `comparator-always-equal`, `oracle-wrong-rounding`, `oracle-inverted-period`) in isolated temp Python subprocesses |
| Manifest / Bundle / Descriptor hashes | NOT_APPLICABLE — offline Python meta-suite tier (verifies imported mutant module path + SHA-256 directly) |
| Source and provider coverage | NOT_APPLICABLE — offline meta-suite tier |
| Correction / knowledge boundary | Covers rounding, half-open period, equality, and spend-diff meta-invariants |
| Kafka identities and vector | NOT_APPLICABLE — offline meta-suite tier |
| Completed checkpoint & sink receipt | NOT_APPLICABLE — offline meta-suite tier |
| Execution environment | Local offline Python 3.13.2 (`uv --locked`, subprocess-isolated meta-trials); USD 0, `SYNTHETIC` |
| Expected | All 4 mutant subprocesses fail intended assertions (exit `!= 0` after asserting imported mutant file SHA-256) and pass on restored canonical module (exit `0`) |
| Observed | `killed=4/4`; all 4 exited `23` on mutant and `0` on restored source (`wave07b/tmatrix-final/T11-result.json`) |
| Negative control | Each trial explicitly asserts `module.__file__` matches the mutated temp file SHA-256 before checking meta-suite failure |
| Limitations | Offline Python comparator/oracle meta-catalog only; separate from SQL/Flink engine mutants (`T06`, `T07`, `MP-004`) |
| Reviewer status | `PENDING` (advisor review and owner signoff pending) |
| Exact next command | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T11 --wave-root D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b` |
