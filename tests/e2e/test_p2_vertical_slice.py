"""Real-process P2 ingest-to-dbt vertical slice on the local Compose database."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg.types.json import Jsonb
from sqlalchemy.engine import make_url

from core.comparator import canonical_sha256, compare_candidates
from core.evidence.adapters.invoice_csv import import_invoice_csv
from core.evidence.adapters.openrouter_generation import import_openrouter_generation_snapshot
from independent_oracle import replay_fixture
from services.ingestion_api.invoice_imports import persist_invoice_import
from tools.meterproof.export_candidate import export_candidate, write_candidate_output
from tools.meterproof.freeze_manifest import (
    dbt_vars_for_manifest,
    freeze_manifest,
    write_manifest_outputs,
)
from tools.meterproof.p1_spike import verify_manifest_sidecar

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("METERPROOF_DB_SMOKE") != "1",
        reason="set METERPROOF_DB_SMOKE=1 to run against the local Compose database",
    ),
]

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIR = ROOT / "tests" / "fixtures" / "p1_sandbox"
INVOICE_DIR = ROOT / "tests" / "fixtures" / "p2_invoice"
F3_FIXTURE_PATH = ROOT / "tests" / "fixtures" / "contracts" / "F3_invoice_late_duplicate_wrong.json"
SANDBOX_TENANT = "meterproof-spike-sandbox"
SYNTHETIC_TENANT = "demo-tenant"
SANDBOX_BINDING = {
    "provider_id": "openrouter",
    "provider_account_ref": "openrouter-sandbox-01",
}
INVOICE_CSV_BY_CASE = {
    "F3_DUPLICATE_DELIVERY": "f3_duplicate_delivery.csv",
    "F3_LATE_LINE_EXCLUDED": "f3_late_line.csv",
    "F3_WRONG_INVOICE_AMOUNT": "f3_wrong_invoice_amount.csv",
}


def _load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"expected JSON object in {path.name}")
    return value


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _psycopg_dsn(database_url: str) -> str:
    return database_url.replace("postgresql+psycopg://", "postgresql://", 1)


def _utc_datetime(value: str) -> datetime:
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(normalized)
    if parsed.utcoffset() is None:
        raise AssertionError("fixture timestamps must include a timezone")
    return parsed.astimezone(UTC)


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _current_sql_git_sha() -> str:
    status = subprocess.run(
        [
            "git",
            "status",
            "--porcelain",
            "--untracked-files=no",
            "--",
            "pipelines/dbt",
            "tools/meterproof",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=True,
    )
    if status.stdout.strip():
        raise AssertionError(
            "vertical-slice E2E requires committed pipelines/dbt and tools/meterproof code; "
            f"working-tree changes found:\n{status.stdout.strip()}"
        )
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=True,
    )
    return result.stdout.strip()


def _outside_repository(path: Path) -> bool:
    resolved = path.resolve()
    return resolved != ROOT and ROOT not in resolved.parents


def _environment_for_run(database_url: str, run_dir: Path) -> dict[str, str]:
    url = make_url(database_url)
    if url.host not in {"127.0.0.1", "localhost"} or url.port not in {54329, 54339, 55432}:
        raise AssertionError("P2.4 E2E requires an approved loopback database port")
    for required in ("METERPROOF_POSTGRES_PASSWORD", "UV_PROJECT_ENVIRONMENT", "UV_CACHE_DIR"):
        if not os.environ.get(required):
            raise AssertionError(f"{required} must be set for the local P2.4 E2E")
    python_env = Path(os.environ["UV_PROJECT_ENVIRONMENT"]).resolve()
    if not _outside_repository(python_env):
        raise AssertionError("UV_PROJECT_ENVIRONMENT must stay outside the repository")
    if not _outside_repository(run_dir):
        raise AssertionError("P2.4 logs and artifacts must stay outside the repository")

    env = os.environ.copy()
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        env.pop(key, None)
    env.update(
        {
            "METERPROOF_DATABASE_URL": database_url,
            "METERPROOF_DBT_HOST": str(url.host),
            "METERPROOF_DBT_PORT": str(url.port),
            "METERPROOF_DBT_USER": str(url.username),
            "METERPROOF_DBT_DBNAME": str(url.database),
            "METERPROOF_DBT_SCHEMA": "dbt_candidate",
            "METERPROOF_TEST_MODE": "1",
            "METERPROOF_TEST_LOG_DIR": str(run_dir / "process-logs"),
            "DBT_TARGET_PATH": str(run_dir / "dbt-target"),
            "DBT_LOG_PATH": str(run_dir / "dbt-logs"),
            "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
    )
    for variable in ("DBT_TARGET_PATH", "DBT_LOG_PATH", "METERPROOF_TEST_LOG_DIR"):
        if not _outside_repository(Path(env[variable])):
            raise AssertionError(f"{variable} must stay outside the repository")
    return env


def _run_logged_command(
    command: list[str], *, env: dict[str, str], log_path: Path, label: str
) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    log_path.write_text(result.stdout + "\n" + result.stderr, encoding="utf-8")
    if result.returncode != 0:
        tail = (result.stdout + "\n" + result.stderr).splitlines()[-80:]
        raise AssertionError(f"{label} exited {result.returncode}:\n" + "\n".join(tail))


def _reset_database(env: dict[str, str], *, run_dir: Path) -> None:
    alembic = [
        sys.executable,
        "-m",
        "alembic",
        "-c",
        str(ROOT / "infra" / "db" / "alembic.ini"),
    ]
    # This opt-in local E2E owns disposable state. Evidence-preserving migration
    # downgrades must refuse populated coverage; fresh-run reset is not a downgrade.
    url = make_url(env["METERPROOF_DATABASE_URL"])
    if (
        env.get("METERPROOF_DB_SMOKE") != "1"
        or url.host not in {"127.0.0.1", "localhost"}
        or url.port not in {54329, 54339, 55432}
    ):
        raise AssertionError("schema reset requires the opt-in local E2E database")
    with psycopg.connect(_psycopg_dsn(env["METERPROOF_DATABASE_URL"])) as connection:
        connection.execute("DROP SCHEMA IF EXISTS meterproof_read_model CASCADE")
        connection.execute("DROP SCHEMA IF EXISTS meterproof_stream CASCADE")
        connection.execute("DROP SCHEMA IF EXISTS meterproof CASCADE")
        connection.execute("DROP TABLE IF EXISTS public.alembic_version")
        connection.execute(
            """
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'meterproof_read') THEN
                    EXECUTE format('REVOKE ALL ON DATABASE %I FROM meterproof_read', current_database());
                END IF;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'meterproof_view_owner') THEN
                    EXECUTE format('REVOKE ALL ON DATABASE %I FROM meterproof_view_owner', current_database());
                END IF;
            END $$;
            """
        )
    (run_dir / "schema-reset.log").write_text("Disposable local E2E schema reset\n")
    _run_logged_command(
        [*alembic, "upgrade", "head"],
        env=env,
        log_path=run_dir / "alembic-upgrade.log",
        label="Alembic upgrade head",
    )


def _make_client_registry(path: Path) -> dict[str, str]:
    tokens = {
        name: secrets.token_urlsafe(32)
        for name in ("sandbox-app", "sandbox-provider", "synthetic-app")
    }
    clients: list[dict[str, Any]] = []
    for name, tenant_id, binding in (
        ("sandbox-app", SANDBOX_TENANT, SANDBOX_BINDING),
        ("sandbox-provider", SANDBOX_TENANT, SANDBOX_BINDING),
        ("synthetic-app", SYNTHETIC_TENANT, None),
    ):
        client: dict[str, Any] = {
            "token_sha256": hashlib.sha256(tokens[name].encode("utf-8")).hexdigest(),
            "tenant_id": tenant_id,
        }
        if binding is not None:
            client["provider_binding"] = binding
        clients.append(client)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"clients": clients}, sort_keys=True), encoding="utf-8")
    stored = path.read_text(encoding="utf-8")
    if any(token in stored for token in tokens.values()):
        raise AssertionError("API client file must contain only token hashes")
    return tokens


def _start_api(
    *, port: int, env: dict[str, str], log_path: Path
) -> tuple[subprocess.Popen[bytes], Any]:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_handle = log_path.open("wb")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "services.ingestion_api.app:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--no-access-log",
        ],
        cwd=ROOT,
        env=env,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return process, log_handle


def _start_worker(*, env: dict[str, str], log_path: Path) -> tuple[subprocess.Popen[bytes], Any]:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_handle = log_path.open("wb")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "services.durable_worker.worker",
            "--worker-id",
            f"p2-e2e-{uuid4().hex}",
        ],
        cwd=ROOT,
        env=env,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return process, log_handle


def _stop_process(process: subprocess.Popen[bytes] | None, log_handle: Any | None) -> None:
    try:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=8)
    finally:
        if log_handle is not None and not log_handle.closed:
            log_handle.close()


def _wait_for_health(process: subprocess.Popen[bytes], port: int) -> None:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise AssertionError("API process exited before /healthz became ready")
        try:
            response = httpx.get(
                f"http://127.0.0.1:{port}/healthz",
                timeout=0.5,
                trust_env=False,
            )
            if response.status_code == 200:
                return
        except httpx.HTTPError:
            time.sleep(0.05)
    raise AssertionError("API process did not become healthy on loopback")


def _post_receipt(port: int, token: str, body: dict[str, Any]) -> None:
    response = httpx.post(
        f"http://127.0.0.1:{port}/v1/source-receipts",
        headers={"Authorization": f"Bearer {token}"},
        json=body,
        timeout=5,
        trust_env=False,
    )
    if response.status_code != 201:
        raise AssertionError(f"source receipt POST returned HTTP {response.status_code}")


def _wait_for_worker(connection: psycopg.Connection[Any], process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise AssertionError("durable worker process exited before draining the outbox")
        row = connection.execute(
            "SELECT count(*), count(*) FILTER (WHERE status = 'DONE'), "
            "count(*) FILTER (WHERE status = 'DEAD') FROM meterproof.outbox_events"
        ).fetchone()
        if row is not None and row[0] > 0 and row[0] == row[1] and row[2] == 0:
            return
        time.sleep(0.1)
    raise AssertionError("durable worker did not drain every receipt and invoice outbox event")


def _seed_demo_policy(connection: psycopg.Connection[Any], tenant_id: str) -> None:
    connection.execute(
        "INSERT INTO meterproof.price_policies "
        "(tenant_id, price_policy_version, currency, unit_price_usd, rounding_mode, effective_from) "
        "VALUES (%s, 'demo-v1', 'USD', 0.05, 'ROUND_HALF_EVEN', %s) "
        "ON CONFLICT (tenant_id, price_policy_version) DO NOTHING",
        (tenant_id, _utc_datetime("2026-11-01T00:00:00Z")),
    )
    policy = connection.execute(
        "SELECT currency, unit_price_usd, rounding_mode, effective_from "
        "FROM meterproof.price_policies WHERE tenant_id = %s AND price_policy_version = 'demo-v1'",
        (tenant_id,),
    ).fetchone()
    if policy != ("USD", Decimal("0.05"), "ROUND_HALF_EVEN", _utc_datetime("2026-11-01T00:00:00Z")):
        raise AssertionError(
            "synthetic tenant demo-v1 policy differs from the frozen fixture policy"
        )


def _ingest_fixtures(
    *,
    connection: psycopg.Connection[Any],
    run_dir: Path,
    env: dict[str, str],
) -> dict[str, Any]:
    (run_dir / "coverage").mkdir(parents=True, exist_ok=True)
    f1 = _load_json(FIXTURE_DIR / "P1.3_F1-S.json")
    f2 = _load_json(FIXTURE_DIR / "P1.3_F2-S.json")
    f3 = _load_json(F3_FIXTURE_PATH)
    tokens = _make_client_registry(run_dir / "api-clients.json")
    api_port = _free_loopback_port()
    api_env = {**env, "METERPROOF_API_CLIENTS_FILE": str(run_dir / "api-clients.json")}
    api_process: subprocess.Popen[bytes] | None = None
    api_log: Any | None = None
    worker_process: subprocess.Popen[bytes] | None = None
    worker_log: Any | None = None
    f3_invoice_receipt_ids: dict[str, list[str]] = {}
    try:
        api_process, api_log = _start_api(
            port=api_port,
            env=api_env,
            log_path=run_dir / "api.log",
        )
        _wait_for_health(api_process, api_port)
        worker_process, worker_log = _start_worker(env=api_env, log_path=run_dir / "worker.log")

        f1_app = [receipt for receipt in f1["receipts"] if receipt["source_kind"] == "APP"]
        f2_app = [receipt for receipt in f2["receipts"] if receipt["source_kind"] == "APP"]
        for receipt in f1_app + f2_app:
            _post_receipt(api_port, tokens["sandbox-app"], receipt)

        provider_ids = set(f1["provider_scope"]["generation_ids"])
        provider_import = import_openrouter_generation_snapshot(
            FIXTURE_DIR / "provider_evidence_snapshot.json",
            app_observations_path=FIXTURE_DIR / "p1.1_app_observations.json",
            coverage_manifest_path=FIXTURE_DIR / "coverage_manifest.json",
            unknown_register_path=FIXTURE_DIR / "unknown_register.json",
            coverage_path=run_dir / "provider-coverage.json",
        )
        provider_receipts = [
            receipt
            for receipt in provider_import.receipts
            if receipt["provider_generation_id"] in provider_ids
        ]
        if {receipt["provider_generation_id"] for receipt in provider_receipts} != provider_ids:
            raise AssertionError(
                "P1.2 adapter did not produce exactly the F1-S provider generations"
            )
        for receipt in provider_receipts:
            _post_receipt(api_port, tokens["sandbox-provider"], receipt)

        f3_case_by_id = {item["case_id"]: item for item in f3["cases"]}
        for case in f3["cases"]:
            for receipt in case["receipts"]:
                if receipt["source_kind"] == "APP":
                    _post_receipt(api_port, tokens["synthetic-app"], receipt)

        for case_id, file_name in INVOICE_CSV_BY_CASE.items():
            csv_path = INVOICE_DIR / file_name
            invoice_result = import_invoice_csv(
                csv_path,
                tenant_id=SYNTHETIC_TENANT,
                expected_segments=("invoice-2026-11",),
                coverage_path=run_dir / "coverage" / f"{case_id}.json",
            )
            observed_times = [
                _utc_datetime(str(receipt["first_observed_at"]))
                for receipt in invoice_result.receipts
            ]
            invoice_import_id = f"p2-f3-{case_id.lower()}"
            persisted = persist_invoice_import(
                connection,
                tenant_id=SYNTHETIC_TENANT,
                invoice_import_id=invoice_import_id,
                billing_period_id="2026-11-01_UTC",
                first_observed_at=max(observed_times),
                import_result=invoice_result,
            )
            if case_id == "F3_DUPLICATE_DELIVERY" and (
                persisted.new_receipt_count != 1 or persisted.duplicate_receipt_count < 1
            ):
                raise AssertionError("duplicate invoice source_event_id was not retained once")
            f3_invoice_receipt_ids[case_id] = sorted(
                {str(receipt["source_receipt_id"]) for receipt in invoice_result.receipts}
            )
        _seed_demo_policy(connection, SYNTHETIC_TENANT)
        connection.commit()
        _wait_for_worker(connection, worker_process)
        connection.commit()
    finally:
        _stop_process(worker_process, worker_log)
        _stop_process(api_process, api_log)
        (run_dir / "api-clients.json").unlink(missing_ok=True)

    f1_receipt_ids = [str(receipt["source_receipt_id"]) for receipt in f1_app]
    f1_receipt_ids.extend(str(receipt["source_receipt_id"]) for receipt in provider_receipts)
    return {
        "f1": f1,
        "f2": f2,
        "f3": f3,
        "sandbox_candidate_receipt_ids": {
            "F1-S": sorted(f1_receipt_ids),
            "F2-S": sorted(str(receipt["source_receipt_id"]) for receipt in f2_app),
        },
        "sandbox_source_exclusions": {
            "F1-S": [f1["scope"]["invoice_exclusion"]],
            "F2-S": [f2["scope"]["invoice_exclusion"]],
        },
        "synthetic_candidate_receipt_ids": {
            case["case_id"]: sorted(
                [
                    str(receipt["source_receipt_id"])
                    for receipt in f3_case_by_id[case["case_id"]]["receipts"]
                    if receipt["source_kind"] == "APP"
                ]
                + f3_invoice_receipt_ids[case["case_id"]]
            )
            for case in f3["cases"]
        },
        "synthetic_source_exclusions": {case["case_id"]: [] for case in f3["cases"]},
    }


def _freeze_scope(
    connection: psycopg.Connection[Any],
    *,
    run_dir: Path,
    tenant_id: str,
    run_id: str,
    origin: str,
    billing_period: dict[str, str],
    candidate_receipt_ids: dict[str, list[str]],
    candidate_source_exclusions: dict[str, list[str]],
    oracle_fixture_sha256: str,
    sql_git_sha: str,
    mp004_wrong_bill_per_attempt: bool,
) -> tuple[dict[str, Any], dict[str, Any], Path, Path]:
    frozen = freeze_manifest(
        connection,
        tenant_id=tenant_id,
        run_id=run_id,
        billing_period=billing_period,
        origin=origin,
        as_known_at="2026-12-01T00:00:00Z",
        price_policy_version="demo-v1",
        candidate_receipt_ids=candidate_receipt_ids,
        candidate_source_exclusions=candidate_source_exclusions,
        sql_git_sha=sql_git_sha,
        oracle_fixture_sha256=oracle_fixture_sha256,
        sql_model_vars={"mp004_wrong_bill_per_attempt": True}
        if mp004_wrong_bill_per_attempt
        else {},
    )
    manifest_path = run_dir / f"{run_id}-manifest.json"
    oracle_export_path = run_dir / f"{run_id}-oracle-receipts.json"
    write_manifest_outputs(
        frozen,
        manifest_path=manifest_path,
        oracle_export_path=oracle_export_path,
        project_root=ROOT,
    )
    return (
        _load_json(manifest_path),
        _load_json(oracle_export_path),
        manifest_path,
        oracle_export_path,
    )


# Explicit presentation-only bridge from legacy P1.3 expected_facts to P4+/P5 pinned presentation.
# Authority: docs/contracts/P5_SEMANTICS_NOTE.md#L59-L60 and Presentation profiles note.
P13_LEGACY_UNRESOLVED_TO_P5_PINNED: dict[str, str] = {
    "attempt dab592cf-8ac7-4d8f-8a9b-e44066493815: UNKNOWN_PROVIDER_OUTCOME with no provider_generation_id; cost is not inferred": (
        "dab592cf-8ac7-4d8f-8a9b-e44066493815: UNKNOWN_PROVIDER_OUTCOME with no linked provider receipt"
    ),
}


def _case_pinned_cut(base_cut: dict[str, Any], receipt_ids: list[str]) -> dict[str, Any]:
    admitted = set(base_cut["receipt_ids"])
    scoped_ids = [rid for rid in receipt_ids if rid in admitted]
    return {
        **base_cut,
        "receipt_ids": scoped_ids,
        "metadata_by_receipt_id": {
            rid: base_cut["metadata_by_receipt_id"][rid]
            for rid in scoped_ids
            if rid in base_cut["metadata_by_receipt_id"]
        },
    }


def _normalize_p13_expected_facts(expected_facts: dict[str, Any], case_id: str) -> dict[str, Any]:
    normalized = copy.deepcopy(expected_facts)
    changed_fields: set[str] = set()
    if "counted_invoice_source_event_ids" not in normalized:
        normalized["counted_invoice_source_event_ids"] = []
        changed_fields.add("counted_invoice_source_event_ids")
    mapped_unresolved = [
        P13_LEGACY_UNRESOLVED_TO_P5_PINNED.get(item, item)
        for item in normalized.get("unresolved_items", [])
    ]
    if mapped_unresolved != normalized.get("unresolved_items", []):
        normalized["unresolved_items"] = mapped_unresolved
        changed_fields.add("unresolved_items")
    for key, value in expected_facts.items():
        if key not in changed_fields and normalized[key] != value:
            raise AssertionError(f"{case_id}: forbidden field mutation {key}")
    allowed = {"counted_invoice_source_event_ids", "unresolved_items"}
    if not changed_fields <= allowed:
        raise AssertionError(f"{case_id}: unexpected bridged fields {changed_fields - allowed}")
    return normalized


def _oracle_rows(
    *,
    origin: str,
    manifest: dict[str, Any],
    frozen_export: dict[str, Any],
    f1: dict[str, Any],
    f2: dict[str, Any],
    f3: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    expected_by_case: dict[str, dict[str, Any]] = {}
    base_cut = frozen_export["pinned_cut"]
    if origin == "SANDBOX":
        input_and_expected = (
            ("F1-S", f1, _load_json(FIXTURE_DIR / "expected_P1.3_F1-S.json")),
            ("F2-S", f2, _load_json(FIXTURE_DIR / "expected_P1.3_F2-S.json")),
        )
        rows: list[dict[str, Any]] = []
        for case_id, fixture, expected in input_and_expected:
            fixture_for_oracle = copy.deepcopy(fixture)
            receipt_ids = frozen_export["candidate_receipt_ids"][case_id]
            fixture_for_oracle["receipts"] = [
                frozen_export["receipts_by_id"][receipt_id] for receipt_id in receipt_ids
            ]
            fixture_for_oracle["provider_scope"] = manifest["external_provider_scope"]
            fixture_for_oracle["pinned_cut"] = _case_pinned_cut(base_cut, receipt_ids)
            rows.extend(replay_fixture(fixture_for_oracle, case_id=case_id))
            expected_by_case[case_id] = {
                "expected_root": expected,
                "expected_case": expected,
                "fixture": fixture,
                "fixture_case": fixture,
            }
        return sorted(rows, key=lambda row: row["case_id"]), expected_by_case

    expected_root = _load_json(FIXTURE_DIR / "expected_P1.3_F3.json")
    expected_cases = {case["case_id"]: case for case in expected_root["cases"]}
    fixture_cases = {case["case_id"]: case for case in f3["cases"]}
    rows = []
    for case_id, case in fixture_cases.items():
        receipt_ids = frozen_export["candidate_receipt_ids"][case_id]
        single_fixture = copy.deepcopy(f3)
        single_case = copy.deepcopy(case)
        single_case["receipts"] = [
            frozen_export["receipts_by_id"][receipt_id] for receipt_id in receipt_ids
        ]
        single_fixture["cases"] = [single_case]
        single_fixture["provider_scope"] = manifest["external_provider_scope"]
        single_fixture["pinned_cut"] = _case_pinned_cut(base_cut, receipt_ids)
        rows.extend(replay_fixture(single_fixture))
        expected_by_case[case_id] = {
            "expected_root": expected_root,
            "expected_case": expected_cases[case_id],
            "fixture": single_fixture,
            "fixture_case": single_case,
        }
    return sorted(rows, key=lambda row: row["case_id"]), expected_by_case


def _assert_expected_facts(
    rows: list[dict[str, Any]], expected_by_case: dict[str, dict[str, Any]]
) -> None:
    row_by_case = {row["case_id"]: row for row in rows}
    for case_id, detail in expected_by_case.items():
        facts = row_by_case[case_id]["facts"]
        expected_facts = _normalize_p13_expected_facts(
            detail["expected_case"]["expected_facts"], case_id
        )
        fixture = detail["fixture"]
        if case_id in {"F1-S", "F2-S"}:
            expected_exclusion = fixture["scope"]["invoice_exclusion"]
            if facts.get("source_exclusions") != [expected_exclusion]:
                raise AssertionError(f"{case_id} did not preserve its P1.3 fixture exclusion text")
        for key, expected in expected_facts.items():
            if key == "known_provider_spend_basis" or (
                key == "source_exclusions" and case_id in {"F1-S", "F2-S"}
            ):
                continue
            if key not in facts:
                raise AssertionError(f"{case_id} candidate is missing expected fact {key}")
            observed = facts[key]
            if (
                key
                in {
                    "customer_charge_usd",
                    "known_provider_spend_usd",
                    "unattributed_known_spend_usd",
                    "invoice_amount_usd",
                    "invoice_delta",
                }
                and expected is not None
            ):
                if Decimal(str(observed)) != Decimal(str(expected)):
                    raise AssertionError(
                        f"{case_id} {key}: expected {expected}, observed {observed}"
                    )
            elif observed != expected:
                raise AssertionError(
                    f"{case_id} {key}: expected {expected!r}, observed {observed!r}"
                )
        unexpected_keys = set(facts) - (set(expected_facts) - {"known_provider_spend_basis"})
        if unexpected_keys:
            raise AssertionError(
                f"{case_id} emitted unexpected fact keys {sorted(unexpected_keys)}"
            )


def _expected_business_verdict(detail: dict[str, Any]) -> str:
    return str(detail["expected_case"]["business_verdict"])


def _build_dbt(
    *,
    manifest: dict[str, Any],
    env: dict[str, str],
    run_dir: Path,
    label: str,
) -> None:
    Path(env["DBT_TARGET_PATH"]).mkdir(parents=True, exist_ok=True)
    Path(env["DBT_LOG_PATH"]).mkdir(parents=True, exist_ok=True)
    dbt_vars = dbt_vars_for_manifest(manifest)
    model_vars = manifest.get("sql_model_vars", {})
    if isinstance(model_vars, dict) and model_vars.get("mp004_wrong_bill_per_attempt") is True:
        dbt_vars["mp004_wrong_bill_per_attempt"] = True
    command = [
        "uv",
        "run",
        "--locked",
        "--offline",
        "--group",
        "dbt",
        "dbt",
        "build",
        "--project-dir",
        str(ROOT / "pipelines" / "dbt"),
        "--profiles-dir",
        str(ROOT / "pipelines" / "dbt"),
        "--log-path",
        env["DBT_LOG_PATH"],
        "--vars",
        json.dumps(dbt_vars, sort_keys=True, separators=(",", ":")),
        "--threads",
        "1",
        "--no-partial-parse",
    ]
    _run_logged_command(
        command,
        env=env,
        log_path=run_dir / f"{label}-dbt-build.log",
        label=f"dbt build {label}",
    )


def _decisions(
    *,
    candidate_rows: list[dict[str, Any]],
    oracle_rows: list[dict[str, Any]],
    expected_by_case: dict[str, dict[str, Any]],
    manifest: dict[str, Any],
    candidate_digest: str,
    oracle_digest: str,
    affected_keys: list[str],
    mutated: bool,
) -> list[tuple[str, dict[str, Any]]]:
    candidate_by_case = {row["case_id"]: row for row in candidate_rows}
    oracle_by_case = {row["case_id"]: row for row in oracle_rows}
    decisions: list[tuple[str, dict[str, Any]]] = []
    for case_id in sorted(candidate_by_case):
        candidate = candidate_by_case[case_id]
        detail = expected_by_case[case_id]
        status, case_keys = compare_candidates(
            [candidate],
            [oracle_by_case[case_id]],
            manifest["manifest_sha256"],
            manifest["manifest_sha256"],
        )
        # Preserve batch-qualified keys from the unchanged P1.4 comparator.
        qualified_keys = [key for key in affected_keys if key.startswith(f"{case_id}.")]
        verdict = _expected_business_verdict(detail) if status == "EQUAL" else "UNDETERMINED"
        if mutated and status != "EQUAL":
            verdict = "UNDETERMINED"
        facts = candidate["facts"]
        fixture_case = detail["fixture_case"]
        scope_text = fixture_case.get("scope", detail["expected_root"].get("scope"))
        if not isinstance(scope_text, str):
            scope_text = f"bounded {manifest['origin']} case {case_id}"
        scope_text = f"{case_id}: {scope_text}"
        decision: dict[str, Any] = {
            "schema_version": "1",
            "origin": manifest["origin"],
            "run_id": manifest["run_id"],
            "manifest_sha256": manifest["manifest_sha256"],
            "scope": scope_text,
            "comparison_status": status,
            "business_verdict": verdict,
            "coverage_summary": (
                f"{manifest['origin']} source cut at {manifest['as_known_at']}; "
                f"candidate case {case_id}"
            ),
            "source_exclusions": list(facts.get("source_exclusions", [])),
            "test_receipts": [
                f"sql_candidate_sha256:{candidate_digest}",
                f"oracle_candidate_sha256:{oracle_digest}",
            ],
            "unresolved_items": list(facts.get("unresolved_items", [])),
            "policy_version": manifest["price_policy_version"],
            "published_eligible": False,
        }
        if qualified_keys:
            decision["affected_business_keys"] = qualified_keys
        elif status == "DIFFERENT" and not affected_keys:
            decision["affected_business_keys"] = case_keys
        decisions.append((case_id, decision))
    return decisions


def _persist_run(
    connection: psycopg.Connection[Any],
    *,
    manifest: dict[str, Any],
    candidate_digest: str,
    decisions: list[dict[str, Any]],
) -> None:
    now = datetime.now(UTC)
    tenant_id = manifest["tenant_id"]
    run_id = manifest["run_id"]
    connection.execute(
        "INSERT INTO meterproof.replay_runs "
        "(tenant_id, run_id, manifest_sha256, state, started_at, completed_at) "
        "VALUES (%s, %s, %s, 'PENDING', NULL, NULL)",
        (tenant_id, run_id, manifest["manifest_sha256"]),
    )
    connection.execute(
        "UPDATE meterproof.replay_runs SET state='RUNNING', started_at=%s "
        "WHERE tenant_id=%s AND run_id=%s",
        (now, tenant_id, run_id),
    )
    connection.execute(
        "UPDATE meterproof.replay_runs SET state='COMPLETED', completed_at=%s "
        "WHERE tenant_id=%s AND run_id=%s",
        (now, tenant_id, run_id),
    )
    connection.execute(
        "INSERT INTO meterproof.batch_candidates "
        "(tenant_id, run_id, candidate_id, sql_git_sha, output_sha256) "
        "VALUES (%s, %s, 'dbt-v1', %s, %s)",
        (tenant_id, run_id, manifest["sql_git_sha"], candidate_digest),
    )
    for decision in decisions:
        connection.execute(
            "INSERT INTO meterproof.verification_decisions "
            "(tenant_id, run_id, scope, batch_candidate_id, origin, manifest_sha256, "
            "comparison_status, business_verdict, coverage_summary, source_exclusions, "
            "affected_business_keys, test_receipts, unresolved_items, policy_version, published_eligible) "
            "VALUES (%s, %s, %s, 'dbt-v1', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                tenant_id,
                run_id,
                decision["scope"],
                decision["origin"],
                decision["manifest_sha256"],
                decision["comparison_status"],
                decision["business_verdict"],
                Jsonb(
                    {
                        "as_known_at": manifest["as_known_at"],
                        "candidate_case_count": len(manifest["candidate_receipt_ids"]),
                    }
                ),
                Jsonb(decision["source_exclusions"]),
                Jsonb(decision.get("affected_business_keys", [])),
                Jsonb(decision["test_receipts"]),
                Jsonb(decision["unresolved_items"]),
                decision["policy_version"],
                decision["published_eligible"],
            ),
        )


def _run_scope(
    *,
    connection: psycopg.Connection[Any],
    run_dir: Path,
    env: dict[str, str],
    origin: str,
    tenant_id: str,
    run_id: str,
    billing_period: dict[str, str],
    candidate_receipt_ids: dict[str, list[str]],
    candidate_source_exclusions: dict[str, list[str]],
    oracle_fixture_sha256: str,
    fixture_data: dict[str, Any],
    sql_git_sha: str,
    mutated: bool,
) -> dict[str, Any]:
    _seed_demo_policy(connection, tenant_id)
    connection.commit()
    manifest, oracle_export, manifest_path, oracle_export_path = _freeze_scope(
        connection,
        run_dir=run_dir,
        tenant_id=tenant_id,
        run_id=run_id,
        origin=origin,
        billing_period=billing_period,
        candidate_receipt_ids=candidate_receipt_ids,
        candidate_source_exclusions=candidate_source_exclusions,
        oracle_fixture_sha256=oracle_fixture_sha256,
        sql_git_sha=sql_git_sha,
        mp004_wrong_bill_per_attempt=mutated,
    )
    # Re-check the canonical sidecar immediately before each dbt build.
    _build_dbt(manifest=manifest, env=env, run_dir=run_dir, label=run_id)
    candidate = export_candidate(
        connection,
        manifest=manifest,
        dbt_manifest_path=Path(env["DBT_TARGET_PATH"]) / "manifest.json",
    )
    candidate_path = run_dir / f"{run_id}-sql-candidate.json"
    write_candidate_output(candidate, output_path=candidate_path, project_root=ROOT)
    oracle_rows, expected_by_case = _oracle_rows(
        origin=origin,
        manifest=manifest,
        frozen_export=oracle_export,
        f1=fixture_data["f1"],
        f2=fixture_data["f2"],
        f3=fixture_data["f3"],
    )
    candidate_rows = candidate["rows"]
    oracle_digest = canonical_sha256(oracle_rows)
    overall_status, affected_keys = compare_candidates(
        candidate_rows,
        oracle_rows,
        manifest["manifest_sha256"],
        oracle_export["manifest_sha256"],
    )
    if mutated:
        if overall_status != "DIFFERENT" or affected_keys != [
            "F1-S.billable_units",
            "F1-S.customer_charge_usd",
        ]:
            raise AssertionError(f"MP-004 mutation observed {overall_status} {affected_keys}")
    else:
        if overall_status != "EQUAL" or affected_keys:
            raise AssertionError(f"dbt/oracle candidate mismatch: {overall_status} {affected_keys}")
        _assert_expected_facts(candidate_rows, expected_by_case)

    expected_status_by_case = {
        case_id: str(detail["expected_case"]["comparison_status"])
        for case_id, detail in expected_by_case.items()
    }
    decision_pairs = _decisions(
        candidate_rows=candidate_rows,
        oracle_rows=oracle_rows,
        expected_by_case=expected_by_case,
        manifest=manifest,
        candidate_digest=candidate["candidate_digest"],
        oracle_digest=oracle_digest,
        affected_keys=affected_keys,
        mutated=mutated,
    )
    import jsonschema  # type: ignore[import-untyped]

    decision_schema = _load_json(
        ROOT / "contracts" / "jsonschema" / "verification_decision.v1.schema.json"
    )
    decisions = [decision for _, decision in decision_pairs]
    for case_id, decision in decision_pairs:
        jsonschema.validate(decision, decision_schema)
        expected_detail = expected_by_case[case_id]
        if not mutated and (
            decision["comparison_status"] != expected_status_by_case[case_id]
            or decision["business_verdict"] != _expected_business_verdict(expected_detail)
        ):
            raise AssertionError(f"{case_id} decision differs from P1.3 expected JSON")
        if mutated and decision["business_verdict"] == "VERIFIED":
            raise AssertionError("MP-004 mutation produced a VERIFIED decision")
    if mutated and any(decision["business_verdict"] == "VERIFIED" for decision in decisions):
        raise AssertionError("MP-004 mutation produced at least one VERIFIED decision")

    _persist_run(
        connection,
        manifest=manifest,
        candidate_digest=candidate["candidate_digest"],
        decisions=decisions,
    )
    connection.commit()
    receipt_export_sha256 = _sha256_file(oracle_export_path)
    return {
        "origin": origin,
        "tenant_id": tenant_id,
        "run_id": run_id,
        "manifest_sha256": manifest["manifest_sha256"],
        "candidate_digest": candidate["candidate_digest"],
        "oracle_digest": oracle_digest,
        "comparison_status": overall_status,
        "affected_business_keys": affected_keys,
        "candidate_rows": candidate_rows,
        "oracle_export_sha256": receipt_export_sha256,
        "manifest_path": str(manifest_path),
        "candidate_path": str(candidate_path),
        "decisions": decisions,
    }


def _run_vertical_slice(*, run_dir: Path, sql_git_sha: str, mutated: bool) -> dict[str, Any]:
    database_url = os.environ.get("METERPROOF_DATABASE_URL")
    if not database_url:
        raise AssertionError("METERPROOF_DATABASE_URL must point to the local db profile")
    env = _environment_for_run(database_url, run_dir)
    _reset_database(env, run_dir=run_dir)
    with psycopg.connect(_psycopg_dsn(database_url)) as connection:
        fixture_data = _ingest_fixtures(connection=connection, run_dir=run_dir, env=env)
        p1_manifest_path = FIXTURE_DIR / "p1.3_manifest.json"
        oracle_fixture_sha256 = verify_manifest_sidecar(ROOT, p1_manifest_path)
        billing_period = {
            key: str(value) for key, value in fixture_data["f1"]["billing_period"].items()
        }
        sandbox_result = _run_scope(
            connection=connection,
            run_dir=run_dir,
            env=env,
            origin="SANDBOX",
            tenant_id=SANDBOX_TENANT,
            run_id="p2.4-sandbox-baseline",
            billing_period=billing_period,
            candidate_receipt_ids=fixture_data["sandbox_candidate_receipt_ids"],
            candidate_source_exclusions=fixture_data["sandbox_source_exclusions"],
            oracle_fixture_sha256=oracle_fixture_sha256,
            fixture_data=fixture_data,
            sql_git_sha=sql_git_sha,
            mutated=mutated,
        )
        results = {"SANDBOX": sandbox_result}
        if not mutated:
            synthetic_period = {
                key: str(value) for key, value in fixture_data["f3"]["billing_period"].items()
            }
            results["SYNTHETIC"] = _run_scope(
                connection=connection,
                run_dir=run_dir,
                env=env,
                origin="SYNTHETIC",
                tenant_id=SYNTHETIC_TENANT,
                run_id="p2.4-synthetic-baseline",
                billing_period=synthetic_period,
                candidate_receipt_ids=fixture_data["synthetic_candidate_receipt_ids"],
                candidate_source_exclusions=fixture_data["synthetic_source_exclusions"],
                oracle_fixture_sha256=oracle_fixture_sha256,
                fixture_data=fixture_data,
                sql_git_sha=sql_git_sha,
                mutated=False,
            )
        return results


def test_ingest_manifest_dbt_oracle_decision_repeats_and_catches_mp004() -> None:
    sql_git_sha = _current_sql_git_sha()
    database_url = os.environ.get("METERPROOF_DATABASE_URL")
    if not database_url:
        pytest.skip("METERPROOF_DATABASE_URL must point at the local db profile")
    log_root_value = os.environ.get("METERPROOF_TEST_LOG_DIR")
    if not log_root_value:
        raise AssertionError("METERPROOF_TEST_LOG_DIR must point outside the repository")
    log_root = Path(log_root_value).resolve()
    if not _outside_repository(log_root):
        raise AssertionError("METERPROOF_TEST_LOG_DIR must stay outside the repository")
    baseline_runs: list[dict[str, Any]] = []
    for index in (1, 2):
        run_dir = log_root / "p2.4-vertical-slice" / f"baseline-{index}"
        run_dir.mkdir(parents=True, exist_ok=True)
        baseline_runs.append(
            _run_vertical_slice(run_dir=run_dir, sql_git_sha=sql_git_sha, mutated=False)
        )
    for origin in ("SANDBOX", "SYNTHETIC"):
        first = baseline_runs[0][origin]
        second = baseline_runs[1][origin]
        if first["candidate_digest"] != second["candidate_digest"]:
            raise AssertionError(f"{origin} candidate digest changed across fresh database runs")

    mutation_dir = log_root / "p2.4-vertical-slice" / "mp004-mutation"
    mutation_dir.mkdir(parents=True, exist_ok=True)
    mutation = _run_vertical_slice(run_dir=mutation_dir, sql_git_sha=sql_git_sha, mutated=True)[
        "SANDBOX"
    ]
    if mutation["comparison_status"] != "DIFFERENT" or mutation["affected_business_keys"] != [
        "F1-S.billable_units",
        "F1-S.customer_charge_usd",
    ]:
        raise AssertionError("MP-004 mutation did not produce the exact declared differences")
    with psycopg.connect(_psycopg_dsn(database_url)) as connection:
        verified_count = connection.execute(
            "SELECT count(*) FROM meterproof.verification_decisions "
            "WHERE tenant_id = %s AND run_id = %s AND business_verdict = 'VERIFIED'",
            (SANDBOX_TENANT, "p2.4-sandbox-baseline"),
        ).fetchone()
        persisted_counts = connection.execute(
            "SELECT (SELECT count(*) FROM meterproof.replay_runs WHERE tenant_id = %s AND run_id = %s), "
            "(SELECT count(*) FROM meterproof.batch_candidates WHERE tenant_id = %s AND run_id = %s), "
            "(SELECT count(*) FROM meterproof.verification_decisions WHERE tenant_id = %s AND run_id = %s)",
            (SANDBOX_TENANT, "p2.4-sandbox-baseline") * 3,
        ).fetchone()
    if verified_count != (0,) or persisted_counts != (1, 1, 2):
        raise AssertionError(
            "MP-004 decisions or replay persistence violate the no-publication guard"
        )
    summary = {
        "schema": "meterproof.p2.vertical-slice-summary.v1",
        "baseline_runs": [
            {
                origin: {
                    "run_id": result[origin]["run_id"],
                    "manifest_sha256": result[origin]["manifest_sha256"],
                    "candidate_digest": result[origin]["candidate_digest"],
                }
                for origin in ("SANDBOX", "SYNTHETIC")
            }
            for result in baseline_runs
        ],
        "mp004_mutation": {
            "manifest_sha256": mutation["manifest_sha256"],
            "candidate_digest": mutation["candidate_digest"],
            "comparison_status": mutation["comparison_status"],
            "affected_business_keys": mutation["affected_business_keys"],
        },
    }
    summary_path = log_root / "p2.4-vertical-slice" / "summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
