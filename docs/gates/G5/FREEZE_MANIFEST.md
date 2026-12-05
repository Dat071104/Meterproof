# P5.3 Freeze Manifest (WAVE-07B E6 / R6)

- **Successor Freeze v4 Commit (Amendment 1, test-only):** `20c7ea0e4657bc96d88a81315d437c5c76a707bf` (`20c7ea0`; docs receipt commit `911da8c` retained ahead of `2a4a2c7`; `core/`, `services/`, `independent_oracle/`, `pipelines/`, `infra/`, `contracts/`, `tools/`, `tests/fixtures/`, `tests/mutation/`, `tests/fault/` 100% byte-identical to `2a4a2c7`)
- **Freeze v4 Tree SHA-256:** `2ef12ac55ae1db6ab67fdf28931f0fd2a0d6402833589f73232db9829a4efb03` (`wave07b/freeze-hashes-v4.json`)
- **Amendment 1 Test-Only Changes Since `2a4a2c7` (re-verified via affected full integration rerun: `165 passed, 0 failed, 0 skipped`):**
  - `docs/ops/prompts/WAVE-07B_AMENDMENT-1.md`
  - `tests/integration/test_dbt_reference_cut.py`: `1b39570878b41f09f0d2c26b4f27335594cec240de9c8c8a7c1dd5d7a34b5987`
  - `tests/integration/test_dbt_seed_fixture.py`: `1df73ccc76414772c927190d646b1c30c6e7145a924bb2b33748fc292be35a9d`
- **Prior freezes preserved:** `eae41194a4366f0841081946a6024766e3ab48cc` (`eae4119`), `0e4d74a3395c04d96c5e5f5320ff89a24400382e` (`0e4d74a`), `8804c7479b9f0942af14fe14843b17aa06ff0b75` (`8804c74`), `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` (`2a4a2c7`)
- **Freeze v3 pre-freeze commit:** `39d0a6002667173596f8f6c789834d00a04808ac`
- **Executable/fixture/patch tree SHA-256 (v3):** `f6b3cf4edaa2b4bea4eccfa0dde2a49e9302f74465687ce6b4d9ce4c79fe7029` (`wave07b/freeze-hashes-v3.json`)
- **Pinned healthy Flink JAR SHA-256:** `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f` (`D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/java-postcut-after/meterproof-flink-candidate-0.1.0.jar`)
- **Change from `8804c74` to `2a4a2c7`:** `tools/meterproof/p5_tmatrix_live.py` (`run_t01` sealed bundle copy via `verify_bundle` + temporal `business_verdict` alignment; `run_t02`, `run_t04`, `run_t10` unchanged and passed at `8804c74`; `T08`, `T09`, `T11`, `T12` unchanged and passed at `eae4119`).
- **Tracked files hashed (v3 core inventory):** 286 (`+1` amendment file in `v4`)

## Key Artifact & Patch Hashes

| Path | SHA-256 |
|---|---|
| core/comparator/ARCHITECTURE_BOUNDARY.md | `89fef90be1ff641a16d1e032219805540acdb69682da1d167f4531e5ab23ac8f` |
| core/comparator/__init__.py | `2f4bb5228f8bb03927ee9fc2ea2c4e02dce042758e7d58b9a1dfb7f00fbf78f7` |
| core/comparator/p5_diff.py | `5ea727fdcf0d9133481167abd13bc98d05fab6dd9bdb0e6b5ced2cb803445506` |
| core/comparator/p5_preflight.py | `1ba8b093d1bd26be8a975166658dbc72860dfdb7d13453dc5c9837bae8aceede` |
| core/comparator/p5_result.py | `0a87330c331db98fb21a31ac754bcd5a730be2b86d200498d20ea88780e72348` |
| core/publication/coverage.py | `01e9a542e2d7bf93782b3606c65afe348a1faa33f7749625c7f53cd337027971` |
| core/publication/publisher.py | `4112856c4ff9c657889d49e8f4aa609d7557b7ade46b54bab8f09fa34881ab43` |
| core/publication/verification.py | `ee319e1d55d6976c05b20a35428769775ed7fd0ce134ee5db97a0eebc1f68ba2` |
| independent_oracle/ARCHITECTURE_BOUNDARY.md | `7617acef28f5d1c0c0e820e052eb5f480baf1d5ddc9dbef58bbe5a94ff869d8c` |
| independent_oracle/__init__.py | `09db4a56ea23157bd9cd1856f600dc05cf144847c1cf65590fe1feccceea0cb2` |
| independent_oracle/oracle.py | `4f580f8f4d2c60d31d13c5c117e6922c3b6e5f7fab16086c6acfb9c3dc131baf` |
| independent_oracle/temporal.py | `2280f3b0b0ff9d293ba40a4cc526a9c11b1626a3c313185f7d37733056e167ad` |
| pipelines/dbt/models/facts/fct_billable_units.sql | `654c9594743aca25efed238765a1c47769dfef9f034ad89db629a15e9e1bf2e4` |
| pipelines/dbt/models/facts/fct_customer_charge.sql | `a40e95349060ca575432697e21dcbb85daae7cd00b88642b2a5313b80fd166ef` |
| pipelines/dbt/models/facts/fct_provider_spend.sql | `fd7ecab49131b1391a6db11cfc935463218cab1966d57ca8a2d8b314c85e7472` |
| pipelines/dbt/models/intermediate/int_candidate_origin.sql | `717ca9eb4b3422dc6d5cf929764fbe845506033298702ece97bc658288f3de86` |
| pipelines/dbt/models/intermediate/int_candidate_receipts.sql | `e2611bec8da86221a7f16b1fc92242d5f30240a4a30191d9095d8db30fc9cbb7` |
| pipelines/dbt/models/intermediate/int_candidate_scope.sql | `160a591e7a3fe87a1e86d19a0a24ee749f2721350c62f535a16a913e459a17cf` |
| pipelines/dbt/models/intermediate/int_candidate_source_exclusions.sql | `2f7cf25055c096d91afd66da89faa52d2d1dd1acd94cc1164af37991f1d96059` |
| pipelines/dbt/models/marts/mart_candidate.sql | `c6287ee4a41d16ce9ca8b930397d064f6544d4e579857333650af32372ac2969` |
| pipelines/dbt/models/schema.yml | `57de72707534e53f07ba565140cd220e3dec17ce6b10a421a67057595344d90d` |
| pipelines/dbt/models/sources.yml | `e1c131575bc003b303528d7ec1a82b9591d8d00e83c916ff3757ea095425f9c4` |
| pipelines/dbt/models/staging/stg_invoice_imports.sql | `de00b54f514b2dc70a92dd2efbeeaf64eab0f7845b09d7fa33e38e24dddc66c6` |
| pipelines/dbt/models/staging/stg_outbox_events.sql | `072cbc3d5a2f15b13ef238df17b8f8ba7138c652e06fa976d9d4ef2032fcb787` |
| pipelines/dbt/models/staging/stg_price_policies.sql | `b332500fea0dd56ee312e1aec66738fbef7631e348498c63b65a112140b618e1` |
| pipelines/dbt/models/staging/stg_provider_attempts.sql | `03739c39acd785d010c04812f6f0f2ce0bcccef9e25e3fe4161bb9ac42a4bada` |
| pipelines/dbt/models/staging/stg_provider_observations.sql | `8176a5534d8c7dc320e266cfc9988f1a3a29f2218a9d3d79d5df45bb2e4f717f` |
| pipelines/dbt/models/staging/stg_request_intents.sql | `647d5ec218d6e63b733fe80fbb115bebde30f0f31e45269b562719e2a3a08863` |
| pipelines/dbt/models/staging/stg_source_manifest.sql | `3483b1f0017b69e810f9e1dbac31f620888b931804f7f406e1121882da5b7c67` |
| pipelines/dbt/models/staging/stg_source_receipts.sql | `0ca7659784e5b8054eba2cb1b5ff778718288c32f4c25fe4f3e317cec65183bb` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/CandidateEvaluator.java | `6b2439f6b71000f29ddd3f421071bdaac48cbefa6df253097f0714e86b675dab` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/CandidateJob.java | `f25a99ec49b319841255367be5a240565507d650f5511c093e3f2f776c36495d` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/CandidateOperator.java | `7a35d41c8509a56751b892560cb20f28dbd7db4b661b5309bc4030a04539e0e1` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/CandidateResult.java | `bb6aba9d177e02ee59247313c8387d60301d0e5470586e87c293453ff74d16b0` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/CandidateSources.java | `2922f8f5b2a3757f79cc560d59ac2b2da6a19cf57584bc81d8424fb02b2bf918` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/CheckpointCompatibilityProbe.java | `e091a9a0947b2ad9ab80cb575de36225cf81bd6124ca17fddabfc862f8d1fa61` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/CheckpointGatedKafkaSource.java | `18319b14edb533907e035b712570c293b9fd2f84515f2926d0201e8f819a077f` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/CompletionFiles.java | `1257ac82f24f6dd546b6fa9500ed215b944825f22846d794a899c6677da496fc` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/CoverageClosure.java | `4de02c522692d61b6aa1298a016755ec48c76ba4dbba11f5651857551666134e` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/FrozenReceiptSchema.java | `993312bdc78922968de1a5ceb28f962357c382e695f77f89a94a552b37d946f9` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/JdbcCandidateSink.java | `6d02c36de8105929f78cb7eaad99fe346e43155ef357ef8146084b7a231fda79` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/JsonSupport.java | `9bfe0c3f022ee3f2041aac2c3f5c688245adad603b7807182f9cab15c7c28d85` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/RawDeserializer.java | `1745235f51ea333799e3ef8db8da126d4c5a87982bc45fa08bc69521c96ae83f` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/ReceiptValidationException.java | `598e23d2a928ffadf12d9edcf9635ab93a12a1b0b6878faed1561fa63a7eb055` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/ReceiptValidator.java | `131733e6f4d5447cacd9a3a369fe89deef4e09b9be7d5a1c93df56beebdd036e` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/SidecarConfig.java | `0bf45799dfa6852d0911e18840b39a1187d9a0bee9ca9ff47800238aa75b1972` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/SidecarValidationException.java | `6ff106ae9470b78a542f351e9aa2745af08ed44403e2df43b0b02d92f884f0e3` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/ValidatedReceipt.java | `ecd4c97299acaca4691954110b4750f484ffc05701a0231b8ae1d140f971a9d1` |
| pipelines/flink_java/src/main/java/io/meterproof/flink/WatermarkAndClosurePolicy.java | `13d884ba5e79715f8eaea1d072317cc42eb0d3f4dd8566264c1c4b5c0ce78ab6` |
| tests/fixtures/p5_mp004/mp004_incident.json | `8254c7ea59896823db1f934ee6c9b6ff6093ac0157619eaa9723fb7aa4b0299c` |
| tests/mutation/comparator-always-equal.patch | `fbb29cb755e71aed57f235c36aeda06fb4dc57445cdd227ee217c2d29b26594c` |
| tests/mutation/comparator-ignore-money.patch | `13e1daa251635cc15f5d37f534fdf77815b8ead178e28c5466f31cfcc1417822` |
| tests/mutation/flink-drop-late-admitted.patch | `1b14603b0da70af3db18653f41c92e1f6d69bbbd491af7f87ffc8e4b893a5c6f` |
| tests/mutation/flink-reverse-anchor.patch | `8d9eb8e3c243346fe714fe70fcd274319fe86d75ae75bb75e259983247242575` |
| tests/mutation/flink-skip-supersede.patch | `bfe6fe2a53b15e8e988b144c6f4c82753929cebfe03fad65cff4a6381d94d50f` |
| tests/mutation/mp004-sql-pricing.patch | `16fb3363b5533cabb8ef43ddf0a9f658e6c9122f54dd7e06ef9c558a2ce697df` |
| tests/mutation/mutants.json | `f811b7bdb4be1c58893b2b6577853bbcc989b9553a69edd9cf6dea39d88a88d9` |
| tests/mutation/oracle-inverted-period.patch | `1ad6a37a9d21a6251a87d19776ce1a8ebd04592360e181d13d401c6d5af55410` |
| tests/mutation/oracle-wrong-rounding.patch | `2267d2385991d9aca61eae6b9dbed28a604fb68d45214f3e8f2076e7ad67e0a9` |
| tests/mutation/p5_mutants.json | `508eb03f0650dba541e3b5b91c1e2923477e252f420d8df723d3fcfe051a6965` |
| tests/mutation/sql-bill-attempt.patch | `44ef01411fe2c0fb804a98489f27a14b1958fa6053d88dd2e2c0f98d2eb3ee17` |
| tests/mutation/sql-closed-end.patch | `a9541f88cee35ae43639049fc6bbb82aee3fe12ff3f5d07b9087add3085e78f7` |
| tests/mutation/sql-round-half-up.patch | `30c0458f02abcc4cfa4878e8945e24c26358a28e662a532a638d0154a5f66937` |
| tests/mutation/sql-wrong-revision-key.patch | `c9aa6cd48a6da6a7dce0c93c26f1c46449296c437d8fc4c216bd101afa52d4a3` |
| tools/meterproof/p5_execute.py | `8b9616f5321e9429dd1cf08a804d1abd148db172b7f897a36c652c73011ad5c6` |
| tools/meterproof/p5_manual.py | `15e28657a426fc45d7af91c70e74a6fdd5bb261468e307a8f131dbc561c57b30` |
| tools/meterproof/p5_mp004.py | `7b27ef00bec3fff186a055658189bd15022bd9c3576b4ed88c78d5167ca85dbc` |
| tools/meterproof/p5_mp004_capsule.py | `880cb82b58060728fc5e71dce55ed44ddd57382e932462ee7e2928ebed51feee` |
| tools/meterproof/p5_mp004_support.py | `cca6c6413f18e3ab749c8b4426ad2f75fba82d3dd8e8d49cbaa75dd08c75c342` |
| tools/meterproof/p5_mutation_adapter.py | `75f7e3318b08429043a68e4b7143f1a6ecca19cfdf6a70ddaac487bc10265f44` |
| tools/meterproof/p5_mutation_support.py | `f411365b89d82d0b88b69182c3e51addf5e9e0d06862826d38f7336c1ce33978` |
| tools/meterproof/p5_prepare.py | `1dfda8712e1c50e977d0552c1d1e05792893f5f3727685b9ec751ea01b9fc139` |
| tools/meterproof/p5_proof.py | `9c26466405b5c01045633a7e194b528dc26cfe9e0754c283e02a23e9b910e541` |
| tools/meterproof/p5_testcopy.py | `425bb1e56385b8ab48a7fe6521275f2f73c4736678e8c6b42446b4e3e0253f02` |
| tools/meterproof/p5_tmatrix.py | `e18286d4ac42bc6cdf40cdf7e952a1ada6db1266590d42a917b1852a0b974627` |
| tools/meterproof/p5_tmatrix_live.py | `93fc2170bb228215c53597bc4a6407960431b4b0d1c9fdd1fd401696d6cdaf8b` |
| tools/meterproof/p5_tmatrix_mutants.py | `89f4ec2adb7f13a8afba046aa6fd31216b32ed493be35bd58ad2aaa4ab008474` |
| tools/meterproof/p5_verify.py | `464236ac5197328972af5486dcdc99326b649bb7b4a4dbf4a17910ce97183d79` |
