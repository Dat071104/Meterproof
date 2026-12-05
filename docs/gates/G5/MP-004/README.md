# MP-004 Redacted Evidence Capsule

**Origin:** `SYNTHETIC` (loopback `StubOpenRouterServer`; USD 0; no real prompts, keys, or personal data).

## Scripted Replay Command (Clean Stack)

```powershell
$env:UV_CACHE_DIR='D:\DATA_ENGINEER\METERPROOF\.meterproof\uv-cache'
$env:UV_PROJECT_ENVIRONMENT='D:\DATA_ENGINEER\METERPROOF\.meterproof\uv-env'
$env:MYPY_CACHE_DIR='D:\DATA_ENGINEER\METERPROOF\.meterproof\mypy-cache'
$env:PYTHONDONTWRITEBYTECODE='1'
uv run --locked python -m tools.meterproof.p5_mp004 `
  --output-dir D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/mp004-reviewer-replay `
  --wave-root D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b `
  --jar D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/java-postcut-after/meterproof-flink-candidate-0.1.0.jar
```

## Offline Detached-Checkout Replay Procedure (WAVE-07B R4)

To replay any historical sealed bundle whose `sql_git_sha` precedes documentation-only commits without moving the execution branch or fetching over the network:

1. Create a temporary detached worktree/clone at `<sql_git_sha>` (no network fetch):
   `git worktree add --detach D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07b\replay-checkout <sql_git_sha>`
2. Run `replay_bundle(bundle, replay_checkout, dsn, artifact_root)` using the pinned `uv.lock` environment (`UV_PROJECT_ENVIRONMENT`), and pass the explicitly bound healthy JAR `--jar ...` (`cbafb8fa...`).
3. Remove the temporary detached checkout when done: `git worktree remove D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07b\replay-checkout`.
4. Never rewrite manifests, forge `HEAD`, weaken `load_verified_snapshot`, or use the mutation adapter for a healthy replay.

## Artifacts in This Capsule

- [hashes.json](hashes.json) — code, JAR, manifest, bundle, descriptor, mutant, and external SHA-256 bindings.
- [facts_and_digests.json](facts_and_digests.json) — canonical business facts and digests for V0, mutant, V1, Scope (b) timeout, and clean-stack reproduction.
- [diff_and_slice.json](diff_and_slice.json) — comparator diff JSON and redacted §11 failure slice.
- [trace.md](trace.md) — `claim -> receipt -> manifest -> row-level diff -> new report version` trace table.

## Reviewer Replay Status

- Executor clean-stack reproduction: executed (see `facts_and_digests.json`).
- Reviewer clean-environment replay (`P5.md` verification): EXECUTED 2026-12-05 by the advisor/reviewer — see [REVIEWER_REPLAY.md](REVIEWER_REPLAY.md).
