"""D-20: Debezium connector recovery after Maven resume stops Kafka+Connect.

After ``build_java_mutant_jar`` stops flink/connect/kafka together and
resumes only the ``cdc`` profile (whose healthcheck checks plugin listing,
not connector/task state), the registered Debezium connector can be
``FAILED`` or unassigned while Connect answers HTTP. ``ensure_connector_running``
must restart it (bounded) and fail closed, and the route exec/setup paths
must invoke it after the Maven window and before ``capture_and_seal``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.error import URLError

import pytest

import tools.meterproof.p7_bench_route_stream as route_stream

ROOT = Path(__file__).resolve().parents[2]
CONNECTOR = "meterproof-outbox-connector"
CONNECT_URL = "http://connect.test:8083"


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def _status(connector_state: str, task_states: list[str]) -> dict[str, Any]:
    return {
        "connector": {"state": connector_state},
        "tasks": [{"id": index, "state": state} for index, state in enumerate(task_states)],
    }


class FakeTransport:
    """Scripted ``p4_cdc._http_json`` stand-in: GET consumes the script."""

    def __init__(self, script: list[Any]) -> None:
        self.script = list(script)
        self.calls: list[tuple[str, str]] = []
        self._get_index = 0

    def __call__(
        self,
        method: str,
        url: str,
        body: Any = None,
        *,
        timeout: float = 10.0,
    ) -> tuple[int, Any]:
        self.calls.append((method, url))
        if method == "POST":
            return 200, {}
        if self._get_index < len(self.script):
            item = self.script[self._get_index]
        else:
            item = self.script[-1]
        self._get_index += 1
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, tuple):
            return item
        return 200, item

    @property
    def restarts(self) -> list[str]:
        return [url for method, url in self.calls if method == "POST"]

    @property
    def gets(self) -> int:
        return sum(1 for method, _url in self.calls if method == "GET")


def _ensure(transport: FakeTransport, clock: FakeClock, **overrides: Any) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "connector_name": CONNECTOR,
        "connector_url": CONNECT_URL,
        "transport": transport,
        "monotonic": clock.monotonic,
        "sleep": clock.sleep,
        "timeout_seconds": 10.0,
        "poll_interval_seconds": 0.25,
        "restart_backoff_seconds": 0.5,
        "max_restarts": 3,
    }
    kwargs.update(overrides)
    return route_stream.ensure_connector_running(**kwargs)


def test_ensure_returns_immediately_when_connector_and_tasks_running() -> None:
    transport = FakeTransport([_status("RUNNING", ["RUNNING"])])
    clock = FakeClock()
    result = _ensure(transport, clock)
    assert result["connector"]["state"] == "RUNNING"
    assert result["tasks"] == [{"id": 0, "state": "RUNNING"}]
    assert transport.gets == 1
    assert transport.restarts == []
    assert clock.now == 0.0


def test_ensure_restarts_failed_connector_and_succeeds_once_running() -> None:
    transport = FakeTransport([_status("FAILED", ["FAILED"]), _status("RUNNING", ["RUNNING"])])
    clock = FakeClock()
    result = _ensure(transport, clock)
    assert result["connector"]["state"] == "RUNNING"
    assert len(transport.restarts) == 1
    restart_url = transport.restarts[0]
    assert restart_url == (
        f"{CONNECT_URL}/connectors/{CONNECTOR}/restart?includeTasks=true&onlyFailed=true"
    )


def test_ensure_restarts_failed_task_even_when_connector_running() -> None:
    transport = FakeTransport([_status("RUNNING", ["FAILED"]), _status("RUNNING", ["RUNNING"])])
    result = _ensure(transport, FakeClock())
    assert result["tasks"][0]["state"] == "RUNNING"
    assert len(transport.restarts) == 1


def test_ensure_tolerates_transient_unreachable_and_error_codes_during_startup() -> None:
    transport = FakeTransport(
        [
            URLError("connection refused during Connect boot"),
            (503, {"error_code": 503, "message": "broker unavailable"}),
            (404, {"error_code": 404, "message": "connector not found yet"}),
            _status("RUNNING", []),
            _status("RUNNING", ["RUNNING"]),
        ]
    )
    result = _ensure(transport, FakeClock())
    assert result["tasks"] == [{"id": 0, "state": "RUNNING"}]
    # Transient HTTP/network errors are not FAILED: no restart is issued.
    assert transport.restarts == []


def test_ensure_fails_closed_when_connector_stays_failed_after_max_restarts() -> None:
    transport = FakeTransport([_status("FAILED", ["FAILED"])])
    with pytest.raises(RuntimeError, match="did not reach RUNNING") as excinfo:
        _ensure(transport, FakeClock(), max_restarts=2)
    assert len(transport.restarts) == 2
    # Full last status payload is carried in the failure for diagnosis.
    assert "FAILED" in str(excinfo.value)
    assert CONNECTOR in str(excinfo.value)


def test_ensure_fails_closed_on_timeout_when_never_running() -> None:
    transport = FakeTransport([_status("UNASSIGNED", [])])
    with pytest.raises(RuntimeError, match="did not reach RUNNING"):
        _ensure(transport, FakeClock(), timeout_seconds=1.0)
    assert transport.restarts == []


def _java_build_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[dict[str, Any], list[str]]:
    invocation = tmp_path / "invocation"
    source_root = invocation / "mutant" / "source"
    source_root.mkdir(parents=True)
    build_dir = invocation / "mutant" / "build"
    m2_dir = invocation / "m2-cache"
    m2_dir.mkdir()
    log_dir = invocation / "mutant"
    compose_file = tmp_path / "repo" / "infra" / "compose" / "compose.yaml"
    compose_file.parent.mkdir(parents=True)
    compose_file.write_text("services: {}\n", encoding="utf-8")
    order: list[str] = []

    def fake_run_logged(
        command: list[str], *, cwd: Path, log_path: Path, timeout_seconds: int
    ) -> dict[str, Any]:
        log_path.write_text("fixture build log\n", encoding="utf-8")
        if "stop" in command:
            order.append("stop")
        elif "up" in command:
            order.append("resume")
        elif "mvn" in command:
            order.append("build")
            jar_path = build_dir / "meterproof-flink-candidate-0.1.0.jar"
            jar_path.write_bytes(b"fixture mutant jar")
        return {"native_exit": 0, "log_path": str(log_path)}

    monkeypatch.setattr(route_stream, "_run_logged", fake_run_logged)
    return (
        {
            "materialization": {"source_root": str(source_root)},
            "invocation_root": invocation,
            "build_dir": build_dir,
            "m2_dir": m2_dir,
            "log_dir": log_dir,
            "compose_file": compose_file,
            "maven_image": "maven:3.10-eclipse-temurin-17@sha256:" + "a" * 64,
            "effective_paths": {},
            "deadline_monotonic": float("inf"),
        },
        order,
    )


def test_build_java_mutant_jar_invokes_guard_after_resume_when_connector_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kwargs, order = _java_build_fixture(tmp_path, monkeypatch)
    seen: list[dict[str, Any]] = []

    def fake_ensure(**call_kwargs: Any) -> dict[str, Any]:
        order.append("ensure")
        seen.append(call_kwargs)
        return _status("RUNNING", ["RUNNING"])

    monkeypatch.setattr(route_stream, "ensure_connector_running", fake_ensure, raising=False)
    provenance = route_stream.build_java_mutant_jar(connector_name=CONNECTOR, **kwargs)
    assert provenance["kind"] == "maven-image"
    assert seen and seen[0].get("connector_name") == CONNECTOR
    assert order.index("resume") < order.index("ensure")


def test_build_java_mutant_jar_without_connector_name_skips_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kwargs, order = _java_build_fixture(tmp_path, monkeypatch)
    calls: list[Any] = []
    monkeypatch.setattr(
        route_stream,
        "ensure_connector_running",
        lambda **kw: calls.append(kw),
        raising=False,
    )
    provenance = route_stream.build_java_mutant_jar(**kwargs)
    assert provenance["kind"] == "maven-image"
    assert calls == []
    assert "ensure" not in order


def test_route_exec_and_setup_wire_guard_after_build_and_before_capture() -> None:
    exec_text = (ROOT / "tools/meterproof/p7_bench_route_exec.py").read_text(encoding="utf-8")
    build_at = exec_text.index("maven_provenance = build_java_mutant_jar(")
    segment = exec_text[build_at : build_at + 2500]
    assert "finally:" in segment
    assert "ensure_connector_running(connector_name=connector)" in segment
    assert segment.index("finally:") < segment.index(
        "ensure_connector_running(connector_name=connector)"
    )

    setup_text = (ROOT / "tools/meterproof/p7_bench_route_setup.py").read_text(encoding="utf-8")
    seal_sites = [
        index
        for index in range(len(setup_text))
        if setup_text.startswith("seal = capture_and_seal(", index)
    ]
    assert len(seal_sites) == 3
    previous = -1
    for site in seal_sites:
        window = setup_text[max(previous, site - 600) : site]
        assert "ensure_connector_running(connector_name=connector)" in window
        previous = site


def test_prepare_case_source_t02_ensures_connector_before_capture_and_seal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import tools.meterproof.p5_mp004_support as mp004_support
    import tools.meterproof.p7_bench_route_setup as route_setup
    import tools.meterproof.p7_bench_route_stream as stream_module

    invocation = tmp_path / "invocation"
    invocation.mkdir()
    attempt_dir = invocation / "attempt"
    attempt_dir.mkdir()
    plugin_dir = invocation / "plugins"
    plugin_dir.mkdir()
    (plugin_dir / "plugin.jar").write_bytes(b"pinned connector plugin")
    ledger = invocation / "cut-ledger.sqlite3"
    ledger.write_bytes(b"ledger")
    repo_root = tmp_path / "repo"
    compose_file = repo_root / "infra" / "compose" / "compose.yaml"
    compose_file.parent.mkdir(parents=True)
    compose_file.write_text("services: {}\n", encoding="utf-8")
    frozen = repo_root / "tools" / "meterproof" / "p5_tmatrix_live.py"
    frozen.parent.mkdir(parents=True)
    frozen.write_text("# fixture frozen marker\n", encoding="utf-8")

    env_names = (
        "UV_PROJECT_ENVIRONMENT",
        "UV_CACHE_DIR",
        "METERPROOF_P5_ARTIFACTS",
        "METERPROOF_P4_CUT_REGISTRY",
        "METERPROOF_WAVE06_ARTIFACTS",
        "METERPROOF_P6_ARTIFACT_ROOT",
        "METERPROOF_FLINK_CHECKPOINTS_DIR",
        "METERPROOF_CONNECT_PLUGINS_DIR",
        "METERPROOF_M2_DIR",
        "METERPROOF_API_CLIENTS_FILE",
        "MYPY_CACHE_DIR",
        "DBT_TARGET_PATH",
        "DBT_LOG_PATH",
        "TMP",
        "TEMP",
        "TMPDIR",
    )
    for name in env_names:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("METERPROOF_CONNECT_PLUGINS_DIR", str(plugin_dir))
    monkeypatch.setenv("METERPROOF_P4_CUT_REGISTRY", str(ledger))
    monkeypatch.setenv("METERPROOF_POSTGRES_PORT", "55432")

    order: list[str] = []

    def fake_ensure(**call_kwargs: Any) -> dict[str, Any]:
        order.append(f"ensure:{call_kwargs.get('connector_name')}")
        return _status("RUNNING", ["RUNNING"])

    monkeypatch.setattr(stream_module, "ensure_connector_running", fake_ensure, raising=False)

    def fake_prepare_receipts(**call_kwargs: Any) -> list[str]:
        case_dir = Path(call_kwargs["case_dir"])
        case_dir.mkdir(parents=True, exist_ok=True)
        return ["fake-receipt-1"]

    monkeypatch.setattr(route_setup, "_prepare_receipts_and_invoice", fake_prepare_receipts)

    def fake_capture_and_seal(**call_kwargs: Any) -> dict[str, Any]:
        order.append("capture")
        manifest = {
            "tenant_id": call_kwargs["tenant_id"],
            "manifest_sha256": "a" * 64,
            "price_policy_version": call_kwargs["price_policy_version"],
            "run_id": call_kwargs["run_label"],
            "billing_period": call_kwargs["billing_period"],
            "candidate_receipt_ids": {"T02-TWO-ATTEMPTS": ["fake-receipt-1"]},
        }
        directory = Path(call_kwargs["directory"])
        sealed = directory / "sealed"
        sealed.mkdir(parents=True, exist_ok=True)
        (sealed / "snapshot.json").write_text(
            json.dumps({"source_manifest": manifest}), encoding="utf-8"
        )
        return {"manifest": manifest, "bundle_digest": "b" * 64}

    monkeypatch.setattr(mp004_support, "capture_and_seal", fake_capture_and_seal)

    prepared = route_setup.prepare_case_source(
        case_spec={"case_id": "t02-two-attempts", "trial_input": {}},
        route={"family": "t02", "scope_keys": ["T02-TWO-ATTEMPTS"]},
        attempt_dir=attempt_dir,
        invocation_root=invocation,
        repo_root=repo_root,
        artifacts_root=invocation / "artifacts",
        dsn="postgresql://user:pass@127.0.0.1:55432/meterproof",
        connector=CONNECTOR,
        slot="test-slot",
        healthy_jar=tmp_path / "healthy.jar",
        effective_paths={},
        deadline_monotonic=float("inf"),
    )
    assert prepared["scope"] == "T02-TWO-ATTEMPTS"
    assert order == [f"ensure:{CONNECTOR}", "capture"]
