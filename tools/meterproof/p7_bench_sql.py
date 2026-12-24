"""H3 SQL benchmark adapter executing `dbt build` in disposable isolated schemas.

Persists command, exit code, target/manifest.json, target/run_results.json,
dbt-build.log, and available candidate rows before cleanup, including when
`dbt build` fails. Never edits frozen adapters.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb

from core.replay.isolated import load_verified_snapshot
from tools.meterproof.export_candidate import export_candidate
from tools.meterproof.p5_mutation_adapter import load_mutation_snapshot
from tools.meterproof.p5_mutation_support import tree_digest


def _matches_catalog_digest(raw_bytes: bytes, expected_sha256: str) -> bool:
    lf_bytes = raw_bytes.replace(b"\r\n", b"\n")
    crlf_bytes = lf_bytes.replace(b"\n", b"\r\n")
    import hashlib

    return expected_sha256 in {
        hashlib.sha256(raw_bytes).hexdigest(),
        hashlib.sha256(lf_bytes).hexdigest(),
        hashlib.sha256(crlf_bytes).hexdigest(),
    }


def bind_mutant_identity(materialization: dict[str, Any], identity: dict[str, Any]) -> None:
    """Bind resolved provenance without changing either materialized patch identity."""
    fields = (
        "catalogue_path",
        "catalogue_sha256",
        "entry_sha256",
        "parent_file_sha256",
        "patch_path",
        "patch_sha256",
        "patch_lf_sha256",
    )
    for name in fields:
        if name in materialization and materialization[name] != identity[name]:
            raise ValueError(f"materialized mutant identity differs: {name}")
    materialization.update({name: identity[name] for name in fields})


def materialize_p7_mutant(*, repository: Path, trial: Path, spec: dict[str, Any]) -> dict[str, Any]:
    """External mutant materializer accepting LF or CRLF catalog digests without editing frozen catalogs."""
    import hashlib

    if trial.exists() or trial.resolve().is_relative_to(repository.resolve()):
        raise ValueError("a fresh external trial directory is required")
    target = repository / spec["target"]
    if not target.resolve().is_relative_to(repository.resolve()):
        raise ValueError("mutation target escapes repository")
    if not _matches_catalog_digest(target.read_bytes(), str(spec["parent_file_sha256"])):
        raise ValueError("mutation parent source differs")
    patch = repository / "tests/mutation" / (str(spec["name"]) + ".patch")
    patch_bytes = patch.read_bytes()
    if not _matches_catalog_digest(patch_bytes, str(spec["patch_sha256"])):
        raise ValueError("mutation patch integrity differs")

    source = trial / "source"
    source.mkdir(parents=True)
    folders = {
        "sql": ["pipelines/dbt"],
        "java": ["pipelines/flink_java", "contracts/jsonschema"],
        "oracle": ["independent_oracle"],
        "comparator": ["core"],
    }[str(spec["kind"])]
    for folder in folders:
        shutil.copytree(
            repository / folder,
            source / folder,
            ignore=shutil.ignore_patterns("target", "logs", "__pycache__", ".user.yml"),
        )
    for arguments in (
        [
            "git",
            "-c",
            "core.longpaths=true",
            "apply",
            "--ignore-space-change",
            "--ignore-whitespace",
            "--check",
            str(patch),
        ],
        [
            "git",
            "-c",
            "core.longpaths=true",
            "apply",
            "--ignore-space-change",
            "--ignore-whitespace",
            str(patch),
        ],
    ):
        process = subprocess.run(
            arguments,
            cwd=source,
            capture_output=True,
            text=True,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if process.returncode:
            raise ValueError("patch cannot be materialized: " + process.stderr)
    result = {
        "name": spec["name"],
        "source_root": str(source),
        "patch_sha256": spec["patch_sha256"],
        "patch_lf_sha256": hashlib.sha256(patch_bytes).hexdigest(),
        "executed_tree_sha256": tree_digest(source),
        "executed_file_sha256": hashlib.sha256((source / spec["target"]).read_bytes()).hexdigest(),
    }
    (trial / "materialization.json").write_text(
        json.dumps(result, sort_keys=True, indent=2), encoding="utf-8"
    )
    return result


def _materialize_isolated_inputs(
    admin: Any,
    *,
    payload: dict[str, Any],
    input_schema: str,
    output_schema: str,
    role: str,
    password: str,
) -> None:
    with admin.transaction():
        admin.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT"
            ).format(sql.Identifier(role), sql.Literal(password))
        )
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(input_schema)))
        admin.execute(
            sql.SQL("CREATE SCHEMA {} AUTHORIZATION {}").format(
                sql.Identifier(output_schema), sql.Identifier(role)
            )
        )
        for table, rows in payload["tables"].items():
            admin.execute(
                sql.SQL(
                    "CREATE TABLE {}.{} (LIKE meterproof.{} INCLUDING DEFAULTS INCLUDING CONSTRAINTS)"
                ).format(
                    sql.Identifier(input_schema),
                    sql.Identifier(table),
                    sql.Identifier(table),
                )
            )
            if rows:
                admin.execute(
                    sql.SQL(
                        "INSERT INTO {}.{} SELECT * FROM jsonb_populate_recordset(NULL::{}.{},%s)"
                    ).format(
                        sql.Identifier(input_schema),
                        sql.Identifier(table),
                        sql.Identifier(input_schema),
                        sql.Identifier(table),
                    ),
                    (Jsonb(rows),),
                )
        admin.execute(
            sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(
                sql.Identifier(input_schema), sql.Identifier(role)
            )
        )
        admin.execute(
            sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}").format(
                sql.Identifier(input_schema), sql.Identifier(role)
            )
        )


def replay_sql_with_dbt_build(
    bundle: Path,
    dbt_project_root: Path,
    database_url: str,
    artifact_root: Path,
    *,
    source_root: Path,
    run_id: str | None = None,
    allow_mutation_tree: bool = False,
) -> dict[str, Any]:
    """Execute `dbt build` on sealed input and persist full B0/candidate artifacts (H3)."""
    if allow_mutation_tree:
        if os.environ.get("METERPROOF_MUTATION_SMOKE") != "1":
            raise RuntimeError("Mutation build requires METERPROOF_MUTATION_SMOKE=1")
        payload = load_mutation_snapshot(bundle, dbt_project_root)
    else:
        payload = load_verified_snapshot(bundle, source_root)

    manifest = payload["source_manifest"]
    bundle_digest = payload["verified_bundle_digest"]
    execution = f"b0_{bundle_digest[:12]}_{uuid4().hex[:16]}"
    input_schema, output_schema, role = f"{execution}_in", f"{execution}_out", execution
    run_dir = artifact_root / execution
    run_dir.mkdir(parents=True, exist_ok=False)
    password = secrets.token_urlsafe(32)
    dsn = database_url.replace("postgresql+psycopg://", "postgresql://")
    created = False

    try:
        with psycopg.connect(dsn, autocommit=True) as admin:
            if run_id is not None:
                binding = admin.execute(
                    "SELECT 1 FROM meterproof.replay_runs r JOIN meterproof.publication_executions e "
                    "USING(tenant_id,run_id) WHERE r.tenant_id=%s AND r.run_id=%s "
                    "AND r.manifest_sha256=%s AND r.state='RUNNING' AND e.captured_at<=r.started_at",
                    (manifest["tenant_id"], run_id, manifest["manifest_sha256"]),
                ).fetchone()
                if binding is None:
                    raise RuntimeError("publication fence must precede replay computation")
            server_version = admin.execute("SHOW server_version").fetchone()
            if server_version is None or server_version[0] != payload["environment"]["postgres"]:
                raise RuntimeError("PostgreSQL version mismatch")
            _materialize_isolated_inputs(
                admin,
                payload=payload,
                input_schema=input_schema,
                output_schema=output_schema,
                role=role,
                password=password,
            )
            created = True

        params: dict[str, Any] = dict(conninfo_to_dict(dsn))
        params.update(user=role, password=password)
        with psycopg.connect(**params) as limited:
            try:
                limited.execute("SELECT * FROM meterproof.source_receipts LIMIT 1")
            except psycopg.errors.InsufficientPrivilege:
                denied = True
            else:
                raise RuntimeError("replay role can read live tables")
        (run_dir / "role-denial.log").write_text(
            "live table read denied SQLSTATE42501\n", encoding="utf-8"
        )

        variables = dict(payload["dbt_vars"], meterproof_source_schema=input_schema)
        if manifest.get("sql_model_vars", {}).get("mp004_wrong_bill_per_attempt") is True:
            variables["mp004_wrong_bill_per_attempt"] = True

        profile = {
            "meterproof": {
                "target": "isolated",
                "outputs": {
                    "isolated": {
                        "type": "postgres",
                        "host": params.get("host", "127.0.0.1"),
                        "port": int(params.get("port", 5432)),
                        "user": role,
                        "password": password,
                        "dbname": params["dbname"],
                        "schema": output_schema,
                        "threads": 1,
                    }
                },
            }
        }
        profile_dir = run_dir / "profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        profile_path = profile_dir / "profiles.yml"
        profile_path.write_text(json.dumps(profile), encoding="utf-8")

        effective_dbt_root = source_root if allow_mutation_tree else dbt_project_root
        dbt_cmd = [
            sys.executable,
            "-m",
            "dbt.cli.main",
            "build",
            "--project-dir",
            str(effective_dbt_root / "pipelines/dbt"),
            "--profiles-dir",
            str(profile_dir),
            "--vars",
            json.dumps(variables),
            "--no-partial-parse",
        ]
        env = {
            **os.environ,
            "DBT_TARGET_PATH": str(run_dir / "target"),
            "DBT_LOG_PATH": str(run_dir / "logs"),
            "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
        }
        try:
            proc = subprocess.run(
                dbt_cmd,
                cwd=dbt_project_root,
                env=env,
                capture_output=True,
                text=True,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        finally:
            profile_path.unlink(missing_ok=True)

        (run_dir / "dbt-build.log").write_text(proc.stdout + proc.stderr, encoding="utf-8")
        persisted_target = run_dir / "b0-persisted"
        persisted_target.mkdir(parents=True, exist_ok=True)
        for fname in ("manifest.json", "run_results.json"):
            src = run_dir / "target" / fname
            if src.is_file():
                shutil.copy2(src, persisted_target / fname)

        candidate: dict[str, Any] | None = None
        export_error: str | None = None
        manifest_json_path = run_dir / "target" / "manifest.json"
        if manifest_json_path.is_file():
            try:
                with psycopg.connect(**params) as limited:
                    candidate = export_candidate(
                        limited,
                        manifest=manifest,
                        dbt_manifest_path=manifest_json_path,
                    )
                candidate.update(
                    run_id=run_id,
                    execution_id=execution,
                    manifest_run_label=manifest["run_id"],
                    price_policy_version=manifest["price_policy_version"],
                    bundle_digest=bundle_digest,
                    live_read_denied=denied,
                    artifact_dir=str(run_dir),
                )
                (run_dir / "candidate.json").write_text(
                    json.dumps(candidate, sort_keys=True, indent=2), encoding="utf-8"
                )
            except Exception as exc:  # noqa: BLE001 - preserve failed build artifacts per H3
                export_error = f"{type(exc).__name__}: {exc}"

        meta = {
            "schema": "meterproof.p7.b0_sql_execution.v1",
            "execution_id": execution,
            "run_id": run_id,
            "manifest_run_label": manifest["run_id"],
            "manifest_sha256": manifest["manifest_sha256"],
            "price_policy_version": manifest["price_policy_version"],
            "bundle_digest": bundle_digest,
            "dbt_which": "build",
            "dbt_command": dbt_cmd,
            "dbt_exit_code": proc.returncode,
            "dbt_build_log": str(run_dir / "dbt-build.log"),
            "manifest_path": str(persisted_target / "manifest.json")
            if (persisted_target / "manifest.json").is_file()
            else None,
            "run_results_path": str(persisted_target / "run_results.json")
            if (persisted_target / "run_results.json").is_file()
            else None,
            "candidate_exported": candidate is not None,
            "candidate_path": str(run_dir / "candidate.json") if candidate is not None else None,
            "meta_path": str(run_dir / "b0-meta.json"),
            "export_error": export_error,
            "allow_mutation_tree": allow_mutation_tree,
        }
        (run_dir / "b0-meta.json").write_text(
            json.dumps(meta, sort_keys=True, indent=2), encoding="utf-8"
        )
        return {"meta": meta, "candidate": candidate, "run_dir": str(run_dir)}
    finally:
        if created:
            with psycopg.connect(dsn, autocommit=True) as admin:
                for name in (input_schema, output_schema):
                    admin.execute(
                        sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(name))
                    )
                admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))
