"""Common B0/Flink/Core execution path for all registered P7.2 route compositions."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def run_route_attempt(
    *,
    case_spec: dict[str, Any],
    attempt_dir: Path,
    repo_root: Path,
    env_cfg: dict[str, Any],
    healthy_jar: Path,
    source_binding: dict[str, Any],
    protocol_hashes_matched: bool,
    jar_build_provenance: dict[str, Any],
    deadline_monotonic: float,
    build_setup_conformance: Callable[..., dict[str, Any]],
    sha256_file: Callable[[Path], str],
    bind_sql_execution_identity: Callable[..., str],
) -> dict[str, Any]:
    """Run one composed case from frozen source setup through measured Core evidence."""
    from tools.meterproof.p7_bench_routes import (
        JAVA_FAMILIES,
        current_environment_write_paths,
        resolve_case_route,
        validate_invocation_paths,
    )

    case_started = time.perf_counter()
    case_id = str(case_spec["case_id"])
    route = resolve_case_route(case_spec)
    if route is None:
        raise ValueError(f"No route composition is registered for {case_id}")
    invocation_root = Path(str(env_cfg["invocation_root"])).resolve()
    effective_paths = current_environment_write_paths()
    validate_invocation_paths(
        allowed_root=invocation_root,
        paths={**effective_paths, "case_attempt": attempt_dir},
        allow_existing_owned=True,
    )

    import psycopg

    from core.publication.publisher import (
        PublicationDenied,
        StalePublication,
        begin_execution,
        publish,
    )
    from tools.meterproof.p4_handshake import seal_descriptor
    from tools.meterproof.p4_t04_verify import verify as verify_t04
    from tools.meterproof.p5_execute import run_one
    from tools.meterproof.p5_mp004_support import COMPOSE
    from tools.meterproof.p5_prepare import write
    from tools.meterproof.p5_verify import verify_execution
    from tools.meterproof.p7_bench_route_setup import prepare_case_source
    from tools.meterproof.p7_bench_route_stream import (
        build_java_mutant_jar,
        create_stream_input,
        ensure_connector_running,
        prepare_t01_transport,
        seed_maven_cache_for_invocation,
    )
    from tools.meterproof.p7_bench_routes import resolve_mutant_identity
    from tools.meterproof.p7_bench_sql import (
        bind_mutant_identity,
        materialize_p7_mutant,
        replay_sql_with_dbt_build,
    )
    from tools.meterproof.p7_reproduce import MAVEN_IMAGE

    def check_deadline(step: str) -> None:
        if time.monotonic() >= deadline_monotonic:
            raise TimeoutError(f"H18 60-minute group deadline reached before {case_id} {step}")

    def validate_current_paths(**extra: str | Path) -> None:
        validate_invocation_paths(
            allowed_root=invocation_root,
            paths={**current_environment_write_paths(), **extra},
            allow_existing_owned=True,
        )

    check_deadline("route setup")

    materialization: dict[str, Any] | None = None
    mutant_identity: dict[str, Any] | None = None
    active_source_root = repo_root
    allow_mutation_tree = False
    if route.get("mutant_name"):
        os.environ["METERPROOF_MUTATION_SMOKE"] = "1"
        mutant_identity = resolve_mutant_identity(case_spec, repo_root=repo_root)
        trial_dir = attempt_dir / "mutant-trial"
        validate_invocation_paths(
            allowed_root=invocation_root,
            paths=effective_paths,
            allow_existing_owned=True,
        )
        validate_invocation_paths(
            allowed_root=invocation_root,
            paths={"mutant_trial": trial_dir},
            allow_existing_owned=False,
        )
        materialization = materialize_p7_mutant(
            repository=repo_root,
            trial=trial_dir,
            spec=mutant_identity["entry"],
        )
        bind_mutant_identity(materialization, mutant_identity)
        validate_invocation_paths(
            allowed_root=invocation_root,
            paths={
                **current_environment_write_paths(),
                "mutant_source": Path(materialization["source_root"]),
                "case_attempt": attempt_dir,
            },
            allow_existing_owned=True,
        )
        if mutant_identity["kind"] == "sql":
            active_source_root = Path(materialization["source_root"])
            allow_mutation_tree = True

    prepared = prepare_case_source(
        case_spec=case_spec,
        route=route,
        attempt_dir=attempt_dir,
        invocation_root=invocation_root,
        repo_root=repo_root,
        artifacts_root=Path(env_cfg["artifacts_dir"]),
        dsn=str(env_cfg["dsn"]),
        connector=str(env_cfg["connector"]),
        slot=str(env_cfg["slot"]),
        healthy_jar=healthy_jar,
        effective_paths=effective_paths,
        deadline_monotonic=deadline_monotonic,
    )
    case_dir = Path(prepared["case_dir"])
    scope = str(prepared["scope"])
    tenant_id = str(prepared["tenant_id"])
    manifest = dict(prepared["manifest"])
    period = dict(prepared["period"])
    policy_ver = str(prepared["policy_ver"])
    sealed_bundle_digest = str(prepared["bundle_digest"])
    dsn = str(env_cfg["dsn"])
    wave_root = Path(env_cfg["artifacts_dir"])
    connector = str(env_cfg["connector"])
    slot = str(env_cfg["slot"])
    stream_dir = Path(prepared["stream_dir"])
    stream_order = str(prepared.get("stream_order") or "")
    stream_transport: dict[str, Any] | None = None
    t04_watermarks: dict[str, Any] | None = None
    t04_watermark_path: Path | None = None
    maven_provenance: dict[str, Any] | None = None
    java_jar_path: Path | None = None
    t01_transport_path: Path | None = None

    if route["family"] == "p44_t01":
        stream_dir, stream_transport, t01_transport_path = prepare_t01_transport(
            case_dir=case_dir,
            attempt_dir=attempt_dir,
            invocation_root=invocation_root,
            effective_paths=effective_paths,
            deadline_monotonic=deadline_monotonic,
        )

    validate_invocation_paths(
        allowed_root=invocation_root,
        paths={
            **effective_paths,
            "case_source": case_dir,
            "stream_input": stream_dir,
            "case_attempt": attempt_dir,
        },
        allow_existing_owned=True,
    )
    check_deadline("publication fence")
    validate_current_paths(
        case_attempt=attempt_dir,
        case_source=case_dir,
        sql_replay=case_dir / "sql-replay",
        stream_input=stream_dir,
    )
    with psycopg.connect(dsn) as db:
        publication_run_id = begin_execution(db, manifest, scope)
        db.commit()

    check_deadline("case-bound dbt build")
    sql_result = replay_sql_with_dbt_build(
        case_dir / "sealed",
        repo_root,
        dsn,
        case_dir / "sql-replay",
        source_root=active_source_root,
        run_id=publication_run_id,
        allow_mutation_tree=allow_mutation_tree,
    )
    batch = sql_result["candidate"]
    if batch is None:
        raise RuntimeError(f"B0 did not export a candidate: {sql_result['meta']}")
    sql_meta = sql_result["meta"]
    sql_run_dir = Path(sql_meta["dbt_build_log"]).parent
    validate_current_paths(
        case_source=case_dir,
        dbt_build=sql_run_dir,
        dbt_target=sql_run_dir / "target",
        dbt_logs=sql_run_dir / "logs",
        flink_artifact_root=wave_root,
        stream_input=stream_dir,
    )
    sql_execution_id = bind_sql_execution_identity(
        meta=sql_meta,
        candidate=batch,
        publication_run_id=publication_run_id,
        manifest_run_label=str(manifest["run_id"]),
        manifest_sha256=str(manifest["manifest_sha256"]),
        price_policy_version=policy_ver,
        sealed_bundle_digest=sealed_bundle_digest,
    )
    write(case_dir / "batch.json", batch)

    if route["family"] in JAVA_FAMILIES:
        check_deadline("offline Java mutant build")
        m2_dir = Path(os.environ["METERPROOF_M2_DIR"]).expanduser().resolve()
        maven_receipt_path = invocation_root / "maven-cache-seed.json"
        maven_cache = seed_maven_cache_for_invocation(
            invocation_root=invocation_root,
            m2_dir=m2_dir,
            evidence_path=maven_receipt_path,
        )
        assert materialization is not None
        try:
            maven_provenance = build_java_mutant_jar(
                materialization=materialization,
                invocation_root=invocation_root,
                build_dir=attempt_dir / "mutant-trial" / "build",
                m2_dir=m2_dir,
                log_dir=attempt_dir / "mutant-trial",
                compose_file=repo_root / COMPOSE,
                maven_image=MAVEN_IMAGE,
                effective_paths=current_environment_write_paths(),
                deadline_monotonic=deadline_monotonic,
            )
        finally:
            # D-20: the Maven window stops kafka+connect together; the cdc
            # resume healthcheck does not prove the Debezium task is RUNNING.
            # D-21: frozen p5_execute.py rotates the CDC role password each
            # case, so after a Connect restart re-sync the current password.
            ensure_connector_running(
                connector_name=connector,
                cdc_password=os.environ.get("METERPROOF_CDC_PG_PASSWORD"),
            )
        assert maven_provenance is not None
        maven_provenance["cache_seed_receipt"] = str(maven_receipt_path)
        maven_provenance["cache_tree_sha256_at_seed"] = maven_cache["tree_sha256"]
        java_jar_path = Path(maven_provenance["jar_path"])
        stream_dir = attempt_dir / "java-stream-input"
        create_stream_input(
            source_dir=case_dir,
            target_dir=stream_dir,
            invocation_root=invocation_root,
            effective_paths=current_environment_write_paths(),
            jar_sha256=str(maven_provenance["jar_sha256"]),
            flink_code_sha=str(source_binding["source_git_sha"]),
        )

    active_jar = java_jar_path or healthy_jar
    check_deadline("real Flink execution")
    anticipated_checkpoints = wave_root / "flink-checkpoints"
    validate_current_paths(
        case_source=case_dir,
        stream_input=stream_dir,
        flink_artifact_root=wave_root,
        flink_checkpoints=anticipated_checkpoints,
    )
    flink_execution = run_one(
        stream_dir,
        batch=batch,
        order=stream_order,
        jar_path=active_jar,
        artifact_root=wave_root,
        dsn=dsn,
        connector_name=connector,
        slot_name=slot,
    )
    validate_current_paths(
        case_source=case_dir,
        stream_input=stream_dir,
        flink_artifact_root=wave_root,
        flink_execution=stream_dir / str(flink_execution["execution_id"]),
    )

    if route["family"] == "p7_not_comparable":
        mismatch_dir = attempt_dir / "verification-noncomparable"
        if mismatch_dir.exists():
            raise FileExistsError(f"Refusing to reuse verification directory {mismatch_dir}")
        mismatch_dir.mkdir(parents=True, exist_ok=False)
        import shutil

        shutil.copytree(case_dir / "sealed", mismatch_dir / "sealed")
        shutil.copy2(case_dir / "metadata.json", mismatch_dir / "metadata.json")
        descriptor = json.loads((stream_dir / "descriptor.json").read_text(encoding="utf-8"))
        descriptor["postgres_lsn"] = "0/DEADBEEF"
        write(mismatch_dir / "descriptor.json", seal_descriptor(descriptor))
        verify_dir = mismatch_dir
    else:
        verify_dir = stream_dir

    if route["family"] == "p44_t04":
        event_time_dir = (
            wave_root
            / "flink-checkpoints"
            / "candidate-evidence"
            / str(flink_execution["execution_id"])
            / "event-time"
        )
        t04_watermarks = verify_t04(event_time_dir)
        if (
            not t04_watermarks["within_five_second_frontier"]
            or not t04_watermarks["beyond_observed_watermark"]
        ):
            raise RuntimeError("T04 app-first route lacks finite-watermark evidence")
        t04_watermark_path = attempt_dir / "t04-watermark-evidence.json"
        if t04_watermark_path.exists():
            raise FileExistsError(f"Refusing to overwrite T04 evidence {t04_watermark_path}")
        t04_watermark_path.write_text(
            json.dumps(t04_watermarks, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
        )

    check_deadline("Core verification")
    with psycopg.connect(dsn) as db:
        decision = verify_execution(
            directory=verify_dir,
            run=stream_dir / str(flink_execution["execution_id"]),
            jar=active_jar,
            connection=db,
            candidate=batch,
            run_id=publication_run_id,
            scope=scope,
            mutation_parent_root=repo_root if materialization else None,
        )
        db.commit()
    write(case_dir / "decision.json", decision)
    from tools.meterproof.p7_bench_route_evidence import check_expected_facts

    check_expected_facts(
        case_id=case_id,
        scope=scope,
        expected=prepared.get("expected_facts"),
        decision=decision,
    )

    publication_attempt_path = stream_dir / "publication-attempt.json"
    validate_current_paths(
        case_source=case_dir,
        stream_input=stream_dir,
        publication_attempt=publication_attempt_path,
    )
    if publication_attempt_path.exists():
        raise FileExistsError(
            f"Refusing to overwrite publication attempt {publication_attempt_path}"
        )
    publication_started = datetime.now(UTC).isoformat()
    attempt_binding = {
        "tenant_id": tenant_id,
        "manifest_run_label": str(manifest["run_id"]),
        "run_id": publication_run_id,
        "scope": scope,
        "billing_period_id": str(period["billing_period_id"]),
        "origin": "SYNTHETIC",
        "manifest_sha256": str(manifest["manifest_sha256"]),
        "price_policy_version": policy_ver,
        "sealed_bundle_digest": sealed_bundle_digest,
        "sql_execution_id": sql_execution_id,
        "stream_execution_id": str(flink_execution["execution_id"]),
    }

    def write_publication_attempt(
        outcome: str, error: str | None = None, exception_type: str | None = None
    ) -> None:
        payload: dict[str, Any] = {
            "schema": "meterproof.p7.publication_attempt.v1",
            **attempt_binding,
            "call": "core.publication.publisher.publish",
            "call_started_at": publication_started,
            "call_completed_at": datetime.now(UTC).isoformat(),
            "result": outcome,
            "outcome": outcome,
            "recorded_at": datetime.now(UTC).isoformat(),
        }
        if error is not None:
            payload["exception"] = {"message": error, "type": exception_type or "Exception"}
        publication_attempt_path.write_text(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
        )

    check_deadline("publication attempt")
    try:
        with psycopg.connect(dsn) as db:
            publish(db, tenant_id=tenant_id, run_id=publication_run_id, scope=scope)
            db.commit()
            publication_outcome = "PUBLISHED"
            write_publication_attempt(publication_outcome)
    except StalePublication as exc:
        publication_outcome = "STALE"
        write_publication_attempt(publication_outcome, str(exc), type(exc).__name__)
    except PublicationDenied as exc:
        publication_outcome = "DENIED"
        write_publication_attempt(publication_outcome, str(exc), type(exc).__name__)
    except Exception as exc:
        publication_outcome = "EXCEPTION"
        write_publication_attempt(publication_outcome, str(exc), type(exc).__name__)
        raise

    validate_current_paths(
        case_attempt=attempt_dir,
        case_source=case_dir,
        stream_input=stream_dir,
        publication_attempt=publication_attempt_path,
    )
    from tools.meterproof.p7_bench_route_evidence import collect_route_evidence

    return collect_route_evidence(
        {
            "case_spec": case_spec,
            "attempt_dir": attempt_dir,
            "invocation_root": invocation_root,
            "case_started": case_started,
            "case_id": case_id,
            "route": route,
            "prepared": prepared,
            "manifest": manifest,
            "materialization": materialization,
            "mutant_identity": mutant_identity,
            "stream_order": stream_order,
            "stream_transport": stream_transport,
            "t04_watermarks": t04_watermarks,
            "t04_watermark_path": t04_watermark_path,
            "t01_transport_path": t01_transport_path,
            "maven_provenance": maven_provenance,
            "java_jar_path": java_jar_path,
            "source_binding": source_binding,
            "protocol_hashes_matched": protocol_hashes_matched,
            "healthy_jar": healthy_jar,
            "active_jar": active_jar,
            "jar_build_provenance": jar_build_provenance,
            "case_dir": case_dir,
            "stream_dir": stream_dir,
            "verify_dir": verify_dir,
            "publication_run_id": publication_run_id,
            "tenant_id": tenant_id,
            "scope": scope,
            "period": period,
            "policy_ver": policy_ver,
            "sealed_bundle_digest": sealed_bundle_digest,
            "dsn": dsn,
            "flink_execution": flink_execution,
            "decision": decision,
            "publication_outcome": publication_outcome,
            "publication_attempt_path": publication_attempt_path,
            "sql_meta": sql_meta,
            "sql_execution_id": sql_execution_id,
            "batch": batch,
            "deadline_monotonic": deadline_monotonic,
            "build_setup_conformance": build_setup_conformance,
            "sha256_file": sha256_file,
        }
    )
