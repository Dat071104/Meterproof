"""P5 transport adapter; Core receives bound proof, never imports this runner."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import jsonschema  # type: ignore[import-untyped]
from psycopg.rows import dict_row

from core.comparator import canonical_sha256, compare_candidates
from core.replay.isolated import load_verified_snapshot
from core.replay.sealed_bundle import BundleError, verify_bundle
from tools.meterproof.freeze_manifest import verify_manifest_sha256
from tools.meterproof.p4_cut_registry import RetiredCutError
from tools.meterproof.p4_handshake import (
    FACT_FIELDS,
    CutBlocked,
    reconcile_identities,
    require,
    validate_topology,
    verify_descriptor,
)
from tools.meterproof.p4_wave_lab import live_topology

_REQUIRED_WITHOUT_PROVIDER_SCOPE = FACT_FIELDS - {
    "unattributed_known_spend_usd",
    "provider_generation_ids_counted",
}


def validate_p5_rows(rows: Any, descriptor: Mapping[str, Any]) -> None:
    """Validate P5 candidate row schema including D-A3.7/D-A3.8 conditional provider-spend keys."""
    require(isinstance(rows, list), "candidate rows must be an array")
    cases = []
    for row in rows:
        require(set(row) == {"case_id", "origin", "facts"}, "candidate row fields differ")
        require(row["origin"] == descriptor["origin"], "candidate origin differs")
        facts = row["facts"]
        require(isinstance(facts, dict), "candidate fact fields differ")
        keys = set(facts)
        if keys != FACT_FIELDS:
            require(
                keys == _REQUIRED_WITHOUT_PROVIDER_SCOPE
                and facts.get("known_provider_spend_usd") is None,
                "candidate fact fields differ",
            )
        require(
            type(facts["billable_units"]) is int and facts["billable_units"] >= 0,
            "billable units type differs",
        )
        cases.append(row["case_id"])
    require(
        cases == descriptor["case_ids"] and len(set(cases)) == len(cases),
        "unique exact sorted case membership required",
    )
    try:
        canonical_sha256(rows)
    except (ValueError, TypeError, ArithmeticError) as error:
        raise CutBlocked("invalid canonical facts") from error


def compare_p5_completed(
    descriptor: Mapping[str, Any],
    batch: Mapping[str, Any],
    completion: Mapping[str, Any],
    job: Mapping[str, Any],
    checkpoints: Mapping[str, Any],
    sink: Mapping[str, Any],
) -> tuple[str, list[str]]:
    """Validate P5 completed stream/batch alignment without mutating frozen P4 handshake."""
    verify_descriptor(descriptor)
    completion_schema = json.loads(
        (
            Path(__file__).resolve().parents[2]
            / "pipelines/flink_java/contracts/completion_receipt.v1.schema.json"
        ).read_text()
    )
    try:
        jsonschema.Draft202012Validator(completion_schema).validate(dict(completion))
    except jsonschema.ValidationError as failure:
        raise CutBlocked("P4 completion schema rejected") from failure

    require(
        batch.get("manifest_sha256") == descriptor["source_manifest_sha256"],
        "batch manifest binding differs",
    )
    require(
        batch.get("bundle_digest") == descriptor["bundle_digest"], "batch bundle binding differs"
    )
    require(
        completion.get("descriptor_sha256") == descriptor["descriptor_sha256"],
        "completion descriptor binding differs",
    )
    require(
        completion.get("source_manifest_sha256") == descriptor["source_manifest_sha256"],
        "completion manifest differs",
    )
    require(
        job.get("jid") == completion.get("job_id") and job.get("state") == "FINISHED",
        "matching finished job required",
    )
    covering = completion.get("covering_checkpoint_id")
    completed = completion.get("checkpoint_id")
    require(
        type(covering) is int and type(completed) is int and 0 < covering <= completed,
        "completed checkpoint does not cover finalized state",
    )
    require(
        completion.get("covering_snapshot_finalized") is True
        and completion.get("finalized") is True,
        "terminal closure absent",
    )
    require(
        completion.get("final_watermark_ms") == 9223372036854775807, "terminal watermark absent"
    )
    history = [*checkpoints.get("history", []), checkpoints.get("latest", {}).get("completed")]
    require(
        any(
            row and row.get("id") == completed and row.get("status") == "COMPLETED"
            for row in history
        ),
        "receipt checkpoint not completed",
    )
    require(completion.get("endpoints") == descriptor["offsets"], "source endpoint vector differs")
    left = batch.get("rows")
    right = completion.get("candidates")
    if not isinstance(left, list) or not isinstance(right, list):
        raise CutBlocked("candidate rows must be arrays")
    validate_p5_rows(left, descriptor)
    validate_p5_rows(right, descriptor)
    digest = canonical_sha256(right)
    require(completion.get("canonical_digest") == digest, "stream digest differs from rows")
    if "candidate_digest" in batch:
        require(
            batch["candidate_digest"] == canonical_sha256(left), "batch digest differs from rows"
        )
    for key, expected in {
        "execution_id": completion["execution_id"],
        "tenant_id": descriptor["tenant_id"],
        "last_committed_offset_vector": descriptor["offsets"],
        "commit_seq": completion["sink_commit_seq"],
        "descriptor_sha256": descriptor["descriptor_sha256"],
        "source_manifest_sha256": descriptor["source_manifest_sha256"],
        "canonical_digest": digest,
        "case_count": len(right),
        "finalized_watermark_ms": completion["final_watermark_ms"],
    }.items():
        require(sink.get(key) == expected, "sink commit binding differs: " + key)
    return compare_candidates(
        left, right, descriptor["source_manifest_sha256"], descriptor["source_manifest_sha256"]
    )


def load_proof_snapshot(bundle: Path, *, mutation_parent_root: Path | None = None) -> dict:
    if mutation_parent_root is None:
        return load_verified_snapshot(bundle, Path.cwd())
    if os.environ.get("METERPROOF_MUTATION_SMOKE") != "1":
        raise ValueError("test-only mutation proof requires explicit local opt-in")
    from tools.meterproof.p5_mutation_adapter import load_mutation_snapshot

    return load_mutation_snapshot(bundle, mutation_parent_root)


def _validate(
    directory: Path,
    run: Path,
    jar: Path,
    connection: Any,
    batch: dict,
    oracle_rows: list[dict],
    run_id: str,
    mutation_parent_root: Path | None = None,
) -> dict:
    descriptor = json.loads((directory / "descriptor.json").read_text())
    verify_descriptor(descriptor)
    verified = verify_bundle(directory / "sealed")
    bundle = json.loads(verified["bundle.json"])
    if bundle["bundle_digest"] != descriptor["bundle_digest"]:
        raise CutBlocked("sealed bundle binding differs")
    snapshot = json.loads(verified["snapshot.json"])
    source = snapshot["source_manifest"]
    requested = batch.get("p5_scope")
    expected_scope = {
        "postgres_lsn": source["app_source_cut"]["postgres_lsn"],
        "offsets": descriptor["offsets"],
        "policy_version": source["price_policy_version"],
        "policy_sha256": descriptor["policy_sha256"],
        "correction_window_policy": source["correction_window_policy"],
    }
    if requested != expected_scope:
        raise CutBlocked("requested source/policy/closure scope differs")
    if source["manifest_sha256"] != descriptor["source_manifest_sha256"]:
        raise CutBlocked("sealed manifest differs")
    if (
        source["app_source_cut"]["postgres_snapshot_cut"] != descriptor["postgres_snapshot"]
        or source["app_source_cut"]["postgres_lsn"] != descriptor["postgres_lsn"]
    ):
        raise CutBlocked("snapshot/LSN binding differs")
    captures = json.loads((directory / "captures.json").read_text())
    from tools.meterproof.p4_identities import validate_transport_and_receipt

    expected = [
        (
            r["tenant_id"],
            r["source_kind"],
            r["source_event_id"],
            r["source_receipt_id"],
            r["payload_sha256"],
        )
        for r in snapshot["tables"]["source_receipts"]
    ]
    deliveries = []
    for capture in captures:
        valid = validate_transport_and_receipt(capture["value"])
        payload = valid["payload"]
        vector = next(
            (
                v
                for v in descriptor["offsets"]
                if v["topic"] == capture["topic"] and v["partition"] == capture["partition"]
            ),
            None,
        )
        if vector is None or not vector["start"] <= capture["offset"] < vector["end"]:
            raise CutBlocked("capture outside declared vector")
        deliveries.append(
            {
                "identity": (
                    payload["tenant_id"],
                    payload["source_kind"],
                    payload["source_event_id"],
                    payload["source_receipt_id"],
                    valid["source_identity"]["payload_sha256"],
                ),
                "topic": capture["topic"],
                "partition": capture["partition"],
                "offset": capture["offset"],
            }
        )
    reconciled = reconcile_identities(expected, deliveries, tenant_id=descriptor["tenant_id"])
    if reconciled["identity_sha256"] != descriptor["cdc_handoff"]["identity_sha256"]:
        raise CutBlocked("CDC handoff identity binding differs")
    metadata = json.loads((directory / "metadata.json").read_text())
    if canonical_sha256(metadata["price_policy"]) != descriptor["policy_sha256"]:
        raise CutBlocked("policy binding differs")
    if (
        metadata["candidate_receipt_ids"] != source["candidate_receipt_ids"]
        or metadata["candidate_source_exclusions"] != source["candidate_source_exclusions"]
        or metadata.get("external_provider_scope") != source["external_provider_scope"]
    ):
        raise CutBlocked("case/exclusion scope differs from sealed manifest")
    if (
        metadata["as_known_at"] != source["as_known_at"]
        or metadata["billing_period"] != source["billing_period"]
    ):
        raise CutBlocked("knowledge/period scope differs")
    if metadata["price_policy"] != snapshot["tables"]["price_policies"][0]:
        raise CutBlocked("raw policy differs from sealed snapshot")
    admissions = {r["source_receipt_id"]: r for r in snapshot["tables"]["source_admissions"]}
    revisions = {
        r["source_receipt_id"]: r for r in snapshot["tables"]["provider_observation_revisions"]
    }
    events = {r["payload"]["source_receipt_id"]: r for r in snapshot["tables"]["outbox_events"]}
    receipt_ids = {r["source_receipt_id"] for r in snapshot["tables"]["source_receipts"]}
    if set(metadata["receipt_metadata"]) != receipt_ids:
        raise CutBlocked("raw metadata population differs")
    for r in snapshot["tables"]["source_receipts"]:
        rid = r["source_receipt_id"]
        m = metadata["receipt_metadata"][rid]
        expected_meta = {
            "provider_id": r["provider_id"],
            "provider_account_ref": r["provider_account_ref"],
            "admitted_at": admissions[rid]["admitted_at"],
            "revision_number": revisions.get(rid, {}).get("revision_number"),
            "invoice_import_id": events[rid]["invoice_import_id"],
            "payload_sha256": r["payload_sha256"],
        }
        if m != expected_meta:
            raise CutBlocked("raw receipt metadata differs from sealed source")
    imports = {r["invoice_import_id"]: r for r in snapshot["tables"]["invoice_imports"]}
    if set(metadata["invoice_imports"]) != set(imports):
        raise CutBlocked("invoice import scope differs")
    for iid, raw_import in imports.items():
        current = metadata["invoice_imports"][iid]
        event_ids = sorted(
            r["source_event_id"]
            for r in snapshot["tables"]["outbox_events"]
            if r["invoice_import_id"] == iid
        )
        if (
            current["export_sha256"] != raw_import["export_sha256"]
            or current["expected_source_event_ids"] != event_ids
        ):
            raise CutBlocked("whole-import source closure differs")
        if (
            raw_import["coverage_evidence"]["evidence_state"] != "COMPLETE"
            or current["coverage_evidence"]["status"] != "COMPLETE"
        ):
            raise CutBlocked("invoice coverage not closed")
    if canonical_sha256(metadata) != descriptor["metadata_sha256"]:
        raise CutBlocked("raw metadata binding differs")
    verify_manifest_sha256(source)
    # Reuse the frozen HEAD/clean-source, receipt hash, admission and runtime guards.
    load_proof_snapshot(directory / "sealed", mutation_parent_root=mutation_parent_root)
    if source["correction_window_policy"] != "first-observed-at-as-known-at-cut-v1":
        raise CutBlocked("correction window differs")
    if source["price_policy_version"] != metadata["price_policy"]["price_policy_version"]:
        raise CutBlocked("policy version differs")
    if hashlib.sha256(jar.read_bytes()).hexdigest() != descriptor["jar_sha256"]:
        raise CutBlocked("JAR binding differs")
    validate_topology(descriptor, live_topology([r["topic"] for r in descriptor["topics"]]))
    completion = json.loads((run / "completion.json").read_text())
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            "SELECT * FROM meterproof_stream.sink_commit_receipts WHERE execution_id=%s AND commit_seq=%s",
            (completion["execution_id"], completion["sink_commit_seq"]),
        )
        sink = cursor.fetchone()
        if sink is None:
            raise CutBlocked("persisted JDBC receipt absent")
        cursor.execute(
            "SELECT case_id,origin,facts FROM meterproof_stream.stream_candidates WHERE execution_id=%s ORDER BY case_id",
            (completion["execution_id"],),
        )
        rows = cursor.fetchall()
    if canonical_sha256(rows) != sink["canonical_digest"]:
        raise CutBlocked("persisted JDBC candidate differs")
    compare_p5_completed(
        descriptor,
        batch,
        completion,
        json.loads((run / "job.json").read_text()),
        json.loads((run / "checkpoints.json").read_text()),
        sink,
    )
    wanted = sorted(expected)
    return {
        "status": "VALIDATED",
        "run_id": run_id,
        "manifest_sha256": source["manifest_sha256"],
        "rows_sha256": {
            "sql": canonical_sha256(batch["rows"]),
            "flink": canonical_sha256(rows),
            "oracle": canonical_sha256(oracle_rows),
        },
        "descriptor_sha256": descriptor["descriptor_sha256"],
        "source_coverage": {"present": wanted, "missing": [], "extra": []},
        "code_identities": {
            "sql": source["sql_git_sha"],
            "flink": descriptor["flink_code_sha"],
            "oracle_fixture": source["oracle_fixture_sha256"],
        },
    }


def validate_p5_proof(
    *,
    directory: Path,
    run: Path,
    jar: Path,
    connection: Any,
    batch: dict,
    oracle_rows: list[dict],
    run_id: str,
    mutation_parent_root: Path | None = None,
) -> dict:
    try:
        return _validate(
            directory, run, jar, connection, batch, oracle_rows, run_id, mutation_parent_root
        )
    except (CutBlocked, RetiredCutError, BundleError) as error:
        return {
            "status": "NOT_COMPARABLE",
            "reason_code": "SOURCE_CUT_BLOCKED",
            "diagnostic": str(error),
        }
    except Exception as error:  # noqa: BLE001 - public boundary persists unexpected failures as ERROR
        return {
            "status": "ERROR",
            "reason_code": "INTERNAL_ERROR",
            "diagnostic": type(error).__name__ + ": " + str(error),
        }
