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
| `quay.io/debezium/connect:3.7.1.Final` | `sha256:1589366704e1e016bad42b15fbdb364ba48780c61d0094197ca8632cb1271539` |
| `apache/kafka:4.3.1` | `sha256:77e3df9054047a88b520d0cc46e16696d3b22022e1d580aeccd2632df6532837` |
| `flink:2.2.1-java17` | `sha256:55ccb2ad4b98362c3f3503c5a6d7cd00b92eb25e38815ddaf0be5903ade54ffe` |
| `maven:3.10-eclipse-temurin-17` | `sha256:0362bf77ae7b21e3e0a0f4b211e85eb973e2cf9a680b2d36210e580336bb2255` |
| `python:3.13-slim` | `sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7` |
| `meterproof/verify-api:0.1.1` | `sha256:81b10a983427689d6330ef80952c4c74fcd1a76fbc79840902da409f8a0c3b2a` |
| `meterproof/verify-api:0.1.0` | `sha256:210ecca89208b26e34661c852f4b022356ecbaca850db9cbc14dd127cac4ecc0` |
| `prom/prometheus:v3.2.1` | `sha256:6927e0919a144aa7616fd0137d4816816d42f6b816de3af269ab065250859a62` |
| `grafana/grafana:11.5.2` | `sha256:8b37a2f028f164ce7b9889e1765b9d6ee23fec80f871d156fbf436d6198d32b7` |
| `zricethezav/gitleaks:v8.28.0` | `sha256:cdbb7c955abce02001a9f6c9f602fb195b7fadc1e812065883f695d1eeaba854` |

`meterproof/verify-api:0.1.0` and `meterproof/verify-api:0.1.1` are local builds from `infra/docker/Dockerfile.verify_api`. During Tier B, compose runs them with `--pull never`.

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

Expected artifacts under `$WORK_ROOT\bootstrap\`: `online-bootstrap-summary.json`, `01-uv-sync.log`, `02-smt-build.log`, `03-flink-build.log`, `smt\meterproof-outbox-smt-0.1.0.jar`, `flink\meterproof-flink-candidate-0.1.0.jar`.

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

Expected outputs: all steps exit `0`, zero lint/format/type/test/overlay/hygiene findings; summary at `$WORK_ROOT\tier-a\tier-a-summary.json`.

### Phase 2: `TIER_B` (Local Demo Stack, Schema Inventory, Release/Rollback Probe)

Brings up an isolated `compose.p6-demo.yaml` stack (`--pull never`), runs `alembic upgrade head`, extracts the live schema/role/policy inventory (`p7_schema_inventory extract`), seeds two SQL/dbt versions on a temporary bridge, detaches the bridge, starts `verify-api:0.1.1` + Prometheus + Grafana on `demo_internal`, runs in-network authenticated read-only & obs probes, rolls back to `0.1.0` (`--pull never --no-deps --force-recreate`), re-probes, and tears down all `demo` containers and volumes (`down -v --remove-orphans`).

Command:

```powershell
& "$WORK_ROOT\uv-env\Scripts\python.exe" -B -m tools.meterproof.p7_reproduce tier-b `
  --clone-root $CLONE_ROOT `
  --work-root $WORK_ROOT
```

Expected outputs: exit `0`, zero leftover METERPROOF containers/volumes, zero `OOMKilled` samples, summary at `$WORK_ROOT\tier-b\tier-b-summary.json`, extracted DB inventory at `$WORK_ROOT\tier-b\schema-inventory.v1.json`.

Verify documentation schema parity:

```powershell
& "$WORK_ROOT\uv-env\Scripts\python.exe" -B -m tools.meterproof.p7_schema_inventory verify-docs `
  --inventory "$WORK_ROOT\tier-b\schema-inventory.v1.json"
```

### Phase 3: `TIER_C` (Clean-Clone Differential MP-004 Failure Capsule Reproduction)

Compares the clean-built `meterproof-flink-candidate-0.1.0.jar` against the reference JAR (`compare_jar_artifacts`), installs the clean-built `meterproof-outbox-smt-0.1.0.jar` into `$WORK_ROOT\tier-c\mp004-wave\connect-plugins\meterproof-outbox-smt\`, executes `tools/meterproof/p5_mp004.py` end-to-end (PostgreSQL WAL -> Debezium -> Kafka -> Flink Java -> dbt/SQL -> Python Oracle -> Source Cut -> Quarantine -> Replay), asserts exact parity against the frozen capsule `docs/gates/G5/MP-004/facts_and_digests.json` and `diff_and_slice.json`, and tears down `--profile full` with `-v --remove-orphans`.

Command:

```powershell
& "$WORK_ROOT\uv-env\Scripts\python.exe" -B -m tools.meterproof.p7_reproduce tier-c `
  --clone-root $CLONE_ROOT `
  --work-root $WORK_ROOT `
  --smt-jar "$WORK_ROOT\bootstrap\smt\meterproof-outbox-smt-0.1.0.jar" `
  --flink-jar "$WORK_ROOT\bootstrap\flink\meterproof-flink-candidate-0.1.0.jar"
```

Pass `--frozen-reference-jar <PATH_TO_FROZEN_G5_JAR>` to include JAR byte/class-entry equivalence reporting (`jar-comparison.json`).

Expected outputs: `MP-004` capsule digest/slice parity `equal: true`, zero leftover METERPROOF containers/volumes, zero `OOMKilled` samples, summary at `$WORK_ROOT\tier-c\tier-c-summary.json`.

## 5. Observed Self-Reproduction Run (WAVE-09A1)

Clean-clone self-reproduction execution results, timings, resource readings, JAR equivalence classification, and build environment limitations will be recorded here once the clean-clone run completes against the committed P7.1 SHA.
