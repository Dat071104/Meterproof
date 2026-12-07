# WAVE-08B FIX4 receipt

Status: IN_PROGRESS - executed evidence assembled; advisor review pending. G6 PENDING_OWNER_SIGNOFF.
Branch: p6/wave-08-p6. Tested source: `0a9c38f766246b079b416269b1db6a196e4296b5`. Documentation commits are separate. Origin: SYNTHETIC.

## WAVE-08B FIX4 current disposition (2026-12-08)

**M1 CLOSED within the measured caller interval; M2 CLOSED; N1 PENDING for the empirical checkpoint/query reservation.** Tested source `0a9c38f766246b079b416269b1db6a196e4296b5`. Two fresh healthy Phase 3 WAL runs completed with fresh-cut recovery and recorded headroom. Full Phase 3 process completed native0. The 256 KiB checkpoint/query allowance remains empirical and PENDING; no universal WAL/disk worst-case bound is claimed. Earlier FIX3 timing failures remain historical evidence, superseded only by executed FIX4 observations.

The verifier traversed all 8 runbooks: 34 steps PASSED, 0 PENDING, 0 FAILED. Dependent observations: WAL-3 PASSED, CONN-5 PASSED, FLINK-2 PASSED, FLINK-7 PASSED, DLQ-3 PASSED, RVC-4 PASSED. Current-job evidence, if passed, is an actual healthy CandidateJob and its checkpoint REST response. SEC-13 live tests include the positive N1 case and small-budget refusal; native0. N2-N5 and R2/R5/R6/R7 retain their reviewed scope.

M1 propagates the one absolute deadline through optional metrics-role setup, container checks and HTTP alert waits. Compose startup/teardown are excluded; setup, pressure/alerts, invalidation and fresh-cut recovery share 120 s. Async exporter observation owns no caller wait; late read-only HTTP responses are discarded. N1 uses validated 225-row/973,898-byte reservations and fresh post-batch resource samples (k=1), subtracting every intervening reservation before admission. All numerical caps and recovery/alert assertions are unchanged. These controls cover the isolated fixture, not arbitrary writers or hard real-time OS scheduling.

Evidence: `wave08/wave08b/fix4/`. Offline414 and CI-path Ruff/format/Mypy native0. Complete Compose lifecycle C4 brackets rehash every historical file and ledger, 0 diffs. Project-only teardown leaves no project containers/volumes; dataforge is healthy/untouched. Full C3 is not required by the scoped tools/tests/docs exception; FIX1 202/0/0 at `0f6c0942507a070c6a5c98b67bdcffa84c903965` remains historical only.

P6 IN_PROGRESS; G6 PENDING_OWNER_SIGNOFF. Release boxes, owner block and all C1 decisions remain blank; C1 stays OPEN. USD0; no provider/key/cloud calls, openrouter.env read, host JDK, new image pulls, push, merge or signoff. See `docs/gates/G6/WAVE-08B_FIX4_receipt.md` for exact commands, bindings and limits.


## Findings and controls

| ID | Status | Commit | Before / after control |
|---|---|---|---|
| M1 | CLOSED for measured caller interval | 9d52d48 | m1-before.log native1 (5 expected failures); m1-gate.log native0; optional default connection control retained; real30s SQL setup aborted at1.511528s for1.5s configured deadline, including client/OS delivery overhead; persisted series in sec13/slow-setup-control/ |
| M2 | CLOSED | eb18ff6 | m2-before.log native1 -> m2-after.log native0; FIX3 failing stage is fresh_snapshot_read admission and118.952s is last persisted observation, not failure time |
| N1 | PENDING: checkpoint/query reservation empirical | 0a9c38f | n1-before.log native1 -> n1-after.log native0; 225-row reservation973898B, cumulative disk charge refusal; full live outcome and repeatability below |

No second source attempt or cap amendment. The mistyped initial test selector exited4 with no tests; it is excluded from acceptance. All staged controls had asserted native0. Map refresh --stage preceded each code commit; explicit staging and Codex commit trailers used.

## Measured interval, phase wall times and source cut

The clock starts after disposable Compose up returns, before readiness/setup/migrations/role setup. It stops at the final fresh-cut recovery observation. Startup and project-only teardown are excluded. Every synchronous connection/wait on that path gets the same absolute monotonic deadline; there is no separate recovery clock. File serialization and OS scheduling do not constitute a hard real-time execution guarantee.

| Run | Setup | Healthy + observation | Pressure + firing | Catchup + resolution | Invalidation | Fresh cut | Total s | Headroom s | WAL B |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| wal-causal | 1.526014 | 0.525546 | 36.219436 | 0.409637 | 2.575415 | 0.731497 | 41.988 | 78.012454 | 67637288 |
| wal-live | 1.869169 | 0.525229 | 40.719891 | 9.464603 | 3.068106 | 0.822892 | 56.47 | 63.53011 | 67637288 |
| wal-live-repeat | 1.527705 | 0.504865 | 37.295171 | 9.398936 | 2.911688 | 0.859211 | 52.498 | 67.502424 | 67637232 |


Each complete WAL summary binds run_id, initial/terminal LSN, all series samples, exported snapshot ID and fresh slot consistent-point LSN. `wal-drill-snapshot.json` records every recovered row ID/hash and population SHA. Lost-interval rows are present;20 post-cut rows are consumed and reconciled against the full source. Missing-row/zero-message negative controls remain. The old slot remains refused. Never use a failed series as healthy acceptance.

Disk reserve proof: every paused and invalidation DML has its own fresh post-operation disk/container sample (k=1). Before every operation, fresh current WAL and remaining time are checked, and all reservations since the last disk sample are subtracted from both Docker and host headroom. The next sample refreshes the baseline. This prevents spending the same margin twice; it does not bound arbitrary unrelated writers, or turn the empirical checkpoint/query256KiB into a worst-case cost.

## Six dependent runbook steps

Crosswalk: `wave08/wave08b/fix4/phase3/runbooks/runbook-crosswalk.json`. Totals: 34 PASSED / 0 PENDING / 0 FAILED.

| Step | Observation |
|---|---|
| WAL-3 | PASSED |
| CONN-5 | PASSED |
| FLINK-2 | PASSED |
| FLINK-7 | PASSED |
| DLQ-3 | PASSED |
| RVC-4 | PASSED |


The current Flink observation comes from the real held CandidateJob replaying fresh E2E inputs with the pinned healthy JAR. Its job ID/checkpoints response are observed by the actual verifier, then it is released. No dummy job or restored historical checkpoint is substituted. Demo teardown is an actual idempotent down of an absent demo, not a new demo lifecycle claim. The repeated WAL call reuses the same assertion callbacks: both execute healthy/firing/resolved assertions; the alert dictionary retains the second call's latest observations, while each call has a separate run ID, series, snapshot and timing summary. Do not attribute those latest alert timestamps to the first run.

## Executed checks and exact commands

All commands run from repository root with external locked interpreter `.meterproof/uv-env/Scripts/python.exe -B`, external caches/artifacts and plugin autoload disabled. Native logs are under the FIX4 evidence root.

- `python -B -m pytest -p no:cacheprovider tests/contracts tests/unit -q`:414 passed, native0; offline-contracts-unit.log.
- `python -B -m pytest -p no:cacheprovider tests/unit/test_p6_claims_audit.py -q`: claims-final.log; all existing bypass mutants retained.
- `python -B live_driver.py phase3`: phase3-complete.log; full load (3 fresh E2E and3 real T03 recovery trials),10 wrong-rule causal controls, healthy alerts/WAL and repeated fresh healthy WAL; existing n>=20 percentile guard unchanged.
- `python -B live_driver.py sec13`: sec13-complete.log and sec13-all-live-tests.log; both named test modules execute with positive N1 INCLUDED and small-budget refusal. Real slow setup abort and series persistence recorded.
- `python -B live_assertions.py`: live-artifact-controls.log; complete real series validation, breached-real-row/healthy-summary negative control, timing and crosswalk assertions.
- CI-path `ruff check infra core services tools tests independent_oracle pipelines`, `ruff format --check` with the same directories, and `mypy --cache-dir <external> infra core services tools tests`: native0 in ruff-check/ruff-format/mypy.log.
- `validate_overlay.py --target .`, `check_adr_scores.py --root .`, strict `check_repo_hygiene.py --root .`, `git diff --check`: final audit logs.
- Locally pinned Gitleaks v8.30.1 `git` and `dir --config .gitleaks.toml --redact=100 --exit-code 1 .`: native0; planted synthetic negative control native1 expected. Final tree scan after records. Exact AND allowlist unchanged.
- `validate_receipt_hashes.py --ref 0a9c38f766246b079b416269b1db6a196e4296b5`: full G6 receipt revalidation including declared historical Git objects, current tested Git bytes and exact external artifacts. FIX3 fresh bindings stay attached to520f4b2; no binding is omitted.

C4 uses complete run-interval/lifecycle brackets (the reviewed FIX3 convention), not one expensive manifest per nested Compose command. All Compose invocations, including owned drill up/down, runbook restore commands and cleanup, are recorded inside the brackets; every historical file and ledger is rehashed,0 diffs. Main/demo teardowns explicitly target project labels; dataforge-postgres is inspected only and remains healthy. Full C3 scoped exception applies; services/, core/, app.py and migrations unchanged. Historical FIX1 C3 source/result202/0/0 remains cited, not rerun at this SHA.

## Source and evidence bindings

Tested source Git-object bytes follow. External bindings cover exact evidence bytes; the validator log is generated after this section to avoid self-reference.

- `tools/meterproof/p6_wal_deadline.py`: `371ebfa750c600c9af37337ae42793dcdb3ac701a709031a0a1abb633c475258`
- `tools/meterproof/p6_wal_budget.py`: `6e695972030bbbcbc8587f2efeb66611e7545f2c7d84c656a647abac7faa4487`
- `tools/meterproof/p6_wal_drill.py`: `ff976470ae54f0a4358566c3d9473f0f8d00cf2334a20c0999ff90785ea015ec`
- `tools/meterproof/p6_phase3_drills.py`: `8ee5ee43b7a8f5e65a7afa71fc2f13ff13dfa578dffcf93448377d5220c5ddd9`
- `tools/meterproof/p6_exporter.py`: `f851695d6e42ee0666cb288647cf764fe07f1a512b211462ca48b1f9685a5426`
- `tools/meterproof/p6_wal_evidence.py`: `7db62d56ede4db8144ab7af9e21f52fb097b124940c3923c695c8cdec4989eeb`
- `tools/meterproof/p6_runbook_verify.py`: `951b5d2262dd21472d35f0456c5438ec694b8ae541d259b4a5e1e63a64085bcb`
- `tests/unit/test_p6_wal_deadline.py`: `e07681132b5e270db874d7f8761f4b36c6c50cc35d5c334c47244eb0af9acbcd`
- `tests/unit/test_p6_wal_fpw.py`: `6cb58107b653f1be2262cdfa47426d01e8de6cac7643f45f0fdb03e52fe47d03`
- `tests/security/test_p6_obs_wal_drills.py`: `5175a5aefbe67612684153285173be0022925106087c0e1a73cb8460d0858081`
- `tests/integration/test_p6_observability_live.py`: `b30728afb8ac4a586bc636e2dc3965937b90fea29b3eba2a600b37376468a1d9`
- `wave08/wave08b/fix4/m2-before.log`: `f9933f119eae2f95361128765c457a64fe0112546bd763208fa2803678224cc9`
- `wave08/wave08b/fix4/m2-after.log`: `fe13d43a6a2b1284dc629b16b8742334ceab2be4c30d95eff1e4d3817010c9f7`
- `wave08/wave08b/fix4/m1-before.log`: `add942ae8b2c6ed0b06dd7219362649f985ab5b07c4de9ec55e55e42bc1cd8f4`
- `wave08/wave08b/fix4/m1-gate.log`: `c203007c2294d06ef93bd85b95f061dbb4a2bf585762753e14e4da98bf02ebfe`
- `wave08/wave08b/fix4/n1-before.log`: `a93ce2bd0f5ec0246c32103e9d8015eef7897b7f2d5a0b13ae4a091b3f2df561`
- `wave08/wave08b/fix4/n1-after.log`: `2ed4cff71695639378a774a4b837f064f00d261c747d13ca48d0959b8e335ea2`
- `wave08/wave08b/fix4/offline-contracts-unit.log`: `7d02e2ad53788d1fa79b7eae70a51c0b9f278bd2ec1fd9add9775df4231c87ee`
- `wave08/wave08b/fix4/ruff-check.log`: `69c629710a3f02b9f1d1fba39312561da6c30d42c42606972f8a51a99c3619bc`
- `wave08/wave08b/fix4/ruff-format.log`: `ed98ad0e967ed0f0cdc1e28d49c0be6d4e9c2bf676978407d51c6fef1946c315`
- `wave08/wave08b/fix4/mypy.log`: `eadc4a5802526d8657302552ee36cc4860abbe9d3af7192cce58f3bdd68d0cf4`
- `wave08/wave08b/fix4/phase3-complete.log`: `561b26113f3b5a7b16ce7edc0494b6a296d0f75139d6bc9305a71dc0d9bfe0d1`
- `wave08/wave08b/fix4/sec13-complete.log`: `f5c27f6efe8f46567fa3be3da8f92c2c254757dce885b00ea697327d6e2092fc`
- `wave08/wave08b/fix4/sec13-all-live-tests.log`: `d9aaf9727713bb58bb65181ab47d41954f7f6e2859220cef28805d0227ea61fa`
- `wave08/wave08b/fix4/live-artifact-controls.log`: `f827c76de36840ed8f9544bf320dd0fcb5961df6eefe46253db9bb09db1b1ffe`
- `wave08/wave08b/fix4/phase-timings.json`: `799f8bea4622e9021108ab7fc6e17a8a8d4fb4187163e909d8590ec1d2821ea0`
- `wave08/wave08b/fix4/runbook-counts.json`: `c50e1ad2e30fbcf54371e6bb8168321c2282d109c9d8f8c8a462cb95c5bd6fef`
- `wave08/wave08b/fix4/live_driver.py`: `52439fad5fba2ed44b4fa4a1abcb5dada5b85728cc0eb918ab9fcb55b6397c81`
- `wave08/wave08b/fix4/live_driver-phase3.py`: `317468f9a949af72df594fd7e53d556ad80b955059ad8d4b06e81a82c497546f`
- `wave08/wave08b/fix4/sec13/slow-setup-control/outcome.json`: `9d9cc231e88ddac3c6e4f4c0c28b15c5610c5b60d029452f959e609c5c6196b3`
- `wave08/wave08b/fix4/c4/phase3/after-run.json.gz`: `0666af0c8670d2bf8a91c09c469031ec75a3d8a8e4604283ec66482b49ffbec6`
- `wave08/wave08b/fix4/c4/phase3/before-run.json.gz`: `c6deae09ba61ca37ec8e929b1b1a90a7b30a782e104f447462e6287388f4392d`
- `wave08/wave08b/fix4/c4/phase3/compose-commands.json`: `d1bbf74203f0eabdf63044ea3997fd2703ecf84b7be3d21d7a75052deb74096c`
- `wave08/wave08b/fix4/c4/phase3/outcome.json`: `76546e3f344071bc280fb32619015d2c4891f51e7b3c470801e2f084f28d463f`
- `wave08/wave08b/fix4/c4/sec13/after-run.json.gz`: `0cc037874209a7888a4772a72e247af3724e3095156386090c7d903bddee4450`
- `wave08/wave08b/fix4/c4/sec13/before-run.json.gz`: `cb754c61803e84c68e2a5ef6ccdc5714c70385c7385198dc7650dcc233065e1a`
- `wave08/wave08b/fix4/c4/sec13/compose-commands.json`: `d2d5f16525e64fa34db07d78804cb06b3dfc45c064c9f7bfb029bc969855697c`
- `wave08/wave08b/fix4/c4/sec13/outcome.json`: `6830c612d74f0e84d63d6686d24d1e0eb4cdcbf82ec41d6227d30ea55ef3c3e1`
- `wave08/wave08b/fix4/phase3/wal-causal/wal-drill-summary.json`: `eeba7a05b5a6833e62afd04481edd6765ba6a469129154f07c3bfeacdcc597c9`
- `wave08/wave08b/fix4/phase3/wal-causal/wal-drill-series.json`: `66cd5567711fe86fb2ababc105632f91bd4bccd7d7eb010ed0d59e47c6a4ebf8`
- `wave08/wave08b/fix4/phase3/wal-causal/wal-drill-snapshot.json`: `0ef85ca4af31614d8d1029ed024ead87632a0a53640838c730da62b9fb06d1bf`
- `wave08/wave08b/fix4/phase3/wal-live/wal-drill-summary.json`: `870fc7ea8fcfccc97bf2462b86fc5a0d03ff40838af245ae56dbf19b8795fdf3`
- `wave08/wave08b/fix4/phase3/wal-live/wal-drill-series.json`: `e69d82b8f9195c6c11318499ef3251bf4deff95a4c9977a61a859eac99471f18`
- `wave08/wave08b/fix4/phase3/wal-live/wal-drill-snapshot.json`: `ff81b9a0f3319cb15b335a44267b050d5c0f9e50de09df600f5595e82ce7d0e9`
- `wave08/wave08b/fix4/phase3/wal-live-repeat/wal-drill-summary.json`: `91ae44b65172de5635b063a28773cfd51470d36965a37e480bb02ba048529772`
- `wave08/wave08b/fix4/phase3/wal-live-repeat/wal-drill-series.json`: `9f6af9c7122d329121331f68e87e7c9d75610328283d54972a51e8a146a08686`
- `wave08/wave08b/fix4/phase3/wal-live-repeat/wal-drill-snapshot.json`: `ff81b9a0f3319cb15b335a44267b050d5c0f9e50de09df600f5595e82ce7d0e9`
- `wave08/wave08b/fix4/phase3/runbooks/runbook-crosswalk.json`: `4b356f8a8224c9fa816f120ffb2a34b660779e816f34d3e9208163edd9c72261`

No owner acceptance, waiver or gate PASS is recorded. Residual empirical reservation and C1 decisions require advisor/owner disposition.

## Additional final audit bindings

- `wave08/wave08b/fix4/claims-final.log`: `9bffa519d99445bdae6b653e8c8807bd48ec9b421a550973207e6ff2ed095bbf`
- `wave08/wave08b/fix4/overlay-final.log`: `3f8f4e03cb037880052fdd6bfd2f9d3788c6b81505c3a71ef07a9e38506fd973`
- `wave08/wave08b/fix4/adr-final.log`: `cfc4a6152b2430d628ccb185af781e1fbbc01f94de5563cdad480490f79175ed`
- `wave08/wave08b/fix4/hygiene-final.log`: `fe6a37390385c2889b760d3d9cd265bd4ec4a5f3b5531e9c586bd19d83538435`
- `wave08/wave08b/fix4/gitleaks-git.log`: `7afafeb7269254f4024e2676a8ce893c50f63b7ee6c9e4a825b57e0a699d4c1c`
- `wave08/wave08b/fix4/gitleaks-dir.log`: `72c34271bf37222758ff6651d0b43b061320d2ba5259dfc3575507162dff53c4`
- `wave08/wave08b/fix4/gitleaks-negative.log`: `774ff29ecc51ca89897c74fe918cffb346b84ce1fc6dd6576abb0cf0bd5cf929`
- `wave08/wave08b/fix4/validate_receipt_hashes.py`: `3fb10b87650d2f0624f2459771d69981074339876654d92fa1a86f1d052a774a`
- `wave08/wave08b/fix4/live_assertions.py`: `6208d9c2d135364fec6a11bbce3104e23f21d299a525cc5bae27825dd18e1ccc`
- `wave08/wave08b/fix4/runner.py`: `46eb09f82f2fbbea7f034395371803cf3083ce82effade857f1d0369c1e1603e`
- `wave08/wave08b/fix4/fast_manifest.py`: `1cd9d43edbc6fd4d78d671747e5e4198206a1af608b1aadde1c78c6b0209b291`

Final full receipt validation follows these bindings. The final Gitleaks working-tree scan and post-commit history scan are gitleaks-dir-final.log and gitleaks-git-final.log; their logs are external and are not self-referential receipt bindings.
