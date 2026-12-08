# Reproducing METERPROOF Locally

This runbook reproduces METERPROOF from a fresh clone of the repository without paid external API calls (USD 0), without public cloud infrastructure, and without using a host JDK.

> **Disclosure:** Local workstation execution only (`SYNTHETIC` / `SANDBOX` test data); no public deployment; Flink cluster lab runs on demand only (`--profile full`). Do not infer global provider completeness from single-window or clean-clone checks.

## 1. Host Environment & Resource Requirements

Tested on the reference workstation:

- **OS:** Microsoft Windows 11 Home Single Language (`10.0.26300`, Build `26300`)
- **Git:** `2.53.0.windows.2`
- **Docker Engine / Compose:** Docker `29.9.3` (build `5457199`), Docker Compose `v5.7.0`
- **Python & `uv`:** `Python 3.13.2` (`C:\Python313\python.exe`), `uv 0.11.20`
- **CPU / RAM / Disk:** 20 logical CPUs, ~7.61 GiB shared Docker WSL2 memory, at least **2 GiB** free disk reserve on both system drive (`C:`) and workspace drive (`D:`) before any live tier starts.
- **No Host JDK:** Both Maven builds (`pipelines/debezium/smt` and `pipelines/flink_java`) execute exclusively inside `maven:3.10-eclipse-temurin-17`.
- **Sequential Heavy Execution:** Do not run Maven builds concurrently with Debezium/Kafka/Flink live stacks inside the ~7.61 GiB Docker budget.

## 2. Pinned Container Images (Local Cache, No Implicit Pulls)

Runtime tiers use `--pull never` / `--pull=false`. Pre-cached image tags and digests:

| Image | Pinned Digest |
|---|---|
| `postgres:18.7` | `sha256:eb63372c1e05c755f55fa30cbd07aecc443676fc6c0fa90b9002d01537841e1a` |
| `postgres:18` | `sha256:64c8b0d31e4ab6ea665e8426ea406a94bf52de3c05b3a4a8bf713704eefa9328` |
| `quay.io/debezium/connect:3.7.1.Final` | `sha256:1589366704e1e016bad42b15fbdb364ba48780c61d0094197ca8632cb1271539` |
| `apache/kafka:4.3.2` | `sha256:852a0d49fc4e656b022e7f23785411802c9a088c78a7c5e39f33969de9c227a7` |
| `flink:2.2.1-java17` | `sha256:55ccb2ad4b98362c3f3503c5a6d7cd00b92eb25e38815ddaf0be5903ade54ffe` |
| `maven:3.10-eclipse-temurin-17` | `sha256:0362bf77ae7b21e3e0a0f4b211e85eb973e2cf9a680b2d36210e580336bb2255` |
| `python:3.13-slim` | `sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7` |
| `prom/prometheus:v3.2.1` | `sha256:6927e0919a144aa7616fd0137d4816816d42f6b816de3af269ab065250859a62` |
| `grafana/grafana:11.5.2` | `sha256:8b37a2f028f164ce7b9889e1765b9d6ee23fec80f871d156fbf436d6198d32b7` |
| `zricethezav/gitleaks:v8.30.1` | `sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f` |

`meterproof/verify-api:0.1.0` and `meterproof/verify-api:0.1.1` are built locally from `infra/compose/Dockerfile.verify_api` during `ONLINE_BOOTSTRAP` using `docker build --pull=false`, and then launched in `TIER_B` with `--pull never`.

## 3. Clean-Clone Layout & Isolation Rules

Clone the exact commit SHA into an empty directory outside any prior wave artifact root, and place all temporary environments (`uv-env`, `uv-cache`, Maven `.m2`, work roots) under a fresh work root:

```powershell
$CLONE_ROOT = "<REPRO_WORK_ROOT>\clean-clone"
$WORK_ROOT  = "<REPRO_WORK_ROOT>\work"
git clone --no-hardlinks --branch p7/wave-09-p7 <REPO_PATH> $CLONE_ROOT
git -C $CLONE_ROOT checkout --detach <TARGET_COMMIT_SHA>
```

The runner `tools/meterproof/p7_reproduce.py` isolates `METERPROOF_WAVE_ROOT`, `UV_PROJECT_ENVIRONMENT`, `UV_CACHE_DIR`, `MYPY_CACHE_DIR`, and `PYTEST_CACHE_DIR` under `$WORK_ROOT` so prior wave directories (`wave06`–`wave08`, lab SQLite ledger) remain untouched. Never pass `--external-root` pointing at modified or dirty wave roots; external blob validation uses `--index-ref HEAD` against read-only artifacts.

## 4. Network & Verification Phases

### Phase 0: `ONLINE_BOOTSTRAP` (Credential-free PyPI & Maven Central only)

1. `uv sync --locked --all-groups --no-python-downloads --python C:\Python313\python.exe` populates an isolated venv + wheel cache from `uv.lock`.
2. Containerized Maven (`maven:3.10-eclipse-temurin-17`, isolated `.m2` under `$WORK_ROOT\m2`) builds `pipelines/debezium/smt` and `pipelines/flink_java` cleanly without touching the host filesystem or host JDK, then runs `dependency:go-offline`.

Command:

```powershell
C:\Python313\python.exe -B -m tools.meterproof.p7_reproduce online-bootstrap `
  --clone-root $CLONE_ROOT `
  --work-root $WORK_ROOT `
  --python C:\Python313\python.exe
```

Expected artifacts under `$WORK_ROOT\online-bootstrap\<short-sha>\`: `bootstrap-summary.json`, `uv-sync-online.log`, `docker-build-verify-api-0.1.0.log`, `docker-build-verify-api-0.1.1.log`, `verify-api-0.1.0-pip-freeze.log`, `verify-api-0.1.1-pip-freeze.log`, `mvn-smt-online.log`, `mvn-flink-online.log`, `mvn-smt-offline-rebuild.log`, `mvn-flink-offline-rebuild.log`; built JARs under `$WORK_ROOT\maven-out\<short-sha>\`: `smt\meterproof-outbox-smt-0.1.0.jar` and `flink\meterproof-flink-candidate-0.1.0.jar`.

### Phase 1: `OFFLINE_TIER_A` (Strict `--offline --locked`)

Executes purely from cached wheels and local files:

1. `uv sync --locked --all-groups --offline`
2. `ruff check infra core services tools tests independent_oracle pipelines`
3. `ruff format --check infra core services tools tests independent_oracle pipelines`
4. `mypy --cache-dir $WORK_ROOT\mypy-cache infra core services tools tests`
5. `pytest tests/contracts tests/unit -q`
6. `python -B tools/meterproof/validate_overlay.py --target .`
7. `python -B tools/meterproof/check_adr_scores.py --root .`
8. `python -B ai-agent-workspace-pack/_agent_ops/tools/check_repo_hygiene.py --root .`
9. Optionally (when verifying owner-local blobs against committed `HEAD` index): `python -B tools/meterproof/p7_evidence_index.py validate --index-ref HEAD --external-root <OWNER_LOCAL_EVIDENCE_ROOT>`

Command:

```powershell
& "$WORK_ROOT\uv-env\Scripts\python.exe" -B -m tools.meterproof.p7_reproduce tier-a `
  --clone-root $CLONE_ROOT `
  --work-root $WORK_ROOT `
  --python C:\Python313\python.exe
```

Expected outputs: all steps exit `0`, zero lint/format/type/test/overlay/hygiene findings; summary at `$WORK_ROOT\tier-a\<short-sha>\tier-a-summary.json`. Re-running an already completed SHA refuses to overwrite its summary.

### Phase 2: `TIER_B` (Local Demo Stack, Schema Inventory, Release/Rollback Probe)

Brings up an isolated `compose.p6-demo.yaml` stack (`--pull never`), runs `alembic upgrade head`, extracts the live schema/role/policy inventory (`p7_schema_inventory extract`), seeds two SQL/dbt versions on a temporary bridge, detaches the bridge, starts `verify-api:0.1.1` + Prometheus + Grafana on `demo_internal`, runs in-network authenticated read-only & obs probes, rolls back to `0.1.0` (`--pull never --no-deps --force-recreate`), re-probes, and tears down all `demo` containers and volumes (`down -v --remove-orphans`).

Command:

```powershell
& "$WORK_ROOT\uv-env\Scripts\python.exe" -B -m tools.meterproof.p7_reproduce tier-b `
  --clone-root $CLONE_ROOT `
  --work-root $WORK_ROOT
```

Expected outputs: exit `0`, zero leftover METERPROOF containers/volumes, zero `OOMKilled` samples, summary at `$WORK_ROOT\tier-b\<short-sha>\tier-b-summary.json`, extracted DB inventory at `$WORK_ROOT\tier-b\<short-sha>\schema-inventory.v1.json`.

Verify documentation schema parity:

```powershell
& "$WORK_ROOT\uv-env\Scripts\python.exe" -B -m tools.meterproof.p7_schema_inventory verify-docs `
  --inventory "$WORK_ROOT\tier-b\<short-sha>\schema-inventory.v1.json"
```

### Phase 3: `TIER_C` (Clean-Clone Differential MP-004 Failure Capsule Reproduction)

Compares the clean-built `meterproof-flink-candidate-0.1.0.jar` against the reference JAR (`compare_jar_artifacts`), installs the clean-built `meterproof-outbox-smt-0.1.0.jar` into `$WORK_ROOT\tier-c\<short-sha>\mp004-wave\connect-plugins\meterproof-outbox-smt\`, executes `tools/meterproof/p5_mp004.py` end-to-end (PostgreSQL WAL -> Debezium -> Kafka -> Flink Java -> dbt/SQL -> Python Oracle -> Source Cut -> Quarantine -> Replay), asserts exact parity against the frozen capsule `docs/gates/G5/MP-004/facts_and_digests.json` and `diff_and_slice.json`, and tears down `--profile full` with `-v --remove-orphans`.

Command:

```powershell
& "$WORK_ROOT\uv-env\Scripts\python.exe" -B -m tools.meterproof.p7_reproduce tier-c `
  --clone-root $CLONE_ROOT `
  --work-root $WORK_ROOT `
  --smt-jar "$WORK_ROOT\maven-out\<short-sha>\smt\meterproof-outbox-smt-0.1.0.jar" `
  --flink-jar "$WORK_ROOT\maven-out\<short-sha>\flink\meterproof-flink-candidate-0.1.0.jar"
```

Pass `--frozen-reference-jar <PATH_TO_FROZEN_G5_JAR>` to include JAR byte/class-entry equivalence reporting (`jar-comparison.json`).

Expected outputs: `MP-004` capsule digest/slice parity `equal: true`, zero leftover METERPROOF containers/volumes, zero `OOMKilled` samples, summary at `$WORK_ROOT\tier-c\<short-sha>\tier-c-summary.json`.

## 5. Observed Self-Reproduction Run (WAVE-09A1)

Executed against committed clean clone SHA `37e4ce943971991dfc73efc95f5a7faf6645c3bc` (and doc-verified offline against final P7.1 commit):

- **ONLINE_BOOTSTRAP (~273s total):**
  - `uv sync --locked --all-groups --no-python-downloads --python C:\Python313\python.exe`: `exit 0` (`13.11s`).
  - `docker build --pull=false` (`meterproof/verify-api:0.1.0` ID `sha256:63ef752...`, `0.1.1` ID `sha256:e349813...`): `exit 0` (`2.39s` + `0.93s`); runtime packages logged via `pip freeze` (`fastapi==0.165.2`, `uvicorn==0.55.0`, `pydantic==2.14.4`, `psycopg==3.3.9`).
  - `maven:3.10-eclipse-temurin-17` online build (`test package dependency:tree`) + `--network none -o` offline rebuild: SMT JAR SHA-256 `0b3374158a6e83748f9af6bf643b1f8697db7c3e35c646699811b48ff0971188` (identical online and offline, `99.94s` online / `19.92s` offline); Flink JAR SHA-256 `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f` (identical online and offline, `77.08s` online / `39.74s` offline).
- **OFFLINE_TIER_A (`60.91s` total):** All 9 offline checks exited `0` (sync offline, ruff check, ruff format, mypy, `pytest tests/contracts tests/unit`, `validate_overlay.py`, `check_adr_scores.py`, `check_repo_hygiene.py`, `p7_evidence_index.py validate --index-ref HEAD`).
- **TIER_B (`75.80s` total):** Isolated `compose.p6-demo.yaml`, Alembic `0001`–`0011`, extracted DB schema inventory (`35` relations/views, `3` roles, `6` RLS policies), seeded 2 SQL/dbt report versions, detached seed bridge, probed `verify-api:0.1.1` + Prometheus + Grafana (`demo-postgres` `23.7MiB/512MiB`, `verify-api` `46.5MiB/256MiB`, `prometheus` `24.7MiB/256MiB`, `grafana` `72.9MiB/256MiB`; `oom_killed_any: false`), rolled back `0.1.1 -> 0.1.0`, clean teardown (`0` leftover containers/volumes).
- **TIER_C (`452.68s` total):**
  - JAR comparison against frozen G5 reference JAR (`cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f`): `BIT_REPRODUCIBLE` across `7,647` entries (`0` added/removed/payload/zip header diffs).
  - Clean-clone `p5_mp004` end-to-end execution exited `0` (`446.78s`; max container memory: TM `410.7MiB/1.6GiB`, JM `315.5MiB/1GiB`, Connect `748.7MiB/1.25GiB`, Kafka `421.5MiB/1GiB`, Postgres `137.9MiB/512MiB`; `oom_killed_any: false`); 27/27 capsule comparison fields matched frozen `docs/gates/G5/MP-004/` (`equal: true`); clean teardown (`0` leftover containers/volumes).
- **Observed limitations:**
  1. `infra/compose/Dockerfile.verify_api` installs FastAPI/Uvicorn/Psycopg unpinned inside the image rather than from `uv.lock`; exact resolved versions are captured via `pip freeze` in the bootstrap log rather than container build-time lockfile pinning.
  2. When host `PATH` defaults to Python 3.14, `--python C:\Python313\python.exe --no-python-downloads` must be passed explicitly to target Python 3.13.
  3. Independent non-author verification by a second reviewer or separate host remains `PENDING` until G7 review.
