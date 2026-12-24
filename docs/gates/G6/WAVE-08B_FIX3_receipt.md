# WAVE-08B FIX3 current partial evidence receipt

Status: IN_PROGRESS - N1 and dependent live observations PENDING; no gate acceptance.

## WAVE-08B FIX3 current disposition (2026-12-08)

**N1 PENDING; N2, N3, N4 and N5 CLOSED within their documented scope. Full live acceptance is incomplete.** The one authorized FPW fix is retained at `520f4b285c509f26aec7f8c493e74bed2818bfcd`: 37 targeted unit tests, 406 offline tests, CI checks and fresh standalone WAL controls passed before commit; standalone measured 69,858,776 bytes in 70.543 s with a 918,480-byte batch reservation and C4 zero. The later full healthy-rule run FAILED native1 at the shared deadline before fresh-cut recovery completed. Last persisted sample: 118.952 s; max paused delta: 172,184 bytes. A causal run completed in 116.988 s. These passes do not override the full-run failure. No second N1 fix was made. The checkpoint/query 256 KiB reservation also stays empirical/PENDING; no blanket hard-bound claim is made.

The remaining verifier traversed all 8 runbooks: 28 steps PASSED, 6 PENDING, 0 FAILED (see actual crosswalk). Missing healthy-alert artifacts and the absent current checkpoint job on the restored stack remain PENDING, not reconstructed as successful observations. 8 fresh independent live tests passed; the exhausted positive N1 case was explicitly deselected and its real failure retained. Published history was restored from the real consistent SYNTHETIC archive only to finish independent procedures, with no new publication/comparison claim. N2 validates complete causal-run samples and rejects the breached-series/healthy-summary mutant; it does not label the failed healthy series PASSED. N3 option(b) keeps every mutant rejected. N4 documents exact explicit-password `create_cdc_slot=False` rotation; N5 fixes the external exact AND path/secret condition, config unchanged.

Evidence: `wave08/wave08b/fix3/fpw-attempt-20261207/`. All completed C4 comparisons and project teardowns report zero historical diffs; final project resources are absent and dataforge remains healthy/untouched. Windows termination 1073807364 is not a pytest verdict; earlier interrupted runs are incomplete history. Historical FIX1 procedure-completeness and FIX2 R1/R3/R4 completion overclaims are superseded. R2/R5/R6/R7 are retained under their reviewed scope.

P6 IN_PROGRESS; G6 PENDING_OWNER_SIGNOFF. Owner boxes/signatures/C1 decisions remain blank, C1 risk OPEN. Full C3 is not required by the scoped P6-tools/tests exception; FIX1 202/0/0 at `0f6c0942507a070c6a5c98b67bdcffa84c903965` remains historical only. USD 0; no keys/provider/cloud/JDK/pulls/push/merge/signoff. Current evidence and limitations: [FIX3 receipt](WAVE-08B_FIX3_receipt.md).

## Historical STOP and earlier controls (disposition superseded)

Status: IN_PROGRESS - STOPPED; N1-N5 PENDING; no gate decision.

## WAVE-08B FIX3 current disposition (2026-12-07)

**STOPPED; N1, N2, N3, N4 and N5 are PENDING.** This supersedes FIX1/FIX2 closure claims for R1, R3 and R4 and any SEC-13 completion claim below. R2, R5, R6 and R7 remain closed per the FIX2 co-advisor review; accepted controls are not reopened. G6 remains unsigned, PENDING_OWNER_SIGNOFF; this is not gate acceptance.

- N1 (`b20f299`): deadline and preflight-persistence unit controls passed (19 tests including existing observability units). The 256 KiB checkpoint/query allowance is an empirical reservation, not an enforced worst-case bound. SEC-13's checkpoint WAL hard bound remains PENDING; the changed live path and small-budget live control were not rerun. Only items with demonstrated enforcement can be called bounded: the paused DML allowance is at most 1 MiB and each switch allowance is one live WAL segment, within the intended 128 MiB / 120 s drill limits; fresh live evidence for this source is still required.
- N2 (`126ee36`): per-sample, run identity, LSN and terminal-summary validation has unit evidence (29 tests including existing observability units); live artifact verification is PENDING.
- N3 (`9e5a445`): both new negation bypasses and the retained mutants are rejected, but the public-text scan fails on the legitimate enumerated limitation in P6.4. Attempt 1: 2 failed / 17 passed; attempt 2: 1 failed / 18 passed. No third attempt is authorized by this order. R4 closure remains PENDING.
- N4: credential-runbook invocation correction not attempted before STOP; PENDING.
- N5: external FIX2 R7 path correction not attempted before STOP; PENDING. The actual ratified config remains the AND of `^tools/meterproof/p6_phase3_drills\.py$` and `^MeterproofApi429Rate$`; `.gitleaks.toml` is unchanged.

Evidence: external `wave08/wave08b/fix3/n1-before.log`, `n1-after.log`, `n2-before.log`, `n2-after.log`, `n3-before.log`, `n3-after.log`, `n3-after-attempt2.log`. Source checkpoint `9e5a445` is not a fully verified release; documentation closeout is separate. Full C3 is not required under the scoped FIX3 exception; FIX1's 202/0/0 at `0f6c0942507a070c6a5c98b67bdcffa84c903965` remains historical evidence only. All required FIX3 live/SEC-13/runbook/full-offline/CI/scanner reruns are PENDING. No Compose run occurred, so no FIX3 C4 before/after pair or teardown is claimed. USD 0; no resources created or changed.

RESUME_POINT: advisor must authorize further attempts for N3; then reverify git/resources, correct the explicit limitation-list grammar without excusing unrelated negators, and run `python -B -m pytest -p no:cacheprovider tests/unit/test_p6_claims_audit.py -q`. Complete N4/N5 and all FIX3 live/static/hash checks before favorable review. The failed N3 attempt was inadvertently committed; this is a process deviation, not closure evidence.

## Executed commands and outcomes

All Python test runs used the external `uv-env` interpreter, `-B`, `-m pytest -p no:cacheprovider`, with output under the evidence root above.

| Command selector | Test result | Observed | Log |
|---|---|---|---|
| `tests/unit/test_p6_wal_deadline.py -q` before | failed | 3 failed | `n1-before.log` |
| `tests/unit/test_p6_wal_deadline.py tests/unit/test_p6_observability.py -q` after | passed | 19 passed | `n1-after.log` |
| `tests/unit/test_p6_wal_evidence.py -q` before | failed | 10 failed, 3 passed | `n2-before.log` |
| `tests/unit/test_p6_wal_evidence.py tests/unit/test_p6_observability.py -q` after | passed | 29 passed | `n2-after.log` |
| `tests/unit/test_p6_claims_audit.py -q` before | failed | 2 failed, 17 passed | `n3-before.log` |
| same, attempt 1 | failed | 2 failed, 17 passed | `n3-after.log` |
| same, attempt 2 | failed | 1 failed, 18 passed | `n3-after-attempt2.log` |

Local Ruff format/import fixes were run on changed files; no complete CI-path static run is claimed. N3's remaining false positives were two processing/coverage terms in P6.4's existing enumerated limitations sentence. Preserve this legitimate sentence when fixing the grammar; do not weaken controls or public disclosures. No source write followed the second failed control.

Skills read: `ai-agent-workspace-pack/build-team/SKILL.md`, its `PONYTAIL_RULES.md` and `SELF_REVIEW_CHECKLIST.md`; `ai-agent-workspace-pack/repo-hygiene-team/SKILL.md`; `.agents/skills/meterproof-failure-drills/SKILL.md`. Governance: ordered FIX3/FIX2/FIX1/dispatch/amendments, root/pack AGENTS, START_HERE, TEAM_ROUTER, project entrypoint/status/workflow and session/handoff/REPO_MAP.

## Source and evidence bindings (STOP checkpoint only)

Source objects at `9e5a44573dc2c7728ffbeffaa99f82e5d27a662f`; external files hashed as recorded, not treated as successful acceptance. Historical receipt bindings remain attached to their original source SHAs.

- `tools/meterproof/p6_wal_deadline.py`: `d8d55150bc9ee24626968a77616839e6ffdd38a98405abd3adb295a42472851e`
- `tools/meterproof/p6_wal_drill.py`: `9acaeddf4a246de01e9368cebc9fe808ec9cf5019ccbbb9c4dc109ce5a296f76`
- `tools/meterproof/p6_wal_evidence.py`: `7db62d56ede4db8144ab7af9e21f52fb097b124940c3923c695c8cdec4989eeb`
- `tools/meterproof/p6_runbook_verify.py`: `951b5d2262dd21472d35f0456c5438ec694b8ae541d259b4a5e1e63a64085bcb`
- `tests/unit/test_p6_wal_deadline.py`: `a550e35bff3975f62fe62820fc3d99e818ca5add09d69a3d5682104650a53687`
- `tests/unit/test_p6_wal_evidence.py`: `88c94ff5b8b555bc8696b09c221705344ab2170fc4b73f487ac7fa4de1d06557`
- `tests/unit/test_p6_claims_audit.py`: `342e420c13624649773e298bb8cf9f40399d97d16e386819b9a9a3acde0fec34`
- `wave08/wave08b/fix3/n1-before.log`: `08c46d8c157b33fd08ce0d5fa7c0a0fa69871bf9e318e7cc9a8c1ca2510f830c`
- `wave08/wave08b/fix3/n1-after.log`: `57ea470d03ba43a527ce10ae23b3b2582cca3a6fe31452d9bc1847b9809ae399`
- `wave08/wave08b/fix3/n2-before.log`: `a30f2f8e197b55a70b7de8d1fc64b0b1a1244950cb02b94f44e6532c4e6c76fb`
- `wave08/wave08b/fix3/n2-after.log`: `4ffb8be58c20ca90c011724476c121f17a1db1b7aab7209c758f4cbdb5520c57`
- `wave08/wave08b/fix3/n3-before.log`: `7f574085a68ec7fcffa1240c1ee49ff0c70e81094e5e0ceb0f2c2c6747579059`
- `wave08/wave08b/fix3/n3-after.log`: `f97aed0a0583e6f2608633e88ffa5aec178f6bc1c285834591fb89465635f54f`
- `wave08/wave08b/fix3/n3-after-attempt2.log`: `12cb539cbba30128dabc8c035a615f36f54a1bf3e48951786316624612e1ef00`

## Evidence limitations and closure records

The native pytest exit codes were not captured separately from the PowerShell command chains; counts above are from the actual pytest logs. Do not treat the shell aggregate exit as the test exit. An unconditional command chain caused the premature N3 commit; future runs must gate staging and commits on a captured native exit and passing assertions.

Closure Receipt:
- CURRENT_TASK.md: updated with this stopped task, pending controls and resume point (gitignored session memory).
- SESSION_BRIEF.md: updated with source checkpoint, failed acceptance and limits (gitignored session memory).
- IMPLEMENTATION_LOG.md: appended FIX3 commands/results and process deviation.
- PROJECT_CONTEXT_CARD.md: updated current disposition, superseding historical closures.
- DECISION_LOG.md: DEC-0029 records empirical reservation and attempt ceiling.
- RISK_REGISTER.md: RISK-0026 records pending live acceptance and failed audit.
- REPO_MAP.md: refreshed and staged before each of the three source commits; not regenerated for docs-only stop commit.

## Amendment 1 resume - N5 report correction

The external FIX2 R7 bullet now records the exact AND condition: `^tools/meterproof/p6_phase3_drills\.py$` AND `^MeterproofApi429Rate$`. Config unchanged. `fix3/resume/n5-before.log` records native exit 1; `n5-after.log` records native exit 0. N5 CLOSED. The stopped snapshot above is historical and superseded by the amendment-resume evidence.

## Amendment 1 final evidence - authorized FPW attempt, partial acceptance

N1's FIX3 fix attempt is exhausted. Keep source520f4b2 with its tested scoped improvement; no additional source fix or failing-code commit occurred in FIX3 after the subsequent full-run failure. The full healthy-rule failure is native1, not the earlier Windows termination. The database deadline aborted pre-operation admission for `fresh_snapshot_read`; 118.952 s is the last persisted observation, not the exact failure time. The missing terminal healthy summary is not accepted as complete evidence. Standalone and causal successes are separately labelled. FIX4 results, when available, supersede this historical disposition.

All8 runbook procedures were invoked with actual SQL/HTTP/subprocess output. Restore used the actual consistent synthetic published-history dump, not invented rows. The verifier was intentionally given no healthy-alert summary because that file was never produced. Pending alert/job observations are not fabricated from marker lines. Complete causal WAL evidence is provided with its own matching run identity/path; no healthy-series substitution. Final teardown includes an idempotent down of an already absent demo stack and does not claim a new demo lifecycle.

The source and test controls at commit time passed before staging. The later composite failure is retained as N1 PENDING. N2 real-series negative control native0; N3 authorized option(b) native20 passed before staging with all mutants; N4/N5 before1 -> after0 documentation controls remain valid. Fresh independent live follow-up executes8 tests, explicitly deselecting the already failed/exhausted positive N1 case. This exclusion is disclosed, not counted as a pass.

The old63-character docker-stats binding was corrected from exact artifact bytes. Full receipt validation checks historical bindings at their declared Git refs and current bindings at the tested source, plus external exact bytes.

### Fresh source and artifact bindings


Tested source: `520f4b285c509f26aec7f8c493e74bed2818bfcd`. Origin SYNTHETIC.

- `tools/meterproof/p6_wal_drill.py`: `b6b6677f3074c2c3996e5a27d7b347488effd9d227f1292d8ccd9c5ba2297e8a`
- `tools/meterproof/p6_wal_deadline.py`: `d8d55150bc9ee24626968a77616839e6ffdd38a98405abd3adb295a42472851e`
- `tools/meterproof/p6_wal_evidence.py`: `7db62d56ede4db8144ab7af9e21f52fb097b124940c3923c695c8cdec4989eeb`
- `tools/meterproof/p6_runbook_verify.py`: `951b5d2262dd21472d35f0456c5438ec694b8ae541d259b4a5e1e63a64085bcb`
- `tools/meterproof/p6_phase3_drills.py`: `a134f544ddd183e37a64d4eaceadf66b1b59979f05ac3a0b6608f5c9508f904e`
- `tests/unit/test_p6_wal_fpw.py`: `c06de08b02835b3797a13049e9ef83d1b89029a71bba9a4c5789adc96f0ef7a2`
- `tests/unit/test_p6_wal_deadline.py`: `5f02c3886898f96063fa08fc020f22d803b01da21d00172c7ea2ea09e621c0b8`
- `tests/unit/test_p6_wal_evidence.py`: `88c94ff5b8b555bc8696b09c221705344ab2170fc4b73f487ac7fa4de1d06557`
- `tests/unit/test_p6_claims_audit.py`: `f04d5779657d0b1b6f2e65c6a62de8eeff976ef04414a9cc06cdf0294bdb4d34`
- `tests/security/test_p6_obs_wal_drills.py`: `5175a5aefbe67612684153285173be0022925106087c0e1a73cb8460d0858081`
- `tests/integration/test_p6_observability_live.py`: `b30728afb8ac4a586bc636e2dc3965937b90fea29b3eba2a600b37376468a1d9`
- `docs/ops/runbooks/credential_rotation.md`: `486ff8429fa39006d730b329198d75432aa718db40b2893e2937015d0671a185`
- `.gitleaks.toml`: `cfae87985445bb9635170e14092fec05ce17fc98815d590633fa6414c2457973`
- `infra/compose/compose.yaml`: `5db8145ebeb4fb808377d248b10b922bee6eb2f4979eefdbe6b3f02ed44bc04b`
- `infra/compose/compose.p6-drill.yaml`: `caa3dfe549c1d996663474e20ccdc68a16f9cf6d500db1dd481c703fc6edf7b6`
- `wave08/wave08b/fix3/fpw-attempt-20261207/candidate-source.json`: `e8b1c93842de58c658bf103c55d43a8324dbf491859cadfed200003cd5ed6eb8`
- `wave08/wave08b/fix3/fpw-attempt-20261207/candidate.patch`: `cf322d4c23433932d25ba2b32bb575a98f490e18ef61168504c16c0a406ed859`
- `wave08/wave08b/fix3/fpw-attempt-20261207/commit-provenance.json`: `6fb9f60079ab8a3b0a5272f045d376b8408a99b64e8b5e039d0b1bb0f1ce339f`
- `wave08/wave08b/fix3/fpw-attempt-20261207/n1-fpw-before.log`: `f05d34f946ddf21bbefb9581893555a751a2a3b1e43814f4a30f668ca092c376`
- `wave08/wave08b/fix3/fpw-attempt-20261207/n1-fpw-unit-passed.log`: `6a873eb104ecfa86ea560bfeb5f4d78d0900a2b1f7e3ed486b49c27f0a3d6afa`
- `wave08/wave08b/fix3/fpw-attempt-20261207/diagnostic-after-restart.log`: `c7067a399d7810a902a40f3780b4a47b73d165f1aba712a388911252aa14ad6e`
- `wave08/wave08b/fix3/fpw-attempt-20261207/diagnostic-after-restart/before-wal.json`: `81cdd1262945e536c219f4b99ecbd1fb27901122c01241ba9cd109a99e2c314a`
- `wave08/wave08b/fix3/fpw-attempt-20261207/diagnostic-after-restart/after-wal.json`: `81cdd1262945e536c219f4b99ecbd1fb27901122c01241ba9cd109a99e2c314a`
- `wave08/wave08b/fix3/fpw-attempt-20261207/diagnostic-after-restart/c4-diff.json`: `2f7fb28390fbba387f52ad89be71fab53bc0355c0fa5fcd9bacbb3b8c1646497`
- `wave08/wave08b/fix3/fpw-attempt-20261207/diagnostic-after-restart/interrupted-run-and-cleanup-c4.json`: `7272f27c4db55ec994a4b62bf79813f6845930b78f4badaf15547d1dae9bb65a`
- `wave08/wave08b/fix3/fpw-attempt-20261207/phase3-complete.log`: `a5268b55251e73900e9b02b9978d70a80c3fb929fb57c1c0ca18619f4bac192d`
- `wave08/wave08b/fix3/fpw-attempt-20261207/phase3/p6-load-results.json`: `c3766080bc7fd2ea98fddcc453048d0dc4acfb06d32669573a059ad92eccc21e`
- `wave08/wave08b/fix3/fpw-attempt-20261207/phase3/causal-wrong-expr-control.json`: `d490dae02c48d79324f430b8b6bbdb3626aa92d47db2f0c179af8a61be0e96f8`
- `wave08/wave08b/fix3/fpw-attempt-20261207/phase3/wal-causal/wal-drill-summary.json`: `baf3813de7add13597afe7dcdbe2a3ad3ee93f3f720f11dbad8c12baf9e6300c`
- `wave08/wave08b/fix3/fpw-attempt-20261207/phase3/wal-causal/wal-drill-series.json`: `37b18924b396ca3ae410c87a5639d6351d57c1eacf0ddf586ff0fb4011aa053e`
- `wave08/wave08b/fix3/fpw-attempt-20261207/phase3/wal-causal/wal-drill-snapshot.json`: `ec0b83c1f954f9701d21fe178d230efdd59d4449324c0122d21eb13d209db918`
- `wave08/wave08b/fix3/fpw-attempt-20261207/phase3/wal-live/wal-drill-series.json`: `bc1f0e8dac3bddcee2d6a3eb5937004836f7e2d18033981366e3e02bb8e99126`
- `wave08/wave08b/fix3/fpw-attempt-20261207/phase3/before-phase3-sha256-manifest.json`: `81cdd1262945e536c219f4b99ecbd1fb27901122c01241ba9cd109a99e2c314a`
- `wave08/wave08b/fix3/fpw-attempt-20261207/phase3/after-failed-phase3-manifest.json`: `81cdd1262945e536c219f4b99ecbd1fb27901122c01241ba9cd109a99e2c314a`
- `wave08/wave08b/fix3/fpw-attempt-20261207/phase3/c4-failed-run-diff.json`: `06ec742edf4c2cccdf84cf75be00a50e2d00a4101cc832c87ddd194ed7b63ba8`
- `wave08/wave08b/fix3/fpw-attempt-20261207/phase3/contingency-published-state.dump`: `5b8a53acebb34320498be7a4956b084a6fce63d063ba8811d9859653cde4114f`
- `wave08/wave08b/fix3/fpw-attempt-20261207/phase3/contingency-published-state.json`: `35a4529000fc929ad3489a4f1694b1c83bd6dc900a8ce063d75a344cb502966b`
- `wave08/wave08b/fix3/fpw-attempt-20261207/n2-real-series-negative.log`: `347ad40e4cf591289d43dd649aa47c4b9c045f872f7d30ddf3b445ec9fd5bdbf`
- `wave08/wave08b/fix3/fpw-attempt-20261207/finish-remaining.log`: `23372d877b186d6e7628cc2079129e4d552c40b184b9a704dee2313bb0f5c963`
- `wave08/wave08b/fix3/fpw-attempt-20261207/remaining/before-run.json`: `81cdd1262945e536c219f4b99ecbd1fb27901122c01241ba9cd109a99e2c314a`
- `wave08/wave08b/fix3/fpw-attempt-20261207/remaining/after-run.json`: `81cdd1262945e536c219f4b99ecbd1fb27901122c01241ba9cd109a99e2c314a`
- `wave08/wave08b/fix3/fpw-attempt-20261207/remaining/c4-diff.json`: `2f7fb28390fbba387f52ad89be71fab53bc0355c0fa5fcd9bacbb3b8c1646497`
- `wave08/wave08b/fix3/fpw-attempt-20261207/remaining/down.json`: `a6bd1dad18c052478c8812c979ef97fde5b5c9e1e8b90f08d2234e7bf1cae4b7`
- `wave08/wave08b/fix3/fpw-attempt-20261207/remaining/outcome.json`: `e6c142d064ce5199bf2ac598c6bee42a2380bf9ad51db3925ea814fb77043ddb`
- `wave08/wave08b/fix3/fpw-attempt-20261207/remaining/restore.log`: `66a726d35a926f4db04121e777c574999a62024e184076b69c5e4a3b7ba9d699`
- `wave08/wave08b/fix3/fpw-attempt-20261207/remaining/independent-live-tests.log`: `56912060bd1024d66a3f4ca3493de77b306e029678c371500a83e6caee52f50d`
- `wave08/wave08b/fix3/fpw-attempt-20261207/remaining/runbooks/runbook-crosswalk.json`: `d4b16e8ccdf784cc0963a073faeb78aa3eb1ff1f39859d21ec07a764cb7761e6`
- `wave08/wave08b/fix3/fpw-attempt-20261207/remaining/runbooks/credential_rotation.log`: `1b0b8644e6150b46ae5c5d0910682c09fa78e13e51972577cdbf8a6e11acc62d`
- `wave08/wave08b/fix3/fpw-attempt-20261207/remaining/runbooks/backup_restore.log`: `04b89dececc1ac1aabc6a67a9becad785d8d366fcbe157533ebfa02eb9913012`
- `wave08/wave08b/fix3/fpw-attempt-20261207/remaining/runbooks/teardown.log`: `396a96a55de5355df16309c6b0f842cd67a8841cf301e5b9620f741ab72abf0d`
- `wave08/wave08b/fix3/fpw-attempt-20261207/offline-contracts-unit.log`: `e024bc5f418fb1a117a90a531a2de3eee584877611db677117c378cf823da8be`
- `wave08/wave08b/fix3/fpw-attempt-20261207/ruff-check.log`: `69c629710a3f02b9f1d1fba39312561da6c30d42c42606972f8a51a99c3619bc`
- `wave08/wave08b/fix3/fpw-attempt-20261207/ruff-format.log`: `e871ab7dd74c0936e4a4adc8f5427e55a8a8f690c84ce495dd9796d1278aae80`
- `wave08/wave08b/fix3/fpw-attempt-20261207/mypy.log`: `add75bf8b1a7153e99764ab4ff02e1bc9edb132fe3a4a64b156a02089acf8700`
- `wave08/wave08b/fix3/fpw-attempt-20261207/gitleaks-negative.log`: `99bafed0bef0346c1d95437aa1b74cb819d11687b62b523564e87874c5e72739`
- `wave08/wave08b/fix3/fpw-attempt-20261207/gitleaks-git.log`: `4cd6e9c868e93879c0d0d539ea4a20edc4a5e17fdab2920057dcf36c55ee3286`
- `wave08/wave08b/fix3/fpw-attempt-20261207/gitleaks-dir.log`: `ad0ac6c3a7b3c645683441206800d7f55f6c2421fc7964d8a3c84f0851cb028f`
