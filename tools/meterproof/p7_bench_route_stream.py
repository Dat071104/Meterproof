"""Transport, Java build, and stream-input adapters for P7.2 route compositions."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.parse import quote

from tools.meterproof.p7_bench_routes import validate_invocation_paths

_IMAGE_DIGEST_PATTERN = re.compile(r"^[^@\s]+@sha256:([0-9a-fA-F]{64})$")


def extract_image_digest_sha256(image: str) -> str:
    """Return the validated lowercase digest bound by a pinned Maven image reference."""
    if not isinstance(image, str):
        raise ValueError("MAVEN_IMAGE_DIGEST_MISSING_OR_INVALID")  # noqa: TRY004
    match = _IMAGE_DIGEST_PATTERN.fullmatch(image)
    if match is None:
        raise ValueError(f"MAVEN_IMAGE_DIGEST_MISSING_OR_INVALID: {image!r}")
    return match.group(1).lower()


def compute_build_command_sha256(command: Sequence[str]) -> str:
    """Hash the complete Maven build command deterministically for scorer provenance."""
    payload = json.dumps(list(command), separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def build_maven_image_provenance(
    *,
    jar_path: Path | str,
    jar_sha256: str,
    image: str,
    build_command: Sequence[str],
    native_exit: int,
    stop_native_exit: int,
    resume_native_exit: int | None,
    stop_wall_seconds: float,
    build_wall_seconds: float,
    resume_wall_seconds: float,
    stop_log: Path | str,
    build_log: Path | str,
    resume_log: Path | str,
    m2_dir: Path | str,
    network_disabled: bool = True,
    package_downloads_disabled: bool = True,
) -> dict[str, Any]:
    """Build scorer-compatible provenance for one offline Maven-image mutant JAR build."""
    command = list(build_command)
    return {
        "kind": "maven-image",
        "image_digest_sha256": extract_image_digest_sha256(image),
        "build_command_sha256": compute_build_command_sha256(command),
        "jar_path": str(jar_path),
        "jar_sha256": jar_sha256,
        "image": image,
        "command": command,
        "native_exit": native_exit,
        "stop_native_exit": stop_native_exit,
        "resume_native_exit": resume_native_exit,
        "stop_wall_seconds": stop_wall_seconds,
        "build_wall_seconds": build_wall_seconds,
        "resume_wall_seconds": resume_wall_seconds,
        "stop_log": str(stop_log),
        "build_log": str(build_log),
        "resume_log": str(resume_log),
        "m2_dir": str(m2_dir),
        "network_disabled": network_disabled,
        "package_downloads_disabled": package_downloads_disabled,
    }


def build_java_maven_command(
    *, source_root: Path, build_dir: Path, m2_dir: Path, image: str
) -> list[str]:
    """Build one already-materialized Java mutant with no network or image pull."""
    return [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "--network",
        "none",
        "--memory=1g",
        "--memory-swap=1g",
        "-v",
        f"{source_root.resolve(strict=False)}:/repo:ro",
        "-v",
        f"{m2_dir.resolve(strict=False)}:/root/.m2",
        "-v",
        f"{build_dir.resolve(strict=False)}:/build",
        "-w",
        "/repo/pipelines/flink_java",
        image,
        "mvn",
        "-B",
        "-o",
        "-Dflink.build.dir=/build",
        "-Dmaven.test.skip=true",
        "package",
    ]


def build_project_services_command(*, compose_file: Path, action: str) -> list[str]:
    """Construct project-scoped stop/resume commands for the Maven resource window."""
    compose_path = compose_file.resolve()
    project_root = compose_path.parents[2]
    command = [
        "docker",
        "compose",
        "--project-directory",
        str(project_root),
        "-f",
        str(compose_path),
    ]
    if action == "stop":
        return [
            *command,
            "--profile",
            "full",
            "stop",
            "flink-taskmanager",
            "flink-jobmanager",
            "connect",
            "kafka",
        ]
    if action == "resume":
        return [
            *command,
            "--profile",
            "cdc",
            "up",
            "-d",
            "--wait",
            "--pull",
            "never",
        ]
    raise ValueError(f"Unsupported project service action {action!r}")


def _sync_connector_password(
    transport: Callable[..., tuple[int, Any]],
    config_url: str,
    cdc_password: str,
) -> str | None:
    """Update ``database.password`` in a connector config without exposing the value.

    Returns ``None`` on success or a redacted error string. The old config is
    copied and any top-level ``name`` key is dropped because Connect's config
    PUT expects only the config map. Neither request bodies nor response
    payloads are ever embedded in error text because they may contain secrets.
    """
    try:
        code, payload = transport("GET", config_url, timeout=10.0)
    except (URLError, OSError) as exc:
        return f"connector config read {type(exc).__name__}: {exc}"
    if code != 200 or not isinstance(payload, dict):
        return f"connector config read HTTP {code}"
    config = dict(payload)
    config.pop("name", None)
    config["database.password"] = cdc_password
    try:
        put_code, _put_payload = transport("PUT", config_url, config)
    except (URLError, OSError) as exc:
        return f"connector config update {type(exc).__name__}: {exc}"
    if put_code not in (200, 201):
        return f"connector config update HTTP {put_code}"
    return None


def ensure_connector_running(
    connector_name: str,
    *,
    connector_url: str | None = None,
    timeout_seconds: float = 60.0,
    max_restarts: int = 3,
    poll_interval_seconds: float = 0.5,
    restart_backoff_seconds: float = 1.0,
    transport: Callable[..., tuple[int, Any]] | None = None,
    monotonic: Callable[[], float] | None = None,
    sleep: Callable[[float], None] | None = None,
    cdc_password: str | None = None,
) -> dict[str, Any]:
    """Wait until the connector and every task are ``RUNNING``; restart if ``FAILED``.

    Connect's container healthcheck only proves the plugin listing answers,
    not that the registered Debezium connector/task survived a simultaneous
    Kafka+Connect restart (the Maven resource window). This guard polls
    ``GET /connectors/{name}/status`` through a transport with the
    ``p4_cdc._http_json`` shape (lazily imported from ``p4_cdc`` when no
    transport is injected, so offline imports stay light), tolerates
    transient ``URLError``/``OSError``/404/500 answers while Connect boots,
    restarts a ``FAILED`` connector/task at most ``max_restarts`` times via
    ``POST /connectors/{name}/restart?includeTasks=true&onlyFailed=true``,
    and fails closed with the last status payload on timeout/exhaustion.
    It returns immediately (one GET) when already ``RUNNING``.

    When ``cdc_password`` is provided and the connector or a task is
    ``FAILED``, it first re-syncs ``database.password`` into the connector
    config once per call via ``GET``/``PUT /connectors/{name}/config`` (the
    frozen P5 executor rotates the CDC role password on every case, so a
    Connect restart otherwise reconnects with the stale bootstrap password).
    The password value is never included in failure messages.
    """
    if not connector_name:
        raise ValueError("connector_name is required")
    if timeout_seconds < 0:
        raise ValueError("timeout_seconds must not be negative")
    if max_restarts < 0:
        raise ValueError("max_restarts must not be negative")
    if poll_interval_seconds < 0 or restart_backoff_seconds < 0:
        raise ValueError("poll/restart intervals must not be negative")
    effective_transport = transport
    base_url = connector_url.rstrip("/") if connector_url else None
    if effective_transport is None or base_url is None:
        from tools.meterproof.p4_cdc import _connect_url, _http_json

        if effective_transport is None:
            effective_transport = _http_json
        if base_url is None:
            base_url = _connect_url(None)
    clock_monotonic = monotonic or time.monotonic
    clock_sleep = sleep or time.sleep
    quoted = quote(connector_name, safe="")
    status_url = f"{base_url}/connectors/{quoted}/status"
    config_url = f"{base_url}/connectors/{quoted}/config"
    restart_url = f"{base_url}/connectors/{quoted}/restart?includeTasks=true&onlyFailed=true"
    deadline = clock_monotonic() + timeout_seconds
    restarts = 0
    password_sync_attempted = False
    last_status: Any = None
    last_error: str | None = None
    restart_exhausted = False
    while clock_monotonic() < deadline:
        try:
            code, payload = effective_transport("GET", status_url, timeout=10.0)
        except (URLError, OSError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
        else:
            if code == 200 and isinstance(payload, dict):
                last_status = payload
                connector = payload.get("connector")
                connector_state = connector.get("state") if isinstance(connector, dict) else None
                raw_tasks = payload.get("tasks")
                tasks = raw_tasks if isinstance(raw_tasks, list) else []
                task_states = [
                    task.get("state") if isinstance(task, dict) else None for task in tasks
                ]
                if (
                    connector_state == "RUNNING"
                    and tasks
                    and all(state == "RUNNING" for state in task_states)
                ):
                    return payload
                if connector_state == "FAILED" or any(state == "FAILED" for state in task_states):
                    if cdc_password and not password_sync_attempted:
                        password_sync_attempted = True
                        sync_error = _sync_connector_password(
                            effective_transport, config_url, cdc_password
                        )
                        if sync_error is not None:
                            last_error = sync_error
                        clock_sleep(poll_interval_seconds)
                        continue
                    if restarts >= max_restarts:
                        restart_exhausted = True
                        break
                    restarts += 1
                    try:
                        restart_code, restart_payload = effective_transport("POST", restart_url)
                    except (URLError, OSError) as exc:
                        last_error = f"restart {type(exc).__name__}: {exc}"
                    else:
                        if restart_code not in (200, 201, 202, 204):
                            last_error = (
                                f"connector restart HTTP {restart_code}: {restart_payload!r}"
                            )
                    clock_sleep(restart_backoff_seconds * restarts)
                    continue
            else:
                last_status = payload
                last_error = f"connector status HTTP {code}: {payload!r}"
        clock_sleep(poll_interval_seconds)
    reason = (
        f"connector {connector_name} did not reach RUNNING: stayed FAILED after "
        f"{restarts} restart(s)"
        if restart_exhausted
        else f"connector {connector_name} did not reach RUNNING within {timeout_seconds}s"
    )
    raise RuntimeError(
        f"{reason}: restarts={restarts} last_status={last_status!r} last_error={last_error!r}"
    )


def create_stream_input(
    *,
    source_dir: Path,
    target_dir: Path,
    invocation_root: Path,
    effective_paths: Mapping[str, str | Path],
    jar_sha256: str | None = None,
    flink_code_sha: str | None = None,
) -> dict[str, Any]:
    """Copy the sealed P4 inputs to a fresh execution path and optionally rebind a Java JAR."""
    validate_invocation_paths(
        allowed_root=invocation_root,
        paths=effective_paths,
        allow_existing_owned=True,
    )
    validate_invocation_paths(
        allowed_root=invocation_root,
        paths={"stream_input": target_dir},
        allow_existing_owned=False,
    )
    if target_dir.exists():
        raise FileExistsError(f"Refusing to reuse stream input directory {target_dir}")
    target_dir.mkdir(parents=True, exist_ok=False)
    sealed = source_dir / "sealed"
    if not sealed.is_dir():
        raise FileNotFoundError(f"Missing sealed input directory {sealed}")
    shutil.copytree(sealed, target_dir / "sealed")
    for name in ("metadata.json", "captures.json", "topology.json", "identity-reconciliation.json"):
        source = source_dir / name
        if source.is_file():
            shutil.copy2(source, target_dir / name)
    descriptor_path = source_dir / "descriptor.json"
    descriptor = json.loads(descriptor_path.read_text(encoding="utf-8"))
    if jar_sha256 is not None:
        descriptor["jar_sha256"] = jar_sha256
    if flink_code_sha is not None:
        descriptor["flink_code_sha"] = flink_code_sha
    if jar_sha256 is not None or flink_code_sha is not None:
        from tools.meterproof.p4_handshake import seal_descriptor

        descriptor = seal_descriptor(descriptor)
    target_descriptor = target_dir / "descriptor.json"
    target_descriptor.write_text(
        json.dumps(descriptor, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    return {"directory": target_dir, "descriptor": descriptor}


def create_t01_duplicate_input(
    *,
    source_dir: Path,
    target_dir: Path,
    invocation_root: Path,
    effective_paths: Mapping[str, str | Path],
    deadline_monotonic: float,
) -> dict[str, Any]:
    """Duplicate one provider Kafka delivery and preserve the raw duplicate before B0."""
    validate_invocation_paths(
        allowed_root=invocation_root,
        paths={**effective_paths, "stream_input": target_dir},
        allow_existing_owned=True,
    )
    if target_dir.exists():
        raise FileExistsError(f"Refusing to reuse T01 stream input directory {target_dir}")
    source_captures = json.loads((source_dir / "captures.json").read_text(encoding="utf-8"))
    provider = next(
        (
            row
            for row in source_captures
            if row.get("value", {}).get("payload", {}).get("source_kind") == "PROVIDER"
        ),
        None,
    )
    if provider is None:
        raise ValueError("T01 source cut has no provider capture to duplicate")

    from tools.meterproof.p4_cdc import consume_topic_records
    from tools.meterproof.p4_recovery_lab import produce
    from tools.meterproof.p5_tmatrix_live import COMPOSE

    produce(provider)
    tenant_id = str(provider["value"]["source_identity"]["tenant_id"])
    topic = str(provider["topic"])
    original_topic_count = sum(1 for row in source_captures if row.get("topic") == topic)
    deadline = min(deadline_monotonic, time.monotonic() + 30)
    matched: list[dict[str, Any]] = []
    while True:
        if time.monotonic() >= deadline:
            raise TimeoutError(
                "T01 duplicate Kafka record was not observed before the route deadline"
            )
        records = consume_topic_records(COMPOSE, topic, timeout_ms=2000)
        matched = [
            row
            for row in records
            if row.get("value")
            and row["value"].get("source_identity", {}).get("tenant_id") == tenant_id
        ]
        if len(matched) > original_topic_count:
            break
        time.sleep(0.25)

    expanded = [row for row in source_captures if row.get("topic") != topic] + matched
    descriptor = json.loads((source_dir / "descriptor.json").read_text(encoding="utf-8"))
    for position in descriptor["offsets"]:
        values = [
            row["offset"]
            for row in expanded
            if row["topic"] == position["topic"] and row["partition"] == position["partition"]
        ]
        if values:
            position["start"] = min(values)
            position["end"] = max(values) + 1
    from tools.meterproof.p4_handshake import seal_descriptor

    descriptor = seal_descriptor(descriptor)
    validate_invocation_paths(
        allowed_root=invocation_root,
        paths={**effective_paths, "stream_input": target_dir},
        allow_existing_owned=True,
    )
    target_dir.mkdir(parents=True, exist_ok=False)
    shutil.copytree(source_dir / "sealed", target_dir / "sealed")
    for name in ("metadata.json", "topology.json", "identity-reconciliation.json"):
        source = source_dir / name
        if source.is_file():
            shutil.copy2(source, target_dir / name)
    (target_dir / "captures.json").write_text(
        json.dumps(expanded, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    (target_dir / "descriptor.json").write_text(
        json.dumps(descriptor, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    return {
        "directory": target_dir,
        "descriptor": descriptor,
        "duplicate_event_id": provider["value"]["payload"]["source_event_id"],
        "original_topic_records": original_topic_count,
        "observed_topic_records": len(matched),
        "capture_count": len(expanded),
    }


def prepare_t01_transport(
    *,
    case_dir: Path,
    attempt_dir: Path,
    invocation_root: Path,
    effective_paths: Mapping[str, str | Path],
    deadline_monotonic: float,
) -> tuple[Path, dict[str, Any] | None, Path | None]:
    """Create a new stream cut with one retained provider Kafka redelivery."""
    stream_dir = attempt_dir / "t01-stream-input"
    evidence_path = attempt_dir / "t01-transport-evidence.json"
    evidence = create_t01_duplicate_input(
        source_dir=case_dir,
        target_dir=stream_dir,
        invocation_root=invocation_root,
        effective_paths=effective_paths,
        deadline_monotonic=deadline_monotonic,
    )
    evidence["directory"] = str(evidence["directory"])
    if evidence_path.exists():
        raise FileExistsError(f"Refusing to overwrite T01 transport evidence {evidence_path}")
    evidence_path.write_text(
        json.dumps(evidence, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    return stream_dir, evidence, evidence_path


def _run_logged(
    command: list[str], *, cwd: Path, log_path: Path, timeout_seconds: int
) -> dict[str, Any]:
    if log_path.exists():
        raise FileExistsError(f"Refusing to overwrite command log {log_path}")
    try:
        result = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout_seconds,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        output = result.stdout + result.stderr
        log_path.write_text(output, encoding="utf-8")
        if result.returncode != 0:
            raise RuntimeError(f"Command exited {result.returncode}: {command[0]} {command[1:]}")
        return {"native_exit": result.returncode, "log_path": str(log_path)}
    except subprocess.TimeoutExpired as exc:
        out = (
            exc.stdout.decode(errors="replace")
            if isinstance(exc.stdout, bytes)
            else exc.stdout or ""
        )
        err = (
            exc.stderr.decode(errors="replace")
            if isinstance(exc.stderr, bytes)
            else exc.stderr or ""
        )
        if not log_path.exists():
            log_path.write_text(
                out + err + f"\nTIMEOUT after {timeout_seconds}s\n", encoding="utf-8"
            )
        raise TimeoutError(f"Command timed out after {timeout_seconds}s: {command[0]}") from exc


def _tree_digest(root: Path) -> tuple[str, int, int]:
    entries: list[tuple[str, str]] = []
    total_bytes = 0
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                total_bytes += len(chunk)
                digest.update(chunk)
        entries.append((path.relative_to(root).as_posix(), digest.hexdigest()))
    payload = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest(), len(entries), total_bytes


def seed_invocation_maven_cache(
    *, invocation_root: Path, source_cache: Path, destination: Path
) -> dict[str, Any]:
    """Copy the existing wave09 P7.1 Maven cache into a new invocation-owned path."""
    source = source_cache.expanduser().resolve()
    expected_root = Path(
        "D:/DATA_ENGINEER/METERPROOF/.meterproof/wave09/09a/p7.1/repro-work/m2"
    ).resolve()
    if (
        source != expected_root
        or source.name.casefold() == "m2"
        and ".meterproof/m2" in source.as_posix()
    ):
        raise ValueError(f"Maven cache source is not the authorized wave09 cache: {source}")
    validate_invocation_paths(
        allowed_root=invocation_root,
        paths={"METERPROOF_M2_DIR": destination},
        allow_existing_owned=False,
    )
    if not source.is_dir():
        raise FileNotFoundError(f"Offline Maven cache is missing: {source}")
    shutil.copytree(source, destination, copy_function=shutil.copy2)
    digest, files, size = _tree_digest(destination)
    if files == 0:
        raise ValueError("Offline Maven cache is empty")
    return {
        "source": str(source),
        "destination": str(destination.resolve()),
        "files": files,
        "bytes": size,
        "tree_sha256": digest,
        "offline_only": True,
    }


def seed_maven_cache_for_invocation(
    *, invocation_root: Path, m2_dir: Path, evidence_path: Path
) -> dict[str, Any]:
    """Seed or reuse only the invocation-owned copy of the existing wave09 Maven cache."""
    if m2_dir.exists():
        if not evidence_path.is_file():
            raise FileExistsError(
                f"Invocation Maven destination exists without its seed receipt: {m2_dir}"
            )
        receipt = json.loads(evidence_path.read_text(encoding="utf-8"))
        if Path(receipt.get("destination", "")).resolve() != m2_dir.resolve():
            raise ValueError("Invocation Maven cache seed receipt points to another destination")
        validate_invocation_paths(
            allowed_root=invocation_root,
            paths={"METERPROOF_M2_DIR": m2_dir},
            allow_existing_owned=True,
        )
        return receipt
    receipt = seed_invocation_maven_cache(
        invocation_root=invocation_root,
        source_cache=Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave09/09a/p7.1/repro-work/m2"),
        destination=m2_dir,
    )
    if evidence_path.exists():
        raise FileExistsError(f"Refusing to overwrite Maven cache seed receipt {evidence_path}")
    evidence_path.write_text(
        json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    return receipt


def build_java_mutant_jar(
    *,
    materialization: dict[str, Any],
    invocation_root: Path,
    build_dir: Path,
    m2_dir: Path,
    log_dir: Path,
    compose_file: Path,
    maven_image: str,
    effective_paths: Mapping[str, str | Path],
    deadline_monotonic: float,
    connector_name: str | None = None,
    connector_url: str | None = None,
    cdc_password: str | None = None,
) -> dict[str, Any]:
    """Build one selected Java mutant offline while only project stream services are stopped.

    When ``connector_name`` is given, the Debezium connector is verified (and
    restarted if ``FAILED``) after the ``cdc`` services resume, because the
    resume healthcheck does not prove connector/task state. ``cdc_password``
    is forwarded so a rotated CDC role password can be re-synced into the
    connector config before the task reconnects.
    """
    source_root = Path(str(materialization["source_root"])).resolve()
    stop_log = log_dir / "heavy-services-stop.log"
    build_log = log_dir / "maven-build.log"
    resume_log = log_dir / "cdc-services-resume.log"
    validate_invocation_paths(
        allowed_root=invocation_root,
        paths={
            **effective_paths,
            "mutant_source": source_root,
            "mutant_build": build_dir,
            "METERPROOF_M2_DIR": m2_dir,
            "stop_log": stop_log,
            "build_log": build_log,
            "resume_log": resume_log,
        },
        allow_existing_owned=True,
    )
    if time.monotonic() >= deadline_monotonic:
        raise TimeoutError("H18 group deadline reached before Java mutant build")
    if not m2_dir.is_dir():
        raise FileNotFoundError(f"Invocation Maven cache has not been seeded: {m2_dir}")
    build_dir.mkdir(parents=True, exist_ok=False)
    validate_invocation_paths(
        allowed_root=invocation_root,
        paths={
            **effective_paths,
            "mutant_source": source_root,
            "mutant_build": build_dir,
            "METERPROOF_M2_DIR": m2_dir,
            "stop_log": stop_log,
            "build_log": build_log,
            "resume_log": resume_log,
        },
        allow_existing_owned=True,
    )
    project_root = compose_file.resolve().parents[2]
    stop_command = build_project_services_command(compose_file=compose_file, action="stop")
    build_command = build_java_maven_command(
        source_root=source_root,
        build_dir=build_dir,
        m2_dir=m2_dir,
        image=maven_image,
    )
    resume_result: dict[str, Any] | None = None
    stop_wall_seconds = 0.0
    build_wall_seconds = 0.0
    resume_wall_seconds = 0.0
    try:
        command_started = time.monotonic()
        stop_result = _run_logged(
            stop_command, cwd=project_root, log_path=stop_log, timeout_seconds=180
        )
        stop_wall_seconds = round(time.monotonic() - command_started, 3)
        command_started = time.monotonic()
        build_result = _run_logged(
            build_command, cwd=invocation_root, log_path=build_log, timeout_seconds=600
        )
        build_wall_seconds = round(time.monotonic() - command_started, 3)
    finally:
        resume_command = build_project_services_command(compose_file=compose_file, action="resume")
        command_started = time.monotonic()
        resume_result = _run_logged(
            resume_command, cwd=project_root, log_path=resume_log, timeout_seconds=240
        )
        resume_wall_seconds = round(time.monotonic() - command_started, 3)
        if connector_name is not None:
            ensure_connector_running(
                connector_name=connector_name,
                connector_url=connector_url,
                cdc_password=cdc_password,
            )
    jar_path = build_dir / "meterproof-flink-candidate-0.1.0.jar"
    if not jar_path.is_file():
        raise FileNotFoundError(f"Offline Maven build did not produce {jar_path}")
    return build_maven_image_provenance(
        jar_path=jar_path,
        jar_sha256=hashlib.sha256(jar_path.read_bytes()).hexdigest(),
        image=maven_image,
        build_command=build_command,
        native_exit=build_result["native_exit"],
        stop_native_exit=stop_result["native_exit"],
        resume_native_exit=resume_result["native_exit"] if resume_result else None,
        stop_wall_seconds=stop_wall_seconds,
        build_wall_seconds=build_wall_seconds,
        resume_wall_seconds=resume_wall_seconds,
        stop_log=stop_log,
        build_log=build_log,
        resume_log=resume_log,
        m2_dir=m2_dir.resolve(),
        network_disabled=True,
        package_downloads_disabled=True,
    )
