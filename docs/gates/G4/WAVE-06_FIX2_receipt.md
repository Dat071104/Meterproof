# WAVE-06 FIX2 receipt

Status: IN_PROGRESS -- evidence complete; advisor review pending.


## WAVE-06 FIX2

Result: READY_FOR_REVIEW -- executor evidence complete; advisor review pending, G4 unsigned.

Residual R1: fresh CDC recovery now durably retires the old cut and descriptor before destructive recovery side effects. An external SQLite ledger records immutable retirement identities, a pending/ready recovery generation and explicit bindings for newly sealed descriptors. Public setup/deploy and comparison preflight consult the same ledger and refuse retired or unbound generations. `old_cut_invalidated` is read from the completed recorded generation. Historical artifacts are preserved. No Java, JAR, F2/F3/F4 binding logic, source schema or migration 0001-0010 was changed. No Maven was run.

| Item | Failing-before | Commit | Passing-after | Evidence |
|---|---|---|---|---|
| G1: durable cut retirement | Two DID NOT RAISE failures: old descriptor still EQUAL and old descriptor SHA accepted as new cut | `2266d46` | 29 focused tests; preflight, shared resume and deploy-only bypass mutants each fail with exit 1; live scratch old-binding refusal and new-binding acceptance; retirement remains enforced after Docker teardown | `fix2-before.*`, `fix2-targeted-commands.json`, `fix2-regression/cdc/fix2-retirement-live.json`, `retirement-after-teardown.json` |

Commands and process exits are in `wave06/fix2-regression/commands.json`. Clean-stack full integration: 127 passed, zero skipped, including the complete P4.1 live CDC suite and its same-public-path slot-loss/retirement drill. P2 E2E: 1 passed. Offline: 223 passed. CI-scoped Ruff, format, Mypy, overlay, six ADR checks and strict hygiene all exited 0. Targeted static checks and diagnostic-fixture corrections preceded live acceptance; no runtime bug attempt was hidden or retried. The initial P2 E2E invocation refused uncommitted helper source before business execution; it was preserved as `p2-e2e-uncommitted-precondition.*`. After validated source commit `2266d46`, the committed-source E2E rerun passed without altering its guard.

All nine saved accepted final-JAR scenarios were re-evaluated through the updated preflight, both before and after teardown: EQUAL in every case, none retired. Evidence: `fix2-saved-preflight.json` and the post-teardown log. The designated JAR SHA-256 remains `d2e05ee64e88af731d9585824a296fb7945fe10d634a71e3ba5b3b8f1c9e7d88`; Java/POM source tree remains `5105481ee984b53c8a4786044aef9e142036ff102c63f41949ac68953cb4d79a`. Accepted F2/F3/F4 and fault-run evidence is unchanged, not claimed as newly executed.

Pinned Gitleaks history/tree exited 0, synthetic negative exited 1. Final claims audit and its negative are recorded in the regression evidence. No allowlist expansion. Resource sampler: 199 bounded samples; highest sampled aggregate 1.9707 GiB including unrelated containers against 7.61 GiB. These are not continuous peaks. All five project OOM flags were false. Authorized project-only teardown exited 0; no project containers/volumes remain, and the same dataforge container is healthy and untouched. External evidence and retirement ledger are retained.

Limits: local single-writer SYNTHETIC lab only. Preserve the ledger with evidence; it is not a distributed fence or protection against an owner replacing control state. A pending recovery refuses reuse and requires evidence-based operator recovery. The scratch descriptor is transport-diagnostic, not business-comparison proof. USD 0; no host JDK, Maven, key/provider/cloud calls, push, merge or signoff. G4 status remains IN_PROGRESS, owner block blank and release boxes unchecked.

RESUME_POINT: advisor reviews WAVE-06 FIX2 and the unsigned G4 packet. Owner alone decides/signs G4.

FIX2 fresh integration cut: descriptor `9a1a0a64faf29fef2ca0a5d725355720e6c2abec571f0ead680a4b20252783ec`, source manifest `4dd85ea8c7673d1a4eeef8ae8f05c20580a34006d1e0732d4079485a61579c28`, bundle `dfa33283c65365fb7c95720bd50de4064b401617f214a5f9539ab18de507dbb6`. Three EQUAL execution IDs: `p44-run-5e9be0749260`, `p44-run-642a71597ce3`, `p44-run-f59c891af04f`. Exact job IDs, digests and source directory are in `fix2-regression/stream-binding.json`. Runtime source hashes are in `fix2-source-hashes.json`; code commit `2266d46` contains those exact implementation bytes. Integration completed in 1093.40s, committed-source E2E in 67.12s, offline in 8.93s. Mypy checked 151 files.
