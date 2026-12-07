"""Live step-level verification runner for all 8 operational runbooks under docs/ops/runbooks/ (F06/R3)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import secrets
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

import httpx
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from core.observability.metrics import read_stale_publication_conflicts
from services.ingestion_api.app import create_app as create_ingestion_app
from services.verification_api.app import create_app as create_verification_app
from tools.meterproof.p4_cdc import check_cdc_resume, retained_offsets
from tools.meterproof.p4_setup import CDC_ROLE, SINK_ROLE, ensure_p4_database_setup
from tools.meterproof.p6_backup_restore import (
    ensure_cluster_roles_for_restore,
    pg_dump_consistent,
    pg_restore_into_cluster,
)
from tools.meterproof.p6_exporter import METRICS_ROLE, drop_metrics_role, ensure_metrics_role
from tools.meterproof.p6_read_model import provision_ephemeral_read_login
from tools.meterproof.p6_trace import main as p6_trace_main
from tools.meterproof.p6_wal_drill import (
    ALERT_THRESHOLD_BYTES,
    MAX_ELAPSED_SECONDS,
    MAX_WAL_GEN_BYTES,
)
from tools.meterproof.p6_wal_evidence import validate_series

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


def _role_dsn(admin_dsn: str, role: str, password: str) -> str:
    parts = conninfo_to_dict(admin_dsn.replace("postgresql+psycopg://", "postgresql://", 1))
    parts["user"] = role
    parts["password"] = password
    return make_conninfo("", **{k: str(v) for k, v in parts.items() if v is not None})


def validate_wal_drill_assertions(
    series_path: Path | None,
    summary_path: Path | None = None,
) -> tuple[int, str]:
    """Parse and assert WAL drill series & summary invariants instead of checking file existence."""
    if series_path is None or not series_path.is_file():
        return 1, f"missing wal-drill-series.json: {series_path}"
    try:
        series = json.loads(series_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return 1, f"invalid JSON in {series_path}: {exc}"
    if not isinstance(series, list) or not series:
        return 1, f"invalid wal-drill-series.json (expected non-empty list): {series_path}"
    phases = {row.get("phase") for row in series if isinstance(row, dict)}
    required_phases = {
        "before",
        "healthy_baseline",
        "pressured",
        "resumed_resolved",
        "slot_lost",
        "fresh_cut_recovery",
        "after",
    }
    missing_phases = sorted(required_phases - phases)
    if missing_phases:
        return 1, f"wal-drill-series missing required phases: {missing_phases}"

    resolved_summary = summary_path
    if resolved_summary is None:
        for cand in (
            series_path.parent / "wal-drill-summary.json",
            series_path.parent / "wal-live" / "wal-drill-summary.json",
        ):
            if cand.is_file():
                resolved_summary = cand
                break
    if resolved_summary is None or not resolved_summary.is_file():
        return 1, f"missing wal-drill-summary.json next to {series_path}"
    try:
        summary = json.loads(resolved_summary.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return 1, f"invalid JSON in {resolved_summary}: {exc}"
    if not isinstance(summary, dict):
        return 1, f"invalid summary object in {resolved_summary}"

    try:
        validate_series(series, summary, series_path)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError) as exc:
        return 1, f"WAL series assertion failure: {exc}"

    checks: list[tuple[bool, str]] = [
        (
            int(summary.get("actual_generated_wal_bytes", MAX_WAL_GEN_BYTES + 1))
            <= MAX_WAL_GEN_BYTES,
            f"actual_generated_wal_bytes={summary.get('actual_generated_wal_bytes')}",
        ),
        (
            float(summary.get("elapsed_seconds", MAX_ELAPSED_SECONDS + 1)) <= MAX_ELAPSED_SECONDS,
            f"elapsed_seconds={summary.get('elapsed_seconds')}",
        ),
        (
            int(summary.get("healthy_retained_bytes", ALERT_THRESHOLD_BYTES))
            < ALERT_THRESHOLD_BYTES,
            f"healthy_retained_bytes={summary.get('healthy_retained_bytes')}",
        ),
        (
            int(summary.get("pressured_retained_bytes", 0)) > ALERT_THRESHOLD_BYTES,
            f"pressured_retained_bytes={summary.get('pressured_retained_bytes')}",
        ),
        (
            int(summary.get("resolved_retained_bytes", ALERT_THRESHOLD_BYTES))
            < ALERT_THRESHOLD_BYTES,
            f"resolved_retained_bytes={summary.get('resolved_retained_bytes')}",
        ),
        (
            summary.get("slot_lost_refused") is True,
            f"slot_lost_refused={summary.get('slot_lost_refused')}",
        ),
    ]
    fcr = summary.get("fresh_cut_recovery") or {}
    checks.extend(
        [
            (
                fcr.get("population_equals_source") is True,
                f"population_equals_source={fcr.get('population_equals_source')}",
            ),
            (
                int(fcr.get("post_cut_expected_count", 0)) > 0
                and fcr.get("post_cut_expected_count") == fcr.get("post_cut_arrived_count"),
                f"post_cut_counts={fcr.get('post_cut_arrived_count')}/{fcr.get('post_cut_expected_count')}",
            ),
            (
                fcr.get("old_slot_still_refused") is True,
                f"old_slot_still_refused={fcr.get('old_slot_still_refused')}",
            ),
        ]
    )
    failures = [msg for ok, msg in checks if not ok]
    if failures:
        return 1, f"WAL drill assertion failures: {failures}"
    return (
        0,
        (
            f"validated {series_path} & {resolved_summary}: "
            f"wal_bytes={summary['actual_generated_wal_bytes']} elapsed={summary['elapsed_seconds']}s "
            f"recovered_rows={fcr.get('recovered_total_rows')} post_cut={fcr.get('post_cut_arrived_count')}"
        ),
    )


def validate_trace_assertions(trace_path: Path | None) -> tuple[int, str]:
    """Parse and assert cut-bound lineage, P5 proof binding, and matching receipt hashes."""
    if trace_path is None or not trace_path.is_file():
        return 1, f"missing trace JSON: {trace_path}"
    try:
        payload = json.loads(trace_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return 1, f"invalid JSON in {trace_path}: {exc}"
    if not isinstance(payload, dict):
        return 1, f"invalid trace object: {trace_path}"
    cut_lineage = payload.get("cut_lineage") or {}
    cut_source = cut_lineage.get("source")
    p5_binding = payload.get("p5_proof_binding") or {}
    p5_status = p5_binding.get("status")
    receipts = payload.get("receipts_and_deliveries") or []
    if cut_source != "app_source_cut":
        return 1, f"unexpected cut_lineage.source={cut_source!r}"
    if cut_lineage.get("all_receipt_hashes_match") is not True:
        return (
            1,
            f"cut_lineage.all_receipt_hashes_match={cut_lineage.get('all_receipt_hashes_match')!r}",
        )
    if cut_lineage.get("snapshot_matches_cut") is not True:
        return 1, f"cut_lineage.snapshot_matches_cut={cut_lineage.get('snapshot_matches_cut')!r}"
    if p5_status != "bound" or p5_binding.get("comparison_status") != "EQUAL":
        return 1, f"unexpected p5_proof_binding={p5_binding!r}"
    if not receipts or not all(bool(r.get("cut_payload_hash_matches")) for r in receipts):
        return 1, f"receipts_and_deliveries hash match failure in {trace_path}"
    return 0, f"validated {trace_path}: source={cut_source} p5={p5_status} receipts={len(receipts)}"


def validate_load_results_assertions(load_path: Path | None) -> tuple[str, int | None, str]:
    """Parse and assert p6-load-results.json recovery trials and lag series; PENDING if absent."""
    if load_path is None or not load_path.is_file():
        return "PENDING", None, f"load results artifact not provided/executed ({load_path})"
    try:
        payload = json.loads(load_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return "FAILED", 1, f"invalid JSON in {load_path}: {exc}"
    trials = payload.get("recovery_trials") or []
    e2e_trials = payload.get("e2e_trials") or []
    lag_samples = payload.get("consumer_lag_series") or []
    if len(trials) < 3:
        return "FAILED", 1, f"expected >= 3 recovery trials, got {len(trials)}"
    for tr in trials:
        if not tr.get("execution_id") or not tr.get("job_id"):
            return "FAILED", 1, f"recovery trial missing execution/job id: {tr}"
        if float(tr.get("recovery_duration_ms", 0)) <= 0:
            return "FAILED", 1, f"recovery trial non-positive duration: {tr}"
        if int(tr.get("completed_checkpoint_id", -1)) < int(tr.get("covering_checkpoint_id", 0)):
            return "FAILED", 1, f"covering checkpoint not reached: {tr}"
    if len(e2e_trials) < 3:
        return "FAILED", 1, f"expected >= 3 e2e trials, got {len(e2e_trials)}"
    if not lag_samples:
        return "FAILED", 1, f"missing consumer_lag_series in {load_path}"
    return (
        "PASSED",
        0,
        f"validated {load_path}: recovery_trials={len(trials)}, e2e_trials={len(e2e_trials)}, lag_samples={len(lag_samples)}",
    )


def validate_phase3_summary_assertions(
    summary_path: Path | None,
    *,
    alert_names: Sequence[str],
) -> tuple[str, int | None, str]:
    """Parse and assert firing/resolution states in Phase 3 alert summary; PENDING if absent."""
    if summary_path is None or not summary_path.is_file():
        return "PENDING", None, f"phase3 summary artifact not provided/executed ({summary_path})"
    try:
        payload = json.loads(summary_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return "FAILED", 1, f"invalid JSON in {summary_path}: {exc}"
    alerts = payload.get("alerts") or {}
    details: list[str] = []
    for name in alert_names:
        entry = alerts.get(name)
        if not isinstance(entry, dict):
            return "PENDING", None, f"alert {name} not recorded in {summary_path}"
        fired_state = (entry.get("fired") or {}).get("state")
        resolved_state = (entry.get("resolved") or {}).get("state")
        if fired_state != "firing" or resolved_state != "resolved":
            return (
                "FAILED",
                1,
                f"alert {name} invalid states fired={fired_state!r} resolved={resolved_state!r}",
            )
        if name == "MeterproofDlqArrivalRate" and int(entry.get("dlq_count_preserved", 0)) < 1:
            return "FAILED", 1, f"dlq_count_preserved={entry.get('dlq_count_preserved')} < 1"
        details.append(f"{name}=firing->resolved")
    return "PASSED", 0, f"validated {summary_path}: {', '.join(details)}"


def _step(
    step_id: str,
    step: str,
    *,
    status: str,
    exit_code: int | None,
    evidence: str,
    output: str,
) -> dict[str, Any]:
    return {
        "step_id": step_id,
        "step": step,
        "status": status,
        "exit_code": exit_code,
        "evidence": evidence,
        "output": output,
    }


def _summarize_runbook(name: str, log_path: Path, steps: list[dict[str, Any]]) -> dict[str, Any]:
    passed = sum(1 for st in steps if st["status"] == "PASSED")
    pending = sum(1 for st in steps if st["status"] == "PENDING")
    failed = sum(1 for st in steps if st["status"] == "FAILED")
    all_passed = failed == 0 and pending == 0 and passed == len(steps)
    status = "PASSED" if all_passed else ("FAILED" if failed > 0 else "PENDING")
    blocks: list[str] = []
    for idx, st in enumerate(steps, 1):
        blocks.append(
            f"=== STEP {idx} ({st['step_id']}): {st['step']} "
            f"[status={st['status']}, exit={st['exit_code']}, evidence={st['evidence']}] ===\n"
            f"{st['output']}\n"
        )
    log_path.write_text("\n".join(blocks), encoding="utf-8")
    return {
        "runbook": f"docs/ops/runbooks/{name}.md",
        "log_path": str(log_path),
        "step_count": len(steps),
        "passed_steps": passed,
        "pending_steps": pending,
        "failed_steps": failed,
        "status": status,
        "all_passed": all_passed,
        "steps": [
            {
                "step_id": st["step_id"],
                "step": st["step"],
                "status": st["status"],
                "exit_code": st["exit_code"],
                "evidence": st["evidence"],
            }
            for st in steps
        ],
    }


def update_teardown_crosswalk(
    out_dir: Path,
    *,
    down_exit: int,
    down_output: str,
    post_ps_exit: int,
    post_ps_output: str,
    c4_diffs: Sequence[str],
    c4_diff_path: Path,
    demo_teardown_status: str = "PENDING",
    demo_teardown_exit: int | None = None,
    demo_teardown_output: str = (
        "Not executed in Phase 3 full-lab session (demo stack not running; executed in P6.4 demo verification)."
    ),
) -> dict[str, Any]:
    """Update teardown.log and runbook-crosswalk.json after live Compose teardown & C4 diff."""
    td_steps = [
        _step(
            "TD-1",
            "docker compose --profile full --profile obs down -v --remove-orphans",
            status="PASSED" if down_exit == 0 else "FAILED",
            exit_code=down_exit,
            evidence="runbooks/teardown.log",
            output=down_output,
        ),
        _step(
            "TD-2",
            "demo stack down -v --remove-orphans (when running)",
            status=demo_teardown_status,
            exit_code=demo_teardown_exit,
            evidence="P6.4 demo release or PENDING in Phase 3 lab",
            output=demo_teardown_output,
        ),
        _step(
            "TD-3",
            "verify zero meterproof containers/volumes and dataforge-postgres healthy/untouched",
            status="PASSED" if post_ps_exit == 0 else "FAILED",
            exit_code=post_ps_exit,
            evidence="runbooks/teardown.log",
            output=post_ps_output,
        ),
        _step(
            "TD-4",
            "verify C4 historical SHA-256 manifest diff (0 diffs)",
            status="PASSED" if len(c4_diffs) == 0 else "FAILED",
            exit_code=0 if len(c4_diffs) == 0 else 1,
            evidence=str(c4_diff_path),
            output=f"c4_diffs={list(c4_diffs)}",
        ),
    ]
    td_entry = _summarize_runbook("teardown", out_dir / "teardown.log", td_steps)
    cw_path = out_dir / "runbook-crosswalk.json"
    crosswalk = json.loads(cw_path.read_text(encoding="utf-8"))
    crosswalk["teardown"] = td_entry
    cw_path.write_text(json.dumps(crosswalk, indent=2), encoding="utf-8")
    return crosswalk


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
    wal_summary_path: Path | None = None,
    phase3_summary_path: Path | None = None,
    load_results_path: Path | None = None,
    cdc_old_password: str | None = None,
    sink_old_password: str | None = None,
    artifacts_roots: tuple[Path, ...] = (),
) -> dict[str, Any]:
    """Execute step-level verification across all 8 runbooks and validate referenced JSON assertions."""
    out_dir.mkdir(parents=True, exist_ok=True)
    crosswalk: dict[str, Any] = {}

    def _record_steps(name: str, steps: list[dict[str, Any]]) -> None:
        crosswalk[name] = _summarize_runbook(name, out_dir / f"{name}.log", steps)

    # 1. wal_slot_pressure.md
    wal_steps: list[dict[str, Any]] = []
    with psycopg.connect(metrics_dsn) as mconn:
        rows = mconn.execute(
            "SELECT slot_name, active, wal_status, "
            "pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)::bigint AS retained_bytes "
            "FROM pg_replication_slots"
        ).fetchall()
    wal_steps.append(
        _step(
            "WAL-1",
            "query pg_replication_slots as meterproof_metrics",
            status="PASSED" if rows else "FAILED",
            exit_code=0 if rows else 1,
            evidence="live SQL (meterproof_metrics)",
            output=repr(rows),
        )
    )
    st_code, st_body = _http_get(
        "http://127.0.0.1:8083/connectors/meterproof-outbox-connector/status"
    )
    st_ok = st_code == 200
    if st_ok:
        try:
            st_json = json.loads(st_body)
            st_ok = (st_json.get("connector") or {}).get("state") == "RUNNING"
        except json.JSONDecodeError:
            st_ok = False
    wal_steps.append(
        _step(
            "WAL-2",
            "GET Connect connector status (RUNNING)",
            status="PASSED" if st_ok else "FAILED",
            exit_code=0 if st_ok else 1,
            evidence="http://127.0.0.1:8083/connectors/meterproof-outbox-connector/status",
            output=f"http={st_code} {st_body}",
        )
    )
    w_alert_status, w_alert_rc, w_alert_msg = validate_phase3_summary_assertions(
        phase3_summary_path,
        alert_names=("MeterproofSlotWalPressure", "MeterproofConnectUnavailable"),
    )
    wal_steps.append(
        _step(
            "WAL-3",
            "validate MeterproofSlotWalPressure & connector resume alert assertions",
            status=w_alert_status,
            exit_code=w_alert_rc,
            evidence=str(phase3_summary_path) if phase3_summary_path else "PENDING",
            output=w_alert_msg,
        )
    )
    if wal_series_path is None:
        wal_steps.append(
            _step(
                "WAL-4",
                "validate wal-drill-series.json + wal-drill-summary.json + fresh-cut recovery",
                status="PENDING",
                exit_code=None,
                evidence="PENDING",
                output="wal_series_path not provided",
            )
        )
    else:
        rc_wal, msg_wal = validate_wal_drill_assertions(wal_series_path, wal_summary_path)
        wal_steps.append(
            _step(
                "WAL-4",
                "validate wal-drill-series.json + wal-drill-summary.json + fresh-cut recovery",
                status="PASSED" if rc_wal == 0 else "FAILED",
                exit_code=rc_wal,
                evidence=str(wal_series_path),
                output=msg_wal,
            )
        )
    _record_steps("wal_slot_pressure", wal_steps)

    # 2. connector_failure_restart.md
    conn_steps: list[dict[str, Any]] = [
        _step(
            "CONN-1",
            "GET Connect connector status (RUNNING)",
            status="PASSED" if st_ok else "FAILED",
            exit_code=0 if st_ok else 1,
            evidence="http://127.0.0.1:8083/connectors/meterproof-outbox-connector/status",
            output=st_body,
        ),
    ]
    slot_resume_ok = False
    slot_resume_out = ""
    try:
        conn_offsets = retained_offsets("meterproof-outbox-connector")
        if not conn_offsets:
            with psycopg.connect(dsn) as cur_conn:
                cur_row = cur_conn.execute("SELECT pg_current_wal_lsn()::text").fetchone()
                assert cur_row is not None
                conn_offsets = [{"offset": {"lsn": str(cur_row[0])}}]
        res_slot = check_cdc_resume(
            dsn,
            slot_name="meterproof_outbox_slot",
            stored_offsets=conn_offsets,
        )
        slot_resume_ok = res_slot.get("wal_status") in ("reserved", "extended")
        slot_resume_out = repr(res_slot)
    except Exception as exc:  # noqa: BLE001
        slot_resume_out = f"{type(exc).__name__}: {exc}"
    conn_steps.append(
        _step(
            "CONN-2",
            "check pg_replication_slots via check_cdc_resume before restart",
            status="PASSED" if slot_resume_ok else "FAILED",
            exit_code=0 if slot_resume_ok else 1,
            evidence="tools.meterproof.p4_cdc.check_cdc_resume",
            output=slot_resume_out,
        )
    )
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
    conn_steps.append(
        _step(
            "CONN-3",
            "kafka-get-offsets.sh --time latest",
            status="PASSED" if rc_off == 0 and out_off.strip() else "FAILED",
            exit_code=rc_off,
            evidence="docker exec meterproof-kafka-1",
            output=out_off,
        )
    )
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
        _step(
            "CONN-4",
            "kafka-consumer-groups.sh --describe --group meterproof-p6-lag-drill",
            status="PASSED" if rc_grp == 0 else "FAILED",
            exit_code=rc_grp,
            evidence="docker exec meterproof-kafka-1",
            output=out_grp,
        )
    )
    c_alert_status, c_alert_rc, c_alert_msg = validate_phase3_summary_assertions(
        phase3_summary_path,
        alert_names=("MeterproofConnectUnavailable", "MeterproofKafkaConsumerLag"),
    )
    conn_steps.append(
        _step(
            "CONN-5",
            "validate connector pause/resume & Kafka lag alert firing/resolution",
            status=c_alert_status,
            exit_code=c_alert_rc,
            evidence=str(phase3_summary_path) if phase3_summary_path else "PENDING",
            output=c_alert_msg,
        )
    )
    _record_steps("connector_failure_restart", conn_steps)

    # 3. flink_checkpoint_recovery.md
    fl_steps: list[dict[str, Any]] = []
    ov_code, ov_body = _http_get("http://127.0.0.1:8081/jobs/overview")
    tm_code, tm_body = _http_get("http://127.0.0.1:8081/taskmanagers")
    job_ids: list[str] = []
    ov_ok = ov_code == 200
    if ov_ok:
        try:
            ov_json = json.loads(ov_body)
            job_ids = [str(j["jid"]) for j in ov_json.get("jobs", []) if j.get("jid")]
        except json.JSONDecodeError:
            ov_ok = False
    fl_steps.append(
        _step(
            "FLINK-1",
            "GET /jobs/overview",
            status="PASSED" if ov_ok else "FAILED",
            exit_code=0 if ov_ok else 1,
            evidence="http://127.0.0.1:8081/jobs/overview",
            output=ov_body,
        )
    )
    if job_ids:
        cp_url = f"http://127.0.0.1:8081/jobs/{job_ids[0]}/checkpoints"
        cp_code, cp_body = _http_get(cp_url)
        cp_ok = cp_code == 200
        if cp_ok:
            try:
                cp_json = json.loads(cp_body)
                cp_ok = isinstance(cp_json.get("counts"), dict)
            except json.JSONDecodeError:
                cp_ok = False
        fl_steps.append(
            _step(
                "FLINK-2",
                "GET /jobs/<job_id>/checkpoints",
                status="PASSED" if cp_ok else "FAILED",
                exit_code=0 if cp_ok else 1,
                evidence=cp_url,
                output=cp_body,
            )
        )
    else:
        fl_steps.append(
            _step(
                "FLINK-2",
                "GET /jobs/<job_id>/checkpoints",
                status="PENDING",
                exit_code=None,
                evidence="http://127.0.0.1:8081/jobs/overview (no jobs found)",
                output="No Flink job ID present in /jobs/overview",
            )
        )

    tm_ok = tm_code == 200
    if tm_ok:
        try:
            tm_json = json.loads(tm_body)
            tm_ok = len(tm_json.get("taskmanagers") or []) >= 1
        except json.JSONDecodeError:
            tm_ok = False
    fl_steps.append(
        _step(
            "FLINK-3",
            "GET /taskmanagers (>= 1 active)",
            status="PASSED" if tm_ok else "FAILED",
            exit_code=0 if tm_ok else 1,
            evidence="http://127.0.0.1:8081/taskmanagers",
            output=tm_body,
        )
    )
    with psycopg.connect(metrics_dsn) as mconn:
        sink_act = mconn.execute(
            "SELECT sink_commit_count, stream_candidate_count FROM meterproof_obs.v_sink_activity"
        ).fetchone()
    sink_ok = sink_act is not None and int(sink_act[0]) > 0 and int(sink_act[1]) > 0
    fl_steps.append(
        _step(
            "FLINK-4",
            "SELECT v_sink_activity",
            status="PASSED" if sink_ok else "FAILED",
            exit_code=0 if sink_ok else 1,
            evidence="live SQL (meterproof_obs.v_sink_activity)",
            output=repr(sink_act),
        )
    )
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
    rc_tr_val, msg_tr_val = (
        validate_trace_assertions(trace_out) if rc_tr == 0 else (rc_tr, "p6_trace failed")
    )
    fl_steps.append(
        _step(
            "FLINK-5",
            "p6_trace CLI + validate cut lineage & P5 proof binding",
            status="PASSED" if rc_tr == 0 and rc_tr_val == 0 else "FAILED",
            exit_code=0 if rc_tr == 0 and rc_tr_val == 0 else 1,
            evidence=str(trace_out),
            output=msg_tr_val,
        )
    )
    ld_status, ld_rc, ld_msg = validate_load_results_assertions(load_results_path)
    fl_steps.append(
        _step(
            "FLINK-6",
            "validate 3 T03 recovery trials (EQUAL + covering checkpoint)",
            status=ld_status,
            exit_code=ld_rc,
            evidence=str(load_results_path) if load_results_path else "PENDING",
            output=ld_msg,
        )
    )
    fa_status, fa_rc, fa_msg = validate_phase3_summary_assertions(
        phase3_summary_path, alert_names=("MeterproofFlinkCheckpointAgeHigh",)
    )
    fl_steps.append(
        _step(
            "FLINK-7",
            "validate MeterproofFlinkCheckpointAgeHigh alert firing/resolution",
            status=fa_status,
            exit_code=fa_rc,
            evidence=str(phase3_summary_path) if phase3_summary_path else "PENDING",
            output=fa_msg,
        )
    )
    _record_steps("flink_checkpoint_recovery", fl_steps)

    # 4. dlq_triage.md (uses recorded_at, NOT created_at)
    dlq_steps: list[dict[str, Any]] = []
    with psycopg.connect(metrics_dsn) as mconn:
        agg_rows = mconn.execute(
            "SELECT reason_code, row_count FROM meterproof_obs.v_dlq_counts"
        ).fetchall()
    dlq_steps.append(
        _step(
            "DLQ-1",
            "SELECT v_dlq_counts as meterproof_metrics",
            status="PASSED" if agg_rows else "FAILED",
            exit_code=0 if agg_rows else 1,
            evidence="live SQL (meterproof_obs.v_dlq_counts)",
            output=repr(agg_rows),
        )
    )
    with psycopg.connect(dsn) as aconn:
        recent = aconn.execute(
            "SELECT dead_letter_id, execution_id, topic, partition, kafka_offset, reason_code, recorded_at "
            "FROM meterproof_stream.stream_dead_letters ORDER BY dead_letter_id DESC LIMIT 20"
        ).fetchall()
    dlq_steps.append(
        _step(
            "DLQ-2",
            "SELECT stream_dead_letters (recorded_at) as operator",
            status="PASSED" if recent else "FAILED",
            exit_code=0 if recent else 1,
            evidence="live SQL (meterproof_stream.stream_dead_letters)",
            output=repr(recent),
        )
    )
    da_status, da_rc, da_msg = validate_phase3_summary_assertions(
        phase3_summary_path, alert_names=("MeterproofDlqArrivalRate",)
    )
    dlq_steps.append(
        _step(
            "DLQ-3",
            "validate MeterproofDlqArrivalRate firing/resolution & append-only preservation",
            status=da_status,
            exit_code=da_rc,
            evidence=str(phase3_summary_path) if phase3_summary_path else "PENDING",
            output=da_msg,
        )
    )
    _record_steps("dlq_triage", dlq_steps)

    # 5. report_version_conflict.md
    with psycopg.connect(dsn) as aconn:
        pm_rows = aconn.execute(
            "SELECT movement_id, movement_kind, pointer_version, from_report_version_id, to_report_version_id, moved_at "
            "FROM meterproof.pointer_movements WHERE tenant_id = %s AND scope = %s ORDER BY movement_id DESC",
            (tenant_id, scope),
        ).fetchall()
        ptr_row = aconn.execute(
            "SELECT current_report_version_id, pointer_version, billing_period_id, origin "
            "FROM meterproof.report_pointers WHERE tenant_id = %s AND scope = %s",
            (tenant_id, scope),
        ).fetchone()
        rcpt_row = aconn.execute(
            "SELECT source_receipt_id FROM meterproof.source_receipts WHERE tenant_id = %s LIMIT 1",
            (tenant_id,),
        ).fetchone()
    existing_receipt_id = str(rcpt_row[0]) if rcpt_row is not None else None

    # Confirm /v1/reports returns the pointer's current immutable version via verification_api
    v_probe_pw = f"rb-r5-{secrets.token_urlsafe(12)}"
    v_probe_read_dsn = provision_ephemeral_read_login(dsn, password=v_probe_pw)
    v_probe_tok = secrets.token_urlsafe(16)
    v_probe_reg = out_dir / "rvc-v-clients.json"
    v_probe_reg.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(v_probe_tok.encode()).hexdigest(),
                        "tenant_id": tenant_id,
                        "scope": "read",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    saved_rvc = {
        k: os.environ.get(k)
        for k in (
            "METERPROOF_PUBLIC_DEMO_TENANT",
            "METERPROOF_VERIFICATION_DATABASE_URL",
            "METERPROOF_VERIFICATION_API_CLIENTS_FILE",
        )
    }
    os.environ["METERPROOF_PUBLIC_DEMO_TENANT"] = ""
    os.environ["METERPROOF_VERIFICATION_DATABASE_URL"] = v_probe_read_dsn
    os.environ["METERPROOF_VERIFICATION_API_CLIENTS_FILE"] = str(v_probe_reg)
    try:
        rvc_app = create_verification_app()

        async def _check_reports() -> tuple[int, str]:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=rvc_app), base_url="http://verify.local"
            ) as vc:
                resp = await vc.get(
                    "/v1/reports", headers={"Authorization": f"Bearer {v_probe_tok}"}
                )
                return resp.status_code, resp.text

        rvc_code, rvc_body = asyncio.run(_check_reports())
    finally:
        for k, v in saved_rvc.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    ptr_match = ptr_row is not None and rvc_code == 200 and str(ptr_row[0]) in rvc_body
    conf_count = read_stale_publication_conflicts(conflict_file)
    ca_status, _ca_rc, ca_msg = validate_phase3_summary_assertions(
        phase3_summary_path, alert_names=("MeterproofReportVersionConflicts",)
    )
    _record_steps(
        "report_version_conflict",
        [
            _step(
                "RVC-1",
                "p6_trace CLI + validate cut lineage",
                status="PASSED" if rc_tr == 0 and rc_tr_val == 0 else "FAILED",
                exit_code=0 if rc_tr == 0 and rc_tr_val == 0 else 1,
                evidence=str(trace_out),
                output=msg_tr_val,
            ),
            _step(
                "RVC-2",
                "SELECT pointer_movements",
                status="PASSED" if pm_rows else "FAILED",
                exit_code=0 if pm_rows else 1,
                evidence="live SQL (meterproof.pointer_movements)",
                output=repr(pm_rows),
            ),
            _step(
                "RVC-3",
                "confirm meterproof.report_pointers matches verification_api GET /v1/reports",
                status="PASSED" if ptr_match else "FAILED",
                exit_code=0 if ptr_match else 1,
                evidence="live SQL + verification_api GET /v1/reports",
                output=f"pointer={ptr_row} http={rvc_code} match={ptr_match}",
            ),
            _step(
                "RVC-4",
                "read_stale_publication_conflicts & validate MeterproofReportVersionConflicts alert",
                status="PASSED"
                if conf_count > 0 and ca_status == "PASSED"
                else ("FAILED" if conf_count <= 0 or ca_status == "FAILED" else "PENDING"),
                exit_code=0
                if conf_count > 0 and ca_status == "PASSED"
                else (1 if conf_count <= 0 or ca_status == "FAILED" else None),
                evidence=f"{conflict_file} + {phase3_summary_path}",
                output=f"conflicts={conf_count}; {ca_msg}",
            ),
        ],
    )

    # 6. credential_rotation.md (OLD accepted -> ROTATE/RELOAD -> OLD rejected + NEW accepted)
    rot_steps: list[dict[str, Any]] = []

    # 6a. meterproof_read DB role rotation
    old_read_pw = f"rb-old-{secrets.token_urlsafe(12)}"
    new_read_pw = f"rb-new-{secrets.token_urlsafe(12)}"
    old_read_dsn = provision_ephemeral_read_login(dsn, password=old_read_pw)
    old_read_accepted = False
    try:
        with psycopg.connect(old_read_dsn) as rc_old:
            rc_old.execute(
                "SELECT count(*) FROM meterproof_read_model.v_published_reports"
            ).fetchone()
            old_read_accepted = True
    except psycopg.Error:
        old_read_accepted = False
    new_read_dsn = provision_ephemeral_read_login(dsn, password=new_read_pw)
    old_read_rejected = False
    try:
        psycopg.connect(old_read_dsn).close()
    except psycopg.OperationalError:
        old_read_rejected = True
    new_read_accepted = False
    try:
        with psycopg.connect(new_read_dsn) as rc_new:
            rc_new.execute(
                "SELECT count(*) FROM meterproof_read_model.v_published_reports"
            ).fetchone()
            new_read_accepted = True
    except psycopg.Error:
        new_read_accepted = False
    read_rot_ok = old_read_accepted and old_read_rejected and new_read_accepted
    rot_steps.append(
        _step(
            "ROT-DB-READ",
            "meterproof_read: OLD accepted -> rotate -> OLD rejected & NEW accepted",
            status="PASSED" if read_rot_ok else "FAILED",
            exit_code=0 if read_rot_ok else 1,
            evidence="live PostgreSQL (provision_ephemeral_read_login)",
            output=(
                f"old_accepted={old_read_accepted} "
                f"old_rejected={old_read_rejected} "
                f"new_accepted={new_read_accepted}"
            ),
        )
    )

    # 6b. meterproof_metrics DB role rotation + least-privilege verification
    old_met_accepted = False
    try:
        with psycopg.connect(metrics_dsn) as mc_old:
            mc_old.execute(
                "SELECT status, row_count FROM meterproof_obs.v_outbox_backlog"
            ).fetchall()
            old_met_accepted = True
    except psycopg.Error:
        old_met_accepted = False
    new_met_pw = f"rm-new-{secrets.token_urlsafe(12)}"
    new_met_dsn = ensure_metrics_role(dsn, password=new_met_pw)
    old_met_rejected = False
    try:
        psycopg.connect(metrics_dsn).close()
    except psycopg.OperationalError:
        old_met_rejected = True
    new_met_accepted = False
    metrics_denied_raw = False
    metrics_denied_read_model = False
    try:
        with psycopg.connect(new_met_dsn) as mc_new:
            mc_new.execute(
                "SELECT status, row_count FROM meterproof_obs.v_outbox_backlog"
            ).fetchall()
            new_met_accepted = True
            try:
                mc_new.execute("SELECT 1 FROM meterproof.source_receipts LIMIT 1")
            except psycopg.errors.InsufficientPrivilege:
                metrics_denied_raw = True
                mc_new.rollback()
            try:
                mc_new.execute("SELECT 1 FROM meterproof_read_model.v_published_reports LIMIT 1")
            except psycopg.errors.InsufficientPrivilege:
                metrics_denied_read_model = True
                mc_new.rollback()
    except psycopg.Error:
        new_met_accepted = False
    met_rot_ok = (
        old_met_accepted
        and old_met_rejected
        and new_met_accepted
        and metrics_denied_raw
        and metrics_denied_read_model
    )
    rot_steps.append(
        _step(
            "ROT-DB-METRICS",
            "meterproof_metrics: OLD accepted -> rotate -> OLD rejected, NEW accepted & Core/read denied",
            status="PASSED" if met_rot_ok else "FAILED",
            exit_code=0 if met_rot_ok else 1,
            evidence="live PostgreSQL (ensure_metrics_role)",
            output=(
                f"old_accepted={old_met_accepted} old_rejected={old_met_rejected} "
                f"new_accepted={new_met_accepted} denied_raw={metrics_denied_raw} "
                f"denied_read_model={metrics_denied_read_model}"
            ),
        )
    )

    # 6c. meterproof_cdc_reader & meterproof_stream_sink DB role rotation
    eff_cdc_old = cdc_old_password or os.getenv("METERPROOF_CDC_PG_PASSWORD")
    eff_sink_old = sink_old_password or os.getenv("METERPROOF_SINK_PG_PASSWORD")
    if eff_cdc_old and eff_sink_old:
        old_cdc_dsn = _role_dsn(dsn, CDC_ROLE, eff_cdc_old)
        old_sink_dsn = _role_dsn(dsn, SINK_ROLE, eff_sink_old)
        old_cdc_accepted = False
        old_sink_accepted = False
        try:
            with psycopg.connect(old_cdc_dsn) as c_old:
                c_old.execute("SELECT count(*) FROM meterproof.outbox_events").fetchone()
                old_cdc_accepted = True
        except psycopg.Error:
            old_cdc_accepted = False
        try:
            with psycopg.connect(old_sink_dsn) as s_old:
                s_old.execute(
                    "SELECT count(*) FROM meterproof_stream.sink_commit_receipts"
                ).fetchone()
                old_sink_accepted = True
        except psycopg.Error:
            old_sink_accepted = False
        new_cdc_pw = f"rcdc-new-{secrets.token_urlsafe(12)}"
        new_sink_pw = f"rsink-new-{secrets.token_urlsafe(12)}"
        ensure_p4_database_setup(
            dsn,
            cdc_password=new_cdc_pw,
            sink_password=new_sink_pw,
            create_cdc_slot=False,
        )
        new_cdc_dsn = _role_dsn(dsn, CDC_ROLE, new_cdc_pw)
        new_sink_dsn = _role_dsn(dsn, SINK_ROLE, new_sink_pw)
        old_cdc_rejected = False
        old_sink_rejected = False
        try:
            psycopg.connect(old_cdc_dsn).close()
        except psycopg.OperationalError:
            old_cdc_rejected = True
        try:
            psycopg.connect(old_sink_dsn).close()
        except psycopg.OperationalError:
            old_sink_rejected = True
        new_cdc_accepted = False
        new_sink_accepted = False
        try:
            with psycopg.connect(new_cdc_dsn) as c_new:
                c_new.execute("SELECT count(*) FROM meterproof.outbox_events").fetchone()
                new_cdc_accepted = True
        except psycopg.Error:
            new_cdc_accepted = False
        try:
            with psycopg.connect(new_sink_dsn) as s_new:
                s_new.execute(
                    "SELECT count(*) FROM meterproof_stream.sink_commit_receipts"
                ).fetchone()
                new_sink_accepted = True
        except psycopg.Error:
            new_sink_accepted = False
        cdc_sink_ok = (
            old_cdc_accepted
            and old_cdc_rejected
            and new_cdc_accepted
            and old_sink_accepted
            and old_sink_rejected
            and new_sink_accepted
        )
        rot_steps.append(
            _step(
                "ROT-DB-CDC-SINK",
                "meterproof_cdc_reader & meterproof_stream_sink: OLD accepted -> rotate -> OLD rejected & NEW accepted",
                status="PASSED" if cdc_sink_ok else "FAILED",
                exit_code=0 if cdc_sink_ok else 1,
                evidence="live PostgreSQL (ensure_p4_database_setup)",
                output=(
                    f"cdc(old_ok={old_cdc_accepted}, old_rej={old_cdc_rejected}, new_ok={new_cdc_accepted}) "
                    f"sink(old_ok={old_sink_accepted}, old_rej={old_sink_rejected}, new_ok={new_sink_accepted})"
                ),
            )
        )
    else:
        rot_steps.append(
            _step(
                "ROT-DB-CDC-SINK",
                "meterproof_cdc_reader & meterproof_stream_sink rotation",
                status="PENDING",
                exit_code=None,
                evidence="PENDING",
                output="Current CDC/sink passwords not supplied in caller environment",
            )
        )

    # 6d. API bearer token rotation (verification_api & ingestion_api)
    old_v_tok = secrets.token_urlsafe(16)
    new_v_tok = secrets.token_urlsafe(16)
    old_i_tok = secrets.token_urlsafe(16)
    new_i_tok = secrets.token_urlsafe(16)
    v_reg = out_dir / "rot-v-clients.json"
    i_reg = out_dir / "rot-i-clients.json"

    def _write_registries(v_tok: str, i_tok: str) -> None:
        v_reg.write_text(
            json.dumps(
                {
                    "clients": [
                        {
                            "token_sha256": hashlib.sha256(v_tok.encode()).hexdigest(),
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
                            "token_sha256": hashlib.sha256(i_tok.encode()).hexdigest(),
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
            "METERPROOF_DATABASE_URL",
        )
    }
    os.environ["METERPROOF_PUBLIC_DEMO_TENANT"] = ""
    os.environ["METERPROOF_VERIFICATION_DATABASE_URL"] = new_read_dsn
    os.environ["METERPROOF_DATABASE_URL"] = dsn
    os.environ["METERPROOF_VERIFICATION_API_CLIENTS_FILE"] = str(v_reg)
    os.environ["METERPROOF_API_CLIENTS_FILE"] = str(i_reg)
    i_probe_path = (
        f"/v1/source-receipts/{existing_receipt_id}"
        if existing_receipt_id
        else "/v1/source-receipts/nonexistent"
    )
    expected_i_ok = 200 if existing_receipt_id else 404
    try:
        # Phase A: initial provisioning -> verify OLD tokens ACCEPTED
        _write_registries(old_v_tok, old_i_tok)
        v_app_old = create_verification_app()
        i_app_old = create_ingestion_app()

        async def _probe_pre_rotation() -> tuple[int, int, int, int, int]:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=v_app_old), base_url="http://verify.local"
            ) as vc:
                vh = (await vc.get("/healthz")).status_code
                vr = (await vc.get("/readyz")).status_code
                v_old_ok = (
                    await vc.get("/v1/reports", headers={"Authorization": f"Bearer {old_v_tok}"})
                ).status_code
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=i_app_old), base_url="http://ingest.local"
            ) as ic:
                ih = (await ic.get("/healthz")).status_code
                i_old_ok = (
                    await ic.get(i_probe_path, headers={"Authorization": f"Bearer {old_i_tok}"})
                ).status_code
            return vh, vr, v_old_ok, ih, i_old_ok

        vh_pre, vr_pre, v_old_accepted, ih_pre, i_old_accepted = asyncio.run(_probe_pre_rotation())

        # Phase B: rotate registries & reload apps -> verify OLD rejected (401) & NEW accepted
        _write_registries(new_v_tok, new_i_tok)
        v_app_new = create_verification_app()
        i_app_new = create_ingestion_app()

        async def _probe_post_rotation() -> tuple[int, int, int, int, int, int, int]:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=v_app_new), base_url="http://verify.local"
            ) as vc:
                vh = (await vc.get("/healthz")).status_code
                vr = (await vc.get("/readyz")).status_code
                v_old_rej = (
                    await vc.get("/v1/reports", headers={"Authorization": f"Bearer {old_v_tok}"})
                ).status_code
                v_new_ok = (
                    await vc.get("/v1/reports", headers={"Authorization": f"Bearer {new_v_tok}"})
                ).status_code
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=i_app_new), base_url="http://ingest.local"
            ) as ic:
                ih = (await ic.get("/healthz")).status_code
                i_old_rej = (
                    await ic.get(i_probe_path, headers={"Authorization": f"Bearer {old_i_tok}"})
                ).status_code
                i_new_ok = (
                    await ic.get(i_probe_path, headers={"Authorization": f"Bearer {new_i_tok}"})
                ).status_code
            return vh, vr, v_old_rej, v_new_ok, ih, i_old_rej, i_new_ok

        vh_post, vr_post, v_old_rej, v_new_ok, ih_post, i_old_rej, i_new_ok = asyncio.run(
            _probe_post_rotation()
        )
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    v_tok_rot_ok = (
        vh_pre == 200
        and vr_pre == 200
        and v_old_accepted == 200
        and vh_post == 200
        and vr_post == 200
        and v_old_rej == 401
        and v_new_ok == 200
    )
    i_tok_rot_ok = (
        ih_pre == 200
        and i_old_accepted == expected_i_ok
        and ih_post == 200
        and i_old_rej == 401
        and i_new_ok == expected_i_ok
    )
    rot_steps.append(
        _step(
            "ROT-API-VERIFY",
            "verification_api bearer token: OLD accepted (200) -> rotate/reload -> OLD rejected (401) & NEW accepted (200)",
            status="PASSED" if v_tok_rot_ok else "FAILED",
            exit_code=0 if v_tok_rot_ok else 1,
            evidence="ASGI TestClient (create_verification_app)",
            output=(
                f"pre(healthz={vh_pre}, readyz={vr_pre}, old={v_old_accepted}) "
                f"post(healthz={vh_post}, readyz={vr_post}, old={v_old_rej}, new={v_new_ok})"
            ),
        )
    )
    rot_steps.append(
        _step(
            "ROT-API-INGEST",
            "ingestion_api bearer token: OLD accepted -> rotate/reload -> OLD rejected (401) & NEW accepted",
            status="PASSED" if i_tok_rot_ok else "FAILED",
            exit_code=0 if i_tok_rot_ok else 1,
            evidence=f"ASGI TestClient (create_ingestion_app, path={i_probe_path})",
            output=(
                f"pre(healthz={ih_pre}, old={i_old_accepted}) "
                f"post(healthz={ih_post}, old={i_old_rej}, new={i_new_ok}, expected={expected_i_ok})"
            ),
        )
    )
    _record_steps("credential_rotation", rot_steps)

    # 7. backup_restore.md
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
        restored_counts: tuple[int, int] | None = None
        if res_live.returncode == 0:
            with psycopg.connect(tgt_dsn) as tconn:
                r_cnt = tconn.execute("SELECT count(*) FROM meterproof.report_versions").fetchone()
                p_cnt = tconn.execute(
                    "SELECT count(*) FROM meterproof.pointer_movements"
                ).fetchone()
                restored_counts = (
                    int(r_cnt[0]) if r_cnt else 0,
                    int(p_cnt[0]) if p_cnt else 0,
                )
        br_steps.append(
            _step(
                "BR-1",
                "live P6.2 pg_dump + target role pre-create + pg_restore (meterproof_metrics active)",
                status="PASSED"
                if res_live.returncode == 0 and restored_counts is not None
                else "FAILED",
                exit_code=int(res_live.returncode),
                evidence=str(live_dump_path),
                output=(
                    f"dump_sha={live_dump_sha} rc={res_live.returncode} restored_counts={restored_counts}\n"
                    f"{res_live.stderr.decode(errors='replace')}"
                ),
            )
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
        _step(
            "BR-2",
            "pytest tests/integration/test_p6_backup_restore.py (parity + ACL/trigger/RLS negative controls)",
            status="PASSED" if rc_br == 0 else "FAILED",
            exit_code=rc_br,
            evidence="tests/integration/test_p6_backup_restore.py",
            output=out_br,
        )
    )
    _record_steps("backup_restore", br_steps)

    # 8. teardown.md (pre-down check here; post-down & C4 steps updated by update_teardown_crosswalk)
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
            _step(
                "TD-1",
                "docker compose --profile full --profile obs down -v --remove-orphans",
                status="PENDING",
                exit_code=None,
                evidence="PENDING (executed after verify_all_runbooks returns)",
                output="Waiting for post-runbook compose teardown",
            ),
            _step(
                "TD-2",
                "demo stack down -v --remove-orphans (when running)",
                status="PENDING",
                exit_code=None,
                evidence="PENDING",
                output="Not executed in Phase 3 full-lab session",
            ),
            _step(
                "TD-3",
                "verify dataforge-postgres untouched/healthy pre-teardown",
                status="PASSED" if rc_df == 0 and "running healthy" in out_df else "FAILED",
                exit_code=rc_df,
                evidence="docker inspect dataforge-postgres",
                output=out_df,
            ),
            _step(
                "TD-4",
                "verify C4 historical SHA-256 manifest diff (0 diffs)",
                status="PENDING",
                exit_code=None,
                evidence="PENDING (executed after compose teardown)",
                output="Waiting for post-teardown C4 manifest check",
            ),
        ],
    )

    (out_dir / "runbook-crosswalk.json").write_text(
        json.dumps(crosswalk, indent=2), encoding="utf-8"
    )
    failed = {k: v for k, v in crosswalk.items() if v["failed_steps"] > 0}
    if failed:
        raise AssertionError(f"Runbook verification failed steps: {failed}")
    return {"crosswalk": crosswalk, "rotated_metrics_dsn": new_met_dsn}
