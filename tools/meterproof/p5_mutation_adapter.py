"""Env-gated P5 mutation adapter: intact sealed input, external dbt source, isolated role.

This is test-only materialization, not a relaxation of frozen load_verified_snapshot.
The original source SHA is retained; executed patch/tree identities are recorded separately.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import secrets
import subprocess
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

import jsonschema  # type: ignore[import-untyped]
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb

from core.replay.sealed_bundle import BundleError, verify_bundle
from services.ingestion_api.contracts import canonical_payload_sha256
from tools.meterproof.export_candidate import export_candidate
from tools.meterproof.freeze_manifest import dbt_vars_for_manifest, verify_manifest_sha256


class ReplayError(BundleError):
    """Integrity or isolated replay failed before candidate admission."""


def load_mutation_snapshot(bundle: Path, root: Path) -> dict[str, Any]:
    verified = verify_bundle(bundle)
    payload = json.loads(verified["snapshot.json"])
    schema = json.loads(
        (root / "contracts/jsonschema/sealed_manifest_bundle.v1.schema.json").read_bytes()
    )
    try:
        jsonschema.Draft202012Validator(schema).validate(payload)
        manifest = payload["source_manifest"]
        verify_manifest_sha256(manifest)
        dirty = subprocess.check_output(
            [
                "git",
                "status",
                "--porcelain",
                "--untracked-files=all",
                "--ignored=matching",
                "--",
                "pipelines/dbt/models",
                "pipelines/dbt/macros",
                "pipelines/dbt/tests",
                "pipelines/dbt/seeds",
                "pipelines/dbt/snapshots",
                "pipelines/dbt/analyses",
                "pipelines/dbt/dbt_project.yml",
                "pipelines/dbt/packages.yml",
                "pipelines/dbt/selectors.yml",
                "pipelines/dbt/package-lock.yml",
                "uv.lock",
            ],
            cwd=root,
            text=True,
        ).strip()
        parent = manifest["sql_git_sha"]
        subprocess.run(
            ["git", "cat-file", "-e", parent + "^{commit}"],
            cwd=root,
            check=True,
            capture_output=True,
        )
        source_diff = subprocess.check_output(
            ["git", "diff", parent, "--", "pipelines/dbt", "uv.lock"], cwd=root, text=True
        )
        if source_diff or dirty:
            raise ReplayError("parent SQL source or lock differs; mutation adapter refuses")
        if (
            payload["environment"]["lock_sha256"]
            != hashlib.sha256((root / "uv.lock").read_bytes()).hexdigest()
        ):
            raise ReplayError("lock version mismatch")
        if payload["dbt_vars"] != dbt_vars_for_manifest(manifest):
            raise ReplayError("sealed dbt variables mismatch")
        for key, actual in (
            ("python", platform.python_version()),
            ("dbt", importlib.metadata.version("dbt-core")),
        ):
            if payload["environment"][key] != actual:
                raise ReplayError("runtime version mismatch")
        expected = manifest["payload_sha256_by_receipt_id"]
        receipts = payload["tables"]["source_receipts"]
        if {r["source_receipt_id"]: r["payload_sha256"] for r in receipts} != expected:
            raise ReplayError("snapshot receipt membership differs")
        events = payload["tables"]["outbox_events"]
        if {
            r["payload"]["source_receipt_id"]: canonical_payload_sha256(r["payload"])
            for r in events
        } != expected:
            raise ReplayError("snapshot payload membership differs")
        payload["verified_bundle_digest"] = json.loads(verified["bundle.json"])["bundle_digest"]
        return payload
    except ReplayError:
        raise
    except (KeyError, ValueError, jsonschema.ValidationError) as exc:
        raise ReplayError("invalid sealed snapshot") from exc


def replay_mutation_bundle(
    bundle: Path,
    root: Path,
    database_url: str,
    artifact_root: Path,
    *,
    source_root: Path,
    run_id: str | None = None,
) -> dict[str, Any]:
    if os.environ.get("METERPROOF_MUTATION_SMOKE") != "1":
        raise ReplayError("test-only mutation adapter requires METERPROOF_MUTATION_SMOKE=1")
    payload = load_mutation_snapshot(bundle, source_root)
    manifest = payload["source_manifest"]
    descriptor = {"bundle_digest": payload["verified_bundle_digest"]}
    execution = "r_" + descriptor["bundle_digest"][:12] + "_" + uuid4().hex[:16]
    input_schema, output_schema, role = execution + "_in", execution + "_out", execution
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
                    raise ReplayError("publication fence must precede replay computation")
            server_version = admin.execute("SHOW server_version").fetchone()
            if server_version is None or server_version[0] != payload["environment"]["postgres"]:
                raise ReplayError("PostgreSQL version mismatch")
            with admin.transaction():
                admin.execute(
                    sql.SQL(
                        "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT"
                    ).format(sql.Identifier(role), sql.Literal(password))
                )
                created = True
                admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(input_schema)))
                admin.execute(
                    sql.SQL("CREATE SCHEMA {} AUTHORIZATION {}").format(
                        sql.Identifier(output_schema), sql.Identifier(role)
                    )
                )
                for table, rows in payload["tables"].items():
                    if table not in {
                        "source_receipts",
                        "outbox_events",
                        "provider_observation_revisions",
                        "source_admissions",
                        "provider_observations",
                        "provider_attempts",
                        "request_intents",
                        "invoice_imports",
                        "price_policies",
                        "source_manifests",
                    }:
                        raise ReplayError("unsupported snapshot table")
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
        params: dict[str, Any] = dict(conninfo_to_dict(dsn))
        params.update(user=role, password=password)
        with psycopg.connect(**params) as limited:
            try:
                limited.execute("SELECT * FROM meterproof.source_receipts LIMIT 1")
            except psycopg.errors.InsufficientPrivilege:
                denied = True
            else:
                raise ReplayError("replay role can read live tables")
        (run_dir / "role-denial.log").write_text("live table read denied SQLSTATE42501\n")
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
        profile_dir.mkdir()
        profile_path = profile_dir / "profiles.yml"
        profile_path.write_text(json.dumps(profile))
        env = {
            **os.environ,
            "DBT_TARGET_PATH": str(run_dir / "target"),
            "DBT_LOG_PATH": str(run_dir / "logs"),
            "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
        }
        try:
            process = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "dbt.cli.main",
                    "run",
                    "--project-dir",
                    str(root / "pipelines/dbt"),
                    "--profiles-dir",
                    str(profile_dir),
                    "--vars",
                    json.dumps(variables),
                    "--no-partial-parse",
                ],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            (run_dir / "dbt-build.log").write_text(process.stdout + process.stderr)
            if process.returncode:
                raise ReplayError("dbt replay failed; see external build log")
        finally:
            profile_path.unlink(missing_ok=True)
        with psycopg.connect(**params) as limited:
            candidate = export_candidate(
                limited, manifest=manifest, dbt_manifest_path=run_dir / "target/manifest.json"
            )
        candidate.update(
            run_id=run_id,
            execution_id=execution,
            bundle_digest=descriptor["bundle_digest"],
            live_read_denied=denied,
            artifact_dir=str(run_dir),
        )
        (run_dir / "candidate.json").write_text(json.dumps(candidate, sort_keys=True, indent=2))
        return candidate
    finally:
        if created:
            with psycopg.connect(dsn, autocommit=True) as admin:
                for name in (input_schema, output_schema):
                    admin.execute(
                        sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(name))
                    )
                admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))
