"""P6.4 local-demo build, SQL/dbt isolated runtime, N -> N-1 rollback, and egress isolation runner."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import psycopg

from core.evidence.adapters.invoice_csv import import_invoice_csv
from core.publication.publisher import begin_execution, publish, read_report
from core.publication.verification import finalize_execution
from core.replay.isolated import load_verified_snapshot, replay_bundle
from core.replay.seal_snapshot import seal_frozen
from independent_oracle import replay_fixture
from services.durable_worker.worker import process_event_once
from services.ingestion_api.app import create_app as create_ingestion_app
from services.ingestion_api.invoice_imports import persist_invoice_import
from tools.meterproof.freeze_manifest import freeze_manifest
from tools.meterproof.p6_phase3_drills import (
    capture_sha256_manifest,
    compare_manifests,
)
from tools.meterproof.p6_read_model import (
    provision_ephemeral_read_login,
    set_public_demo_tenant,
    upsert_published_scope_summary,
)

ROOT = Path(__file__).resolve().parents[2]
MP_ROOT = Path(os.getenv("METERPROOF_WORKSPACE_ROOT", str(ROOT.parent)))
DEMO_COMPOSE = ROOT / "infra" / "compose" / "compose.p6-demo.yaml"
VERIFY_DOCKERFILE = ROOT / "infra" / "compose" / "Dockerfile.verify_api"

PERIOD = {
    "billing_period_id": "2026-11-01_UTC",
    "start": "2026-11-01T00:00:00Z",
    "end": "2026-12-01T00:00:00Z",
    "time_zone": "UTC",
}


def _cmd(
    args: list[str],
    *,
    env: dict[str, str] | None = None,
    log_path: Path | None = None,
    check: bool = True,
    timeout: int = 300,
) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        args,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(
            f"$ {' '.join(args)}\n[exit={proc.returncode}]\n{proc.stdout}\n{proc.stderr}\n",
            encoding="utf-8",
        )
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"command failed ({proc.returncode}): {' '.join(args)}\n{proc.stdout}\n{proc.stderr}"
        )
    return proc


def _wait_pg(dsn: str, timeout: float = 45.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with psycopg.connect(dsn, connect_timeout=2) as conn:
                conn.execute("SELECT 1")
            return
        except psycopg.Error:
            time.sleep(1.0)
    raise TimeoutError("demo-postgres did not become reachable during seed phase")


def _seed_two_sql_dbt_versions(
    *,
    admin_dsn: str,
    artifacts: Path,
    read_token: str,
) -> dict[str, Any]:
    """Seed SYNTHETIC source events, SQL/dbt replay, and two published versions cleanly without Flink."""
    artifacts.mkdir(parents=True, exist_ok=True)
    tenant = f"p6-demo-{uuid4().hex[:10]}"
    ingest_token = secrets.token_urlsafe(24)
    ingest_clients = artifacts / "ingest-clients.json"
    ingest_clients.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(ingest_token.encode("utf-8")).hexdigest(),
                        "tenant_id": tenant,
                        "provider_binding": {
                            "provider_id": "openrouter",
                            "provider_account_ref": "openrouter-sandbox-01",
                        },
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    saved_env = {
        k: os.environ.get(k)
        for k in (
            "METERPROOF_DATABASE_URL",
            "METERPROOF_SQL_DSN",
            "METERPROOF_API_CLIENTS_FILE",
            "DBT_TARGET_PATH",
            "DBT_LOG_PATH",
        )
    }
    os.environ["METERPROOF_DATABASE_URL"] = admin_dsn.replace(
        "postgresql://", "postgresql+psycopg://", 1
    )
    os.environ["METERPROOF_SQL_DSN"] = admin_dsn
    os.environ["METERPROOF_API_CLIENTS_FILE"] = str(ingest_clients)
    os.environ["DBT_TARGET_PATH"] = str(artifacts / "dbt-target")
    os.environ["DBT_LOG_PATH"] = str(artifacts / "dbt-logs")
    try:
        ingest_app = create_ingestion_app()

        async def _post_receipts() -> list[dict[str, Any]]:
            posted: list[dict[str, Any]] = []
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=ingest_app), base_url="http://ingest.local"
            ) as cli:
                for idx in range(1):
                    logical = f"demo-logical-{uuid4().hex[:8]}"
                    attempt = f"demo-att-{uuid4().hex[:8]}"
                    gen = f"demo-gen-{uuid4().hex[:8]}"
                    app_ev = {
                        "schema_version": "1",
                        "source_receipt_id": f"demo-app-r-{idx}-{uuid4().hex[:8]}",
                        "source_event_id": f"demo-app-e-{idx}-{uuid4().hex[:8]}",
                        "origin": "SYNTHETIC",
                        "source_kind": "APP",
                        "tenant_id": tenant,
                        "occurred_at": "2026-11-20T00:00:00Z",
                        "first_observed_at": "2026-11-20T00:00:01Z",
                        "redaction_status": "SANITIZED",
                        "logical_request_id": logical,
                        "provider_attempt_id": attempt,
                        "provider_generation_id": gen,
                        "outcome": "APP_OBSERVED_SUCCESS",
                    }
                    prov_ev = {
                        "schema_version": "1",
                        "source_receipt_id": f"demo-prov-r-{idx}-{uuid4().hex[:8]}",
                        "source_event_id": f"demo-prov-e-{idx}-{uuid4().hex[:8]}",
                        "origin": "SYNTHETIC",
                        "source_kind": "PROVIDER",
                        "tenant_id": tenant,
                        "occurred_at": "2026-11-21T00:00:00Z",
                        "first_observed_at": "2026-11-21T00:00:01Z",
                        "redaction_status": "SANITIZED",
                        "logical_request_id": logical,
                        "provider_attempt_id": attempt,
                        "provider_generation_id": gen,
                        "outcome": "PROVIDER_CONFIRMED_BILLED",
                        "known_provider_cost_usd": "0.01",
                        "provider_amount_evidence_id": f"demo-ev-{idx}-{uuid4().hex[:8]}",
                    }
                    for ev in (app_ev, prov_ev):
                        resp = await cli.post(
                            "/v1/source-receipts",
                            json=ev,
                            headers={"Authorization": f"Bearer {ingest_token}"},
                        )
                        assert resp.status_code == 201, resp.text
                        assert process_event_once(
                            tenant_id=tenant,
                            source_kind=str(ev["source_kind"]),
                            source_event_id=str(ev["source_event_id"]),
                        )
                        posted.append(ev)
            return posted

        receipts = asyncio.run(_post_receipts())
        imported = import_invoice_csv(
            ROOT / "tests/fixtures/p2_invoice/f3_duplicate_delivery.csv",
            tenant_id=tenant,
            expected_segments=("invoice-2026-11",),
            coverage_path=artifacts / "invoice-coverage.json",
        )
        with psycopg.connect(admin_dsn) as db:
            persisted = persist_invoice_import(
                db,
                tenant_id=tenant,
                invoice_import_id=f"demo-inv-{uuid4().hex[:8]}",
                billing_period_id=PERIOD["billing_period_id"],
                first_observed_at=datetime(2026, 11, 30, 14, 0, 1, tzinfo=UTC),
                import_result=imported,
            )
            db.execute(
                "INSERT INTO meterproof.price_policies VALUES "
                "(%s,'p3-v1','USD',0.05,'ROUND_HALF_EVEN','2026-11-01T00:00:00Z'),"
                "(%s,'p3-v2','USD',0.06,'ROUND_HALF_EVEN','2026-11-01T00:00:00Z')",
                (tenant, tenant),
            )
        for ev_id in persisted.source_event_ids:
            assert process_event_once(
                tenant_id=tenant, source_kind="INVOICE", source_event_id=ev_id
            )

        all_ids = sorted({str(r["source_receipt_id"]) for r in [*receipts, *imported.receipts]})
        sql_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        oracle_sha = hashlib.sha256(
            json.dumps({"fixture": "P6-DEMO", "source_ids": all_ids}, sort_keys=True).encode()
        ).hexdigest()

        def _oracle_for(snap: dict[str, Any], scope: str) -> list[dict[str, Any]]:
            manifest = snap["source_manifest"]
            ids = set(manifest["candidate_receipt_ids"][scope])
            return replay_fixture(
                {
                    "fixture_id": scope,
                    "origin": manifest["origin"],
                    "billing_period": manifest["billing_period"],
                    "price_policy": manifest["price_policy"],
                    "source_cut": {
                        "rule": "include source receipts with first_observed_at <= as_known_at",
                        "as_known_at": manifest["as_known_at"],
                    },
                    "provider_scope": manifest["external_provider_scope"],
                    "pinned_cut": snapshot_or_pinned(snap),
                    "receipts": [
                        r
                        for rid, r in snap["oracle_export"]["receipts_by_id"].items()
                        if rid in ids
                    ],
                },
                case_id=scope,
            )

        def snapshot_or_pinned(snap: dict[str, Any]) -> Any:
            return snap["oracle_export"]["pinned_cut"]

        versions: list[dict[str, Any]] = []
        parent_digest: str | None = None
        for idx, as_known in enumerate(("2026-12-01T00:00:00Z", "2026-12-01T00:00:05Z"), start=1):
            bdir = artifacts / f"bundle-v{idx}-{uuid4().hex[:6]}"
            with psycopg.connect(admin_dsn) as db:
                frozen = freeze_manifest(
                    db,
                    tenant_id=tenant,
                    run_id=uuid4().hex,
                    billing_period=PERIOD,
                    origin="SYNTHETIC",
                    as_known_at=as_known,
                    price_policy_version="p3-v1",
                    candidate_receipt_ids={"P6-DEMO": all_ids},
                    candidate_source_exclusions={"P6-DEMO": []},
                    sql_git_sha=sql_sha,
                    oracle_fixture_sha256=oracle_sha,
                    sql_model_vars={},
                    include_snapshot=True,
                    parent_bundle_digest=parent_digest,
                )
            parent_digest = seal_frozen(frozen, bdir, ROOT)
            snap = load_verified_snapshot(bdir, ROOT)
            with psycopg.connect(admin_dsn) as db:
                run_id = begin_execution(db, frozen.manifest, "P6-DEMO")
            cand = replay_bundle(bdir, ROOT, admin_dsn, artifacts, run_id=run_id)
            with psycopg.connect(admin_dsn) as db:
                dec = finalize_execution(
                    db, snap, cand, run_id, "P6-DEMO", _oracle_for(snap, "P6-DEMO")
                )
                assert dec["published_eligible"], dec
                rep = publish(db, tenant_id=tenant, run_id=run_id, scope="P6-DEMO")
                canon = read_report(db, tenant, rep["report_version_id"])
            upsert_published_scope_summary(
                admin_dsn,
                tenant_id=tenant,
                report_version_id=rep["report_version_id"],
                run_id=run_id,
                scope="P6-DEMO",
                billing_period_id=rep["billing_period_id"],
                origin="SYNTHETIC",
                source_manifest_sha256=rep["source_manifest_sha256"],
                receipt_count=len(all_ids),
            )
            versions.append({"published": rep, "canonical_report": canon})

        set_public_demo_tenant(admin_dsn, tenant_id=tenant, public_demo=True)
        return {
            "tenant_id": tenant,
            "v1": versions[0],
            "v2": versions[1],
            "read_token_sha256": hashlib.sha256(read_token.encode("utf-8")).hexdigest(),
        }
    finally:
        for k, old_v in saved_env.items():
            if old_v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = old_v


def _in_container_probe(
    container_name: str,
    *,
    expected_release: str,
    bearer_token: str,
    v1_id: str,
    v2_id: str,
    tenant_id: str,
    demo_read_dsn: str,
) -> dict[str, Any]:
    """Run positive DB, HTTP read/UI, and negative egress-blocked probes inside isolated container."""
    script = f"""
import json, socket, urllib.request, psycopg
out = {{}}
for path in ("/healthz", "/readyz"):
    with urllib.request.urlopen(f"http://127.0.0.1:8001{{path}}", timeout=5) as resp:
        out[path] = {{"status": resp.status, "body": json.loads(resp.read().decode("utf-8"))}}
        assert resp.status == 200
        assert out[path]["body"]["release_version"] == {expected_release!r}

hdrs = {{"Authorization": "Bearer {bearer_token}"}}
for key, path in (
    ("list", "/v1/reports"),
    ("current", "/v1/reports/current?scope=P6-DEMO&billing_period_id=2026-11-01_UTC&origin=SYNTHETIC"),
    ("v1", "/v1/reports/{v1_id}"),
    ("v2", "/v1/reports/{v2_id}"),
):
    req = urllib.request.Request(f"http://127.0.0.1:8001{{path}}", headers=hdrs)
    with urllib.request.urlopen(req, timeout=5) as resp:
        raw = resp.read().decode("utf-8")
        out[key] = {{"status": resp.status, "raw": raw, "json": json.loads(raw)}}

with urllib.request.urlopen("http://127.0.0.1:8001/ui", timeout=5) as resp:
    ui_html = resp.read().decode("utf-8")
    out["ui"] = {{
        "status": resp.status,
        "csp": resp.headers.get("Content-Security-Policy"),
        "has_synthetic": "SYNTHETIC" in ui_html,
    }}

with psycopg.connect({demo_read_dsn!r}, connect_timeout=3) as conn:
    conn.execute("SET LOCAL TRANSACTION READ ONLY")
    cnt_unset = conn.execute("SELECT count(*) FROM meterproof_read_model.v_published_reports").fetchone()
    conn.execute("SELECT set_config('meterproof.tenant_id', %s, true)", ({tenant_id!r},))
    cnt_set = conn.execute("SELECT count(*) FROM meterproof_read_model.v_published_reports").fetchone()
    out["positive_db"] = {{
        "reachable": True,
        "visible_without_guc": int(cnt_unset[0]),
        "visible_with_guc": int(cnt_set[0]),
    }}
    assert int(cnt_unset[0]) == 0 and int(cnt_set[0]) >= 2

egress = {{}}
for ip, port in (("1.1.1.1", 443), ("93.184.216.34", 443)):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(2.0)
    try:
        rc = sock.connect_ex((ip, port))
    finally:
        sock.close()
    assert rc != 0, f"egress unexpectedly succeeded to {{ip}}:{{port}}"
    egress[f"{{ip}}:{{port}}"] = rc
out["negative_egress"] = egress
print(json.dumps(out))
"""
    proc = _cmd(["docker", "exec", container_name, "python", "-c", script], timeout=60)
    return json.loads(proc.stdout.strip())


def _in_container_obs_probe(
    container_name: str,
    *,
    grafana_user: str,
    grafana_password: str,
) -> dict[str, Any]:
    """Verify isolated demo Prometheus scrapes verify-api:9101 and Grafana loads the dashboard."""
    script = f"""
import base64, json, time, urllib.request

auth = "Basic " + base64.b64encode(f"{grafana_user}:{grafana_password}".encode()).decode("ascii")
deadline = time.monotonic() + 35.0
prom_ok = False
targets_payload = {{}}
while time.monotonic() < deadline:
    try:
        with urllib.request.urlopen("http://prometheus:9090/api/v1/targets", timeout=3) as r:
            targets_payload = json.loads(r.read().decode("utf-8"))
        active = targets_payload.get("data", {{}}).get("activeTargets", [])
        if any(
            t.get("labels", {{}}).get("job") == "meterproof-verification-api"
            and t.get("health") == "up"
            for t in active
        ):
            prom_ok = True
            break
    except Exception:
        pass
    time.sleep(1.0)
assert prom_ok, f"Prometheus did not scrape verify-api:9101 healthy: {{targets_payload}}"

query_payload = {{}}
q_ok = False
while time.monotonic() < deadline:
    with urllib.request.urlopen(
        "http://prometheus:9090/api/v1/query?query=meterproof_api_requests_total", timeout=3
    ) as r:
        query_payload = json.loads(r.read().decode("utf-8"))
    if query_payload.get("data", {{}}).get("result"):
        q_ok = True
        break
    time.sleep(1.0)
assert q_ok, f"Prometheus missing meterproof_api_requests_total series: {{query_payload}}"

g_health = None
g_ds = []
g_dash = {{}}
while time.monotonic() < deadline:
    try:
        with urllib.request.urlopen("http://grafana:3000/api/health", timeout=3) as r:
            g_health = json.loads(r.read().decode("utf-8"))
        req_ds = urllib.request.Request(
            "http://grafana:3000/api/datasources", headers={{"Authorization": auth}}
        )
        with urllib.request.urlopen(req_ds, timeout=3) as r:
            g_ds = json.loads(r.read().decode("utf-8"))
        req_dash = urllib.request.Request(
            "http://grafana:3000/api/dashboards/uid/meterproof-p6-overview",
            headers={{"Authorization": auth}},
        )
        with urllib.request.urlopen(req_dash, timeout=3) as r:
            g_dash = json.loads(r.read().decode("utf-8"))
        if g_dash.get("dashboard", {{}}).get("uid") == "meterproof-p6-overview":
            break
    except Exception:
        pass
    time.sleep(1.0)
assert g_dash.get("dashboard", {{}}).get("uid") == "meterproof-p6-overview", g_dash
print(json.dumps({{
    "prometheus_target_up": prom_ok,
    "prometheus_api_metric_samples": len(query_payload.get("data", {{}}).get("result", [])),
    "grafana_health": g_health,
    "grafana_datasource_uids": [d.get("uid") for d in g_ds],
    "grafana_dashboard_uid": g_dash.get("dashboard", {{}}).get("uid"),
}}))
"""
    proc = _cmd(["docker", "exec", container_name, "python", "-c", script], timeout=60)
    return json.loads(proc.stdout.strip())


def run_p6_demo_release(out_dir: Path, *, skip_c4: bool | None = None) -> dict[str, Any]:
    """Execute full P6.4 local-demo lifecycle, rollback N -> N-1, egress isolation, and C4 check."""
    out_dir.mkdir(parents=True, exist_ok=True)
    do_c4 = not (skip_c4 if skip_c4 is not None else os.getenv("METERPROOF_SKIP_INNER_C4") == "1")
    before_manifest = (
        capture_sha256_manifest(out_dir / "before-p64-demo-sha256-manifest.json") if do_c4 else None
    )

    # 1. Build 2 distinct local verification_api images (N-1 = 0.1.0, N = 0.1.1)
    print("P64_STEP_1_BUILD_IMAGES", flush=True)
    for ver in ("0.1.0", "0.1.1"):
        _cmd(
            [
                "docker",
                "build",
                "-f",
                str(VERIFY_DOCKERFILE),
                "--build-arg",
                f"METERPROOF_SERVICE_VERSION={ver}",
                "-t",
                f"meterproof/verify-api:{ver}",
                ".",
            ],
            log_path=out_dir / f"build-verify-api-{ver}.log",
            timeout=600,
        )

    # 2. Compose config validation (incl. optional obs profile)
    admin_pw = f"demo-admin-{secrets.token_hex(8)}"
    read_pw = f"demo-read-{secrets.token_hex(12)}"
    grafana_pw = f"demo-graf-{secrets.token_urlsafe(10)}"
    read_token = secrets.token_urlsafe(24)
    clients_file = out_dir / "demo_verify_clients.json"
    seed_override = out_dir / "compose.p6-demo-seed.yaml"
    demo_project = f"meterproof_p6_demo_{uuid4().hex[:8]}"
    seed_pg_port = "54339"
    host_admin_dsn = f"postgresql://meterproof_local:{admin_pw}@127.0.0.1:{seed_pg_port}/meterproof"
    in_net_read_dsn = f"postgresql://meterproof_read:{read_pw}@demo-postgres:5432/meterproof"

    seed_override.write_text(
        "networks:\n"
        "  demo_seed_bridge:\n"
        "    driver: bridge\n"
        "services:\n"
        "  demo-postgres:\n"
        "    networks:\n"
        "      - demo_internal\n"
        "      - demo_seed_bridge\n"
        "    ports:\n"
        f'      - "127.0.0.1:{seed_pg_port}:5432"\n',
        encoding="utf-8",
    )

    clients_file.write_text(json.dumps({"clients": []}), encoding="utf-8")
    base_env = {
        **os.environ,
        "PYTHONDONTWRITEBYTECODE": "1",
        "METERPROOF_DEMO_ADMIN_PASSWORD": admin_pw,
        "METERPROOF_DEMO_READ_DATABASE_URL": in_net_read_dsn,
        "METERPROOF_DEMO_CLIENTS_FILE": str(clients_file),
        "METERPROOF_VERIFY_IMAGE_TAG": "0.1.1",
        "METERPROOF_VERIFY_SERVICE_VERSION": "0.1.1",
        "METERPROOF_GRAFANA_ADMIN_USER": "meterproof_local",
        "METERPROOF_GRAFANA_ADMIN_PASSWORD": grafana_pw,
        "METERPROOF_DEMO_METRICS_HOST": "0.0.0.0",
        "METERPROOF_DEMO_METRICS_PORT": "9101",
    }

    _cmd(
        [
            "docker",
            "compose",
            "-p",
            demo_project,
            "-f",
            str(DEMO_COMPOSE),
            "--profile",
            "obs",
            "config",
        ],
        env=base_env,
        log_path=out_dir / "demo-compose-config.log",
    )

    try:
        # 3. Seed demo DB over temporary host bridge (SQL/dbt path; Flink lab stopped)
        print("P64_STEP_2_SEED_SQL_DBT", flush=True)
        _cmd(
            [
                "docker",
                "compose",
                "-p",
                demo_project,
                "-f",
                str(DEMO_COMPOSE),
                "-f",
                str(seed_override),
                "up",
                "-d",
                "--wait",
                "demo-postgres",
            ],
            env=base_env,
            log_path=out_dir / "demo-seed-pg-up.log",
        )
        _wait_pg(host_admin_dsn)
        _cmd(
            [
                sys.executable,
                "-B",
                "-m",
                "alembic",
                "-c",
                "infra/db/alembic.ini",
                "upgrade",
                "head",
            ],
            env={
                **base_env,
                "METERPROOF_DATABASE_URL": host_admin_dsn.replace(
                    "postgresql://", "postgresql+psycopg://", 1
                ),
            },
            log_path=out_dir / "demo-alembic.log",
        )
        seeded = _seed_two_sql_dbt_versions(
            admin_dsn=host_admin_dsn,
            artifacts=out_dir / "seed-artifacts",
            read_token=read_token,
        )
        provision_ephemeral_read_login(host_admin_dsn, password=read_pw)
        clients_file.write_text(
            json.dumps(
                {
                    "clients": [
                        {
                            "token_sha256": seeded["read_token_sha256"],
                            "tenant_id": seeded["tenant_id"],
                            "scope": "read",
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )

        # Tear down temporary seed bridge cleanly while retaining volume, then switch to pure internal: true
        _cmd(
            ["docker", "compose", "-p", demo_project, "-f", str(DEMO_COMPOSE), "down"],
            env=base_env,
            log_path=out_dir / "demo-seed-detach.log",
        )
        base_env["METERPROOF_PUBLIC_DEMO_TENANT"] = seeded["tenant_id"]

        # 4. Boot isolated local demo (N = 0.1.1) with --profile obs strictly on demo_internal (internal: true)
        print("P64_STEP_3_ISOLATED_RELEASE_N", flush=True)
        _cmd(
            [
                "docker",
                "compose",
                "-p",
                demo_project,
                "-f",
                str(DEMO_COMPOSE),
                "--profile",
                "obs",
                "up",
                "-d",
                "--wait",
            ],
            env=base_env,
            log_path=out_dir / "demo-release-n-up.log",
        )
        verify_cname = f"{demo_project}-verify-api-1"
        pg_cname = f"{demo_project}-demo-postgres-1"

        net_inspect = json.loads(
            _cmd(["docker", "network", "inspect", f"{demo_project}_demo_internal"]).stdout
        )[0]
        assert net_inspect["Internal"] is True, net_inspect
        v_inspect = json.loads(_cmd(["docker", "inspect", verify_cname]).stdout)[0]
        mounted_srcs = [m.get("Source", "") for m in v_inspect.get("Mounts", [])]
        assert not any("openrouter.env" in s.lower() for s in mounted_srcs), mounted_srcs

        v1_id = seeded["v1"]["published"]["report_version_id"]
        v2_id = seeded["v2"]["published"]["report_version_id"]
        n_probe = _in_container_probe(
            verify_cname,
            expected_release="0.1.1",
            bearer_token=read_token,
            v1_id=v1_id,
            v2_id=v2_id,
            tenant_id=seeded["tenant_id"],
            demo_read_dsn=in_net_read_dsn,
        )
        assert len(n_probe["list"]["json"]["items"]) == 2
        assert n_probe["current"]["json"]["report_version_id"] == v2_id
        assert n_probe["v1"]["json"]["report_version_id"] == v1_id
        assert n_probe["current"]["json"] == seeded["v2"]["canonical_report"]
        assert n_probe["ui"]["has_synthetic"] is True
        assert "default-src 'none'" in str(n_probe["ui"]["csp"])

        obs_probe = _in_container_obs_probe(
            verify_cname,
            grafana_user="meterproof_local",
            grafana_password=grafana_pw,
        )

        ptr_before = _cmd(
            [
                "docker",
                "exec",
                pg_cname,
                "psql",
                "-U",
                "meterproof_local",
                "-d",
                "meterproof",
                "-t",
                "-A",
                "-c",
                f"SELECT pointer_version || '|' || current_report_version_id FROM meterproof.report_pointers WHERE tenant_id='{seeded['tenant_id']}' AND scope='P6-DEMO'",
            ]
        ).stdout.strip()

        # 5. Roll back verify-api N (0.1.1) -> N-1 (0.1.0) cleanly with --pull never & DB unchanged
        print("P64_STEP_4_ROLLBACK_N_MINUS_1", flush=True)
        rb_env = {
            **base_env,
            "METERPROOF_VERIFY_IMAGE_TAG": "0.1.0",
            "METERPROOF_VERIFY_SERVICE_VERSION": "0.1.0",
        }
        _cmd(
            [
                "docker",
                "compose",
                "-p",
                demo_project,
                "-f",
                str(DEMO_COMPOSE),
                "up",
                "-d",
                "--no-deps",
                "--force-recreate",
                "--pull",
                "never",
                "--wait",
                "verify-api",
            ],
            env=rb_env,
            log_path=out_dir / "demo-rollback-up.log",
        )
        rb_probe = _in_container_probe(
            verify_cname,
            expected_release="0.1.0",
            bearer_token=read_token,
            v1_id=v1_id,
            v2_id=v2_id,
            tenant_id=seeded["tenant_id"],
            demo_read_dsn=in_net_read_dsn,
        )
        assert rb_probe["list"]["raw"] == n_probe["list"]["raw"]
        assert rb_probe["current"]["raw"] == n_probe["current"]["raw"]
        assert rb_probe["v1"]["raw"] == n_probe["v1"]["raw"]

        rb_obs_probe = _in_container_obs_probe(
            verify_cname,
            grafana_user="meterproof_local",
            grafana_password=grafana_pw,
        )

        ptr_after = _cmd(
            [
                "docker",
                "exec",
                pg_cname,
                "psql",
                "-U",
                "meterproof_local",
                "-d",
                "meterproof",
                "-t",
                "-A",
                "-c",
                f"SELECT pointer_version || '|' || current_report_version_id FROM meterproof.report_pointers WHERE tenant_id='{seeded['tenant_id']}' AND scope='P6-DEMO'",
            ]
        ).stdout.strip()
        assert ptr_before == ptr_after == f"2|{v2_id}", (ptr_before, ptr_after)

        summary = {
            "origin": "SYNTHETIC",
            "disclosure": "local demo; no public deployment; Flink lab on demand",
            "spend_usd": 0,
            "network_internal": bool(net_inspect["Internal"]),
            "release_n": n_probe,
            "obs": obs_probe,
            "rollback_obs": rb_obs_probe,
            "rollback_n_minus_1": rb_probe,
            "pointer_before_rollback": ptr_before,
            "pointer_after_rollback": ptr_after,
            "pointer_unchanged": ptr_before == ptr_after,
            "seeded_tenant_id": seeded["tenant_id"],
            "v1_id": v1_id,
            "v2_id": v2_id,
        }
        (out_dir / "p6-demo-release-summary.json").write_text(
            json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8"
        )
    finally:
        print("P64_STEP_5_TEARDOWN", flush=True)
        _cmd(
            [
                "docker",
                "compose",
                "-p",
                demo_project,
                "-f",
                str(DEMO_COMPOSE),
                "--profile",
                "obs",
                "down",
                "-v",
                "--remove-orphans",
            ],
            env=base_env,
            check=False,
            log_path=out_dir / "demo-teardown.log",
        )

    if do_c4 and before_manifest is not None:
        after_manifest = capture_sha256_manifest(out_dir / "after-p64-demo-sha256-manifest.json")
        diffs = compare_manifests(before_manifest, after_manifest)
        (out_dir / "c4-demo-manifest-diff.json").write_text(
            json.dumps({"integrity_match": len(diffs) == 0, "diffs": diffs}, indent=2),
            encoding="utf-8",
        )
        assert len(diffs) == 0, diffs
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Execute P6.4 local-demo release and rollback.")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=MP_ROOT / "wave08/wave08b/phase4/demo",
    )
    args = parser.parse_args(argv)
    run_p6_demo_release(args.out_dir)
    print("P64_DEMO_RELEASE_COMPLETE", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
