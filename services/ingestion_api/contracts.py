"""Frozen receipt validation and canonical payload hashing for the private API."""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import jsonschema  # type: ignore[import-untyped]


class ReceiptValidationError(ValueError):
    """The supplied object does not satisfy the frozen v1 receipt schema."""


@lru_cache(maxsize=1)
def _receipt_validator() -> Any:
    repo_root = Path(__file__).resolve().parents[2]
    schema_path = repo_root / "contracts" / "jsonschema" / "source_receipt.v1.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(
        schema,
        format_checker=jsonschema.FormatChecker(),
    )


def validate_source_receipt(value: Any) -> None:
    try:
        _receipt_validator().validate(value)
    except jsonschema.exceptions.ValidationError as exc:
        raise ReceiptValidationError from exc


def canonical_payload_sha256(value: dict[str, Any]) -> str:
    canonical = json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()
