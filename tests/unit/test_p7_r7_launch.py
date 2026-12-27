"""Fail-closed controls for committed Amendment 5 r7 launch assembly."""

from __future__ import annotations

import ast
import json
import subprocess
from pathlib import Path
from typing import Self, TextIO, cast

import pytest

from tests.unit._p7_git_test_support import require_git_metadata
from tests.unit._p7_r7_test_support import resolve_test_healthy_jar
from tools.meterproof import p7_bench_run as runner
from tools.meterproof import p7_r7_launch as launcher
from tools.meterproof.p7_bench_routes import (
    ALL_R7_CASE_GROUPS,
    R7_CASE_PAIRS,
    R7_EXT_CASE_GROUPS,
    validate_r7_invocation,
)
from tools.meterproof.p7_bench_run import H16_PATH_ENV_VARS, H16_REQUIRED_ENV_VARS


@pytest.fixture
def launch_context(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Path]:
    protected_root = tmp_path / "protected"
    probe_root = protected_root / "wave09" / "09a" / "p7.2" / "feasibility" / "probe-r7"
    probe_root.mkdir(parents=True)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    cache_source = tmp_path / "p7.1-uv-cache"
    cache_source.mkdir()
    (cache_source / "cache-control.json").write_text("{}\n", encoding="utf-8")
    healthy_jar = tmp_path / "healthy.jar"
    healthy_jar.write_bytes(b"frozen-healthy-jar")
    pinned_python = tmp_path / "miniconda" / "python.exe"
    pinned_python.parent.mkdir()
    pinned_python.write_bytes(b"test executable placeholder")
    uv_executable = tmp_path / "uv.exe"
    uv_executable.write_bytes(b"test executable placeholder")
    values = {
        "PROTECTED_ROOT": protected_root,
        "PROBE_ROOT": probe_root,
        "REPO_ROOT": repo_root,
        "P71_UV_CACHE_SOURCE": cache_source,
        "HEALTHY_JAR": healthy_jar,
        "PINNED_PYTHON": pinned_python,
        "UV_EXECUTABLE": uv_executable,
    }
    for name, value in values.items():
        monkeypatch.setattr(launcher, name, value)
    return {**values, "attempt_root": probe_root / "r7a-attempt-5"}


def test_plan_uses_single_registered_pair_and_attempt_owned_paths(
    launch_context: dict[str, Path],
) -> None:
    plan = launcher.build_invocation_plan("r7a", launch_context["attempt_root"])

    assert plan.case_ids == R7_CASE_PAIRS["r7a"]
    assert plan.invocation_root == launch_context["attempt_root"] / "r7a"
    assert plan.out_dir == plan.invocation_root / "runner"
    assert plan.h16_root == plan.invocation_root / "h16"
    assert plan.runner_python == plan.uv_environment / "Scripts" / "python.exe"
    assert plan.protected_root == launch_context["PROTECTED_ROOT"]


def test_unknown_invocation_is_refused_before_subprocess(launch_context: dict[str, Path]) -> None:
    with pytest.raises(launcher.LaunchRefused, match="not in the committed r7 matrix"):
        launcher.build_invocation_plan("r7h", launch_context["attempt_root"])


@pytest.mark.parametrize(
    "invocation_id",
    ["r7x1", "r7x2", "r7x3", "r7x4", "r7x5", "r7x1b"],
)
def test_r7_ext_invocation_plan_uses_committed_case_groups(
    launch_context: dict[str, Path], invocation_id: str
) -> None:
    attempt_root = launch_context["PROBE_ROOT"] / f"{invocation_id}-attempt-1"
    plan = launcher.build_invocation_plan(invocation_id, attempt_root)

    assert plan.case_ids == ALL_R7_CASE_GROUPS[invocation_id]
    assert plan.invocation_root == attempt_root / invocation_id
    assert plan.out_dir == plan.invocation_root / "runner"
    if invocation_id == "r7x5":
        assert plan.case_ids == ("t06-sql-wrong-revision-key",)
    if invocation_id == "r7x1b":
        assert plan.case_ids == (
            "p7-ma-02-unlinked-provider-spend",
            "t06-sql-wrong-revision-key",
        )


@pytest.mark.parametrize("invocation_id", ["r7x1", "r7x2", "r7x3", "r7x4", "r7x5", "r7x1b"])
def test_r7_ext_rehearsal_plan_uses_committed_case_groups(
    launch_context: dict[str, Path], invocation_id: str
) -> None:
    rehearsal_root = launch_context["PROBE_ROOT"] / "rehearsal-46"
    plan = launcher.build_invocation_plan(invocation_id, rehearsal_root, rehearsal=True)

    assert plan.case_ids == ALL_R7_CASE_GROUPS[invocation_id]
    assert plan.invocation_root == rehearsal_root / invocation_id


@pytest.mark.parametrize("invocation_id", ["r7x1", "r7x2", "r7x3", "r7x4", "r7x5", "r7x1b"])
def test_validate_r7_invocation_admits_r7_ext_groups(tmp_path: Path, invocation_id: str) -> None:
    invocation = tmp_path / invocation_id
    expected = ALL_R7_CASE_GROUPS[invocation_id]
    receipt = validate_r7_invocation(
        invocation_root=invocation,
        out_dir=invocation / "runner",
        mode="feasibility_probe",
        selected_case_ids=list(expected),
        bootstrap=True,
        teardown=True,
    )

    assert receipt["case_ids"] == list(expected)
    assert receipt["invocation_id"] == invocation_id


def test_r7x1b_registers_amendment_13_remaining_pair_without_touching_history() -> None:
    expected = ("p7-ma-02-unlinked-provider-spend", "t06-sql-wrong-revision-key")

    assert R7_EXT_CASE_GROUPS["r7x1b"] == expected
    assert "r7x1b" not in R7_CASE_PAIRS
    assert R7_CASE_PAIRS["r7a"] == ("p7-sv-01-single-success", "p7-mnv-02-sql-closed-end-covered")
    assert R7_EXT_CASE_GROUPS["r7x1"] == (
        "p7-ma-01-incomplete-invoice-segment",
        "p7-ma-02-unlinked-provider-spend",
    )
    assert R7_EXT_CASE_GROUPS["r7x5"] == ("t06-sql-wrong-revision-key",)


@pytest.mark.parametrize(
    ("invocation_id", "selected_case_ids"),
    [
        ("r7x1", ["p7-ma-02-unlinked-provider-spend", "p7-ma-01-incomplete-invoice-segment"]),
        ("r7x5", []),
        ("r7x5", ["t06-sql-wrong-revision-key", "t01-duplicate-redelivery"]),
        (
            "r7x5",
            ["t06-sql-wrong-revision-key", "t01-duplicate-redelivery", "t04-app-first"],
        ),
    ],
)
def test_validate_r7_invocation_refuses_inexact_r7_ext_selections(
    tmp_path: Path, invocation_id: str, selected_case_ids: list[str]
) -> None:
    invocation = tmp_path / invocation_id
    with pytest.raises(ValueError, match="E4"):
        validate_r7_invocation(
            invocation_root=invocation,
            out_dir=invocation / "runner",
            mode="feasibility_probe",
            selected_case_ids=selected_case_ids,
            bootstrap=True,
            teardown=True,
        )


def test_missing_protected_root_is_refused_before_subprocess(
    launch_context: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(launcher, "PROTECTED_ROOT", None)

    def unexpected_subprocess(*args: object, **kwargs: object) -> None:
        raise AssertionError("a missing protected root must be rejected before subprocess")

    monkeypatch.setattr(launcher.subprocess, "run", unexpected_subprocess)
    monkeypatch.setattr(launcher.subprocess, "Popen", unexpected_subprocess)

    with pytest.raises(launcher.LaunchRefused, match="protected root"):
        launcher.launch_invocation("r7a", launch_context["attempt_root"])


def test_empty_required_cache_path_is_refused_before_subprocess(
    launch_context: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(launcher, "P71_UV_CACHE_SOURCE", "")

    def unexpected_subprocess(*args: object, **kwargs: object) -> None:
        raise AssertionError("an empty cache path must be rejected before subprocess")

    monkeypatch.setattr(launcher.subprocess, "run", unexpected_subprocess)
    monkeypatch.setattr(launcher.subprocess, "Popen", unexpected_subprocess)

    with pytest.raises(launcher.LaunchRefused, match="uv cache source"):
        launcher.launch_invocation("r7a", launch_context["attempt_root"])


def test_attempt_root_outside_authorized_probe_root_is_refused(
    launch_context: dict[str, Path], tmp_path: Path
) -> None:
    with pytest.raises(launcher.LaunchRefused, match="outside authorized probe root"):
        launcher.build_invocation_plan("r7a", tmp_path / "outside" / "r7a-attempt-5")


def test_probe_root_outside_protected_root_is_refused(
    launch_context: dict[str, Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    outside_probe = tmp_path / "unprotected-probe"
    outside_probe.mkdir()
    monkeypatch.setattr(launcher, "PROBE_ROOT", outside_probe)

    with pytest.raises(launcher.LaunchRefused, match="outside the protected evidence root"):
        launcher.build_invocation_plan("r7a", outside_probe / "r7a-attempt-5")


def test_runner_uses_locked_uv_python_in_module_form(launch_context: dict[str, Path]) -> None:
    plan = launcher.build_invocation_plan("r7a", launch_context["attempt_root"])
    argv = launcher.build_runner_argv(plan)

    assert argv[:4] == [str(plan.runner_python), "-B", "-m", "tools.meterproof.p7_bench_run"]
    assert str(launch_context["PINNED_PYTHON"]) not in argv


def test_admission_argv_differs_from_live_argv_by_only_one_flag(
    launch_context: dict[str, Path],
) -> None:
    plan = launcher.build_invocation_plan("r7a", launch_context["attempt_root"])
    live = launcher.build_runner_argv(plan)
    admission = launcher.build_runner_argv(plan, admission_only=True)

    assert admission.count("--admission-only") == 1
    assert [arg for arg in admission if arg != "--admission-only"] == live


def test_h16_exports_all_required_fresh_paths_and_drops_api_client_override(
    launch_context: dict[str, Path],
) -> None:
    plan = launcher.build_invocation_plan("r7a", launch_context["attempt_root"])
    env = launcher.build_h16_environment(plan, base={"METERPROOF_API_CLIENTS_FILE": "outside.json"})

    assert set(H16_REQUIRED_ENV_VARS) <= set(env)
    assert "METERPROOF_API_CLIENTS_FILE" not in env
    for name in H16_PATH_ENV_VARS:
        if name in env:
            assert Path(env[name]).resolve().is_relative_to(plan.invocation_root.resolve()), name
    assert env["UV_PROJECT_ENVIRONMENT"] == str(plan.uv_environment)
    assert env["UV_CACHE_DIR"] == str(plan.uv_cache)
    assert env["PYTHONDONTWRITEBYTECODE"] == "1"


def test_h16_rejects_empty_path_and_path_outside_attempt(
    launch_context: dict[str, Path],
) -> None:
    plan = launcher.build_invocation_plan("r7a", launch_context["attempt_root"])
    env = launcher.build_h16_environment(plan, base={})
    empty = dict(env, METERPROOF_P5_ARTIFACTS="")
    with pytest.raises(launcher.LaunchRefused, match="METERPROOF_P5_ARTIFACTS is empty"):
        launcher.validate_h16_environment(plan, empty)

    outside = dict(env, METERPROOF_P5_ARTIFACTS=str(launch_context["attempt_root"].parent))
    with pytest.raises(launcher.LaunchRefused, match="outside invocation root"):
        launcher.validate_h16_environment(plan, outside)

    wrong_uv = dict(env, UV_PROJECT_ENVIRONMENT=str(plan.h16_root / "other-env"))
    with pytest.raises(launcher.LaunchRefused, match="differs from the derived invocation path"):
        launcher.validate_h16_environment(plan, wrong_uv)


def test_base_interpreter_is_refused_even_at_python_3139(launch_context: dict[str, Path]) -> None:
    plan = launcher.build_invocation_plan("r7a", launch_context["attempt_root"])

    with pytest.raises(launcher.LaunchRefused, match="must be the invocation uv environment"):
        launcher.validate_uv_runtime(
            plan,
            executable=launch_context["PINNED_PYTHON"],
            prefix=launch_context["PINNED_PYTHON"].parent,
            version=(3, 13, 9),
        )


def test_exact_invocation_uv_python_is_admitted(launch_context: dict[str, Path]) -> None:
    plan = launcher.build_invocation_plan("r7a", launch_context["attempt_root"])

    launcher.validate_uv_runtime(
        plan,
        executable=plan.runner_python,
        prefix=plan.uv_environment,
        version=(3, 13, 9),
    )


def test_uv_sync_command_is_locked_offline_and_uses_explicit_python(
    launch_context: dict[str, Path],
) -> None:
    plan = launcher.build_invocation_plan("r7a", launch_context["attempt_root"])
    argv = launcher.build_uv_sync_argv(plan)

    assert argv[1:5] == ["sync", "--locked", "--offline", "--all-groups"]
    assert argv[5:] == ["--python", str(plan.pinned_python)]
    launcher.validate_uv_sync_argv(plan, argv)


def test_uv_sync_rejects_an_online_command_before_execution(
    launch_context: dict[str, Path],
) -> None:
    plan = launcher.build_invocation_plan("r7a", launch_context["attempt_root"])
    argv = launcher.build_uv_sync_argv(plan)
    argv.remove("--offline")

    with pytest.raises(launcher.LaunchRefused, match="must include --offline"):
        launcher.validate_uv_sync_argv(plan, argv)


def test_port_guard_uses_exclusive_socket_bind_without_netsh_subprocess(
    launch_context: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = launcher.build_invocation_plan("r7a", launch_context["attempt_root"])
    bound: list[tuple[str, int]] = []
    options: list[tuple[int, int, int]] = []

    class FakeSocket:
        def __init__(self, family: int, _socket_type: int) -> None:
            self.address = "127.0.0.1" if family == launcher.socket.AF_INET else "::1"

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def setsockopt(self, level: int, option: int, value: int) -> None:
            options.append((level, option, value))

        def bind(self, address: tuple[str, int]) -> None:
            bound.append(address)

    def unexpected_subprocess(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("port admission must not spawn netsh")

    monkeypatch.setattr(launcher.socket, "socket", FakeSocket)
    monkeypatch.setattr(launcher.subprocess, "run", unexpected_subprocess)

    launcher._check_port(plan)

    assert bound == [("127.0.0.1", 54339), ("::1", 54339)]
    if hasattr(launcher.socket, "SO_EXCLUSIVEADDRUSE"):
        assert all(option[1] == launcher.socket.SO_EXCLUSIVEADDRUSE for option in options)


def test_process_guard_ignores_unrelated_python_processes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(launcher.os, "name", "nt")

    def process_query(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        script = argv[-1]
        if "CommandLine" in script and "p7_bench_run" in script:
            return subprocess.CompletedProcess(argv, 0, stdout='{"processes":[]}', stderr="")
        return subprocess.CompletedProcess(argv, 0, stdout="27760,38512", stderr="")

    monkeypatch.setattr(launcher.subprocess, "run", process_query)

    launcher._check_no_python_or_uv_process()

    assert len(calls) == 1
    assert r"tools\.meterproof\.p7_bench_run" in calls[0][-1]


def test_process_guard_refuses_matching_p7_pid_and_start_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(launcher.os, "name", "nt")

    def process_query(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        script = argv[-1]
        if "CommandLine" in script and "p7_bench_run" in script:
            return subprocess.CompletedProcess(
                argv,
                0,
                stdout='{"processes":[{"pid":12345,"started":"2026-12-10T00:00:00Z"}]}',
                stderr="",
            )
        return subprocess.CompletedProcess(argv, 0, stdout="[]", stderr="")

    monkeypatch.setattr(launcher.subprocess, "run", process_query)

    with pytest.raises(launcher.LaunchRefused, match="PID 12345"):
        launcher._check_no_python_or_uv_process()


def test_uv_cache_manifest_skips_secret_paths_without_reading_them(
    launch_context: dict[str, Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cache = tmp_path / "cache-with-secrets"
    cache.mkdir()
    (cache / "package.whl").write_bytes(b"package")
    (cache / "openrouter.env").write_text("DO_NOT_READ\n", encoding="utf-8")
    (cache / ".env.local").write_text("DO_NOT_READ\n", encoding="utf-8")
    (cache / "private.key").write_text("DO_NOT_READ\n", encoding="utf-8")
    original_read_bytes = Path.read_bytes

    def guarded_read_bytes(path: Path) -> bytes:
        if launcher._sensitive_file(path):
            raise AssertionError(f"sensitive file was read: {path.name}")
        return original_read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", guarded_read_bytes)
    manifest = launcher._tree_manifest(cache)

    assert manifest["files"] == 1
    assert manifest["bytes"] == len(b"package")
    assert manifest["excluded_sensitive_paths"] == 3


def test_nonzero_uv_sync_refuses_before_admission_or_live_launch(
    launch_context: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = launcher.build_invocation_plan("r7a", launch_context["attempt_root"])
    calls: list[list[str]] = []

    def failed_sync(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr="offline package unresolved")

    monkeypatch.setattr(launcher.subprocess, "run", failed_sync)

    with pytest.raises(launcher.LaunchRefused, match="uv sync exited 1"):
        launcher.prepare_uv_environment(plan)

    assert len(calls) == 1
    assert "--offline" in calls[0]
    assert not plan.out_dir.exists()


def test_prepare_uv_uses_created_sync_temp_and_preserves_runner_temps(
    launch_context: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = launcher.build_invocation_plan("r7a", launch_context["attempt_root"])
    runner_env = launcher.build_h16_environment(plan, base={})
    temp_names = ("TMP", "TEMP", "TMPDIR")
    runner_temps = {name: Path(runner_env[name]) for name in temp_names}
    assert all(not path.exists() for path in runner_temps.values())

    sync_tmp_values: list[str] = []
    probe_tmp_values: list[str] = []

    def fake_uv_and_python(
        argv: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        capture_output: bool,
        text: bool,
        timeout: int,
        check: bool,
    ) -> subprocess.CompletedProcess[str]:
        assert cwd == plan.repo_root
        assert capture_output and text and not check
        if argv[0] == str(plan.uv_executable):
            assert argv == launcher.build_uv_sync_argv(plan)
            sync_tmp = Path(env["TMP"])
            assert sync_tmp.is_dir(), "uv sync requires a pre-created TMP directory"
            assert sync_tmp == plan.h16_root / "uv-sync-tmp"
            assert all(env[name] == str(sync_tmp) for name in temp_names)
            assert all(sync_tmp != runner_temps[name] for name in temp_names)
            assert "--offline" in argv and env["UV_OFFLINE"] == "1"
            (sync_tmp / "uv-hash.lock").write_text("held by uv", encoding="utf-8")
            plan.runner_python.parent.mkdir(parents=True)
            plan.runner_python.write_bytes(b"fake locked Python executable")
            sync_tmp_values.append(env["TMP"])
            return subprocess.CompletedProcess(
                argv, 0, stdout="locked offline sync complete", stderr=""
            )

        assert argv[0] == str(plan.runner_python)
        assert argv[1:3] == ["-B", "-c"]
        probe_tmp = Path(env["TMP"])
        assert probe_tmp.is_dir()
        assert probe_tmp == plan.h16_root / "uv-sync-tmp"
        probe_tmp_values.append(env["TMP"])
        identity = {
            "executable": str(plan.runner_python),
            "prefix": str(plan.uv_environment),
            "version": [3, 13, 9],
        }
        return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(identity), stderr="")

    monkeypatch.setattr(launcher.subprocess, "run", fake_uv_and_python)

    launcher.prepare_uv_environment(plan, env=runner_env)

    assert sync_tmp_values == [str(plan.h16_root / "uv-sync-tmp")]
    assert probe_tmp_values == sync_tmp_values
    assert (plan.h16_root / "uv-sync-tmp" / "uv-hash.lock").is_file()
    assert all(not path.exists() for path in runner_temps.values())
    launcher.validate_h16_environment(plan, runner_env)
    for name in H16_REQUIRED_ENV_VARS:
        monkeypatch.setenv(name, runner_env[name])
    monkeypatch.delenv("METERPROOF_API_CLIENTS_FILE", raising=False)
    monkeypatch.delenv("METERPROOF_DATABASE_URL", raising=False)
    runner.validate_h16_env(work_root=plan.out_dir)
    assert all(not path.exists() for path in runner_temps.values())


def test_main_accepts_rehearse_flag_and_passes_it_to_launcher(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    observed: dict[str, object] = {}

    def fake_launch(invocation_id: str, attempt_root: Path, *, rehearse: bool = False) -> int:
        observed.update(
            {"invocation_id": invocation_id, "attempt_root": attempt_root, "rehearse": rehearse}
        )
        return 0

    monkeypatch.setattr(launcher, "launch_invocation", fake_launch)

    result = launcher.main(["r7a", str(tmp_path / "rehearsal-1"), "--rehearse"])

    assert result == 0
    assert observed == {
        "invocation_id": "r7a",
        "attempt_root": tmp_path / "rehearsal-1",
        "rehearse": True,
    }


def test_rehearse_records_pass_and_never_popens_live_argv(
    launch_context: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    rehearsal_root = launch_context["PROBE_ROOT"] / "rehearsal-1"
    plan = launcher.build_invocation_plan("r7a", rehearsal_root, rehearsal=True)
    admission_argv, live_argv = launcher._validate_argv_pair(plan)
    runner_env = launcher.build_h16_environment(plan, base={})
    popen_argvs: list[list[str]] = []

    class ImmediateProcess:
        pid = 43210

        def poll(self) -> int | None:
            return 0

        def wait(self) -> int:
            return 0

    def fake_popen(argv: list[str], **kwargs: object) -> ImmediateProcess:
        popen_argvs.append(list(argv))
        assert argv == admission_argv
        cast(TextIO, kwargs["stdout"]).write('{"ok":true,"admission_only":true}')
        return ImmediateProcess()

    monkeypatch.setattr(launcher, "build_h16_environment", lambda _plan: runner_env)
    monkeypatch.setattr(
        launcher,
        "prepare_uv_environment",
        lambda _plan, *, env: {"cache": {}, "sync": {}, "python": {}},
    )
    monkeypatch.setattr(launcher, "_check_no_python_or_uv_process", lambda: None)
    monkeypatch.setattr(launcher, "_check_port", lambda _plan: None)
    monkeypatch.setattr(launcher.subprocess, "Popen", fake_popen)
    # This existing control isolates process assembly; real setup controls are below.
    monkeypatch.setattr(
        launcher, "rehearse_setup_contract", lambda **_kwargs: {"valid": True}, raising=False
    )
    monkeypatch.setattr(
        launcher,
        "rehearse_evidence_contract",
        lambda **_kwargs: {"valid": True},
        raising=False,
    )

    result = launcher.launch_invocation("r7a", rehearsal_root, rehearse=True)

    assert result == 0
    assert live_argv != admission_argv
    assert popen_argvs == [admission_argv]
    journal = plan.invocation_root / "launch-journal.jsonl"
    events = [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()]
    event_names = [event["event"] for event in events]
    assert "admission_passed" in event_names
    assert "rehearsal_passed" in event_names
    assert "live_started" not in event_names
    rehearsal = next(event for event in events if event["event"] == "rehearsal_passed")
    assert rehearsal["k2_wall_seconds"] >= 0
    assert rehearsal["runner_out_dir_absent"] is True


def test_rehearse_evidence_contract_catches_collector_family_drift(
    launch_context: dict[str, Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    require_git_metadata()
    from tools.meterproof import p7_bench_route_evidence as route_evidence

    real_root = Path(__file__).resolve().parents[2]
    probe_root = launch_context["PROTECTED_ROOT"] / "probes"
    probe_root.mkdir()
    jar = resolve_test_healthy_jar(tmp_path, monkeypatch)
    monkeypatch.setattr(launcher, "PROBE_ROOT", probe_root)
    monkeypatch.setattr(launcher, "REPO_ROOT", real_root)
    monkeypatch.setattr(launcher, "HEALTHY_JAR", jar)
    monkeypatch.setattr(launcher, "_check_no_python_or_uv_process", lambda: None)
    monkeypatch.setattr(launcher, "_check_port", lambda _plan: None)
    monkeypatch.setattr(launcher, "prepare_uv_environment", lambda _plan, *, env: {})
    monkeypatch.setattr(
        launcher,
        "_run_runner_process",
        lambda _plan, *, argv, env, phase: {
            "native_exit": 0,
            "stdout_text": '{"ok":true,"admission_only":true}',
        },
    )
    monkeypatch.setattr(launcher, "rehearse_setup_contract", lambda **_kwargs: {"valid": True})
    monkeypatch.setattr(
        route_evidence,
        "DUPLICATE_DELIVERY_FAMILIES",
        frozenset({"p44_t01", "mp004_v0"}),
    )
    rehearsal_root = probe_root / "rehearsal-1"

    with pytest.raises(launcher.LaunchRefused, match="MISSING_DUPLICATE_DELIVERY_AUDIT"):
        launcher.launch_invocation("r7d", rehearsal_root, rehearse=True)

    assert not (rehearsal_root / "r7d/runner").exists()
    events = [
        json.loads(line)["event"]
        for line in (rehearsal_root / "r7d/launch-journal.jsonl").read_text().splitlines()
    ]
    assert "live_started" not in events
    assert "rehearsal_passed" not in events


@pytest.mark.parametrize("legacy_identity", [False, True])
def test_rehearse_checks_real_r7a_setup_and_rejects_pre_p1_identity(
    launch_context: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    legacy_identity: bool,
) -> None:
    require_git_metadata()
    from tools.meterproof import p7_bench_routes as routes

    real_root = Path(__file__).resolve().parents[2]
    # Keep real git-apply paths below Windows MAX_PATH within pytest's temp root.
    probe_root = launch_context["PROTECTED_ROOT"] / "probes"
    probe_root.mkdir()
    jar = resolve_test_healthy_jar(tmp_path, monkeypatch)
    monkeypatch.setattr(launcher, "PROBE_ROOT", probe_root)
    monkeypatch.setattr(launcher, "REPO_ROOT", real_root)
    monkeypatch.setattr(launcher, "HEALTHY_JAR", jar)
    monkeypatch.setattr(launcher, "_check_no_python_or_uv_process", lambda: None)
    monkeypatch.setattr(launcher, "_check_port", lambda _plan: None)
    monkeypatch.setattr(launcher, "prepare_uv_environment", lambda _plan, *, env: {})
    phases: list[str] = []

    def admission(_plan: object, *, argv: list[str], env: object, phase: str) -> dict:
        phases.append(phase)
        assert phase == "admission" and "--admission-only" in argv
        return {"native_exit": 0, "stdout_text": '{"ok":true,"admission_only":true}'}

    monkeypatch.setattr(launcher, "_run_runner_process", admission)
    if legacy_identity:
        # Execute the actual pre-P1 function when preserved in full local Git history.
        has_legacy_commit = (
            subprocess.run(
                ["git", "cat-file", "-e", "420ca8d^{commit}"],
                cwd=real_root,
                capture_output=True,
                check=False,
            ).returncode
            == 0
        )
        if not has_legacy_commit:
            pytest.skip("pre-P1 historical commit 420ca8d is not present in squashed history")
        source = subprocess.check_output(
            ["git", "show", "420ca8d:tools/meterproof/p7_bench_routes.py"],
            cwd=real_root,
            text=True,
        )
        function = next(
            node
            for node in ast.parse(source).body
            if isinstance(node, ast.FunctionDef) and node.name == "resolve_mutant_identity"
        )
        namespace = dict(vars(routes))
        exec(  # noqa: S102 -- fixed, trusted Git function; executes the actual regression control
            compile(ast.Module(body=[function], type_ignores=[]), "pre-P1-resolver", "exec"),
            namespace,
        )
        monkeypatch.setattr(routes, "resolve_mutant_identity", namespace["resolve_mutant_identity"])
    rehearsal_root = probe_root / "rehearsal-1"
    if legacy_identity:
        with pytest.raises(launcher.LaunchRefused, match="patch_sha256"):
            launcher.launch_invocation("r7a", rehearsal_root, rehearse=True)
    else:
        assert launcher.launch_invocation("r7a", rehearsal_root, rehearse=True) == 0
        receipt = json.loads((rehearsal_root / "r7a/setup-contract.json").read_text())
        assert receipt["valid"] is True
        assert [c["case_id"] for c in receipt["cases"]] == list(R7_CASE_PAIRS["r7a"])
        assert receipt["cases"][1]["setup_conformance"]["patch_sha256"].startswith("a9541f88")
        assert receipt["cases"][1]["setup_conformance"]["patch_lf_sha256"].startswith("36d8ecae")
    assert phases == ["admission"]
    assert not (rehearsal_root / "r7a/runner").exists()
    events = [
        json.loads(line)["event"]
        for line in (rehearsal_root / "r7a/launch-journal.jsonl").read_text().splitlines()
    ]
    assert "live_started" not in events
    if legacy_identity:
        assert "rehearsal_passed" not in events
