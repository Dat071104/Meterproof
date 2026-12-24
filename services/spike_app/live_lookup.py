"""Owner-local P1.2 generation metadata lookup runner."""

from __future__ import annotations

import json
import os
import sys
import time
import uuid
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import jsonschema  # type: ignore[import-untyped]

from services.spike_app.client_support import (
    DEFAULT_REQUEST_LEDGER,
    ProviderHTTPError,
    ProviderTransportError,
    RequestCapExceeded,
    json_safe,
    utc_timestamp,
)
from services.spike_app.openrouter_client import OpenRouterClient, OpenRouterClientError
from services.spike_app.provider_evidence import (
    GENERATION_METADATA_DOC_READ_DATE,
    GENERATION_METADATA_DOC_URL,
    build_provider_evidence,
    unknown_lookup_record,
    unknown_timeout_record,
)

ROOT = Path(__file__).resolve().parents[2]
APP_SNAPSHOT = ROOT / "tests" / "fixtures" / "p1_sandbox" / "p1.1_app_observations.json"
FIXTURE_DIR = ROOT / "tests" / "fixtures" / "p1_sandbox"
SCHEMA_PATH = ROOT / "contracts" / "jsonschema" / "source_receipt.v1.schema.json"
EVIDENCE_DIR = Path(r"D:\DATA_ENGINEER\METERPROOF\.meterproof\evidence\p1")
P1_1_SUMMARY = EVIDENCE_DIR / "summary_p1_1_a025cfcf4ad1471daf642e0ef4777e48.json"
L5_GENERATION_ID = "gen-0000000000-meterproof-l5-20261121"
MAX_LOOKUP_ATTEMPTS = 4
LOOKUP_WAIT_SECONDS = (5.0, 10.0, 20.0, 40.0)
RETRYABLE_HTTP_STATUS = {429, 500, 502, 503, 504, 524, 529}


@dataclass(frozen=True)
class GenerationLookupResult:
    metadata: Mapping[str, Any] | None
    attempts: int
    statuses: tuple[str, ...]
    reason_code: str | None


class NonZeroProviderCost(RuntimeError):
    """The free-only P1.2 session observed an amount above zero."""


def is_nonzero_provider_cost(record: Mapping[str, Any]) -> bool:
    cost = record.get("known_provider_cost_usd")
    return cost is not None and Decimal(str(cost)) != Decimal(0)


def lookup_generation_with_retry(
    fetch: Callable[[str], Mapping[str, Any]],
    generation_id: str,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> GenerationLookupResult:
    """Try once after each documented 5/10/20/40-second wait, at most four calls."""
    statuses: list[str] = []
    for wait_seconds in LOOKUP_WAIT_SECONDS:
        sleep(wait_seconds)
        try:
            metadata = fetch(generation_id)
            return GenerationLookupResult(metadata, len(statuses) + 1, tuple(statuses), None)
        except ProviderHTTPError as error:
            statuses.append(f"http_{error.status}")
            if error.status == 404:
                continue
            if error.status in RETRYABLE_HTTP_STATUS:
                continue
            raise
        except ProviderTransportError as error:
            statuses.append("transport_timeout" if error.timed_out else "transport_error")
            continue

    if statuses and all(status == "http_404" for status in statuses):
        reason_code = "metadata_not_found_after_four_tries"
    else:
        reason_code = "metadata_lookup_transient_exhausted"
    return GenerationLookupResult(None, len(statuses), tuple(statuses), reason_code)


def count_dispatches(path: Path) -> int:
    if not path.exists():
        return 0
    count = 0
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"request ledger line {line_number} is invalid JSON") from error
        if isinstance(record, dict) and record.get("event") == "DISPATCH":
            count += 1
    return count


def request_deltas_reconcile(
    *,
    request_count_start: int,
    request_count_end: int,
    ledger_count_start: int,
    ledger_count_end: int,
) -> bool:
    return (request_count_end - request_count_start) == (ledger_count_end - ledger_count_start)


def _read_app_snapshot(
    path: Path = APP_SNAPSHOT,
    *,
    case_map: Mapping[str, str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    snapshot = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    observations = snapshot.get("observations") if isinstance(snapshot, dict) else None
    if not isinstance(observations, list):
        raise TypeError("P1.1 app snapshot observations were malformed")
    if case_map is None:
        p1_1_summary = json.loads(P1_1_SUMMARY.read_text(encoding="utf-8"))
        summary_cases = p1_1_summary.get("cases") if isinstance(p1_1_summary, dict) else None
        if not isinstance(summary_cases, list):
            raise TypeError("P1.1 external safe summary cases were malformed")
        case_map = {}
        for case in summary_cases:
            if not isinstance(case, dict):
                raise TypeError("P1.1 external safe summary contains a malformed case")
            case_id = case.get("case_id")
            logical_id = case.get("logical_request_id")
            if not isinstance(case_id, str) or not isinstance(logical_id, str):
                continue
            case_map[logical_id] = case_id.split("-", maxsplit=1)[0]

    links: dict[str, dict[str, Any]] = {}
    unlinked: set[str] = set()
    unknowns: list[dict[str, Any]] = []
    successful_rows: list[dict[str, Any]] = []

    for row in observations:
        if not isinstance(row, dict):
            raise TypeError("P1.1 app snapshot contains a malformed observation")
        outcome = row.get("outcome")
        receipt = row.get("source_receipt")
        if not isinstance(receipt, dict):
            raise TypeError("P1.1 app observation lacks a source receipt")
        if outcome == "UNKNOWN_PROVIDER_OUTCOME":
            unknowns.append(unknown_timeout_record(row))
            continue
        if outcome != "APP_OBSERVED_SUCCESS":
            continue

        generation_id = receipt.get("provider_generation_id")
        generation_source = row.get("provider_generation_id_source")
        if not isinstance(generation_id, str) or generation_source not in {
            "response_header:X-Generation-Id",
            "stream_event.id",
        }:
            continue
        logical_id = receipt.get("logical_request_id")
        attempt_id = receipt.get("provider_attempt_id")
        if not isinstance(logical_id, str) or not isinstance(attempt_id, str):
            raise TypeError("P1.1 success is missing its logical or attempt ID")

        link = {
            "generation_id": generation_id,
            "logical_request_id": logical_id,
            "provider_attempt_id": attempt_id,
            "tenant_id": receipt.get("tenant_id"),
            "app_model": row.get("model"),
            "occurred_at_fallback": row.get("response_observed_at") or receipt.get("occurred_at"),
            "stream_complete": row.get("stream_complete"),
        }
        previous = links.get(generation_id)
        if previous is not None and previous != link:
            unlinked.add(generation_id)
            links.pop(generation_id, None)
        elif generation_id not in unlinked:
            links[generation_id] = link
        successful_rows.append(link)

    if len(links) + len(unlinked) != len({row["generation_id"] for row in successful_rows}):
        raise ValueError("generation ID linkage could not be reconciled")
    if unlinked:
        raise ValueError("a P1.1 generation ID linked to multiple app attempts")

    cases = []
    counts_by_logical: Counter[str] = Counter(link["logical_request_id"] for link in links.values())
    for link in links.values():
        logical_count = counts_by_logical[link["logical_request_id"]]
        known_case = case_map.get(link["logical_request_id"])
        if known_case in {"L1", "L2", "L4"}:
            case_id = known_case
        elif logical_count > 1:
            case_id = "L2"
        elif link["stream_complete"] is False:
            case_id = "L4"
        else:
            case_id = "L1"
        cases.append({**link, "case_id": case_id})
    return cases, unknowns


def _safe_key_reading(reading: Mapping[str, Any]) -> dict[str, Any]:
    return json_safe(dict(reading))


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    payload = json.dumps(json_safe(dict(value)), indent=2, sort_keys=True) + "\n"
    temporary.write_text(payload, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def _write_manifest(paths: list[Path]) -> None:
    import hashlib

    manifest = FIXTURE_DIR / "MANIFEST.sha256"
    entries = {
        line.split("  ", 1)[1]: line.split("  ", 1)[0]
        for line in manifest.read_text(encoding="utf-8").splitlines()
        if "  " in line
    }
    for path in paths:
        entries[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest.write_text(
        "".join(f"{entries[name]}  {name}\n" for name in sorted(entries)),
        encoding="utf-8",
        newline="\n",
    )


def _validate_provider_receipts(records: list[dict[str, Any]]) -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator_type = jsonschema.validators.validator_for(schema)
    validator_type.check_schema(schema)
    validator = validator_type(schema, format_checker=jsonschema.FormatChecker())
    for record in records:
        validator.validate(record["source_receipt"])


def run_live_session() -> int:
    run_id = uuid.uuid4().hex
    started_at = utc_timestamp()
    client = OpenRouterClient.from_env_file()
    ledger_path = Path(DEFAULT_REQUEST_LEDGER)
    request_count_start = client.request_count
    ledger_count_start = count_dispatches(ledger_path)
    key_before: dict[str, Any] | None = None
    key_after: dict[str, Any] | None = None
    results: dict[str, GenerationLookupResult] = {}
    records: list[dict[str, Any]] = []
    unknowns: list[dict[str, Any]] = []
    status = "IN_PROGRESS"
    stop_reason: str | None = None
    usage_delta: dict[str, tuple[Any, Any]] | None = None
    dispatch_count_end: int | None = None
    post_key_check_started = False

    try:
        links, unknowns = _read_app_snapshot()
        key_before = client.get_key_reading()
        if key_before.get("usage") is None:
            raise OpenRouterClientError("pre-session key reading lacked monetary usage")
        if (
            client.request_count + (len(links) * MAX_LOOKUP_ATTEMPTS) + MAX_LOOKUP_ATTEMPTS + 1
            > client.request_cap
        ):
            raise RequestCapExceeded("P1.2 maximum lookup plan exceeds the effective request cap")

        for link in links:
            generation_id = link["generation_id"]
            result = lookup_generation_with_retry(client.get_generation, generation_id)
            results[generation_id] = result
            if result.metadata is None:
                unknowns.append(
                    unknown_lookup_record(
                        case_id=link["case_id"],
                        generation_id=generation_id,
                        logical_request_id=link["logical_request_id"],
                        provider_attempt_id=link["provider_attempt_id"],
                        reason_code=result.reason_code or "generation_metadata_unavailable",
                    )
                )
                continue
            records.append(
                build_provider_evidence(
                    result.metadata,
                    generation_id=generation_id,
                    logical_request_id=link["logical_request_id"],
                    provider_attempt_id=link["provider_attempt_id"],
                    occurred_at_fallback=link["occurred_at_fallback"],
                    observed_at=utc_timestamp(),
                    tenant_id=link["tenant_id"],
                    app_model=link["app_model"],
                )
            )
            if is_nonzero_provider_cost(records[-1]):
                raise NonZeroProviderCost("nonzero generation total_cost observed")

        l5_result = lookup_generation_with_retry(client.get_generation, L5_GENERATION_ID)
        results[L5_GENERATION_ID] = l5_result
        if l5_result.metadata is None:
            unknowns.append(
                unknown_lookup_record(
                    case_id="L5",
                    generation_id=L5_GENERATION_ID,
                    logical_request_id=None,
                    provider_attempt_id=None,
                    reason_code=l5_result.reason_code or "generation_metadata_unavailable",
                )
            )
        else:
            records.append(
                build_provider_evidence(
                    l5_result.metadata,
                    generation_id=L5_GENERATION_ID,
                    logical_request_id=None,
                    provider_attempt_id=None,
                    occurred_at_fallback=utc_timestamp(),
                    observed_at=utc_timestamp(),
                    app_model=None,
                )
            )
            if is_nonzero_provider_cost(records[-1]):
                raise NonZeroProviderCost("nonzero generation total_cost observed")
            unknowns.append(
                {
                    "case_id": "L5",
                    "logical_request_id": None,
                    "provider_attempt_id": None,
                    "provider_generation_id": L5_GENERATION_ID,
                    "source_outcome": records[-1]["outcome"],
                    "resolution": "UNDETERMINED",
                    "reason_code": "synthetic_id_unexpectedly_resolved_unlinked",
                    "known_provider_cost_usd": records[-1]["known_provider_cost_usd"],
                    "origin": "SANDBOX",
                    "redaction_status": "SANITIZED",
                }
            )

        _validate_provider_receipts(records)
        post_key_check_started = True
        key_after = client.get_key_reading()
        if key_after.get("usage") is None:
            raise OpenRouterClientError("post-session key reading lacked monetary usage")
        usage_delta = client.usage_delta(key_before, key_after)
        if usage_delta:
            status = "STOP_KEY_USAGE_DELTA"
            stop_reason = "Monetary key usage changed during P1.2."
        else:
            status = "P1_2_LOOKUPS_COMPLETE"
    except NonZeroProviderCost as error:
        stop_reason = type(error).__name__
        status = "STOP_PROVIDER_SPEND"
    except jsonschema.exceptions.ValidationError as error:
        stop_reason = type(error).__name__
        status = "STOP_SOURCE_RECEIPT_SCHEMA"
    except (OpenRouterClientError, TypeError, ValueError) as error:
        stop_reason = type(error).__name__
        if isinstance(error, RequestCapExceeded):
            status = "STOP_REQUEST_CAP"
        elif post_key_check_started and key_after is None:
            status = "STOP_POST_SESSION_KEY_READ"
        else:
            status = "STOP_PROVIDER_GUARD"
    finally:
        if key_before is not None and key_after is None and not post_key_check_started:
            post_key_check_started = True
            try:
                key_after = client.get_key_reading()
            except OpenRouterClientError as error:
                stop_reason = f"post_session_key_read_{type(error).__name__}"
                status = "STOP_POST_SESSION_KEY_READ"
        if key_before is not None and key_after is not None:
            usage_delta = client.usage_delta(key_before, key_after)
            if usage_delta:
                status = "STOP_KEY_USAGE_DELTA"
                stop_reason = "Monetary key usage changed during P1.2."
        dispatch_count_end = count_dispatches(ledger_path)

    request_count_end = client.request_count
    ledger_delta = dispatch_count_end - ledger_count_start
    request_ledger_reconciled = request_deltas_reconcile(
        request_count_start=request_count_start,
        request_count_end=request_count_end,
        ledger_count_start=ledger_count_start,
        ledger_count_end=dispatch_count_end,
    )
    if not request_ledger_reconciled:
        status = "STOP_REQUEST_LEDGER_MISMATCH"
        stop_reason = "OpenRouter request counter did not reconcile to DISPATCH records."

    summary = {
        "status": status,
        "run_id": run_id,
        "started_at": started_at,
        "finished_at": utc_timestamp(),
        "lookup_results": {
            generation_id: {
                "attempts": result.attempts,
                "statuses": list(result.statuses),
                "found": result.metadata is not None,
                "reason_code": result.reason_code,
            }
            for generation_id, result in results.items()
        },
        "key_usage_before": _safe_key_reading(key_before) if key_before else None,
        "key_usage_after": _safe_key_reading(key_after) if key_after else None,
        "usage_delta": json_safe(usage_delta) if usage_delta is not None else None,
        "request_count_start": request_count_start,
        "request_count_end": request_count_end,
        "request_cap": client.request_cap,
        "request_dispatch_delta": ledger_delta,
        "request_ledger_reconciled": request_ledger_reconciled,
        "provider_record_count": len(records),
        "unknown_item_count": len(unknowns),
        "stop_reason": stop_reason,
    }
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    _write_json(EVIDENCE_DIR / f"summary_p1_2_{run_id}.json", summary)

    if status == "P1_2_LOOKUPS_COMPLETE":
        snapshot = {
            "schema": "meterproof.p1.provider-evidence.v1",
            "origin": "SANDBOX",
            "redaction_status": "SANITIZED",
            "source_endpoint": "GET /api/v1/generation?id=<id>",
            "documentation_url": GENERATION_METADATA_DOC_URL,
            "documentation_read_date": GENERATION_METADATA_DOC_READ_DATE,
            "looked_up_generation_ids": sorted(results),
            "metadata_fields_included": [
                "model",
                "provider_name",
                "tokens_prompt",
                "tokens_completion",
                "native_tokens_prompt",
                "native_tokens_completion",
                "total_cost",
                "finish_reason",
                "cancelled",
                "latency",
                "generation_time",
                "created_at",
            ],
            "records": records,
        }
        linked_ids = [record["provider_generation_id"] for record in records]
        unknown_register = {
            "schema": "meterproof.p1.unknown-register.v1",
            "origin": "SANDBOX",
            "redaction_status": "SANITIZED",
            "unresolved_items": unknowns,
        }
        coverage = {
            "schema": "meterproof.p1.coverage-manifest.v1",
            "origin": "SANDBOX",
            "redaction_status": "SANITIZED",
            "tenant_id": "meterproof-spike-sandbox",
            "billing_period_id": "2026-11-01_UTC",
            "period_start_inclusive": "2026-11-01T00:00:00Z",
            "period_end_exclusive": "2026-12-01T00:00:00Z",
            "provider_metadata_source": "GET /api/v1/generation",
            "covered_generation_ids": linked_ids,
            "looked_up_generation_ids": sorted(results),
            "linked_attempt_ids": sorted(
                record["provider_attempt_id"]
                for record in records
                if record["provider_attempt_id"] is not None
            ),
            "unresolved_generation_ids": sorted(
                item["provider_generation_id"]
                for item in unknowns
                if item["provider_generation_id"] is not None
            ),
            "covered_observations": {
                "linked_p1_1_generation_ids": len(links),
                "provider_metadata_records": len(records),
                "l3_timeouts": sum(item["case_id"] == "L3" for item in unknowns),
                "l5_negative_lookup": sum(item["case_id"] == "L5" for item in unknowns),
            },
            "not_covered": [
                "account_aggregate_usage_as_per_attempt_cost",
                "invoice_records",
                "nonzero_provider_cost_evidence",
                "other_provider_accounts_or_providers",
                "provider records without a captured P1.1 generation ID",
            ],
            "scope_note": "Per-generation cost comes only from numeric generation metadata total_cost.",
        }
        _write_json(FIXTURE_DIR / "provider_evidence_snapshot.json", snapshot)
        _write_json(FIXTURE_DIR / "coverage_manifest.json", coverage)
        _write_json(FIXTURE_DIR / "unknown_register.json", unknown_register)
        _write_manifest(
            [
                FIXTURE_DIR / "provider_evidence_snapshot.json",
                FIXTURE_DIR / "coverage_manifest.json",
                FIXTURE_DIR / "unknown_register.json",
            ]
        )

    public_summary = {
        "status": status,
        "request_count_end": request_count_end,
        "request_cap": client.request_cap,
        "request_dispatch_delta": ledger_delta,
        "provider_record_count": len(records),
        "unknown_item_count": len(unknowns),
        "usage_delta": json_safe(usage_delta) if usage_delta is not None else None,
        "stop_reason": stop_reason,
    }
    print(json.dumps(public_summary, sort_keys=True))
    return 0 if status == "P1_2_LOOKUPS_COMPLETE" else 4


if __name__ == "__main__":
    sys.exit(run_live_session())
