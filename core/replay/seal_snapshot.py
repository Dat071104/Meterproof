"""Seal freezer outputs captured in its single repeatable-read transaction."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
from pathlib import Path
from typing import Any

import jsonschema  # type: ignore[import-untyped]

from core.replay.sealed_bundle import BundleError, seal_files
from tools.meterproof.freeze_manifest import dbt_vars_for_manifest, verify_manifest_sha256


def seal_frozen(frozen: Any, destination: Path, project_root: Path) -> str:
    if frozen.snapshot_export is None:
        raise BundleError("snapshot export required from the freezer transaction")
    manifest = frozen.manifest
    verify_manifest_sha256(manifest)
    payload = {
        "schema": "meterproof.sealed-snapshot.v1",
        "source_manifest": manifest,
        "tables": {k: v for k, v in frozen.snapshot_export.items() if k != "postgres_version"},
        "oracle_export": frozen.oracle_receipt_export,
        "dbt_vars": dbt_vars_for_manifest(manifest),
        "environment": {
            "python": platform.python_version(),
            "postgres": frozen.snapshot_export["postgres_version"],
            "dbt": importlib.metadata.version("dbt-core"),
            "lock_sha256": hashlib.sha256((project_root / "uv.lock").read_bytes()).hexdigest(),
        },
        "stream_comparison": "NOT_RUN",
    }
    schema = json.loads(
        (project_root / "contracts/jsonschema/sealed_manifest_bundle.v1.schema.json").read_bytes()
    )
    jsonschema.Draft202012Validator(schema).validate(payload)
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), default=str, allow_nan=False
    ).encode()
    return seal_files(
        destination,
        {"snapshot.json": encoded},
        metadata={k: payload[k] for k in ("source_manifest", "environment", "stream_comparison")},
    )
