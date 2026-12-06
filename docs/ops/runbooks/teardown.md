# Runbook: Project-Only Teardown & Historical Artifact Integrity (`C4` / `F09`)

**Hard Safety Rule:** Tear down **only** Meterproof Compose stacks and disposable drill projects (`meterproof`, `meterproof_p6_wal_*`, `meterproof_p6_obs_wal_*`, `meterproof_p6_demo_*`). **NEVER** touch unrelated local containers (e.g., `dataforge-postgres`) or run `docker system prune -af` / global volume wipe. Historical `wave06`, `wave07`, `wave07b`, and `wave06/cdc-cut-registry.sqlite3` remain read-only.

## Project-Only Teardown Commands (Executed)

1. Tear down main/obs Compose stack cleanly:
   ```powershell
   docker compose -f infra/compose/compose.yaml --profile full --profile obs down -v --remove-orphans
   ```
2. Tear down local demo stack (when running):
   ```powershell
   docker compose -p <DEMO_PROJECT> -f infra/compose/compose.p6-demo.yaml --profile obs down -v --remove-orphans
   ```
3. Verify zero `meterproof` containers/volumes remain and `dataforge-postgres` stays healthy/untouched:
   ```powershell
   docker ps -a --filter "name=meterproof" --format "{{.Names}}\t{{.Status}}"
   docker volume ls --filter "name=meterproof" --format "{{.Name}}"
   docker inspect --format "{{.State.Status}} {{.State.Health.Status}}" dataforge-postgres
   ```
4. Verify per-file SHA-256 manifest diff (`C4`) matches pre-run baseline (`0 diffs`):
   `capture_sha256_manifest` / `compare_manifests` across `wave06`, `wave07`, `wave07b`, and `wave06/cdc-cut-registry.sqlite3`.

## Executed Evidence (WAVE-08B Phase 3 @ `ede634f`)

- Teardown logs: `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave08\wave08b\phase3\down-after.log` & `wave08/wave08b/phase3/test-obs-live.log` (`0` project containers/volumes remaining; `dataforge-postgres` untouched).
- Historical integrity (`C4`): `wave08/wave08b/phase3/c4-manifest-diff.json` (`"integrity_match": true, "diffs": []` across `12,824` `wave06`, `76,157` `wave07`, `80,623` `wave07b` files, manifest SHA-256 `81cdd1262945e536c219f4b99ecbd1fb27901122c01241ba9cd109a99e2c314a`).
