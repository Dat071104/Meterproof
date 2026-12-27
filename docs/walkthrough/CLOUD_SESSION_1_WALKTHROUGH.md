# METERPROOF — Cloud Session 1 Walkthrough (Replaces 3-Minute Video)

- **Session ID:** `20261225-session1`
- **Date (UTC):** `2026-12-25` (`03:39Z` – `05:11Z`, ~91 min total VM lifetime)
- **Public Release Tested:** `v1.0.0` (`efd6a4c20acdcae6e0e7aff67b5f4ba3ff09b061`)
- **Lite Wheel Source (distinct from Public Release):** local `dev/official-plan-v34` WAVE-11 FIX3 (`35a0ce96587f002811ac6147497472f238ea4003`); wheel `meterproof_lite-0.1.0.dev0-py3-none-any.whl` SHA-256 `e24f11715d2f5eabadb1969ba529ee94967a43474cc23a1993242cf9afb5a727` (public `v1.0.0` `efd6a4c` contains no Lite implementation, only `products/lite/ARCHITECTURE_BOUNDARY.md`)
- **WAVE-12 FIX1 documentation correction:** code commit `6af77567c6795f30b3d0176ba8f1058884293a26` clarifies the wheel source vs public release and exact scrape latencies; historical Cloud Session 1 evidence is unchanged
- **GCP Project & Isolation:** dedicated lab project (`--configuration=meterproof-cloud`) with a dedicated billing account and monthly budget alert `meterproof-monthly-cap-20usd` / 500,000 VND. Global `default` configuration and all other VMs/projects untouched.
- **VM Spec:** `mp-lab-1` · `us-central1-a` (Iowa) · `e2-standard-4` (4 vCPU, 16 GiB RAM) · 30 GiB `pd-balanced` · Debian 12 · `--max-run-duration=4h --instance-termination-action=DELETE`
- **Network Posture:** Dedicated custom VPC `mp-vpc` (`10.200.0.0/24`), **0 public ingress ports**, SSH strictly through GCP IAP (`35.235.240.0/20` → `tcp:22`, tag `mp-lab`).
- **Data Origin:** `SYNTHETIC` only. **No always-on 24/7 Flink claim (ADR-004).**
- **Estimated Session Cost:** **~USD 0.21** (~1.52 h × USD 0.13402/h compute + USD 0.005/h IPv4 + prorated 30 GiB `pd-balanced`, excluding tax/egress; well below USD 20/month cap).
- **Teardown Status:** **VERIFIED ZERO** (`0` instances, `0` disks, `0` addresses, `0` forwarding rules, `0` `mp-vpc` firewalls/networks).
- **Evidence location:** raw session evidence was archived outside the repository in the local `.meterproof` evidence store; the screenshots reproduced in this walkthrough are committed at `docs/screenshots/cloud_session_1/`.

---

## Step 1 — Clean Cloud Bootstrap (Zero Host JDK)

From a fresh Debian 12 GCP VM with **no host JDK installed** (`which java` empty), `online-bootstrap` cloned `v1.0.0` (`efd6a4c`), built both read-only API container versions (`meterproof/verify-api:0.1.0` & `0.1.1`), and compiled both Java 17 artifacts (`meterproof-outbox-smt-0.1.0.jar` and `meterproof-flink-candidate-0.1.0.jar`, SHA-256 `a717125dbdf93b61b96637f5181d7efe79a755d4755c6074a2d6abeb139a857c`, `7,650` entries) exclusively inside `maven:3.10-eclipse-temurin-17` (`7/7` bootstrap steps exit `0`).

---

## Step 2 — Read-Only Verify API, Immutable Report Versioning & Rollback (`Tier B`)

`p7_reproduce.py tier-b` completed in **`72.235 s`** on `mp-lab-1`:

- Migrated PostgreSQL 18 (`alembic upgrade head`, `0001`–`0011`) and extracted live schema inventory (`35` relations/views, `3` least-privilege roles) matching documentation with **`matched: true`, `diff_count: 0`** (`schema_verify_docs.txt`).
- Seeded two immutable SQL/dbt report versions, detached the temporary seed bridge, and served read-only `verify-api:0.1.1` on isolated `demo_internal` (**egress blocked**: `1.1.1.1:443` and `93.184.216.34:443` both returned `errno 101`).
- Verified `0.1.1 → 0.1.0` rollback (`/healthz 200`, `/readyz 200`, `/v1/reports 200`, `rollback_release_version: "0.1.0"`) without losing immutable report history.

### Live Read-Only Verification Surface (`/ui` on `mp-lab-1`)

Shows two immutable `VERIFIED` report versions (`CURRENT` linked to `HISTORICAL` previous version) with explicit `SYNTHETIC` and `Flink lab on demand` disclosure:

![Verify API Read-Only UI](../screenshots/cloud_session_1/01_verify_api_ui.png)

---

## Step 3 — Live Observability: Prometheus Targets, Alert Rules & Grafana (`--profile obs`)

### Prometheus Scrape Targets (`2/2 UP`: `2ms` `meterproof-verification-api` and `7ms` `prometheus` scrape latencies)

![Prometheus Targets UP](../screenshots/cloud_session_1/03_prometheus_targets.png)

### Prometheus Operational Alerts (`10/10` rules loaded from `alerts.yml`)

![Prometheus Operational Alerts](../screenshots/cloud_session_1/04_prometheus_alerts.png)

### Grafana Operational Overview (ADR-004 Truthfulness Visible)

Live `API 5xx & 429 Rates` plotted at `0` errors from live Verify API scrapes, while streaming/WAL/Flink panels honestly display `No data` because the read-only demo profile runs SQL/dbt without an always-on Flink cluster (ADR-004):

![Grafana Operational Overview](../screenshots/cloud_session_1/05b_grafana_dashboard_1.png)

---

## Step 4 — Full On-Demand Streaming Lab: Postgres WAL → Debezium → Kafka → Flink → Oracle (`MP-004`)

Executed unmodified `tools.meterproof.p5_mp004` (`852.319 s`, exit `0`) using the clean-built `v1.0.0` SMT & Flink JARs on `mp-lab-1`:

- **Live Flink execution captured:** `82` Flink REST snapshots (`34` with active/finished jobs; final job `meterproof-independent-candidate` `jid: 461cbd30d328efa475dbb27a08b0378d`, `state: FINISHED`, `4/4` tasks finished, `0` failed).
- **Differential 3-way parity (`SQL == Flink == Pure-Python Oracle`):**
  - Baseline `v0`: `EQUAL`
  - Mutant pricing injection: `DIFFERENT` (`['customer_charge_usd', 'invoice_delta']`) — publication **blocked**
  - Remediated `v1`: `EQUAL`, stale republish **refused**, `v0` bytes **unchanged**
  - Unattributable timeout: `UNDETERMINED`, publication **blocked**
- **Frozen Capsule Verification (`docs/gates/G5/MP-004/`):** **`27/27` fields matched (`equal: true`, `mismatches: []`)** (`mp004-capsule-comparison.json`).
- **Post-run Docker ownership:** `0` leftover containers, `0` leftover volumes.

---

## Step 5 — METERPROOF Lite on Debian 12 Linux (DuckDB + SQLite Fallback Parity)

Installed local wheel `meterproof_lite-0.1.0.dev0-py3-none-any.whl` (SHA-256 `e24f11715d2f5eabadb1969ba529ee94967a43474cc23a1993242cf9afb5a727`; built from local `dev/official-plan-v34` WAVE-11 FIX3 `35a0ce96587f002811ac6147497472f238ea4003`, distinct from public `v1.0.0` `efd6a4c`) into a clean Python 3.13.2 venv on Debian 12 in `380 ms` (`duckdb==2.0.1`):

- DuckDB run: exit `0` (`VERIFIED_LOCAL_SCOPE`)
- SQLite fallback run (`duckdb` blocked via `sitecustomize.py`): exit `0` (`VERIFIED_LOCAL_SCOPE`)
- **Byte-for-byte parity:** `LITE_LINUX_JSON_BYTE_IDENTICAL=TRUE` (`97e00ad97f332538154ad2d8cffa833c03ccd5634a044760461edffcb2af0e97`) and `LITE_LINUX_HTML_BYTE_IDENTICAL=TRUE` (`f3835730d1cbf91025d4c1a72d826cd76b81beb8461a9f9c2d3e31ad2e062892`).

### Rendered METERPROOF Lite HTML Audit Report (Debian 12 Linux)

![Lite Linux HTML Audit Report](../screenshots/cloud_session_1/06_lite_linux_html_report.png)

---

## Step 6 — Real Engineering Findings & Disclosed Limitations (Honest Audit)

Running from scratch on a fresh Linux cloud VM exposed four real-world operational details that are disclosed rather than hidden:

1. **Upstream Quay manifest pruning:** Red Hat Quay rebuilt `quay.io/debezium/connect:3.7.1.Final` (`sha256:60693d44...`) and pruned historical digest `sha256:15893667...` pinned in `v1.0.0`. All 9 Docker Hub digests matched verbatim; an ephemeral VM-only override (`vm_ephemeral_digest.diff`) ran Tier C against the live upstream `3.7.1.Final` image without altering git history.
2. **Pre-Sprint-1B JAR identity manifest:** `docs/evidence/frozen_flink_jar_identity.v1.json` in `v1.0.0` still tracks pre-Sprint-1B G5 (`7,647` entries) before `SchemaGuardOperator` (`7,650` entries) was added. `p5_mp004` was therefore invoked directly against the clean-built `v1.0.0` JAR (`a717125d...`) and passed `27/27` capsule parity.
3. **Native Linux Flink checkpoint permissions:** Unlike Windows Docker Desktop bind mounts, Flink container UID `9999` requires `0777` on host `${METERPROOF_FLINK_CHECKPOINTS_DIR:-/tmp/meterproof-flink-checkpoints}` on Linux.
4. **Shallow clone test dependency:** `git clone --depth 1` reached `713/715` pytest on Linux; 2 tests (`test_p7_r7_launch.py` referencing historical commit `420ca8d`, and `test_p7_evidence_index.py` checking internal gate receipts omitted from public `v1.0.0`) require full git history/internal branch.

---

## Step 7 — Teardown & Cost Verification

Executed `mp-cloud.ps1 -Action teardown -Execute` followed by `verify-zero` and `cost` at `2026-12-25T05:10Z` (`12:10 +07`):

- Deleted: `mp-lab-1` (`--delete-disks=all`), `mp-allow-iap-ssh`, `mp-subnet-us-central1`, `mp-vpc`.
- Verified `0` instances, `0` disks, `0` addresses, `0` forwarding rules, `0` `mp-vpc` firewall rules/networks (`verify_zero_proof.txt`).
- Verified `gcloud config configurations list`: `default` remained `IS_ACTIVE=True` throughout (`gcloud_configs_after.txt`).
- All raw evidence was archived outside the repository in the local `.meterproof` evidence store for session `20261225-session1`.
