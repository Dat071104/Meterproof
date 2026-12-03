"""P4-local cut/completion preflight; never changes Core comparator or publication."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import jsonschema  # type: ignore[import-untyped]

from core.comparator import canonical_sha256, compare_candidates
from tools.meterproof.p4_cut_registry import RetiredCutError, assert_current, bind_descriptor

FACT_FIELDS = frozenset(
    {
        "billable_units",
        "customer_charge_usd",
        "known_provider_spend_usd",
        "unattributed_known_spend_usd",
        "invoice_amount_usd",
        "invoice_delta",
        "provider_generation_ids_counted",
        "counted_invoice_source_event_ids",
        "unresolved_items",
        "source_exclusions",
    }
)


class CutBlocked(ValueError):
    """Inputs cannot establish a like-for-like cut; not a business mismatch."""


def require(value: bool, reason: str) -> None:
    if not value:
        raise CutBlocked(reason)


def seal_descriptor(value: Mapping[str, Any]) -> dict[str, Any]:
    result = json.loads(json.dumps(value))
    result.pop("descriptor_sha256", None)
    result["descriptor_sha256"] = canonical_sha256(result)
    return result


def seal_recovery_descriptor(
    value: Mapping[str, Any], *, generation: str, new_cut_id: str
) -> dict[str, Any]:
    result = seal_descriptor(value)
    bind_descriptor(result, generation=generation, new_cut_id=new_cut_id)
    verify_descriptor(result)
    return result


def verify_descriptor(descriptor: Mapping[str, Any]) -> None:
    schema = json.loads(
        (
            Path(__file__).resolve().parents[2]
            / "pipelines/flink_java/contracts/input_descriptor.v1.schema.json"
        ).read_text()
    )
    try:
        jsonschema.Draft202012Validator(schema).validate(dict(descriptor))
    except jsonschema.ValidationError as failure:
        raise CutBlocked("P4 descriptor schema rejected") from failure
    require(descriptor.get("schema") == "meterproof.p4.input.v1", "unsupported P4 descriptor")
    actual = seal_descriptor(descriptor)["descriptor_sha256"]
    require(actual == descriptor.get("descriptor_sha256"), "descriptor integrity differs")
    try:
        assert_current(descriptor["cdc_handoff"]["connector"], descriptor)
    except RetiredCutError as error:
        raise CutBlocked(str(error)) from error
    require(descriptor.get("origin") in {"SYNTHETIC", "SANDBOX"}, "local lab origin required")
    for key in (
        "source_manifest_sha256",
        "bundle_digest",
        "policy_sha256",
        "jar_sha256",
        "metadata_sha256",
    ):
        value = descriptor.get(key)
        require(
            isinstance(value, str)
            and len(value) == 64
            and all(c in "0123456789abcdef" for c in value),
            f"invalid {key}",
        )
    cases = descriptor.get("case_ids")
    require(
        isinstance(cases, list) and bool(cases) and cases == sorted(set(cases)),
        "case membership differs",
    )
    vector = descriptor.get("offsets")
    require(isinstance(vector, list) and bool(vector), "explicit offset vector required")
    if not isinstance(vector, list):
        raise CutBlocked("explicit vector required")
    seen = set()
    for entry in vector:
        require(set(entry) == {"topic", "partition", "start", "end"}, "offset entry shape differs")
        coordinate = (entry["topic"], entry["partition"])
        require(coordinate not in seen, "duplicate vector partition")
        seen.add(coordinate)
        require(
            type(entry["partition"]) is int
            and entry["partition"] >= 0
            and type(entry["start"]) is int
            and type(entry["end"]) is int
            and 0 <= entry["start"] <= entry["end"],
            "invalid offset bounds",
        )


def validate_topology(descriptor: Mapping[str, Any], live: list[dict[str, Any]]) -> None:
    verify_descriptor(descriptor)
    topology = {row["topic"]: row for row in live}
    require(len(topology) == len(live), "duplicate live topic")
    for declared in descriptor["topics"]:
        current = topology.get(declared["topic"])
        require(current is not None, "required topic missing")
        if current is None:
            raise CutBlocked("required topic missing")
        require(current["topic_id"] == declared["topic_id"], "topic recreated")
        require(current["partitions"] == declared["partitions"], "partition topology changed")
    for position in descriptor["offsets"]:
        current = topology[position["topic"]]
        partition = str(position["partition"])
        require(
            partition in current["start_offsets"] and partition in current["end_offsets"],
            "required partition missing",
        )
        require(
            current["start_offsets"][partition]
            <= position["start"]
            <= position["end"]
            <= current["end_offsets"][partition],
            "required offset truncated/unavailable; no reset fallback",
        )


def reconcile_identities(
    expected: Iterable[tuple[str, ...]], records: Iterable[Mapping[str, Any]], *, tenant_id: str
) -> dict[str, Any]:
    wanted = set(expected)
    seen = set()
    duplicates = 0
    outside = 0
    audits = []
    for record in records:
        identity = tuple(record["identity"])
        require(len(identity) == 5, "incomplete source identity")
        if identity[0] != tenant_id:
            outside += 1
            disposition = "OUT_OF_SCOPE"
        else:
            require(identity in wanted, "undeclared or changed in-scope source identity")
            disposition = "DUPLICATE_DELIVERY" if identity in seen else "ADMITTED"
            if identity in seen:
                duplicates += 1
            seen.add(identity)
        audits.append(dict(record, disposition=disposition))
    missing = wanted - seen
    require(not missing, "missing admitted sealed identities: " + str(sorted(missing)))
    return {
        "duplicates": duplicates,
        "out_of_scope": outside,
        "identity_sha256": canonical_sha256(sorted(seen)),
        "audit": audits,
    }


def validate_rows(rows: Any, descriptor: Mapping[str, Any]) -> None:
    require(isinstance(rows, list), "candidate rows must be an array")
    cases = []
    for row in rows:
        require(set(row) == {"case_id", "origin", "facts"}, "candidate row fields differ")
        require(row["origin"] == descriptor["origin"], "candidate origin differs")
        require(
            isinstance(row["facts"], dict) and set(row["facts"]) == FACT_FIELDS,
            "candidate fact fields differ",
        )
        require(
            type(row["facts"]["billable_units"]) is int and row["facts"]["billable_units"] >= 0,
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


def compare_completed(
    descriptor: Mapping[str, Any],
    batch: Mapping[str, Any],
    completion: Mapping[str, Any],
    job: Mapping[str, Any],
    checkpoints: Mapping[str, Any],
    sink: Mapping[str, Any],
) -> tuple[str, list[str]]:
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
    validate_rows(left, descriptor)
    validate_rows(right, descriptor)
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
