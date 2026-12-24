"""Shared validation and coverage behavior for source adapters."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from datetime import datetime
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any, Literal


class ExceptionCode(str, Enum):
    """Stable, enumerated adapter failures and evidence exclusions."""

    INVALID_JSON = "INVALID_JSON"
    INVALID_SNAPSHOT = "INVALID_SNAPSHOT"
    INVALID_CSV_ENCODING = "INVALID_CSV_ENCODING"
    INVALID_CSV_HEADER = "INVALID_CSV_HEADER"
    INVALID_CSV_ROW = "INVALID_CSV_ROW"
    INVALID_TIMESTAMP = "INVALID_TIMESTAMP"
    INVALID_DECIMAL = "INVALID_DECIMAL"
    COVERAGE_WRITE_FAILED = "COVERAGE_WRITE_FAILED"
    MISSING_EXPECTED_SEGMENT = "MISSING_EXPECTED_SEGMENT"
    UNKNOWN_PROVIDER_OUTCOME = "UNKNOWN_PROVIDER_OUTCOME"
    PROVIDER_METADATA_NOT_FOUND = "PROVIDER_METADATA_NOT_FOUND"


class AdapterError(ValueError):
    """A validation error whose code is part of the adapter contract."""

    def __init__(self, code: ExceptionCode) -> None:
        self.code = code
        super().__init__(code.value)


_TIMESTAMP_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
    r"(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)


def validate_timestamp(value: object) -> str:
    """Return an RFC 3339 timestamp unchanged, or raise a coded error."""
    if not isinstance(value, str) or not _TIMESTAMP_PATTERN.fullmatch(value):
        raise AdapterError(ExceptionCode.INVALID_TIMESTAMP)
    try:
        datetime.fromisoformat(value)
    except ValueError as exc:
        raise AdapterError(ExceptionCode.INVALID_TIMESTAMP) from exc
    return value


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ensure_coverage_destination_is_distinct(
    coverage_path: Path, input_paths: Iterable[Path]
) -> None:
    """Prevent a caller from replacing an adapter input with its coverage file."""
    try:
        destination = coverage_path.resolve()
        inputs = (path.resolve() for path in input_paths)
        if any(destination == source for source in inputs):
            raise AdapterError(ExceptionCode.COVERAGE_WRITE_FAILED)
    except OSError as exc:
        raise AdapterError(ExceptionCode.COVERAGE_WRITE_FAILED) from exc


def read_json_bytes(path: Path) -> tuple[bytes, Any]:
    """Read JSON with exact decimal parsing and without echoing source data."""
    try:
        payload = path.read_bytes()
    except OSError as exc:
        raise AdapterError(ExceptionCode.INVALID_JSON) from exc

    try:
        parsed = json.loads(
            payload.decode("utf-8"),
            parse_float=Decimal,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise AdapterError(ExceptionCode.INVALID_JSON) from exc
    return payload, parsed


def _reject_json_constant(value: str) -> None:
    del value
    raise ValueError("non-standard JSON number")


def write_coverage_json(path: Path, coverage: Mapping[str, Any]) -> None:
    """Write stable, sanitized coverage JSON at the caller-provided path."""
    try:
        path.write_text(
            json.dumps(coverage, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise AdapterError(ExceptionCode.COVERAGE_WRITE_FAILED) from exc


def build_coverage(
    *,
    source_kind: Literal["PROVIDER", "INVOICE"],
    origin: Literal["SANDBOX", "SYNTHETIC"],
    expected_segments: Iterable[str],
    received_segments: Iterable[str],
    exclusions: list[dict[str, Any]],
    source_timestamps: list[dict[str, str | None]],
    file_sha256: str,
) -> dict[str, Any]:
    expected = sorted(set(expected_segments))
    received = sorted(set(received_segments))
    missing = sorted(set(expected) - set(received))
    all_exclusions = list(exclusions)
    all_exclusions.extend(
        {
            "segment_id": segment_id,
            "exception_code": ExceptionCode.MISSING_EXPECTED_SEGMENT.value,
            "reason": "Expected source segment was not received.",
        }
        for segment_id in missing
    )

    if missing:
        evidence_state = "INCOMPLETE"
    elif any(
        item.get("exception_code")
        in {
            ExceptionCode.UNKNOWN_PROVIDER_OUTCOME.value,
            ExceptionCode.PROVIDER_METADATA_NOT_FOUND.value,
        }
        for item in all_exclusions
    ):
        evidence_state = "UNDETERMINED"
    else:
        evidence_state = "COMPLETE"

    return {
        "schema": "meterproof.source-coverage.v1",
        "source_kind": source_kind,
        "origin": origin,
        "evidence_state": evidence_state,
        "segments": {
            "expected": expected,
            "received": received,
            "missing": missing,
        },
        "exclusions": all_exclusions,
        "source_timestamps": source_timestamps,
        "file_sha256": file_sha256,
    }
