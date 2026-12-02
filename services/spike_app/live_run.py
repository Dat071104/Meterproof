"""Execute the fixed, synthetic P1.1 L1-L4 observations and sanitize their evidence."""

from __future__ import annotations

import hashlib
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from services.spike_app.app import SpikeApp
from services.spike_app.client_support import (
    DEFAULT_REQUEST_LEDGER,
    KeyNotReady,
    NoAllowedFreeModels,
    OpenRouterClientError,
    RequestCapExceeded,
    json_safe,
    utc_timestamp,
)
from services.spike_app.evidence_ledger import DEFAULT_APP_LEDGER, JsonlEvidenceLedger
from services.spike_app.openrouter_client import OpenRouterClient

ROOT = Path(__file__).resolve().parents[2]
SANDBOX_ROOT = ROOT / "tests" / "fixtures" / "p1_sandbox"
L1_L2_L4_PROMPT = "Reply with the single word ok."
L3_PROMPT = "List the integers 1 to 600 separated by spaces."


def _load_events(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _free_candidates(catalog: list[dict[str, Any]]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for model in catalog:
        model_id = model.get("id")
        if not isinstance(model_id, str) or not model_id.endswith(":free"):
            continue
        pricing = model.get("pricing")
        pricing = pricing if isinstance(pricing, dict) else {}
        candidate = {"id": model_id, "pricing": dict(pricing)}
        try:
            candidate["request_pricing_basis"] = OpenRouterClient.request_pricing_basis(pricing)
        except ValueError:
            pass
        candidates.append(candidate)
    return candidates


def sanitize_app_ledger(app_ledger: Path) -> dict[str, Any]:
    """Keep only the IDs, model/pricing data, timestamps, outcome, and text hashes."""
    model_snapshots: list[dict[str, Any]] = []
    observations: list[dict[str, Any]] = []
    for event in _load_events(app_ledger):
        if event.get("record_type") == "MODEL_ALLOWLIST":
            models = []
            for model in event.get("models", []):
                if not isinstance(model, dict):
                    continue
                pricing = model.get("pricing")
                pricing = pricing if isinstance(pricing, dict) else {}
                sanitized_model = {
                    "origin": "SANDBOX",
                    "redaction_status": "SANITIZED",
                    "id": model.get("id"),
                    "pricing": dict(pricing),
                }
                try:
                    sanitized_model["request_pricing_basis"] = (
                        OpenRouterClient.request_pricing_basis(pricing)
                    )
                except ValueError:
                    pass
                models.append(sanitized_model)
            model_snapshots.append(
                {
                    "origin": "SANDBOX",
                    "redaction_status": "SANITIZED",
                    "logical_request_id": event.get("logical_request_id"),
                    "observed_at": event.get("observed_at"),
                    "models": models,
                    "selected_models": event.get("selected_models", []),
                }
            )
            continue
        receipt = event.get("source_receipt")
        if not isinstance(receipt, dict):
            continue
        sanitized: dict[str, Any] = {
            "origin": "SANDBOX",
            "redaction_status": "SANITIZED",
            "source_receipt": receipt,
            "prompt_sha256": event.get("prompt_sha256"),
            "outcome": receipt.get("outcome"),
        }
        for field in (
            "completion_sha256",
            "provider_generation_id_source",
            "model",
            "prompt_tokens",
            "completion_tokens",
            "send_at",
            "response_observed_at",
        ):
            value = event.get(field)
            if value is not None:
                sanitized[field] = value
        observations.append(sanitized)
    return {
        "schema": "meterproof.p1_sandbox_app_observations.v1",
        "origin": "SANDBOX",
        "redaction_status": "SANITIZED",
        "model_allowlist_snapshots": model_snapshots,
        "observations": observations,
    }


def _write_sanitized_snapshot(
    app_ledger: Path,
    model_candidates: list[dict[str, Any]],
    output_dir: Path = SANDBOX_ROOT,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    snapshot = sanitize_app_ledger(app_ledger)
    snapshot["live_free_model_candidates"] = [
        {
            "origin": "SANDBOX",
            "redaction_status": "SANITIZED",
            **candidate,
        }
        for candidate in model_candidates
    ]
    schema = json.loads(
        (ROOT / "contracts" / "jsonschema" / "source_receipt.v1.schema.json").read_text(
            encoding="utf-8"
        )
    )
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    for record in snapshot["observations"]:
        validator.validate(record["source_receipt"])
    destination = output_dir / "p1.1_app_observations.json"
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(destination)

    manifest_lines: list[str] = []
    for path in sorted(output_dir.iterdir()):
        if not path.is_file() or path.name == "MANIFEST.sha256":
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest_lines.append(f"{digest}  {path.name}")
    manifest = output_dir / "MANIFEST.sha256"
    manifest.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
    return destination


def _write_raw_summary(path: Path, summary: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(json_safe(summary), indent=2, sort_keys=True) + "\n").encode("utf-8")
    descriptor = os.open(path, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    try:
        view = memoryview(encoded)
        while view:
            written = os.write(descriptor, view)
            if written <= 0:
                raise OSError("raw summary write made no progress")
            view = view[written:]
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _result_summary(case_id: str, result: Any) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "logical_request_id": result.logical_request_id,
        "provider_attempt_ids": list(result.provider_attempt_ids),
        "outcomes": list(result.outcomes),
        "provider_generation_ids": list(result.provider_generation_ids),
        "status": result.status,
    }


def _usage_delta_status(
    client: OpenRouterClient,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> tuple[bool | None, dict[str, tuple[Any, Any]]]:
    if before is None or after is None or before.get("usage") is None or after.get("usage") is None:
        return None, {}
    delta = client.usage_delta(before, after)
    return bool(delta), delta


def run_live_session() -> int:
    run_id = uuid.uuid4().hex
    app_ledger_path = DEFAULT_APP_LEDGER.parent / f"app_p1_1_{run_id}.jsonl"
    session_summary_path = DEFAULT_APP_LEDGER.parent / f"summary_p1_1_{run_id}.json"
    try:
        client = OpenRouterClient.from_env_file()
    except KeyNotReady:
        print("STATUS=KEY_NOT_READY; offline P1 work must finish before owner action")
        return 3

    app = SpikeApp(client, JsonlEvidenceLedger(app_ledger_path))
    key_before: dict[str, Any] | None = None
    key_after: dict[str, Any] | None = None
    candidates: list[dict[str, Any]] = []
    selected: list[str] = []
    cases: list[dict[str, Any]] = []
    status = "LIVE_IN_PROGRESS"
    stop_reason: str | None = None
    usage_delta: bool | None = None
    usage_delta_fields: dict[str, Any] = {}
    started_at = utc_timestamp()

    try:
        key_before = client.get_key_reading()
        if key_before.get("usage") is None:
            raise OpenRouterClientError("pre-session key reading lacked monetary usage")
        catalog = client.get_models()
        client.free_model_allowlist(catalog)
        candidates = _free_candidates(catalog)
        try:
            selected = client.select_fallback_models()
        except NoAllowedFreeModels:
            status = "NO_FREE_MODEL_ALLOWLIST"
            stop_reason = "No preferred model passed the live free-only zero-pricing checks."
        if selected:
            for index in range(1, 4):
                result = app.handle_request(
                    L1_L2_L4_PROMPT,
                    max_tokens=32,
                    timeout=20.0,
                )
                cases.append(_result_summary(f"L1-{index}", result))

            for index in range(1, 3):
                result = app.handle_request(
                    L1_L2_L4_PROMPT,
                    max_tokens=32,
                    timeout=20.0,
                    retry_limit=0,
                    discard_successful_responses=1,
                )
                cases.append(_result_summary(f"L2-{index}", result))

            for index in range(1, 4):
                result = app.handle_request(
                    L3_PROMPT,
                    max_tokens=2000,
                    timeout=2.0,
                    retry_limit=0,
                )
                cases.append(_result_summary(f"L3-{index}", result))

            for index in range(1, 3):
                result = app.handle_request(
                    L1_L2_L4_PROMPT,
                    max_tokens=32,
                    timeout=30.0,
                    stream=True,
                    stop_after_generation_id=True,
                )
                cases.append(_result_summary(f"L4-{index}", result))

            status = "LIVE_OBSERVATIONS_COMPLETE"
    except RequestCapExceeded:
        status = "STOP_REQUEST_CAP"
        stop_reason = "The configured or live request cap blocked a dispatch."
    except NoAllowedFreeModels:
        status = "NO_FREE_MODEL_ALLOWLIST"
        candidates = client.free_model_candidates
        stop_reason = "No preferred model passed the live free-only zero-pricing checks."
    except OpenRouterClientError as error:
        status = "STOP_PROVIDER_GUARD"
        stop_reason = type(error).__name__
    finally:
        if key_before is not None and key_after is None:
            try:
                key_after = client.get_key_reading()
            except OpenRouterClientError as error:
                if not status.startswith("STOP_"):
                    stop_reason = f"post_session_key_read_{type(error).__name__}"
                    status = "STOP_POST_SESSION_KEY_READ"
        if key_before is not None and key_after is not None:
            usage_delta, usage_delta_fields = _usage_delta_status(client, key_before, key_after)
            if usage_delta is None and not status.startswith("STOP_"):
                status = "STOP_KEY_USAGE_UNAVAILABLE"
                stop_reason = "Monetary key usage is missing from a session reading."
            elif usage_delta and not status.startswith("STOP_"):
                status = "STOP_KEY_USAGE_DELTA"
                stop_reason = "Monetary key usage changed during the session."

        snapshot_path = _write_sanitized_snapshot(app_ledger_path, candidates)
        summary = {
            "status": status,
            "run_id": run_id,
            "started_at": started_at,
            "finished_at": utc_timestamp(),
            "selected_models": selected,
            "key_usage_before": key_before,
            "key_usage_after": key_after,
            "usage_delta": usage_delta,
            "usage_delta_fields": usage_delta_fields,
            "request_count_used": client.request_count,
            "request_cap": client.request_cap,
            "cases": cases,
            "app_ledger_file": app_ledger_path.name,
            "request_ledger_file": Path(DEFAULT_REQUEST_LEDGER).name,
            "sanitized_snapshot": str(snapshot_path.relative_to(ROOT)),
            "stop_reason": stop_reason,
        }
        _write_raw_summary(session_summary_path, summary)

    public_summary = {
        "status": status,
        "request_count_used": client.request_count,
        "request_cap": client.request_cap,
        "usage_before": key_before.get("usage") if key_before else None,
        "usage_after": key_after.get("usage") if key_after else None,
        "usage_delta": usage_delta,
        "usage_delta_fields": usage_delta_fields,
        "free_model_candidates": candidates,
        "selected_models": selected,
        "cases": cases,
    }
    print(json.dumps(public_summary, sort_keys=True))
    if status.startswith("STOP"):
        return 4
    if status == "NO_FREE_MODEL_ALLOWLIST":
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(run_live_session())
