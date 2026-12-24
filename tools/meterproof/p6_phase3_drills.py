"""Live Phase 3 observability, alert firing/resolution, load, trace, and WAL drills (P6.2 + SEC-13)."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
from base64 import b64encode
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

import httpx
import psycopg

from core.observability.metrics import (
    read_stale_publication_conflicts,
    record_stale_publication_conflict,
)
from core.publication.publisher import StalePublication, publish
from services.verification_api.app import create_app as create_verification_app
from tools.meterproof.p4_cdc import deploy_outbox_connector
from tools.meterproof.p4_cut_registry import bootstrap
from tools.meterproof.p4_setup import ensure_p4_database_setup, ensure_p4_kafka_topics
from tools.meterproof.p6_exporter import ensure_metrics_role, render_exporter_text
from tools.meterproof.p6_load import _run_seeded_e2e_and_recovery
from tools.meterproof.p6_runbook_verify import update_teardown_crosswalk, verify_all_runbooks
from tools.meterproof.p6_trace import main as p6_trace_main
from tools.meterproof.p6_wal_deadline import call_before_deadline, remaining_seconds
from tools.meterproof.p6_wal_drill import run_bounded_wal_drill

ROOT = Path(__file__).resolve().parents[2]
MP_ROOT = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof")
COMPOSE = ROOT / "infra/compose/compose.yaml"
DRILL_COMPOSE = ROOT / "infra/compose/compose.p6-drill.yaml"
PROM_IMAGE = (
    "prom/prometheus:v3.2.1@sha256:6927e0919a144aa7616fd0137d4816816d42f6b816de3af269ab065250859a62"
)
HEALTHY_JAR = MP_ROOT / "wave07b/java-postcut-after/meterproof-flink-candidate-0.1.0.jar"
DSN = "postgresql://meterproof_local:meterproof_local_only@127.0.0.1:54329/meterproof"
PROM_URL = "http://127.0.0.1:9090"
GRAFANA_URL = "http://127.0.0.1:3000"


def _cmd(
    args: list[str],
    *,
    env: dict[str, str] | None = None,
    timeout: int = 240,
    log_path: Path | None = None,
    check: bool = True,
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
            f"$ {' '.join(args)}\nexit={proc.returncode}\n{proc.stdout}\n{proc.stderr}",
            encoding="utf-8",
        )
    if check and proc.returncode != 0:
        raise RuntimeError(f"command failed ({proc.returncode}): {' '.join(args)}\n{proc.stderr}")
    return proc


def _http_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
    timeout: float = 5.0,
    deadline: float | None = None,
) -> tuple[int, Any]:
    if deadline is not None:
        return call_before_deadline(
            lambda: _http_json(
                method,
                url,
                headers=headers,
                body=body,
                timeout=min(timeout, remaining_seconds(deadline)),
            ),
            deadline=deadline,
        )
    data = None if body is None else json.dumps(body).encode("utf-8")
    req_headers = {"Accept": "application/json", **(headers or {})}
    if data is not None:
        req_headers["Content-Type"] = "application/json"
    req = Request(url, data=data, headers=req_headers, method=method)
    try:
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, (json.loads(raw) if raw.strip() else None)
    except HTTPError as err:
        return err.code, err.read().decode("utf-8", errors="replace")
    except (URLError, OSError):
        return 0, None


def capture_sha256_manifest(out_path: Path) -> dict[str, Any]:
    from concurrent.futures import ThreadPoolExecutor

    def _hash_one(path: Path) -> dict[str, Any]:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
        return {"sha256": digest.hexdigest(), "bytes": path.stat().st_size}

    manifest: dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for wave_name in ("wave06", "wave07", "wave07b"):
            base = MP_ROOT / wave_name
            paths = sorted(
                p for p in base.rglob("*") if p.is_file() and p.name.casefold() != "openrouter.env"
            )
            results = pool.map(_hash_one, paths)
            files = {
                path.relative_to(base).as_posix(): res
                for path, res in zip(paths, results, strict=True)
            }
            manifest[wave_name] = {"file_count": len(files), "files": files}
            print(f"MANIFEST_CAPTURED {wave_name} files={len(files)}", flush=True)
    ledger = MP_ROOT / "wave06/cdc-cut-registry.sqlite3"
    manifest["cdc_cut_registry_sha256"] = _hash_one(ledger)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, sort_keys=True, indent=2), encoding="utf-8")
    return manifest


def compare_manifests(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    diffs: list[str] = []
    if before["cdc_cut_registry_sha256"] != after["cdc_cut_registry_sha256"]:
        diffs.append("cdc_cut_registry_sha256 changed")
    for wave_name in ("wave06", "wave07", "wave07b"):
        b_files = before[wave_name]["files"]
        a_files = after[wave_name]["files"]
        for key in sorted(set(a_files) - set(b_files)):
            diffs.append(f"{wave_name}: added {key}")
        for key in sorted(set(b_files) - set(a_files)):
            diffs.append(f"{wave_name}: removed {key}")
        for key in sorted(set(b_files) & set(a_files)):
            if b_files[key] != a_files[key]:
                diffs.append(f"{wave_name}: modified {key}")
    return diffs


def _poll_prometheus_alert(
    alert_name: str,
    *,
    expect_firing: bool,
    timeout_s: float = 95.0,
    deadline: float | None = None,
) -> dict[str, Any]:
    poll_deadline = time.monotonic() + timeout_s
    if deadline is not None:
        poll_deadline = min(poll_deadline, deadline)
    last_alerts: list[dict[str, Any]] = []
    while time.monotonic() < poll_deadline:
        code, payload = _http_json(
            "GET",
            f"{PROM_URL}/api/v1/alerts",
            timeout=min(5.0, remaining_seconds(poll_deadline)),
            deadline=deadline,
        )
        if code == 200 and isinstance(payload, dict):
            alerts = payload.get("data", {}).get("alerts", [])
            last_alerts = alerts
            firing = [
                a
                for a in alerts
                if a.get("labels", {}).get("alertname") == alert_name and a.get("state") == "firing"
            ]
            if expect_firing and firing:
                return {
                    "alert": alert_name,
                    "state": "firing",
                    "observed_at": time.time(),
                    "matches": firing,
                }
            if not expect_firing and not firing:
                return {
                    "alert": alert_name,
                    "state": "resolved",
                    "observed_at": time.time(),
                    "all_alerts": alerts,
                }
        time.sleep(max(0.0, min(1.5, poll_deadline - time.monotonic())))
    raise TimeoutError(
        f"Prometheus alert {alert_name} did not reach expect_firing={expect_firing}; last={last_alerts}"
    )


def _prometheus_exporter_up(*, deadline: float | None = None) -> bool:
    code, payload = _http_json("GET", f"{PROM_URL}/api/v1/targets", deadline=deadline)
    if code != 200 or not isinstance(payload, dict):
        return False
    for tgt in payload.get("data", {}).get("activeTargets", []):
        if tgt.get("labels", {}).get("job") == "meterproof-operator-exporter":
            return tgt.get("health") == "up"
    return False


class _MutableExporter:
    """Operator HTTP metrics server with background polling cache and mutable DSNs."""

    def __init__(self, host: str, port: int, initial_kwargs: dict[str, Any]) -> None:
        self.kwargs: dict[str, Any] = dict(initial_kwargs)
        self.lock = threading.Lock()
        self._host = host
        self._port = port
        self._server: Any = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._cached_body: bytes = render_exporter_text(**self.kwargs).encode("utf-8")

    def _refresh_once(self) -> None:
        with self.lock:
            kw = dict(self.kwargs)
        fresh = render_exporter_text(**kw).encode("utf-8")
        with self.lock:
            self._cached_body = fresh

    def start(self) -> None:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        parent = self
        self._stop_event.clear()
        self._refresh_once()

        def _refresher() -> None:
            while not parent._stop_event.wait(1.5):
                try:
                    parent._refresh_once()
                except Exception as exc:  # noqa: BLE001
                    logging.getLogger(__name__).warning(
                        "drill_exporter_refresh_failed: %s", type(exc).__name__
                    )

        class _Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path == "/healthz":
                    body = b'{"status":"ok"}\n'
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if self.path != "/metrics":
                    self.send_response(404)
                    self.end_headers()
                    return
                with parent.lock:
                    body = parent._cached_body
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:
                return

        self._server = ThreadingHTTPServer((self._host, self._port), _Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        threading.Thread(target=_refresher, daemon=True).start()

    def stop(self) -> None:
        self._stop_event.set()
        srv = self._server
        self._server = None
        if srv is not None:
            srv.shutdown()
            srv.server_close()

    def update(self, *, refresh: bool = True, **changes: Any) -> None:
        with self.lock:
            self.kwargs.update(changes)
        if refresh:
            self._refresh_once()


def _create_mutated_alerts_override(out_dir: Path) -> Path:
    """Write a mutated alerts.yml with disabled/impossible thresholds for all 10 rules."""
    mutated = """groups:
  - name: meterproof_p6_operational_alerts
    rules:
      - alert: MeterproofExporterDown
        expr: up{job="meterproof-operator-exporter"} == -1
        for: 6s
      - alert: MeterproofSourceUnavailable
        expr: meterproof_source_unavailable{component!="none"} == 999 or meterproof_postgres_available == 999
        for: 4s
      - alert: MeterproofSlotWalPressure
        expr: meterproof_pg_replication_slot_retained_wal_bytes > 999999999999
        for: 4s
      - alert: MeterproofConnectUnavailable
        expr: meterproof_connect_available < -1
        for: 4s
      - alert: MeterproofKafkaConsumerLag
        expr: meterproof_kafka_consumer_group_lag > 999999999
        for: 4s
      - alert: MeterproofFlinkCheckpointAgeHigh
        expr: meterproof_flink_last_checkpoint_age_seconds > 999999999
        for: 4s
      - alert: MeterproofDlqArrivalRate
        expr: increase(meterproof_dlq_events_total{reason_code="ALL"}[1m]) > 999999
      - alert: MeterproofReportVersionConflicts
        expr: increase(meterproof_report_version_conflicts_total[1m]) > 999999
      - alert: MeterproofApi5xxRate
        expr: increase(meterproof_api_5xx_total[1m]) > 999999
      - alert: MeterproofApi429Rate
        expr: increase(meterproof_api_429_total[1m]) > 999999
"""
    mutated_path = out_dir / "alerts-mutated.yml"
    mutated_path.write_text(mutated, encoding="utf-8")
    override = {
        "services": {
            "prometheus": {
                "volumes": [
                    f"{(ROOT / 'infra/observability/prometheus/prometheus.yml').as_posix()}:/etc/prometheus/prometheus.yml:ro",
                    f"{mutated_path.as_posix()}:/etc/prometheus/alerts.yml:ro",
                ]
            }
        }
    }
    override_path = out_dir / "compose.causal-override.yaml"
    override_path.write_text(json.dumps(override, indent=2), encoding="utf-8")
    return override_path


def _assert_expected_firing_fails(
    alert_name: str, *, timeout_s: float = 12.0, deadline: float | None = None
) -> dict[str, Any]:
    """Assert that _poll_prometheus_alert(..., expect_firing=True) fails under a wrong rule."""
    try:
        res = _poll_prometheus_alert(
            alert_name, expect_firing=True, timeout_s=timeout_s, deadline=deadline
        )
    except TimeoutError:
        return {"alert": alert_name, "expected_firing_failed": True}
    raise AssertionError(
        f"Alert {alert_name} unexpectedly fired under mutated/disabled rule: {res}"
    )


def _start_held_flink_job(
    *,
    e2e_dir: Path,
    wave_root: Path,
    out_dir: Path,
    tag: str,
) -> tuple[str, Path]:
    captures = json.loads((e2e_dir / "captures.json").read_text(encoding="utf-8"))
    held = next(r for r in captures if r["value"]["payload"]["source_kind"] == "PROVIDER")
    hold_env = {
        **os.environ,
        "METERPROOF_P4_HOLD_EVENT": held["value"]["payload"]["source_event_id"],
    }
    _cmd(
        [
            "docker",
            "compose",
            "-f",
            str(COMPOSE),
            "--profile",
            "stream",
            "up",
            "-d",
            "--wait",
            "flink-jobmanager",
            "flink-taskmanager",
        ],
        env=hold_env,
        log_path=out_dir / f"flink-hold-up-{tag}.log",
    )
    tm_deadline = time.monotonic() + 60.0
    while time.monotonic() < tm_deadline:
        tm_code, tm_payload = _http_json("GET", "http://127.0.0.1:8081/taskmanagers")
        if tm_code == 200 and isinstance(tm_payload, dict) and tm_payload.get("taskmanagers"):
            break
        time.sleep(1.0)
    exec_id = f"p6-cp-{tag}-{uuid4().hex[:8]}"
    inputs = wave_root / "flink-checkpoints/inputs" / exec_id
    inputs.mkdir(parents=True, exist_ok=True)
    desc = json.loads((e2e_dir / "descriptor.json").read_text(encoding="utf-8"))
    meta = json.loads((e2e_dir / "metadata.json").read_text(encoding="utf-8"))
    sidecar = {**meta, "execution_id": exec_id, "descriptor_sha256": desc["descriptor_sha256"]}
    from services.ingestion_api.contracts import canonical_payload_sha256

    sidecar["sidecar_sha256"] = canonical_payload_sha256(sidecar)
    (inputs / "sidecar.json").write_text(json.dumps(sidecar, indent=2), encoding="utf-8")
    (inputs / "bounds.json").write_text(json.dumps(desc["offsets"], indent=2), encoding="utf-8")
    _cmd(["docker", "cp", str(HEALTHY_JAR), "meterproof-flink-jobmanager-1:/tmp/p6cp.jar"])
    submit_cp = _cmd(
        [
            "docker",
            "exec",
            "meterproof-flink-jobmanager-1",
            "/opt/flink/bin/flink",
            "run",
            "-d",
            "-c",
            "io.meterproof.flink.CandidateJob",
            "/tmp/p6cp.jar",
            f"/opt/meterproof/checkpoints/inputs/{exec_id}/sidecar.json",
            f"/opt/meterproof/checkpoints/inputs/{exec_id}/bounds.json",
            "/opt/meterproof/checkpoints/candidate-evidence",
        ],
        log_path=out_dir / f"flink-cp-submit-{tag}.log",
    )
    cp_jid = submit_cp.stdout.strip().split("JobID ")[-1].strip()
    ev_dir = wave_root / "flink-checkpoints/candidate-evidence" / exec_id
    for _ in range(90):
        if (ev_dir / "COMMIT.json").is_file():
            _, cp_info = _http_json("GET", f"http://127.0.0.1:8081/jobs/{cp_jid}/checkpoints")
            if isinstance(cp_info, dict) and (cp_info.get("latest") or {}).get("completed"):
                break
        time.sleep(0.5)
    if not (ev_dir / "COMMIT.json").is_file():
        _, exc_info = _http_json("GET", f"http://127.0.0.1:8081/jobs/{cp_jid}/exceptions")
        raise AssertionError(f"testCommitBarrier COMMIT.json did not appear: {exc_info}")
    return cp_jid, ev_dir


def _release_held_flink_job(cp_jid: str, ev_dir: Path) -> None:
    (ev_dir / "release").write_text("release\n", encoding="utf-8")
    deadline = time.monotonic() + 60.0
    while time.monotonic() < deadline:
        code, st = _http_json("GET", f"http://127.0.0.1:8081/jobs/{cp_jid}")
        if (
            code == 200
            and isinstance(st, dict)
            and st.get("state") in {"FINISHED", "FAILED", "CANCELED"}
        ):
            return
        time.sleep(0.5)


def _trigger_api_5xx_and_429() -> None:
    prev_5xx = 0
    prev_429 = 0
    state_path_raw = os.environ.get("METERPROOF_VERIFICATION_METRICS_STATE_FILE")
    if state_path_raw and Path(state_path_raw).is_file():
        snap = json.loads(Path(state_path_raw).read_text(encoding="utf-8"))
        prev_5xx = int(snap.get("errors_5xx_total", 0))
        prev_429 = int(snap.get("rate_limited_429_total", 0))
    need_5xx = prev_5xx + 1
    need_429 = prev_429 + 1

    saved_drill_env = {
        k: os.environ.get(k)
        for k in (
            "METERPROOF_PUBLIC_DEMO_TENANT",
            "METERPROOF_VERIFICATION_DATABASE_URL",
            "METERPROOF_VERIFICATION_RATE_LIMIT_REQUESTS",
            "METERPROOF_VERIFICATION_RATE_LIMIT_WINDOW_SECONDS",
        )
    }
    os.environ["METERPROOF_PUBLIC_DEMO_TENANT"] = ""
    os.environ["METERPROOF_VERIFICATION_RATE_LIMIT_REQUESTS"] = "2"
    os.environ["METERPROOF_VERIFICATION_RATE_LIMIT_WINDOW_SECONDS"] = "60"
    os.environ["METERPROOF_VERIFICATION_DATABASE_URL"] = (
        "postgresql://meterproof_read:wrong@127.0.0.1:59997/missing?connect_timeout=2"
    )
    v_drill_app = create_verification_app()

    async def _trigger_api_alerts() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=v_drill_app), base_url="http://verify.local"
        ) as cli:
            for _ in range(need_5xx):
                r503 = await cli.get("/readyz")
                assert r503.status_code == 503
            await cli.get("/v1/reports")
            await cli.get("/v1/reports")
            for _ in range(need_429):
                r429 = await cli.get("/v1/reports")
                assert r429.status_code == 429

    try:
        asyncio.run(_trigger_api_alerts())
    finally:
        for k, old_v in saved_drill_env.items():
            if old_v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = old_v


def run_phase3_drills(out_dir: Path) -> dict[str, Any]:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    wave_root = out_dir / "runtime"
    (wave_root / "flink-checkpoints").mkdir(parents=True, exist_ok=True)
    shutil.copytree(MP_ROOT / "wave07/connect-plugins", wave_root / "connect-plugins")

    before_manifest = capture_sha256_manifest(out_dir / "before-phase3-sha256-manifest.json")
    print("STEP_1_PROMTOOL_CHECK", flush=True)

    # 1. promtool check config & rules
    _cmd(
        [
            "docker",
            "run",
            "--rm",
            "--entrypoint",
            "/bin/promtool",
            "-v",
            f"{ROOT / 'infra/observability/prometheus'}:/etc/prometheus:ro",
            PROM_IMAGE,
            "check",
            "config",
            "/etc/prometheus/prometheus.yml",
        ],
        log_path=out_dir / "promtool-check-config.log",
    )
    _cmd(
        [
            "docker",
            "run",
            "--rm",
            "--entrypoint",
            "/bin/promtool",
            "-v",
            f"{ROOT / 'infra/observability/prometheus'}:/etc/prometheus:ro",
            PROM_IMAGE,
            "check",
            "rules",
            "/etc/prometheus/alerts.yml",
        ],
        log_path=out_dir / "promtool-check-rules.log",
    )

    # 2. Setup environment & start full + obs stack
    grafana_pw = f"graf-{secrets.token_urlsafe(10)}"
    v_metrics_file = out_dir / "verification_api_metrics.json"
    i_metrics_file = out_dir / "ingestion_api_metrics.json"
    conflict_file = out_dir / "stale_conflicts.json"
    env = {
        **os.environ,
        "PYTHONDONTWRITEBYTECODE": "1",
        "METERPROOF_P6_ARTIFACT_ROOT": str(out_dir),
        "METERPROOF_FLINK_CHECKPOINTS_DIR": str(wave_root / "flink-checkpoints"),
        "METERPROOF_CONNECT_PLUGINS_DIR": str(wave_root / "connect-plugins"),
        "METERPROOF_P4_CUT_REGISTRY": str(wave_root / "cut-ledger.sqlite3"),
        "METERPROOF_CDC_PG_PASSWORD": secrets.token_hex(24),
        "METERPROOF_SINK_PG_PASSWORD": secrets.token_hex(24),
        "METERPROOF_GRAFANA_ADMIN_USER": "meterproof_local",
        "METERPROOF_GRAFANA_ADMIN_PASSWORD": grafana_pw,
        "METERPROOF_CONFLICT_COUNTER_FILE": str(conflict_file),
        "METERPROOF_VERIFICATION_METRICS_STATE_FILE": str(v_metrics_file),
        "METERPROOF_INGESTION_METRICS_STATE_FILE": str(i_metrics_file),
    }
    os.environ.update(env)

    _cmd(
        [
            "docker",
            "compose",
            "-f",
            str(COMPOSE),
            "--profile",
            "full",
            "--profile",
            "obs",
            "down",
            "-v",
            "--remove-orphans",
        ],
        env=env,
        log_path=out_dir / "down-before.log",
    )
    _cmd(
        [
            "docker",
            "compose",
            "-f",
            str(COMPOSE),
            "--profile",
            "full",
            "--profile",
            "obs",
            "up",
            "-d",
            "--wait",
            "--pull",
            "never",
        ],
        env=env,
        timeout=300,
        log_path=out_dir / "up-full-obs.log",
    )
    print("STEP_2_STACK_UP_FULL_OBS", flush=True)

    stats_proc = _cmd(
        [
            "docker",
            "stats",
            "--no-stream",
            "--format",
            "table {{.Name}}\t{{.MemUsage}}\t{{.MemPerc}}\t{{.CPUPerc}}",
        ],
        env=env,
        log_path=out_dir / "docker-stats-full-obs.log",
    )

    _cmd(
        [sys.executable, "-B", "-m", "alembic", "-c", "infra/db/alembic.ini", "upgrade", "head"],
        env={
            **env,
            "METERPROOF_DATABASE_URL": DSN.replace("postgresql://", "postgresql+psycopg://", 1),
        },
        log_path=out_dir / "alembic-head.log",
    )
    bootstrap(legacy_namespaces=["meterproof-outbox-connector"])
    ensure_p4_database_setup(DSN)
    ensure_p4_kafka_topics(COMPOSE)
    deploy_outbox_connector()
    metrics_dsn = ensure_metrics_role(DSN, password=f"mrole-{secrets.token_urlsafe(16)}")

    # Verify Grafana provisioning
    auth_hdr = "Basic " + b64encode(f"meterproof_local:{grafana_pw}".encode()).decode("ascii")
    g_health_code, g_health = _http_json("GET", f"{GRAFANA_URL}/api/health")
    g_ds_code, g_ds = _http_json(
        "GET", f"{GRAFANA_URL}/api/datasources", headers={"Authorization": auth_hdr}
    )
    g_dash_code, g_dash = _http_json(
        "GET",
        f"{GRAFANA_URL}/api/dashboards/uid/meterproof-p6-overview",
        headers={"Authorization": auth_hdr},
    )
    assert g_health_code == 200 and g_ds_code == 200 and g_dash_code == 200
    (out_dir / "grafana-check.json").write_text(
        json.dumps(
            {"health": g_health, "datasources": g_ds, "dashboard_meta": g_dash.get("meta")},
            indent=2,
        ),
        encoding="utf-8",
    )

    # 3. Start operator exporter & confirm Prometheus scrapes it healthy
    exporter = _MutableExporter(
        "0.0.0.0",
        9100,
        {
            "pg_dsn": metrics_dsn,
            "connect_url": "http://127.0.0.1:8083",
            "connector_name": "meterproof-outbox-connector",
            "slot_names": ("meterproof_outbox_slot",),
            "flink_url": "http://127.0.0.1:8081",
            "kafka_container": "meterproof-kafka-1",
            "kafka_groups": ("meterproof-p6-lag-drill",),
            "api_state_files": {
                "verification_api": v_metrics_file,
                "ingestion_api": i_metrics_file,
            },
            "conflict_state_file": conflict_file,
        },
    )
    exporter.start()
    try:
        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline:
            if _prometheus_exporter_up():
                break
            time.sleep(1.0)
        if not _prometheus_exporter_up():
            _, tgt_payload = _http_json("GET", f"{PROM_URL}/api/v1/targets")
            raise AssertionError(
                f"Prometheus failed to scrape meterproof-operator-exporter: {tgt_payload}"
            )

        # 4. Run reproducible SYNTHETIC p6_load (n=24 API + 3 E2E + 3 T03 recovery trials)
        print("STEP_3_P6_LOAD_START", flush=True)
        load_report = _run_seeded_e2e_and_recovery(
            run_root=out_dir / "p6-load-20261206",
            wave_root=wave_root,
            jar_path=HEALTHY_JAR,
            dsn=DSN,
            connector="meterproof-outbox-connector",
            slot="meterproof_outbox_slot",
            seed=20261206,
            api_count=24,
            recovery_trials=3,
            e2e_trials=3,
            rate_per_sec=50.0,
        )
        (out_dir / "p6-load-results.json").write_text(
            json.dumps(load_report, indent=2, sort_keys=True), encoding="utf-8"
        )

        # 5. Run p6_trace against the published report_version_id from p6_load
        ref_ver = load_report["reference_report"]["report_version_id"]
        ref_tenant = load_report["reference_report"]["tenant_id"]
        rc_trace = p6_trace_main(
            [
                "--report-version-id",
                ref_ver,
                "--tenant-id",
                ref_tenant,
                "--dsn",
                DSN,
                "--artifacts-root",
                str(out_dir / "p6-load-20261206"),
                "--artifacts-root",
                str(wave_root),
                "--out",
                str(out_dir / "p6-trace-sample.json"),
            ]
        )
        assert rc_trace == 0

        # 6. Causal control: mutated alerts.yml with wrong expressions fails expected-firing for ALL 10 alerts
        print("STEP_4_CAUSAL_CONTROL_START", flush=True)
        causal_override = _create_mutated_alerts_override(out_dir)
        _cmd(
            [
                "docker",
                "compose",
                "-f",
                str(COMPOSE),
                "-f",
                str(causal_override),
                "--profile",
                "full",
                "--profile",
                "obs",
                "up",
                "-d",
                "--wait",
                "prometheus",
            ],
            env=env,
            log_path=out_dir / "prom-causal-mutated-up.log",
        )
        causal_results: dict[str, Any] = {}

        # Inject all 10 alert causes while mutated alerts.yml is loaded and assert firing fails for every one
        # 6.1 MeterproofExporterDown
        exporter.stop()
        causal_results["MeterproofExporterDown"] = _assert_expected_firing_fails(
            "MeterproofExporterDown", timeout_s=15.0
        )
        exporter.start()
        for _ in range(20):
            if _prometheus_exporter_up():
                break
            time.sleep(1.0)
        assert _prometheus_exporter_up()

        # 6.2 MeterproofSourceUnavailable
        exporter.update(
            pg_dsn="postgresql://meterproof_metrics:wrong@127.0.0.1:59997/missing?connect_timeout=1"
        )
        causal_results["MeterproofSourceUnavailable"] = _assert_expected_firing_fails(
            "MeterproofSourceUnavailable", timeout_s=12.0
        )
        exporter.update(pg_dsn=metrics_dsn)

        # 6.3 MeterproofConnectUnavailable
        _http_json("PUT", "http://127.0.0.1:8083/connectors/meterproof-outbox-connector/pause")
        causal_results["MeterproofConnectUnavailable"] = _assert_expected_firing_fails(
            "MeterproofConnectUnavailable", timeout_s=12.0
        )
        _http_json("PUT", "http://127.0.0.1:8083/connectors/meterproof-outbox-connector/resume")

        # 6.4 MeterproofKafkaConsumerLag
        _cmd(
            [
                "docker",
                "exec",
                "meterproof-kafka-1",
                "/opt/kafka/bin/kafka-console-consumer.sh",
                "--bootstrap-server",
                "kafka:9092",
                "--topic",
                "meterproof.app.events.v1",
                "--group",
                "meterproof-p6-lag-drill",
                "--from-beginning",
                "--max-messages",
                "1",
                "--timeout-ms",
                "10000",
            ],
            log_path=out_dir / "causal-kafka-lag-seed.log",
        )
        _cmd(
            [
                "docker",
                "exec",
                "meterproof-kafka-1",
                "/opt/kafka/bin/kafka-consumer-groups.sh",
                "--bootstrap-server",
                "kafka:9092",
                "--group",
                "meterproof-p6-lag-drill",
                "--topic",
                "meterproof.app.events.v1",
                "--reset-offsets",
                "--to-earliest",
                "--execute",
            ],
            log_path=out_dir / "causal-kafka-lag-inject.log",
        )
        causal_results["MeterproofKafkaConsumerLag"] = _assert_expected_firing_fails(
            "MeterproofKafkaConsumerLag", timeout_s=12.0
        )
        _cmd(
            [
                "docker",
                "exec",
                "meterproof-kafka-1",
                "/opt/kafka/bin/kafka-consumer-groups.sh",
                "--bootstrap-server",
                "kafka:9092",
                "--group",
                "meterproof-p6-lag-drill",
                "--topic",
                "meterproof.app.events.v1",
                "--reset-offsets",
                "--to-latest",
                "--execute",
            ],
            log_path=out_dir / "causal-kafka-lag-resolve.log",
        )

        # 6.5 MeterproofFlinkCheckpointAgeHigh
        c_jid, c_ev_dir = _start_held_flink_job(
            e2e_dir=out_dir / "p6-load-20261206/e2e-0",
            wave_root=wave_root,
            out_dir=out_dir,
            tag="causal",
        )
        causal_results["MeterproofFlinkCheckpointAgeHigh"] = _assert_expected_firing_fails(
            "MeterproofFlinkCheckpointAgeHigh", timeout_s=22.0
        )
        _release_held_flink_job(c_jid, c_ev_dir)

        # 6.6-6.9 MeterproofDlqArrivalRate, MeterproofReportVersionConflicts, MeterproofApi5xxRate, MeterproofApi429Rate
        record_stale_publication_conflict(scope="CAUSAL-CHECK", state_file=conflict_file)
        with psycopg.connect(DSN) as db, db.transaction():
            db.execute(
                "INSERT INTO meterproof_stream.stream_dead_letters "
                "(execution_id, read_attempt_id, topic, partition, kafka_offset, reason_code, error_detail, raw_record) "
                "VALUES ('causal-exec', 'att-1', 'meterproof.outbox.APP', 0, 0, 'CAUSAL_DRILL', 'test', '{}'::jsonb)"
            )
        _trigger_api_5xx_and_429()
        causal_results["MeterproofDlqArrivalRate"] = _assert_expected_firing_fails(
            "MeterproofDlqArrivalRate", timeout_s=8.0
        )
        causal_results["MeterproofReportVersionConflicts"] = _assert_expected_firing_fails(
            "MeterproofReportVersionConflicts", timeout_s=8.0
        )
        causal_results["MeterproofApi5xxRate"] = _assert_expected_firing_fails(
            "MeterproofApi5xxRate", timeout_s=8.0
        )
        causal_results["MeterproofApi429Rate"] = _assert_expected_firing_fails(
            "MeterproofApi429Rate", timeout_s=8.0
        )

        # 6.10 MeterproofSlotWalPressure (bounded disposable drill under mutated rules)
        def _causal_setup_wal(w_dsn: str, w_slot: str, *, deadline: float) -> None:
            w_m_dsn = ensure_metrics_role(
                w_dsn, password=f"wm-c-{secrets.token_urlsafe(12)}", deadline=deadline
            )
            exporter.update(refresh=False, pg_dsn=w_m_dsn, slot_names=(w_slot,))

        def _causal_check_wal(*, deadline: float) -> None:
            causal_results["MeterproofSlotWalPressure"] = _assert_expected_firing_fails(
                "MeterproofSlotWalPressure", timeout_s=12.0, deadline=deadline
            )

        try:
            run_bounded_wal_drill(
                out_dir=out_dir / "wal-causal",
                port="54341",
                slot_name="meterproof_obs_wal_causal",
                run_alembic=True,
                on_setup_dsn=_causal_setup_wal,
                on_pressured=_causal_check_wal,
            )
        finally:
            exporter.update(pg_dsn=metrics_dsn, slot_names=("meterproof_outbox_slot",))

        _, mut_alerts = _http_json("GET", f"{PROM_URL}/api/v1/alerts")
        mut_firing = [
            a["labels"]["alertname"]
            for a in (mut_alerts or {}).get("data", {}).get("alerts", [])
            if a.get("state") == "firing"
        ]
        assert len(causal_results) == 10
        assert all(v["expected_firing_failed"] for v in causal_results.values())
        (out_dir / "causal-wrong-expr-control.json").write_text(
            json.dumps(
                {
                    "mutated_firing": mut_firing,
                    "per_alert_causal_controls": causal_results,
                    "all_10_rules_tested": True,
                    "passed_negative_control": True,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        # Restore real repo alerts.yml
        _cmd(
            [
                "docker",
                "compose",
                "-f",
                str(COMPOSE),
                "--profile",
                "full",
                "--profile",
                "obs",
                "up",
                "-d",
                "--wait",
                "prometheus",
            ],
            env=env,
            log_path=out_dir / "prom-restored-up.log",
        )
        # Wait 70s for causal-check 1m increase windows to clear cleanly before starting live drills
        time.sleep(70)

        alert_results: dict[str, Any] = {}

        # Drill A: MeterproofConnectUnavailable (pause -> firing -> resume -> resolved)
        print("STEP_5_LIVE_ALERTS_START", flush=True)
        _http_json("PUT", "http://127.0.0.1:8083/connectors/meterproof-outbox-connector/pause")
        a_fire = _poll_prometheus_alert("MeterproofConnectUnavailable", expect_firing=True)
        assert _prometheus_exporter_up()
        _http_json("PUT", "http://127.0.0.1:8083/connectors/meterproof-outbox-connector/resume")
        a_res = _poll_prometheus_alert("MeterproofConnectUnavailable", expect_firing=False)
        alert_results["MeterproofConnectUnavailable"] = {"fired": a_fire, "resolved": a_res}

        # Drill B: MeterproofKafkaConsumerLag (reset to earliest -> firing -> seek to latest -> resolved)
        _cmd(
            [
                "docker",
                "exec",
                "meterproof-kafka-1",
                "/opt/kafka/bin/kafka-consumer-groups.sh",
                "--bootstrap-server",
                "kafka:9092",
                "--group",
                "meterproof-p6-lag-drill",
                "--topic",
                "meterproof.app.events.v1",
                "--reset-offsets",
                "--to-earliest",
                "--execute",
            ],
            log_path=out_dir / "kafka-lag-inject.log",
        )
        b_fire = _poll_prometheus_alert("MeterproofKafkaConsumerLag", expect_firing=True)
        assert _prometheus_exporter_up()
        _cmd(
            [
                "docker",
                "exec",
                "meterproof-kafka-1",
                "/opt/kafka/bin/kafka-consumer-groups.sh",
                "--bootstrap-server",
                "kafka:9092",
                "--group",
                "meterproof-p6-lag-drill",
                "--topic",
                "meterproof.app.events.v1",
                "--reset-offsets",
                "--to-latest",
                "--execute",
            ],
            log_path=out_dir / "kafka-lag-resolve.log",
        )
        b_res = _poll_prometheus_alert("MeterproofKafkaConsumerLag", expect_firing=False)
        alert_results["MeterproofKafkaConsumerLag"] = {"fired": b_fire, "resolved": b_res}
        print("ALERT_DRILL_DONE MeterproofKafkaConsumerLag", flush=True)

        # Drill C: MeterproofFlinkCheckpointAgeHigh (held job barrier -> firing -> release file -> resolved)
        cp_jid, ev_dir = _start_held_flink_job(
            e2e_dir=out_dir / "p6-load-20261206/e2e-0",
            wave_root=wave_root,
            out_dir=out_dir,
            tag="live",
        )
        c_fire = _poll_prometheus_alert(
            "MeterproofFlinkCheckpointAgeHigh", expect_firing=True, timeout_s=60.0
        )
        assert _prometheus_exporter_up()
        _release_held_flink_job(cp_jid, ev_dir)
        c_res = _poll_prometheus_alert(
            "MeterproofFlinkCheckpointAgeHigh", expect_firing=False, timeout_s=60.0
        )
        alert_results["MeterproofFlinkCheckpointAgeHigh"] = {"fired": c_fire, "resolved": c_res}
        print("ALERT_DRILL_DONE MeterproofFlinkCheckpointAgeHigh", flush=True)

        # Drill D: MeterproofDlqArrivalRate (insert append-only row -> fire -> window expires WITHOUT delete -> resolved)
        with psycopg.connect(DSN) as db, db.transaction():
            before_row = db.execute(
                "SELECT count(*) FROM meterproof_stream.stream_dead_letters"
            ).fetchone()
            assert before_row is not None
            before_dlq = int(before_row[0])
            db.execute(
                "INSERT INTO meterproof_stream.stream_dead_letters "
                "(execution_id, read_attempt_id, topic, partition, kafka_offset, reason_code, error_detail, raw_record) "
                "VALUES ('dlq-drill', 'att-1', 'meterproof.outbox.APP', 0, 1, 'DRILL_INDUCED_DLQ', 'live drill', '{}'::jsonb)"
            )
        d_fire = _poll_prometheus_alert("MeterproofDlqArrivalRate", expect_firing=True)
        d_res = _poll_prometheus_alert(
            "MeterproofDlqArrivalRate", expect_firing=False, timeout_s=90.0
        )
        with psycopg.connect(DSN) as db:
            after_row = db.execute(
                "SELECT count(*) FROM meterproof_stream.stream_dead_letters"
            ).fetchone()
            assert after_row is not None
            after_dlq = int(after_row[0])
        assert after_dlq == before_dlq + 1, "DLQ audit rows must never be deleted to resolve alert"
        alert_results["MeterproofDlqArrivalRate"] = {
            "fired": d_fire,
            "resolved": d_res,
            "dlq_count_preserved": after_dlq,
        }

        # Drill E: MeterproofReportVersionConflicts (real CAS StalePublication -> fire -> window expires -> resolved)
        e_tenant = load_report["reference_report"]["tenant_id"]
        e_run_id = load_report["reference_report"]["run_id"]
        with psycopg.connect(DSN) as db:
            stale_caught = False
            try:
                publish(db, tenant_id=e_tenant, run_id=e_run_id, scope="P6-LOAD")
            except StalePublication:
                stale_caught = True
                record_stale_publication_conflict(scope="P6-LOAD", state_file=conflict_file)
            assert stale_caught
            assert read_stale_publication_conflicts(conflict_file) >= 1
        e_fire = _poll_prometheus_alert("MeterproofReportVersionConflicts", expect_firing=True)
        e_res = _poll_prometheus_alert(
            "MeterproofReportVersionConflicts", expect_firing=False, timeout_s=90.0
        )
        alert_results["MeterproofReportVersionConflicts"] = {"fired": e_fire, "resolved": e_res}
        print("ALERT_DRILL_DONE MeterproofReportVersionConflicts", flush=True)

        # Drill F & G: MeterproofApi5xxRate & MeterproofApi429Rate
        _trigger_api_5xx_and_429()
        f5_fire = _poll_prometheus_alert("MeterproofApi5xxRate", expect_firing=True)
        f4_fire = _poll_prometheus_alert("MeterproofApi429Rate", expect_firing=True)
        f5_res = _poll_prometheus_alert("MeterproofApi5xxRate", expect_firing=False, timeout_s=90.0)
        f4_res = _poll_prometheus_alert("MeterproofApi429Rate", expect_firing=False, timeout_s=90.0)
        alert_results["MeterproofApi5xxRate"] = {"fired": f5_fire, "resolved": f5_res}
        alert_results["MeterproofApi429Rate"] = {"fired": f4_fire, "resolved": f4_res}
        print("ALERT_DRILL_DONE MeterproofApi5xxRate+429Rate", flush=True)

        # Drill H: MeterproofSlotWalPressure via G7-bounded disposable drill runner
        wal_alert_obs: dict[str, Any] = {}

        def _live_wal_setup(w_dsn: str, w_slot: str, *, deadline: float) -> None:
            w_m_dsn = ensure_metrics_role(
                w_dsn, password=f"wm-live-{secrets.token_urlsafe(12)}", deadline=deadline
            )
            exporter.update(refresh=False, pg_dsn=w_m_dsn, slot_names=(w_slot,))

        def _live_wal_healthy(*, deadline: float) -> None:
            wal_alert_obs["healthy_not_firing"] = _poll_prometheus_alert(
                "MeterproofSlotWalPressure", expect_firing=False, timeout_s=15.0, deadline=deadline
            )

        def _live_wal_pressured(*, deadline: float) -> None:
            wal_alert_obs["fired"] = _poll_prometheus_alert(
                "MeterproofSlotWalPressure", expect_firing=True, timeout_s=45.0, deadline=deadline
            )
            assert _prometheus_exporter_up(deadline=deadline)

        def _live_wal_resolved(*, deadline: float) -> None:
            wal_alert_obs["resolved"] = _poll_prometheus_alert(
                "MeterproofSlotWalPressure", expect_firing=False, timeout_s=45.0, deadline=deadline
            )

        try:
            wal_summary = run_bounded_wal_drill(
                out_dir=out_dir / "wal-live",
                port="54341",
                slot_name="meterproof_obs_wal_slot",
                run_alembic=True,
                on_setup_dsn=_live_wal_setup,
                on_healthy_baseline=_live_wal_healthy,
                on_pressured=_live_wal_pressured,
                on_resolved=_live_wal_resolved,
            )
        finally:
            exporter.update(pg_dsn=metrics_dsn, slot_names=("meterproof_outbox_slot",))

        alert_results["MeterproofSlotWalPressure"] = {
            **wal_alert_obs,
            "wal_summary": wal_summary,
        }
        shutil.copy2(out_dir / "wal-live/wal-drill-series.json", out_dir / "wal-drill-series.json")
        print("ALERT_DRILL_DONE MeterproofSlotWalPressure", flush=True)

        # Drill I: MeterproofExporterDown (stop exporter -> firing -> restart exporter -> resolved)
        exporter.stop()
        exp_fire = _poll_prometheus_alert(
            "MeterproofExporterDown", expect_firing=True, timeout_s=45.0
        )
        exporter.start()
        exp_res = _poll_prometheus_alert(
            "MeterproofExporterDown", expect_firing=False, timeout_s=45.0
        )
        alert_results["MeterproofExporterDown"] = {"fired": exp_fire, "resolved": exp_res}
        print("ALERT_DRILL_DONE MeterproofExporterDown", flush=True)

        # Drill J: MeterproofSourceUnavailable (F05: PG outage must NOT synthesize zeros or trigger false alerts)
        with urlopen("http://127.0.0.1:9100/metrics", timeout=5.0) as resp:
            pre_outage_metrics = resp.read().decode("utf-8")
        assert "meterproof_postgres_available 1" in pre_outage_metrics
        assert "meterproof_dlq_events_total{" in pre_outage_metrics
        exporter.update(
            pg_dsn="postgresql://meterproof_metrics:wrong@127.0.0.1:59997/missing?connect_timeout=1"
        )
        src_fire = _poll_prometheus_alert(
            "MeterproofSourceUnavailable", expect_firing=True, timeout_s=45.0
        )
        with urlopen("http://127.0.0.1:9100/metrics", timeout=5.0) as resp:
            outage_metrics = resp.read().decode("utf-8")
        assert "meterproof_postgres_available 0" in outage_metrics
        assert (
            'meterproof_source_unavailable{component="postgres",target="metrics_db"} 1'
            in outage_metrics
        )
        assert "meterproof_dlq_events_total{" not in outage_metrics
        assert "meterproof_pg_replication_slot_retained_wal_bytes" not in outage_metrics
        _, outage_alerts_payload = _http_json("GET", f"{PROM_URL}/api/v1/alerts")
        outage_firing = {
            a["labels"]["alertname"]
            for a in (outage_alerts_payload or {}).get("data", {}).get("alerts", [])
            if a.get("state") == "firing"
        }
        assert "MeterproofDlqArrivalRate" not in outage_firing
        assert "MeterproofSlotWalPressure" not in outage_firing
        exporter.update(pg_dsn=metrics_dsn)
        src_res = _poll_prometheus_alert(
            "MeterproofSourceUnavailable", expect_firing=False, timeout_s=45.0
        )
        with urlopen("http://127.0.0.1:9100/metrics", timeout=5.0) as resp:
            post_outage_metrics = resp.read().decode("utf-8")
        assert "meterproof_postgres_available 1" in post_outage_metrics
        assert "meterproof_dlq_events_total{" in post_outage_metrics
        alert_results["MeterproofSourceUnavailable"] = {
            "fired": src_fire,
            "resolved": src_res,
            "outage_firing_alerts": sorted(outage_firing),
            "omitted_db_metrics_during_outage": True,
        }
        print("ALERT_DRILL_DONE MeterproofSourceUnavailable", flush=True)

        # 7. Runbook live verification (all 8 operational runbooks, F06/R3)
        print("STEP_6_RUNBOOK_VERIFICATION_START", flush=True)
        pre_runbook_summary_path = out_dir / "phase3-alerts-and-load-summary.json"
        pre_runbook_summary_path.write_text(
            json.dumps(
                {
                    "alerts": alert_results,
                    "causal_controls": causal_results,
                },
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )
        runbook_summary = verify_all_runbooks(
            dsn=DSN,
            metrics_dsn=metrics_dsn,
            out_dir=out_dir / "runbooks",
            report_version_id=ref_ver,
            tenant_id=ref_tenant,
            scope="P6-LOAD",
            conflict_file=conflict_file,
            wal_series_path=out_dir / "wal-live/wal-drill-series.json",
            wal_summary_path=out_dir / "wal-live/wal-drill-summary.json",
            phase3_summary_path=pre_runbook_summary_path,
            load_results_path=out_dir / "p6-load-results.json",
            cdc_old_password=os.environ.get(
                "METERPROOF_CDC_PG_PASSWORD", env["METERPROOF_CDC_PG_PASSWORD"]
            ),
            sink_old_password=os.environ.get(
                "METERPROOF_SINK_PG_PASSWORD", env["METERPROOF_SINK_PG_PASSWORD"]
            ),
            artifacts_roots=(out_dir / "p6-load-20261206", wave_root),
        )

        summary = {
            "alerts": alert_results,
            "causal_controls": causal_results,
            "runbooks": runbook_summary["crosswalk"],
            "docker_stats_output": stats_proc.stdout,
            "load_report_path": str(out_dir / "p6-load-results.json"),
            "trace_sample_path": str(out_dir / "p6-trace-sample.json"),
            "wal_series_path": str(out_dir / "wal-live/wal-drill-series.json"),
        }
        (out_dir / "phase3-drills-summary.json").write_text(
            json.dumps(summary, indent=2, default=str), encoding="utf-8"
        )
    finally:
        exporter.stop()
        down_proc = _cmd(
            [
                "docker",
                "compose",
                "-f",
                str(COMPOSE),
                "--profile",
                "full",
                "--profile",
                "obs",
                "down",
                "-v",
                "--remove-orphans",
            ],
            env=env,
            check=False,
            log_path=out_dir / "down-after.log",
        )
        ps_proc = _cmd(
            [
                "docker",
                "ps",
                "-a",
                "--filter",
                "name=meterproof",
                "--format",
                "{{.Names}}\t{{.Status}}",
            ],
            check=False,
        )
        vol_proc = _cmd(
            [
                "docker",
                "volume",
                "ls",
                "--filter",
                "name=meterproof",
                "--format",
                "{{.Name}}",
            ],
            check=False,
        )
        df_proc = _cmd(
            [
                "docker",
                "inspect",
                "--format",
                "{{.State.Status}} {{.State.Health.Status}}",
                "dataforge-postgres",
            ],
            check=False,
        )
        post_ps_ok = (
            ps_proc.returncode == 0
            and not ps_proc.stdout.strip()
            and vol_proc.returncode == 0
            and not vol_proc.stdout.strip()
            and df_proc.returncode == 0
            and "running healthy" in df_proc.stdout
        )
        post_ps_out = (
            f"meterproof_containers={ps_proc.stdout.strip()!r}\n"
            f"meterproof_volumes={vol_proc.stdout.strip()!r}\n"
            f"dataforge-postgres={df_proc.stdout.strip()!r}"
        )

    after_manifest = capture_sha256_manifest(out_dir / "after-phase3-sha256-manifest.json")
    diffs = compare_manifests(before_manifest, after_manifest)
    c4_diff_path = out_dir / "c4-manifest-diff.json"
    c4_diff_path.write_text(
        json.dumps({"integrity_match": len(diffs) == 0, "diffs": diffs}, indent=2),
        encoding="utf-8",
    )
    if (out_dir / "runbooks/runbook-crosswalk.json").is_file():
        updated_cw = update_teardown_crosswalk(
            out_dir / "runbooks",
            down_exit=down_proc.returncode,
            down_output=f"{down_proc.stdout}\n{down_proc.stderr}".strip(),
            post_ps_exit=0 if post_ps_ok else 1,
            post_ps_output=post_ps_out,
            c4_diffs=diffs,
            c4_diff_path=c4_diff_path,
        )
        summary["runbooks"] = updated_cw
        (out_dir / "phase3-drills-summary.json").write_text(
            json.dumps(summary, indent=2, default=str), encoding="utf-8"
        )
    assert len(diffs) == 0, f"Historical integrity violation: {diffs}"
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Execute Phase 3 P6.2 + SEC-13 live drills.")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=MP_ROOT / "wave08/wave08b/phase3",
    )
    args = parser.parse_args(argv)
    run_phase3_drills(args.out_dir)
    print("PHASE3_DRILLS_COMPLETE", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
