"""CLI for the P2 source-manifest writer."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import psycopg

from tools.meterproof.freeze_manifest import freeze_manifest, write_manifest_outputs
from tools.meterproof.manifest_support import ManifestError, _require_external_path


def _load_request(path_value: str | Path, project_root: Path) -> dict[str, Any]:
    request_path = _require_external_path(path_value, project_root)
    try:
        request = json.loads(request_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManifestError("manifest request file cannot be read as JSON") from exc
    if not isinstance(request, dict):
        raise ManifestError("manifest request must be a JSON object")
    return request


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request-json", required=True)
    parser.add_argument("--manifest-output", required=True)
    parser.add_argument("--oracle-export-output", required=True)
    parser.add_argument("--sealed-bundle-output")
    args = parser.parse_args(argv)
    project_root = Path(__file__).resolve().parents[2]

    database_url = os.getenv("METERPROOF_DATABASE_URL")
    if not database_url:
        parser.error("METERPROOF_DATABASE_URL must point to the local database")
    database_url = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    request = _load_request(args.request_json, project_root)
    if args.sealed_bundle_output:
        request["include_snapshot"] = True
    try:
        with psycopg.connect(database_url) as connection:
            frozen = freeze_manifest(connection, **request)
        write_manifest_outputs(
            frozen,
            manifest_path=args.manifest_output,
            oracle_export_path=args.oracle_export_output,
            project_root=project_root,
        )
        if args.sealed_bundle_output:
            from core.replay.seal_snapshot import seal_frozen

            target = _require_external_path(args.sealed_bundle_output, project_root)
            seal_frozen(frozen, target, project_root)
    except (ManifestError, psycopg.Error) as exc:
        print(f"manifest freeze failed: {type(exc).__name__}", file=sys.stderr)
        return 1
    print(
        f"manifest_sha256={frozen.manifest['manifest_sha256']} "
        f"cases={len(frozen.manifest['candidate_receipt_ids'])} "
        f"receipts={len(frozen.manifest['receipt_ids'])}"
    )
    return 0
