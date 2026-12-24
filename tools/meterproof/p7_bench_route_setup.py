"""Frozen lower-level source-input compositions for P7.2 primary routes."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from tools.meterproof.p7_bench_route_inputs import (
    _insert_price_policy,
    _prepare_receipts_and_invoice,
    build_t02_input,
    namespace_mp004_stage,
    select_mp004_stage,
)
from tools.meterproof.p7_bench_routes import (
    current_environment_write_paths,
    resolve_compose_mounts,
    validate_invocation_paths,
)


def validate_declared_population(route: dict[str, Any], manifest: dict[str, Any]) -> None:
    """Require manual manifest scope keys to match the corrected batch projection exactly."""
    declared = set(map(str, route.get("batch_population_keys") or []))
    candidate_receipts = manifest.get("candidate_receipt_ids")
    if not isinstance(candidate_receipts, dict):
        raise TypeError("manual population is missing candidate_receipt_ids")
    observed = set(map(str, candidate_receipts))
    scope_keys = set(map(str, route.get("scope_keys") or []))
    if observed != declared:
        raise ValueError(
            "manual batch population differs from the declared label population: "
            f"missing={sorted(declared - observed)} extra={sorted(observed - declared)}"
        )
    if not scope_keys or not scope_keys <= observed:
        raise ValueError(
            f"manual scored scope is outside the sealed population: {sorted(scope_keys - observed)}"
        )


def validate_manual_gold(
    manual_expected: list[dict[str, Any]], case_spec: dict[str, Any], *, namespace: str
) -> dict[str, Any]:
    """Reconcile every frozen manual oracle row to the committed label gold after namespace undo."""

    def strip_namespace(value: Any) -> Any:
        if isinstance(value, str):
            prefix = namespace + "-"
            return value.replace(prefix, "")
        if isinstance(value, list):
            return [strip_namespace(item) for item in value]
        if isinstance(value, dict):
            return {key: strip_namespace(item) for key, item in value.items()}
        return value

    normalized = [strip_namespace(row) for row in manual_expected]
    gold_rows = case_spec.get("gold_rows")
    if not isinstance(gold_rows, list):
        raise TypeError(f"{case_spec.get('case_id')}: manual route gold_rows is not a list")

    def indexed(rows: list[dict[str, Any]], label: str) -> dict[tuple[str, str], dict[str, Any]]:
        result: dict[tuple[str, str], dict[str, Any]] = {}
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("facts"), dict):
                raise TypeError(f"{case_spec.get('case_id')}: invalid {label} row")
            key = (str(row.get("origin") or ""), str(row.get("case_id") or ""))
            if not all(key) or key in result:
                raise ValueError(f"{case_spec.get('case_id')}: duplicate/invalid {label} key {key}")
            result[key] = row
        return result

    observed_index = indexed(normalized, "frozen manual oracle")
    gold_index = indexed(gold_rows, "committed gold")
    if observed_index != gold_index:
        observed_keys = set(observed_index)
        gold_keys = set(gold_index)
        raise ValueError(
            f"{case_spec.get('case_id')}: manual oracle differs from frozen gold; "
            f"missing={sorted(gold_keys - observed_keys)}, extra={sorted(observed_keys - gold_keys)}"
        )
    canonical = json.dumps(
        [observed_index[key] for key in sorted(observed_index)],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return {
        "valid": True,
        "row_count": len(observed_index),
        "namespace_removed": namespace,
        "normalized_oracle_sha256": hashlib.sha256(canonical).hexdigest(),
    }


def _connector_plugin_manifest(root: Path) -> dict[str, Any]:
    """Hash the invocation-owned plugin copy; exclude key-like paths without opening them."""
    resolved_root = root.resolve(strict=True)
    entries: list[tuple[str, str]] = []
    excluded_secret_count = 0
    for path in sorted(root.rglob("*")):
        if path.is_symlink() and not path.resolve(strict=True).is_relative_to(resolved_root):
            raise ValueError(f"Connect plugin reparse path escapes invocation root: {path}")
        if not path.is_file():
            continue
        name = path.name.casefold()
        if (
            name == "openrouter.env"
            or name.endswith((".key", ".pem", ".p12", ".pfx"))
            or name == ".env"
            or name.startswith(".env.")
        ):
            excluded_secret_count += 1
            continue
        entries.append(
            (
                path.relative_to(resolved_root).as_posix(),
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        )
    digest = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "root": str(resolved_root),
        "file_count": len(entries),
        "excluded_secret_count": excluded_secret_count,
        "tree_sha256": hashlib.sha256(digest).hexdigest(),
        "files": entries,
    }


def prepare_case_source(
    *,
    case_spec: dict[str, Any],
    route: dict[str, Any],
    attempt_dir: Path,
    invocation_root: Path,
    repo_root: Path,
    artifacts_root: Path,
    dsn: str,
    connector: str,
    slot: str,
    healthy_jar: Path,
    effective_paths: Mapping[str, str | Path],
    deadline_monotonic: float,
) -> dict[str, Any]:
    """Prepare one sealed source cut through existing API boundaries, never a whole family runner."""
    validate_invocation_paths(
        allowed_root=invocation_root,
        paths={**effective_paths, "case_attempt": attempt_dir},
        allow_existing_owned=True,
    )
    if time.monotonic() >= deadline_monotonic:
        raise TimeoutError("H18 60-minute group deadline reached before source preparation")

    def validate_route_paths(**extra: str | Path) -> None:
        validate_invocation_paths(
            allowed_root=invocation_root,
            paths={
                **effective_paths,
                **current_environment_write_paths(),
                "case_attempt": attempt_dir,
                **extra,
            },
            allow_existing_owned=True,
        )

    family = str(route["family"])
    trial = case_spec["trial_input"]
    case_dir: Path
    manifest: dict[str, Any]
    bundle_digest: str
    period: dict[str, Any]
    policy_ver: str
    unit_price: str
    expected_facts: dict[str, Any] | None = None
    duplicate_event_id: str | None = None
    input_definition_sha256: str | None = None
    manual_gold_validation: dict[str, Any] | None = None

    if family in {"p7", "p7_sql_mutant", "p7_java_mutant", "p7_not_comparable"}:
        from tools.meterproof.p5_mp004_support import (
            build_ephemeral_clients,
            capture_and_seal,
            ingest_invoice_scope,
            make_api_app,
            post_and_drain,
        )
        from tools.meterproof.p7_bench_route_stream import ensure_connector_running

        trial = dict(trial)
        scope = str(trial["scope"])
        run_hex = secrets.token_hex(4)
        short = str(case_spec["case_id"])[:10]
        tenant_id = f"{short}-{run_hex}"
        period = dict(trial["billing_period"])
        unit_price = str(trial.get("unit_price_usd", "0.05"))
        policy_ver = f"pol-{short}-{run_hex}"
        raw_acct = trial.get("provider_account_ref")
        acct_ref = f"{tenant_id}-{raw_acct}" if raw_acct else f"{tenant_id}-acct-1"
        case_dir = attempt_dir / "case-work"
        case_dir.mkdir(parents=True, exist_ok=False)
        clients_file = case_dir / "api-clients.json"
        tokens = build_ephemeral_clients(
            clients_file,
            tenant_id,
            {"provider_id": "openrouter", "provider_account_ref": acct_ref},
        )
        app = make_api_app(clients_file)
        validate_route_paths(case_source=case_dir, api_clients=clients_file)
        _insert_price_policy(
            dsn=dsn,
            tenant_id=tenant_id,
            policy={
                "price_policy_version": policy_ver,
                "currency": "USD",
                "unit_price_usd": unit_price,
                "rounding_mode": "ROUND_HALF_EVEN",
                "effective_from": period["start"],
            },
            period=period,
        )
        receipt_ids: list[str] = []
        for item in trial.get("receipts", []):
            if time.monotonic() >= deadline_monotonic:
                raise TimeoutError("H18 60-minute group deadline reached during receipt ingestion")
            body = dict(item["body"])
            body.setdefault("tenant_id", tenant_id)
            post_and_drain(app, tokens[item["token_role"]], body)
            receipt_ids.append(str(body["source_receipt_id"]))
        invoice = trial.get("invoice")
        if isinstance(invoice, dict) and invoice.get("rows"):
            validate_route_paths(case_source=case_dir, api_clients=clients_file)
            imported = ingest_invoice_scope(
                dsn=dsn, tenant_id=tenant_id, invoice_spec=invoice, work_dir=case_dir
            )
            receipt_ids.extend(str(row["source_receipt_id"]) for row in imported)
        validate_route_paths(case_source=case_dir, api_clients=clients_file)
        ensure_connector_running(
            connector_name=connector,
            cdc_password=os.environ.get("METERPROOF_CDC_PG_PASSWORD"),
        )
        seal = capture_and_seal(
            dsn=dsn,
            root=repo_root,
            directory=case_dir,
            tenant_id=tenant_id,
            case_id=scope,
            billing_period=period,
            price_policy_version=policy_ver,
            as_known_at=str(trial["as_known_at"]),
            receipt_ids=receipt_ids,
            jar=healthy_jar,
            connector=connector,
            run_label=f"p7-{short}-{run_hex}",
        )
        manifest = seal["manifest"]
        bundle_digest = str(seal["bundle_digest"])
        input_definition_sha256 = hashlib.sha256(
            (repo_root / "docs/benchmark/labels.v2.json").read_bytes()
        ).hexdigest()
    elif family == "t02":
        from tools.meterproof.p5_mp004_support import capture_and_seal
        from tools.meterproof.p7_bench_route_stream import ensure_connector_running

        tenant_id = "t02-" + secrets.token_hex(5)
        t02 = build_t02_input(tenant_id=tenant_id)
        period = t02["period"]
        unit_price = t02["unit_price_usd"]
        policy_ver = t02["policy_version"]
        case_dir = attempt_dir / "case-work"
        receipt_ids = _prepare_receipts_and_invoice(
            case_dir=case_dir,
            tenant_id=tenant_id,
            receipts=[
                {
                    "body": item,
                    "token_role": "provider" if item["source_kind"] == "PROVIDER" else "app",
                }
                for item in t02["receipts"]
            ],
            invoice=t02["invoice"],
            provider_binding={
                "provider_id": "openrouter",
                "provider_account_ref": tenant_id + "-account",
            },
            dsn=dsn,
            period=period,
            price_policy={
                "price_policy_version": policy_ver,
                "currency": "USD",
                "unit_price_usd": unit_price,
                "rounding_mode": "ROUND_HALF_EVEN",
                "effective_from": period["start"],
            },
            invocation_root=invocation_root,
            effective_paths=effective_paths,
        )
        ensure_connector_running(
            connector_name=connector,
            cdc_password=os.environ.get("METERPROOF_CDC_PG_PASSWORD"),
        )
        seal = capture_and_seal(
            dsn=dsn,
            root=repo_root,
            directory=case_dir,
            tenant_id=tenant_id,
            case_id=t02["scope"],
            billing_period=period,
            price_policy_version=policy_ver,
            as_known_at=t02["as_known_at"],
            receipt_ids=receipt_ids,
            jar=healthy_jar,
            connector=connector,
            run_label=tenant_id,
        )
        manifest = seal["manifest"]
        bundle_digest = str(seal["bundle_digest"])
        input_definition_sha256 = hashlib.sha256(
            (repo_root / "tools/meterproof/p5_tmatrix_live.py").read_bytes()
        ).hexdigest()
        expected_facts = dict(t02["expected_facts"])
    elif family in {"mp004_v0", "mp004_v0_mutant", "mp004_timeout"}:
        from tools.meterproof.p5_mp004_support import capture_and_seal, post_and_drain
        from tools.meterproof.p7_bench_route_stream import ensure_connector_running

        fixture_path = repo_root / "tests/fixtures/p5_mp004/mp004_incident.json"
        stage_name = "scope_b_timeout" if family == "mp004_timeout" else "scope_a_v0"
        # D-19: the shared cohort DB reuses the raw fixture tenant for both
        # mp004-scope-a-v0 and mp004-scope-a-mutant, so every preparation
        # (including retries) gets a fresh tenant namespace instead.
        run_hex = secrets.token_hex(5)
        raw_stage = select_mp004_stage(fixture_path, stage_name)
        tenant_id = f"{raw_stage['tenant_id']}-{run_hex}"
        stage = namespace_mp004_stage(raw_stage, tenant_id=tenant_id)
        period = dict(stage["period"])
        policy = dict(stage["policy"])
        unit_price = str(policy["unit_price_usd"])
        policy_ver = str(policy["price_policy_version"])
        case_dir = attempt_dir / "case-work"
        case_dir.mkdir(parents=True, exist_ok=False)
        clients_file = case_dir / "api-clients.json"
        from tools.meterproof.p5_mp004_support import (
            build_ephemeral_clients,
            ingest_invoice_scope,
            make_api_app,
        )

        tokens = build_ephemeral_clients(clients_file, tenant_id, stage["provider_binding"])
        app = make_api_app(clients_file)
        validate_route_paths(case_source=case_dir, api_clients=clients_file)
        _insert_price_policy(dsn=dsn, tenant_id=tenant_id, policy=policy, period=period)
        receipt_ids = []
        for item in stage["receipts"]:
            body = dict(item["body"])
            post_and_drain(app, tokens[item["token_role"]], body)
            receipt_ids.append(str(body["source_receipt_id"]))
            if body["source_event_id"] == stage["duplicate_event_id"]:
                post_and_drain(app, tokens[item["token_role"]], body, expect_duplicate=True)
        imported = ingest_invoice_scope(
            dsn=dsn, tenant_id=tenant_id, invoice_spec=stage["invoice"], work_dir=case_dir
        )
        receipt_ids.extend(str(row["source_receipt_id"]) for row in imported)
        duplicate_event_id = stage["duplicate_event_id"]
        validate_route_paths(case_source=case_dir, api_clients=clients_file)
        ensure_connector_running(
            connector_name=connector,
            cdc_password=os.environ.get("METERPROOF_CDC_PG_PASSWORD"),
        )
        seal = capture_and_seal(
            dsn=dsn,
            root=repo_root,
            directory=case_dir,
            tenant_id=tenant_id,
            case_id=str(stage["case_id"]),
            billing_period=period,
            price_policy_version=policy_ver,
            as_known_at=str(stage["as_known_at"]),
            receipt_ids=receipt_ids,
            jar=healthy_jar,
            connector=connector,
            run_label=f"mp004-{stage_name}-{run_hex}",
            duplicate_event_id=duplicate_event_id,
        )
        manifest = seal["manifest"]
        bundle_digest = str(seal["bundle_digest"])
        expected_facts = dict(stage["expected_facts"])
        input_definition_sha256 = str(stage["fixture_sha256"])
    elif family in {"t06_manual_sql", "t07_manual_java"}:
        from tools.meterproof.p5_manual import prepare_manual

        reference = repo_root / "tests/fault/p5_manual_reference.json"
        input_definition_sha256 = hashlib.sha256(reference.read_bytes()).hexdigest()
        os.environ["METERPROOF_P5_ARTIFACTS"] = str(artifacts_root)
        os.environ["METERPROOF_FLINK_CHECKPOINTS_DIR"] = str(artifacts_root / "flink-checkpoints")
        os.environ["METERPROOF_CONNECT_PLUGINS_DIR"] = str(artifacts_root / "connect-plugins")
        validate_route_paths(manual_artifacts=artifacts_root)
        case_dir, manual_expected = prepare_manual(
            reference=reference,
            price=str(route["manual_price"]),
            jar=healthy_jar,
            artifact_root=artifacts_root,
            dsn=dsn,
            connector_name=connector,
            slot_name=slot,
        )
        validate_route_paths(manual_source=case_dir)
        snapshot = json.loads((case_dir / "sealed/snapshot.json").read_text(encoding="utf-8"))
        bundle_doc = json.loads((case_dir / "sealed/bundle.json").read_text(encoding="utf-8"))
        manifest = snapshot["source_manifest"]
        validate_declared_population(route, manifest)
        manual_gold_validation = validate_manual_gold(
            manual_expected,
            case_spec,
            namespace=str(manifest["tenant_id"]),
        )
        period = dict(manifest["billing_period"])
        unit_price = str(route["manual_price"])
        policy_ver = str(manifest["price_policy_version"])
        tenant_id = str(manifest["tenant_id"])
        bundle_digest = str(bundle_doc["bundle_digest"])
    elif family in {"p44_t01", "p44_t04"}:
        from tools.meterproof.p5_prepare import prepare

        input_definition_sha256 = hashlib.sha256(
            (repo_root / "tools/meterproof/p5_prepare.py").read_bytes()
        ).hexdigest()
        os.environ["METERPROOF_P5_ARTIFACTS"] = str(artifacts_root)
        os.environ["METERPROOF_FLINK_CHECKPOINTS_DIR"] = str(artifacts_root / "flink-checkpoints")
        os.environ["METERPROOF_CONNECT_PLUGINS_DIR"] = str(artifacts_root / "connect-plugins")
        validate_route_paths(p44_artifacts=artifacts_root)
        os.environ["METERPROOF_P44_TEMPORAL"] = "1" if family == "p44_t04" else "0"
        case_dir = prepare(
            jar_path=healthy_jar,
            artifact_root=artifacts_root,
            dsn=dsn,
            connector_name=connector,
            slot_name=slot,
        )
        validate_route_paths(p44_source=case_dir)
        snapshot = json.loads((case_dir / "sealed/snapshot.json").read_text(encoding="utf-8"))
        bundle_doc = json.loads((case_dir / "sealed/bundle.json").read_text(encoding="utf-8"))
        manifest = snapshot["source_manifest"]
        scope_keys = list(manifest["candidate_receipt_ids"])
        if scope_keys != route["scope_keys"]:
            raise ValueError(f"P44 sealed scope differs from labels: {scope_keys}")
        period = dict(manifest["billing_period"])
        unit_price = str(snapshot["tables"]["price_policies"][0]["unit_price_usd"])
        policy_ver = str(manifest["price_policy_version"])
        tenant_id = str(manifest["tenant_id"])
        bundle_digest = str(bundle_doc["bundle_digest"])
    else:
        raise ValueError(f"No source setup composition for {family!r}")

    source_snapshot = case_dir / "sealed/snapshot.json"
    if not source_snapshot.is_file():
        raise FileNotFoundError(f"Frozen source setup did not produce {source_snapshot}")
    source_doc = json.loads(source_snapshot.read_text(encoding="utf-8"))
    actual_manifest = source_doc["source_manifest"]
    if (
        actual_manifest["tenant_id"] != tenant_id
        or actual_manifest["manifest_sha256"] != manifest["manifest_sha256"]
        or actual_manifest["price_policy_version"] != policy_ver
    ):
        raise ValueError("sealed source manifest identity differs from route setup")
    manifest = actual_manifest
    scope = str(route["scope_keys"][0]) if route["scope_keys"] else str(trial.get("scope") or "")
    if family in {"mp004_v0", "mp004_v0_mutant", "mp004_timeout", "t02"}:
        scope = str(manifest["candidate_receipt_ids"].keys().__iter__().__next__())
    if scope not in manifest["candidate_receipt_ids"]:
        raise ValueError(f"route scope {scope!r} is outside the sealed manifest")
    resolved_write_paths = validate_invocation_paths(
        allowed_root=invocation_root,
        paths={
            **effective_paths,
            **current_environment_write_paths(),
            "case_source": case_dir,
        },
        allow_existing_owned=True,
    )
    plugin_path = Path(os.environ["METERPROOF_CONNECT_PLUGINS_DIR"]).resolve(strict=True)
    cut_ledger_path = Path(os.environ["METERPROOF_P4_CUT_REGISTRY"]).resolve(strict=True)
    if not cut_ledger_path.is_file():
        raise FileNotFoundError(f"Invocation cut ledger is missing: {cut_ledger_path}")
    route_receipt = {
        "schema": "meterproof.p7.route_preparation.v1",
        "case_id": case_spec["case_id"],
        "family": family,
        "scope": scope,
        "tenant_id": tenant_id,
        "manifest_run_label": manifest["run_id"],
        "manifest_sha256": manifest["manifest_sha256"],
        "bundle_digest": bundle_digest,
        "price_policy_version": policy_ver,
        "unit_price_usd": unit_price,
        "population_keys": sorted(manifest["candidate_receipt_ids"]),
        "input_definition_sha256": input_definition_sha256,
        "duplicate_event_id": duplicate_event_id,
        "expected_facts": expected_facts,
        "manual_gold_validation": manual_gold_validation,
        "runtime_routing": {
            "effective_write_paths": resolved_write_paths,
            "cut_ledger_path": resolved_write_paths.get("METERPROOF_P4_CUT_REGISTRY"),
            "cut_ledger_sha256": hashlib.sha256(cut_ledger_path.read_bytes()).hexdigest(),
            "connector": connector,
            "slot": slot,
            "database_endpoint": {
                "scheme": "postgresql",
                "host": urlsplit(dsn).hostname,
                "port": urlsplit(dsn).port,
                "database": urlsplit(dsn).path.lstrip("/"),
                "postgres_port_env": os.environ["METERPROOF_POSTGRES_PORT"],
            },
            "compose_mounts": resolve_compose_mounts(repo_root),
            "connector_plugin_manifest": _connector_plugin_manifest(plugin_path),
        },
    }
    route_receipt_path = attempt_dir / "route-preparation.json"
    if route_receipt_path.exists():
        raise FileExistsError(
            f"Refusing to overwrite route preparation receipt {route_receipt_path}"
        )
    route_receipt_path.write_text(
        json.dumps(route_receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    return {
        "case_dir": case_dir,
        "scope": scope,
        "tenant_id": tenant_id,
        "period": period,
        "unit_price": unit_price,
        "policy_ver": policy_ver,
        "manifest": manifest,
        "bundle_digest": bundle_digest,
        "expected_facts": expected_facts,
        "duplicate_event_id": duplicate_event_id,
        "route_receipt_path": route_receipt_path,
        "active_source_root": repo_root,
        "allow_mutation_tree": False,
        "materialization": None,
        "active_jar": healthy_jar,
        "stream_dir": case_dir,
        "stream_order": route.get("stream_order") or "",
    }
