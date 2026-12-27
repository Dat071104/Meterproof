# Reproducing METERPROOF Locally

This runbook reproduces METERPROOF from a fresh clone of the repository without paid external API calls (USD 0), without public cloud infrastructure, and without using a host JDK.

> **Disclosure:** Local workstation execution only (`SYNTHETIC` / `SANDBOX` test data); no public deployment; Flink cluster lab runs on demand only (`--profile full`). Do not infer global provider completeness from single-window or clean-clone checks.

## 1. Host Environment & Resource Requirements

Tested on the reference workstation:

- **OS:** Microsoft Windows 11 Home Single Language (`10.0.26300`, Build `26300`)
- **Git:** `2.53.0.windows.2`
- **Docker Engine / Compose:** Docker `29.9.3` (build `5457199`), Docker Compose `v5.7.0`
- **Python & `uv`:** `Python 3.13.2` (bound via `$PY313`), `uv 0.11.20`
- **CPU / RAM / Disk:** 20 logical CPUs, ~7.61 GiB shared Docker WSL2 memory, at least **2 GiB** free disk reserve on both system drive and workspace/evidence drive before any live tier starts.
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

## 3. Clean-Clone Layout, Interpreter Selection & Isolation Setup

Clone the exact commit SHA into an empty directory outside any prior wave artifact root, enter the clone (`Set-Location $CLONE_ROOT`), and select your local Python 3.13.2 interpreter via `$PY313`:

```powershell
$CLONE_ROOT = "<REPRO_WORK_ROOT>\clean-clone"
$WORK_ROOT  = "<REPRO_WORK_ROOT>\work"
$PY313      = (Get-Command python3.13 -ErrorAction SilentlyContinue).Source
if (-not $PY313) { $PY313 = "<PATH_TO_PYTHON_3_13_2_EXE>" }  # e.g., local Python 3.13.2 install path

git clone --no-hardlinks --branch main https://github.com/Dat071104/Meterproof.git $CLONE_ROOT
git -C $CLONE_ROOT checkout --detach <TARGET_COMMIT_SHA>
Set-Location $CLONE_ROOT
```

> **Offline local checkout option:** If the remote is unreachable (for example GitHub is blocked), clone from an existing local checkout with `git clone --no-hardlinks <LOCAL_REPO_PATH> $CLONE_ROOT` and check out the same commit; no network access is used.

> **Windows TCP port exclusion check (`54339`):** On Windows, reserved ephemeral port ranges can include `54339` and cause Docker bind failures. Before a live tier run:
>
> ```powershell
> netsh interface ipv4 show excludedportrange protocol=tcp
> ```
>
> If `54339` lies inside an excluded range, choose a free port outside every excluded range and set `METERPROOF_POSTGRES_PORT` (and the matching `METERPROOF_P5_DATABASE_URL` port) for that invocation; record the `netsh` output and chosen port with the attempt metadata. This is a host environment check only, not a repository change.

The runner `tools/meterproof/p7_reproduce.py` sets and exports all isolation environment variables for child commands inside `$WORK_ROOT` so prior wave directories (`wave06`–`wave08`, lab SQLite ledger) are never written:
- `PYTHONDONTWRITEBYTECODE=1`, `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`, `UV_PYTHON_DOWNLOADS=never`
- `UV_PROJECT_ENVIRONMENT=$WORK_ROOT\uv-env`, `UV_CACHE_DIR=$WORK_ROOT\uv-cache`, `MYPY_CACHE_DIR=$WORK_ROOT\mypy-cache`
- `METERPROOF_P5_ARTIFACTS`, `METERPROOF_P4_CUT_REGISTRY`, `METERPROOF_WAVE06_ARTIFACTS`, `METERPROOF_P6_ARTIFACT_ROOT`, `METERPROOF_P6_REDIRECT_WRITES=1`, `METERPROOF_WORKSPACE_ROOT`, `DBT_TARGET_PATH`, `DBT_LOG_PATH`, `METERPROOF_TEST_TMP`, `METERPROOF_TEST_LOG_DIR`

Runtime DSNs, connector/slot names, and credentials:
- **Tier B (`compose.p6-demo.yaml`):** ephemeral `demo-postgres` host-seed DSN `postgresql://meterproof_local:<ephemeral>@127.0.0.1:54339/meterproof` (bridged only during seed/alembic/inventory, then detached) and in-network read-only DSN `postgresql://meterproof_read:<ephemeral>@demo-postgres:5432/meterproof`.
- **Tier C (`compose.yaml --profile full`):** passes `--connector meterproof-p7-repro-connector` and `--slot meterproof_p7_repro_slot` to `tools.meterproof.p5_mp004` with all wave/output roots under `$WORK_ROOT\tier-c\<short-sha>\attempts\<attempt-id>\`.
- **C4 protected-root supervision (`--protected-root`):** On workstations carrying historical `wave06`–`wave08` and `wave06/cdc-cut-registry.sqlite3` (owner/advisor workstation), pass `--protected-root <EVIDENCE_ROOT>` to `tier-b` and `tier-c`; the supervisor captures `before-c4.json` / `after-c4.json` in `finally` and checks zero diffs. Outside public readers without historical wave trees omit `--protected-root` (recorded explicitly as `NOT_APPLICABLE_PUBLIC_READER`).
- **Failed-attempt retention (S7):** Every tier invocation writes logs and `attempt-metadata.json` under `$WORK_ROOT\<tier>\<short-sha>\attempts\<attempt-id>\`, persisting partial stdout/stderr on timeout. Completed summaries at `$WORK_ROOT\<tier>\<short-sha>\*-summary.json` refuse overwrite (`FileExistsError`).

## 4. Network & Verification Phases (Run from `$CLONE_ROOT`)

### Phase 0: `ONLINE_BOOTSTRAP` (Credential-free PyPI & Maven Central only)

1. `uv sync --locked --all-groups --no-python-downloads --python $PY313` populates an isolated venv + wheel cache from `uv.lock`.
2. Containerized Maven (`maven:3.10-eclipse-temurin-17`, isolated `.m2` under `$WORK_ROOT\m2`) builds `pipelines/debezium/smt` and `pipelines/flink_java` cleanly without touching the host filesystem or host JDK, then runs `dependency:go-offline` and an offline `-o` `--network none` rebuild.

Command (run inside `$CLONE_ROOT`):

```powershell
& $PY313 -B -m tools.meterproof.p7_reproduce online-bootstrap `
  --clone-root $CLONE_ROOT `
  --work-root $WORK_ROOT `
  --python $PY313
```

Expected artifacts under `$WORK_ROOT\online-bootstrap\<short-sha>\`: `bootstrap-summary.json` and under `attempts\<attempt-id>\`: `attempt-metadata.json`, `uv-sync-online.log`, `docker-build-verify-api-0.1.0.log`, `docker-build-verify-api-0.1.1.log`, `verify-api-0.1.0-pip-freeze.log`, `verify-api-0.1.1-pip-freeze.log`, `mvn-smt-online.log`, `mvn-flink-online.log`, `mvn-smt-offline-rebuild.log`, `mvn-flink-offline-rebuild.log`; built JARs under `$WORK_ROOT\maven-out\<short-sha>\`: `smt\meterproof-outbox-smt-0.1.0.jar` and `flink\meterproof-flink-candidate-0.1.0.jar`.

### Phase 1: `OFFLINE_TIER_A` (Strict `--offline --locked`)

Executes purely from cached wheels and local files:

1. `uv sync --locked --all-groups --offline --no-python-downloads --python $PY313`
2. `ruff check infra core services tools tests independent_oracle pipelines`
3. `ruff format --check infra core services tools tests independent_oracle pipelines`
4. `mypy --cache-dir $WORK_ROOT\mypy-cache infra core services tools tests`
5. `pytest tests/contracts tests/unit -q`
6. Optionally, when internal overlay tooling is present (development checkout): `python -B tools/meterproof/validate_overlay.py --target .`; clean public `main` checkouts without `tools/meterproof/validate_overlay.py` skip this internal-only step.
7. `python -B tools/meterproof/check_adr_scores.py --root .`
8. Repository hygiene and secret scanning: run `gitleaks git --config .gitleaks.toml --redact=100 --exit-code 1 .` and `gitleaks dir --config .gitleaks.toml --redact=100 --exit-code 1 .` locally, or verify an offline Surface A materialization with `python -B tools/release/prepare_surface_a.py --out-dir <EXTERNAL_DIR>` (link, claims, workflow, and secret-scan configuration checks); on a clean public `main` checkout without the internal hygiene script, skip the internal-only hygiene step and use these local commands instead.
9. Optionally (when `--external-root <OWNER_LOCAL_EVIDENCE_ROOT>` is supplied): `python -B tools/meterproof/p7_evidence_index.py validate --index-ref HEAD --external-root <OWNER_LOCAL_EVIDENCE_ROOT>`

On a full development checkout, steps 1–8 are always executed; internal-only steps 6 and 8 are skipped when their tooling is absent on a clean public `main` checkout, and step 9 runs only with `--external-root`. Retained summaries report one entry per executed step (for example `8/8` for the core offline checks on a full checkout, or `9/9` when the optional evidence-index step is included).

Command (run inside `$CLONE_ROOT`):

```powershell
& "$WORK_ROOT\uv-env\Scripts\python.exe" -B -m tools.meterproof.p7_reproduce tier-a `
  --clone-root $CLONE_ROOT `
  --work-root $WORK_ROOT `
  --python $PY313
```

Expected outputs: all steps exit `0`; summary at `$WORK_ROOT\tier-a\<short-sha>\tier-a-summary.json`; per-attempt logs at `$WORK_ROOT\tier-a\<short-sha>\attempts\<attempt-id>\`.

### Phase 2: `TIER_B` (Local Demo Stack, Schema Inventory, Release/Rollback Probe)

Runs inside the host-side integrity/resource supervisor (C4 `finally` bracket when `--protected-root` is given, 60-minute group deadline, periodic resource/OOM/disk sampling): brings up isolated `compose.p6-demo.yaml` (`--pull never`), runs `alembic upgrade head`, extracts DB schema inventory (`p7_schema_inventory extract`), seeds two SQL/dbt versions on a temporary bridge, detaches the bridge, starts `verify-api:0.1.1` + Prometheus + Grafana on `demo_internal`, runs in-network authenticated read-only & obs probes, rolls back to `0.1.0` (`--pull never --no-deps --force-recreate`), re-probes, and tears down all `demo` containers and volumes (`down -v --remove-orphans`).

Command (run inside `$CLONE_ROOT`; add `--protected-root <EVIDENCE_ROOT>` if historical waves `wave06`–`wave08` exist locally):

```powershell
& "$WORK_ROOT\uv-env\Scripts\python.exe" -B -m tools.meterproof.p7_reproduce tier-b `
  --clone-root $CLONE_ROOT `
  --work-root $WORK_ROOT
```

Expected outputs: exit `0`, zero leftover METERPROOF containers/volumes, zero `OOMKilled` samples, summary at `$WORK_ROOT\tier-b\<short-sha>\tier-b-summary.json` (with per-step `exit_code`s, `probe_assertions`, `resource_samples`, and `c4_integrity`), extracted DB inventory at `$WORK_ROOT\tier-b\<short-sha>\schema-inventory.v1.json`.

Verify documentation schema parity:

```powershell
& "$WORK_ROOT\uv-env\Scripts\python.exe" -B -m tools.meterproof.p7_schema_inventory verify-docs `
  --inventory "$WORK_ROOT\tier-b\<short-sha>\schema-inventory.v1.json"
```

### Phase 3: `TIER_C` (Clean-Clone Differential MP-004 Failure Capsule Reproduction)

Runs inside the same host-side integrity/resource supervisor: verifies the clean-built `meterproof-flink-candidate-0.1.0.jar` against the committed public identity manifest `docs/evidence/frozen_flink_jar_identity.v1.json` (`compare_jar_against_manifest` — no private binary required; optional `--frozen-reference-jar <PATH>` adds full entry-by-entry ZIP comparison), installs the clean-built `meterproof-outbox-smt-0.1.0.jar` into the attempt's `connect-plugins\meterproof-outbox-smt\` directory, executes `tools/meterproof/p5_mp004.py` end-to-end, asserts exact parity against the frozen capsule `docs/gates/G5/MP-004/facts_and_digests.json` and `diff_and_slice.json`, and tears down `--profile full` with `-v --remove-orphans`.

Command (run inside `$CLONE_ROOT`; add `--protected-root <EVIDENCE_ROOT>` if historical waves exist locally):

```powershell
& "$WORK_ROOT\uv-env\Scripts\python.exe" -B -m tools.meterproof.p7_reproduce tier-c `
  --clone-root $CLONE_ROOT `
  --work-root $WORK_ROOT `
  --smt-jar "$WORK_ROOT\maven-out\<short-sha>\smt\meterproof-outbox-smt-0.1.0.jar" `
  --flink-jar "$WORK_ROOT\maven-out\<short-sha>\flink\meterproof-flink-candidate-0.1.0.jar"
```

Expected outputs: `jar_comparison.status` is `BIT_REPRODUCIBLE` or explained `NOT_BIT_REPRODUCIBLE` (written to `$WORK_ROOT\tier-c\<short-sha>\jar-comparison.json`), `MP-004` capsule digest/slice parity `equal: true`, zero leftover METERPROOF containers/volumes, zero `OOMKilled` samples, summary at `$WORK_ROOT\tier-c\<short-sha>\tier-c-summary.json`.

## 5. Observed Self-Reproduction History (WAVE-09A1, Per-SHA Retained Evidence)

Executed on the author workstation (independent third-party verification remains `PENDING` until advisor replay from this corrected runbook):

- **`ONLINE_BOOTSTRAP` at `37e4ce9` (`4m33s` total, retained `online-bootstrap/bootstrap-summary.json`):**
  - `uv sync --locked --all-groups --no-python-downloads`: `exit 0` (`13.11s`).
  - `docker build --pull=false` (`meterproof/verify-api:0.1.0` ID `sha256:63ef752...`, `0.1.1` ID `sha256:e349813...`): `exit 0` (`2.39s` + `0.93s`); runtime packages logged via `pip freeze` (`fastapi==0.165.2`, `uvicorn==0.55.0`, `pydantic==2.14.4`, `psycopg==3.3.9`).
  - `maven:3.10-eclipse-temurin-17` online + `--network none -o` offline rebuilds: SMT JAR SHA-256 `0b3374158a6e83748f9af6bf643b1f8697db7c3e35c646699811b48ff0971188` (`99.94s` online / `19.92s` offline); Flink JAR SHA-256 `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f` (`77.08s` online / `39.74s` offline).
- **`OFFLINE_TIER_A` history:**
  - At `37e4ce9`: `NOT_RETAINED` (its summary/logs were overwritten by the `4684141` Tier A run before the per-SHA directory fix landed).
  - At `4684141`: `exit 0`, `54.076s` (`9/9` steps exit `0`, `439 passed`; retained `tier-a/tier-a-summary.json`).
  - At `2232ef5`: `exit 0`, `73.058s` (`9/9` steps exit `0`, `440 passed`, offline reusing `wave09` `uv` cache; retained `tier-a/2232ef5/tier-a-summary.json`).
  - At `af30b34`: `exit 0`, `69.107s` (`8/8` core offline checks exit `0`, `455 passed`; WAVE-09A1 FIX1 Part P hardening; retained `tier-a/af30b34/tier-a-summary.json`).
- **`TIER_B` at `37e4ce9` (`75.797s` total, retained `tier-b/tier-b-summary.json`):** Isolated `compose.p6-demo.yaml`, Alembic `0001`–`0011`, extracted DB schema inventory (`35` relations/views, `3` roles, `6` RLS policies), seeded 2 SQL/dbt report versions, probed `verify-api:0.1.1` + Prometheus + Grafana, rolled back `0.1.1 -> 0.1.0`, clean teardown (`0` leftover containers/volumes). Late resource sample (not guaranteed peak memory): `demo-postgres` `23.7MiB/512MiB`, `verify-api` `46.5MiB/256MiB`, `prometheus` `24.7MiB/256MiB`, `grafana` `72.9MiB/256MiB`; `oom_killed_any: false`.
- **`TIER_C` at `37e4ce9` (`452.679s` total, retained `tier-c/tier-c-summary.json`):**
  - Clean-built Flink JAR SHA-256 `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f`: `BIT_REPRODUCIBLE` across `7,647` entries vs frozen G5 JAR (`0` diffs).
  - Clean-clone `p5_mp004` exited `0` (`446.784s`); 27/27 capsule comparison fields matched frozen `docs/gates/G5/MP-004/` (`equal: true`); clean teardown (`0` leftover containers/volumes). Late resource sample (not guaranteed peak memory): TM `410.7MiB/1.6GiB`, JM `315.5MiB/1GiB`, Connect `748.7MiB/1.25GiB`, Kafka `421.5MiB/1GiB`, Postgres `137.9MiB/512MiB`; `oom_killed_any: false`.
- **Observed limitations:**
  1. `infra/compose/Dockerfile.verify_api` installs FastAPI/Uvicorn/Psycopg unpinned inside the image rather than from `uv.lock`; exact resolved versions are captured via `pip freeze` logs rather than container build-time lockfile pinning.
  2. Host environments with multiple Python versions (e.g., 3.14 on `PATH`) must set `$PY313` explicitly and pass `--no-python-downloads`.
  3. Independent non-author verification by the advisor from this corrected procedure remains `PENDING`.
