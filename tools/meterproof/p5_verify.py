"""Finalize one real SQL/Flink/oracle execution through the P5 admission boundary."""

import json
from pathlib import Path
from typing import Any

from core.publication.verification import finalize_p5_execution
from independent_oracle import replay_fixture
from tools.meterproof.p5_proof import load_proof_snapshot, validate_p5_proof


def oracle_rows_for_snapshot(snapshot: dict) -> list[dict]:
    manifest = snapshot["source_manifest"]
    rows = []
    for scope, members in sorted(manifest["candidate_receipt_ids"].items()):
        ids = set(members)
        cut = dict(snapshot["oracle_export"]["pinned_cut"])
        cut["receipt_ids"] = sorted(set(cut["receipt_ids"]) & ids)
        rows.extend(
            replay_fixture(
                {
                    "fixture_id": scope,
                    "origin": manifest["origin"],
                    "billing_period": manifest["billing_period"],
                    "price_policy": manifest["price_policy"],
                    "source_cut": {
                        "rule": "include source receipts with first_observed_at <= as_known_at",
                        "as_known_at": manifest["as_known_at"],
                    },
                    "provider_scope": manifest["external_provider_scope"],
                    "pinned_cut": cut,
                    "receipts": [
                        r
                        for rid, r in snapshot["oracle_export"]["receipts_by_id"].items()
                        if rid in ids
                    ],
                },
                case_id=scope,
            )
        )
    return rows


def verify_execution(
    *,
    directory: Path,
    run: Path,
    jar: Path,
    connection: Any,
    candidate: dict,
    run_id: str,
    scope: str,
    mutation_parent_root: Path | None = None,
) -> dict:
    snapshot = load_proof_snapshot(directory / "sealed", mutation_parent_root=mutation_parent_root)
    manifest = snapshot["source_manifest"]
    descriptor = json.loads((directory / "descriptor.json").read_text())
    ids = set(manifest["candidate_receipt_ids"][scope])
    oracle = oracle_rows_for_snapshot(snapshot)
    candidate = dict(
        candidate,
        p5_scope={
            "postgres_lsn": manifest["app_source_cut"]["postgres_lsn"],
            "offsets": descriptor["offsets"],
            "policy_version": manifest["price_policy_version"],
            "policy_sha256": descriptor["policy_sha256"],
            "correction_window_policy": manifest["correction_window_policy"],
        },
    )
    proof = validate_p5_proof(
        directory=directory,
        run=run,
        jar=jar,
        connection=connection,
        batch=candidate,
        oracle_rows=oracle,
        run_id=run_id,
        mutation_parent_root=mutation_parent_root,
    )
    stream = json.loads((run / "completion.json").read_text())["candidates"]
    result = finalize_p5_execution(
        connection,
        snapshot,
        candidate,
        run_id,
        scope,
        oracle_rows=oracle,
        flink_rows=stream,
        proof=proof,
    )
    result["proof"] = proof
    if result["comparison_status"] == "DIFFERENT":
        # Preserve the complete failing scope and all revision/anchor/invoice dependencies.
        result["failure_slice"] = {
            "scope": scope,
            "manifest": manifest,
            "tables": snapshot["tables"],
            "case_receipt_ids": sorted(ids),
            "differing_keys": result["affected_business_keys"],
        }
    (run / "p5-verification.json").write_text(
        json.dumps(result, sort_keys=True, indent=2), encoding="utf-8"
    )
    return result
