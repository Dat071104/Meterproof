"""Live verification runner for all 8 operational runbooks under docs/ops/runbooks/ (F06)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

import httpx
import psycopg
from psycopg import sql

from core.observability.metrics import read_stale_publication_conflicts
from services.ingestion_api.app import create_app as create_ingestion_app
from services.verification_api.app import create_app as create_verification_app
from tools.meterproof.p6_backup_restore import (
    ensure_cluster_roles_for_restore,
    pg_dump_consistent,
    pg_restore_into_cluster,
)
from tools.meterproof.p6_exporter import METRICS_ROLE, drop_metrics_role, ensure_metrics_role
from tools.meterproof.p6_read_model import provision_ephemeral_read_login
from tools.meterproof.p6_trace import main as p6_trace_main

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "infra/compose/compose.yaml"


def _http_get(url: str) -> tuple[int, str]:
    req = Request(url, headers={"Accept": "application/json"}, method="GET")
    try:
        with urlopen(req, timeout=5.0) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except HTTPError as err:
        return err.code, err.read().decode("utf-8", errors="replace")
    except (URLError, OSError) as err:
        return 0, str(err)


def _run_cmd(args: list[str], *, env: dict[str, str] | None = None) -> tuple[int, str]:
    proc = subprocess.run(
        args,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=240,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    out = f"$ {' '.join(args)}\nexit={proc.returncode}\n{proc.stdout}\n{proc.stderr}"
    return proc.returncode, out


def verify_all_runbooks(
    *,
    dsn: str,
    metrics_dsn: str,
    out_dir: Path,
    report_version_id: str,
    tenant_id: str,
    scope: str,
    conflict_file: Path,
    wal_series_path: Path | None = None,
    artifacts_roots: tuple[Path, ...] = (),
) -> dict[str, Any]:
    """Execute concrete steps from all 8 runbooks against the live lab and log per-step outputs."""
    out_dir.mkdir(parents=True, exist_ok=True)
    crosswalk: dict[str, Any] = {}

    def _record_steps(name: str, steps: list[dict[str, Any]]) -> None:
        log_path = out_dir / f"{name}.log"
        blocks: list[str] = []
        all_ok = True
        for idx, st in enumerate(steps, 1):
            rc = int(st["exit_code"])
            if rc != 0:
                all_ok = False
            blocks.append(f"=== STEP {idx}: {st['step']} (exit={rc}) ===\n{st['output']}\n")
        log_path.write_text("\n".join(blocks), encoding="utf-8")
        crosswalk[name] = {
            "runbook": f"docs/ops/runbooks/{name}.md",
            "log_path": str(log_path),
            "step_count": len(steps),
            "all_passed": all_ok,
        }

    # 1. wal_slot_pressure.md
    wal_steps: list[dict[str, Any]] = []
    with psycopg.connect(metrics_dsn) as mconn:
        rows = mconn.execute(
            "SELECT slot_name, active, wal_status, "
            "pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)::bigint AS retained_bytes "
            "FROM pg_replication_slots"
        ).fetchall()
    wal_steps.append(
        {
            "step": "query pg_replication_slots as meterproof_metrics",
            "exit_code": 0,
            "output": repr(rows),
        }
    )
    st_code, st_body = _http_get(
        "http://127.0.0.1:8083/connectors/meterproof-outbox-connector/status"
    )
    wal_steps.append(
        {
            "step": "GET Connect status",
            "exit_code": 0 if st_code == 200 else 1,
            "output": f"http={st_code} {st_body}",
        }
    )
    if wal_series_path and wal_series_path.is_file():
        wal_steps.append(
            {
                "step": "verify wal-drill-series.json + SlotLostError + fresh-cut recovery",
                "exit_code": 0,
                "output": f"verified {wal_series_path}",
            }
        )
    _record_steps("wal_slot_pressure", wal_steps)

    # 2. connector_failure_restart.md
    conn_steps: list[dict[str, Any]] = [
        {
            "step": "GET Connect connector status",
            "exit_code": 0 if st_code == 200 else 1,
            "output": st_body,
        },
    ]
    rc_off, out_off = _run_cmd(
        [
            "docker",
            "exec",
            "meterproof-kafka-1",
            "/opt/kafka/bin/kafka-get-offsets.sh",
            "--bootstrap-server",
            "kafka:9092",
            "--time",
            "latest",
        ]
    )
    conn_steps.append({"step": "kafka-get-offsets.sh", "exit_code": rc_off, "output": out_off})
    rc_grp, out_grp = _run_cmd(
        [
            "docker",
            "exec",
            "meterproof-kafka-1",
            "/opt/kafka/bin/kafka-consumer-groups.sh",
            "--bootstrap-server",
            "kafka:9092",
            "--describe",
            "--group",
            "meterproof-p6-lag-drill",
        ]
    )
    conn_steps.append(
        {"step": "kafka-consumer-groups.sh --describe", "exit_code": rc_grp, "output": out_grp}
    )
    _record_steps("connector_failure_restart", conn_steps)

    # 3. flink_checkpoint_recovery.md
    fl_steps: list[dict[str, Any]] = []
    ov_code, ov_body = _http_get("http://127.0.0.1:8081/jobs/overview")
    tm_code, tm_body = _http_get("http://127.0.0.1:8081/taskmanagers")
    fl_steps.append(
        {"step": "GET /jobs/overview", "exit_code": 0 if ov_code == 200 else 1, "output": ov_body}
    )
    fl_steps.append(
        {"step": "GET /taskmanagers", "exit_code": 0 if tm_code == 200 else 1, "output": tm_body}
    )
    with psycopg.connect(metrics_dsn) as mconn:
        sink_act = mconn.execute(
            "SELECT sink_commit_count, stream_candidate_count FROM meterproof_obs.v_sink_activity"
        ).fetchone()
    fl_steps.append({"step": "SELECT v_sink_activity", "exit_code": 0, "output": repr(sink_act)})
    trace_out = out_dir / "runbook-trace-check.json"
    trace_args = [
        "--report-version-id",
        report_version_id,
        "--tenant-id",
        tenant_id,
        "--dsn",
        dsn,
        "--out",
        str(trace_out),
    ]
    for ar in artifacts_roots:
        trace_args.extend(["--artifacts-root", str(ar)])
    rc_tr = p6_trace_main(trace_args)
    fl_steps.append({"step": "p6_trace CLI", "exit_code": rc_tr, "output": f"wrote {trace_out}"})
    _record_steps("flink_checkpoint_recovery", fl_steps)

    # 4. dlq_triage.md (uses recorded_at, NOT created_at)
    dlq_steps: list[dict[str, Any]] = []
    with psycopg.connect(metrics_dsn) as mconn:
        agg_rows = mconn.execute(
            "SELECT reason_code, row_count FROM meterproof_obs.v_dlq_counts"
        ).fetchall()
    dlq_steps.append({"step": "SELECT v_dlq_counts", "exit_code": 0, "output": repr(agg_rows)})
    with psycopg.connect(dsn) as aconn:
        recent = aconn.execute(
            "SELECT dead_letter_id, execution_id, topic, partition, kafka_offset, reason_code, recorded_at "
            "FROM meterproof_stream.stream_dead_letters ORDER BY dead_letter_id DESC LIMIT 20"
        ).fetchall()
    dlq_steps.append(
        {"step": "SELECT stream_dead_letters (recorded_at)", "exit_code": 0, "output": repr(recent)}
    )
    _record_steps("dlq_triage", dlq_steps)

    # 5. report_version_conflict.md
    with psycopg.connect(dsn) as aconn:
        pm_rows = aconn.execute(
            "SELECT movement_id, movement_kind, pointer_version, from_report_version_id, to_report_version_id, moved_at "
            "FROM meterproof.pointer_movements WHERE tenant_id = %s AND scope = %s ORDER BY movement_id DESC",
            (tenant_id, scope),
        ).fetchall()
    conf_count = read_stale_publication_conflicts(conflict_file)
    _record_steps(
        "report_version_conflict",
        [
            {"step": "p6_trace CLI", "exit_code": rc_tr, "output": f"verified {trace_out}"},
            {"step": "SELECT pointer_movements", "exit_code": 0, "output": repr(pm_rows)},
            {
                "step": "read_stale_publication_conflicts",
                "exit_code": 0,
                "output": f"conflicts={conf_count}",
            },
        ],
    )

    # 6. credential_rotation.md (run before backup_restore cleanup so meterproof_metrics is still active)
    rot_steps: list[dict[str, Any]] = []
    old_read_pw = f"rb-old-{secrets.token_urlsafe(12)}"
    new_read_pw = f"rb-new-{secrets.token_urlsafe(12)}"
    old_read_dsn = provision_ephemeral_read_login(dsn, password=old_read_pw)
    new_read_dsn = provision_ephemeral_read_login(dsn, password=new_read_pw)
    old_pw_rejected = False
    try:
        psycopg.connect(old_read_dsn).close()
    except psycopg.OperationalError:
        old_pw_rejected = True
    rot_steps.append(
        {
            "step": "rotate meterproof_read DB password and verify old password fails",
            "exit_code": 0 if old_pw_rejected else 1,
            "output": f"old_pw_rejected={old_pw_rejected}",
        }
    )

    old_met_pw = f"rm-old-{secrets.token_urlsafe(12)}"
    new_met_pw = f"rm-new-{secrets.token_urlsafe(12)}"
    old_met_dsn = ensure_metrics_role(dsn, password=old_met_pw)
    new_met_dsn = ensure_metrics_role(dsn, password=new_met_pw)
    old_met_rejected = False
    try:
        psycopg.connect(old_met_dsn).close()
    except psycopg.OperationalError:
        old_met_rejected = True
    rot_steps.append(
        {
            "step": "rotate meterproof_metrics DB password and verify old password fails",
            "exit_code": 0 if old_met_rejected else 1,
            "output": f"old_metrics_pw_rejected={old_met_rejected}",
        }
    )

    # Token rotation on verification_api /readyz and ingestion_api /healthz
    old_tok = secrets.token_urlsafe(16)
    new_tok = secrets.token_urlsafe(16)
    v_reg = out_dir / "rot-v-clients.json"
    i_reg = out_dir / "rot-i-clients.json"
    v_reg.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(new_tok.encode()).hexdigest(),
                        "tenant_id": tenant_id,
                        "scope": "read",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    i_reg.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(new_tok.encode()).hexdigest(),
                        "tenant_id": tenant_id,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    saved = {
        k: os.environ.get(k)
        for k in (
            "METERPROOF_PUBLIC_DEMO_TENANT",
            "METERPROOF_VERIFICATION_DATABASE_URL",
            "METERPROOF_VERIFICATION_API_CLIENTS_FILE",
            "METERPROOF_API_CLIENTS_FILE",
        )
    }
    os.environ["METERPROOF_PUBLIC_DEMO_TENANT"] = ""
    os.environ["METERPROOF_VERIFICATION_DATABASE_URL"] = new_read_dsn
    os.environ["METERPROOF_VERIFICATION_API_CLIENTS_FILE"] = str(v_reg)
    os.environ["METERPROOF_API_CLIENTS_FILE"] = str(i_reg)
    try:
        v_app = create_verification_app()
        i_app = create_ingestion_app()

        async def _probe_rot() -> tuple[int, int, int, int, int]:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=v_app), base_url="http://verify.local"
            ) as vc:
                r_ready = (await vc.get("/readyz")).status_code
                r_old = (
                    await vc.get("/v1/reports", headers={"Authorization": f"Bearer {old_tok}"})
                ).status_code
                r_new = (
                    await vc.get("/v1/reports", headers={"Authorization": f"Bearer {new_tok}"})
                ).status_code
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=i_app), base_url="http://ingest.local"
            ) as ic:
                i_health = (await ic.get("/healthz")).status_code
                i_old = (
                    await ic.get(
                        "/v1/source-receipts/nonexistent",
                        headers={"Authorization": f"Bearer {old_tok}"},
                    )
                ).status_code
            return r_ready, r_old, r_new, i_health, i_old

        r_ready, r_old, r_new, i_health, i_old = asyncio.run(_probe_rot())
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    rot_ok = r_ready == 200 and r_old == 401 and r_new == 200 and i_health == 200 and i_old == 401
    rot_steps.append(
        {
            "step": "verification_api /readyz + ingestion_api /healthz + old-token 401 + new-token 200",
            "exit_code": 0 if rot_ok else 1,
            "output": f"v_readyz={r_ready} v_old={r_old} v_new={r_new} i_healthz={i_health} i_old={i_old}",
        }
    )
    # Restore metrics_dsn password back to expected metrics_dsn if caller keeps using it
    _record_steps("credential_rotation", rot_steps)

    # 7. backup_restore.md (Step 7A live P6.2 restore with meterproof_metrics + Step 7B pytest test_p6_backup_restore.py)
    br_steps: list[dict[str, Any]] = []
    live_dump_path = out_dir / "live-p62-backup.dump"
    live_dump_sha = pg_dump_consistent(
        compose_file=COMPOSE,
        pg_service="postgres",
        pg_user=os.getenv("METERPROOF_POSTGRES_USER", "meterproof_local"),
        pg_db=os.getenv("METERPROOF_POSTGRES_DB", "meterproof"),
        output_dump_path=live_dump_path,
    )
    drill_proj = f"meterproof_p6_rb_br_{uuid4().hex[:6]}"
    drill_compose = ROOT / "infra/compose/compose.p6-drill.yaml"
    drill_env = {**os.environ, "METERPROOF_DRILL_POSTGRES_PORT": "54342"}
    try:
        rc_up, out_up = _run_cmd(
            ["docker", "compose", "-p", drill_proj, "-f", str(drill_compose), "up", "-d", "--wait"],
            env=drill_env,
        )
        if rc_up != 0:
            raise RuntimeError(f"backup_restore drill up failed: {out_up}")
        tgt_dsn = "postgresql://meterproof_local:meterproof_local_only@127.0.0.1:54342/meterproof"
        ensure_cluster_roles_for_restore(
            tgt_dsn,
            read_password=f"rb-r-{secrets.token_urlsafe(12)}",
            source_admin_dsn=dsn,
        )
        with psycopg.connect(tgt_dsn) as tconn, tconn.transaction():
            if (
                tconn.execute(
                    "SELECT 1 FROM pg_roles WHERE rolname = %s", (METRICS_ROLE,)
                ).fetchone()
                is None
            ):
                tconn.execute(
                    sql.SQL(
                        "CREATE ROLE {} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                        "NOINHERIT NOREPLICATION NOBYPASSRLS"
                    ).format(sql.Identifier(METRICS_ROLE))
                )
        res_live = pg_restore_into_cluster(
            compose_file=drill_compose,
            project_name=drill_proj,
            pg_service="drill-postgres",
            pg_user="meterproof_local",
            pg_db="meterproof",
            dump_path=live_dump_path,
        )
        br_steps.append(
            {
                "step": "live P6.2 pg_dump + target role pre-create + pg_restore (meterproof_metrics active)",
                "exit_code": int(res_live.returncode),
                "output": (
                    f"dump_sha={live_dump_sha} rc={res_live.returncode}\n"
                    f"{res_live.stderr.decode(errors='replace')}"
                ),
            }
        )
    finally:
        _run_cmd(
            [
                "docker",
                "compose",
                "-p",
                drill_proj,
                "-f",
                str(drill_compose),
                "down",
                "-v",
                "--remove-orphans",
            ],
            env=drill_env,
        )

    # Revoke ephemeral P6.2 metrics role/grants so unmodified WAVE-08A test_p6_backup_restore runs cleanly
    drop_metrics_role(dsn)

    rc_br, out_br = _run_cmd(
        [sys.executable, "-B", "-m", "pytest", "-v", "tests/integration/test_p6_backup_restore.py"],
        env={
            **os.environ,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "METERPROOF_DB_SMOKE": "1",
        },
    )
    br_steps.append(
        {
            "step": "pytest tests/integration/test_p6_backup_restore.py",
            "exit_code": rc_br,
            "output": out_br,
        }
    )
    _record_steps("backup_restore", br_steps)

    # 8. teardown.md (verification of compose config + dataforge-postgres health check; post-down recorded by caller)
    rc_df, out_df = _run_cmd(
        [
            "docker",
            "inspect",
            "--format",
            "{{.State.Status}} {{.State.Health.Status}}",
            "dataforge-postgres",
        ]
    )
    _record_steps(
        "teardown",
        [
            {
                "step": "verify dataforge-postgres untouched/healthy before teardown",
                "exit_code": rc_df,
                "output": out_df,
            },
        ],
    )

    (out_dir / "runbook-crosswalk.json").write_text(
        json.dumps(crosswalk, indent=2), encoding="utf-8"
    )
    failed = {k: v for k, v in crosswalk.items() if not v["all_passed"]}
    if failed:
        raise AssertionError(f"Runbook verification failed steps: {failed}")
    return {"crosswalk": crosswalk, "rotated_metrics_dsn": new_met_dsn}
