"""Export canonical raw candidate rows from the dbt materialized mart."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from core.comparator import canonical_sha256
from tools.meterproof.freeze_manifest import ManifestError, dbt_vars_for_manifest

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class CandidateExportError(ValueError):
    """The dbt artifact or output does not match the frozen candidate scope."""


def export_candidate(
    connection: psycopg.Connection[Any],
    *,
    manifest: Mapping[str, Any],
    dbt_manifest_path: str | Path,
) -> dict[str, Any]:
    """Read and canonicalize the materialized mart rows for one verified manifest."""
    dbt_vars_for_manifest(manifest)
    manifest_sha256 = manifest["manifest_sha256"]
    candidate_ids = manifest["candidate_receipt_ids"]
    expected_case_ids = set(candidate_ids)
    target_manifest = Path(dbt_manifest_path).expanduser().resolve(strict=True)
    try:
        artifact = json.loads(target_manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CandidateExportError("dbt target manifest cannot be read as JSON") from exc
    if not isinstance(artifact, dict) or not isinstance(artifact.get("nodes"), dict):
        raise CandidateExportError("dbt target manifest has no node map")
    model_nodes = [
        node
        for node in artifact["nodes"].values()
        if isinstance(node, dict)
        and node.get("resource_type") == "model"
        and node.get("name") == "mart_candidate"
    ]
    if len(model_nodes) != 1:
        raise CandidateExportError(
            "dbt target manifest must identify exactly one mart_candidate model"
        )
    model = model_nodes[0]
    schema_name = model.get("schema")
    relation_name = model.get("alias")
    if (
        not isinstance(schema_name, str)
        or _IDENTIFIER_RE.fullmatch(schema_name) is None
        or not isinstance(relation_name, str)
        or _IDENTIFIER_RE.fullmatch(relation_name) is None
    ):
        raise CandidateExportError("mart_candidate relation names are not safe SQL identifiers")

    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            f'SELECT case_id, origin, facts FROM "{schema_name}"."{relation_name}" ORDER BY case_id'
        )
        source_rows = cursor.fetchall()
    rows: list[dict[str, Any]] = []
    for source_row in source_rows:
        case_id = source_row.get("case_id")
        origin = source_row.get("origin")
        facts = source_row.get("facts")
        if (
            not isinstance(case_id, str)
            or case_id not in expected_case_ids
            or origin != manifest.get("origin")
            or not isinstance(facts, dict)
        ):
            raise CandidateExportError("mart_candidate has a row outside the frozen case scope")
        rows.append({"case_id": case_id, "origin": origin, "facts": facts})

    if {row["case_id"] for row in rows} != expected_case_ids or len(rows) != len(expected_case_ids):
        raise CandidateExportError("mart_candidate rows do not match the frozen candidate case set")
    candidate_digest = canonical_sha256(rows)
    return {
        "schema": "meterproof.p2.sql-candidate.v1",
        "manifest_sha256": manifest_sha256,
        "candidate_digest": candidate_digest,
        "rows": rows,
    }


def write_candidate_output(
    candidate: Mapping[str, Any], *, output_path: str | Path, project_root: str | Path
) -> None:
    root = Path(project_root).resolve(strict=True)
    target = Path(output_path).expanduser().resolve()
    try:
        target.relative_to(root)
    except ValueError:
        pass
    else:
        raise CandidateExportError("candidate export must be outside the repository")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(candidate, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest-json", required=True)
    parser.add_argument("--dbt-target-manifest", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    project_root = Path(__file__).resolve().parents[2]
    database_url = os.getenv("METERPROOF_DATABASE_URL")
    if not database_url:
        parser.error("METERPROOF_DATABASE_URL must point to the local database")
    try:
        manifest = json.loads(Path(args.manifest_json).read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise CandidateExportError("manifest must be a JSON object")
        database_url = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
        with psycopg.connect(database_url) as connection:
            candidate = export_candidate(
                connection,
                manifest=manifest,
                dbt_manifest_path=args.dbt_target_manifest,
            )
        write_candidate_output(candidate, output_path=args.output, project_root=project_root)
    except (
        CandidateExportError,
        ManifestError,
        OSError,
        json.JSONDecodeError,
        psycopg.Error,
    ) as exc:
        print(f"candidate export failed: {type(exc).__name__}", file=sys.stderr)
        return 1
    print(f"candidate_digest={candidate['candidate_digest']} rows={len(candidate['rows'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
