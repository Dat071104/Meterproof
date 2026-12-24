"""Failing-first P4.4 source-equivalence and comparison preflight boundaries."""

from __future__ import annotations

from copy import deepcopy

import pytest

from core.comparator import canonical_sha256
from tools.meterproof.p4_handshake import (
    CutBlocked,
    compare_completed,
    reconcile_identities,
    seal_descriptor,
    validate_topology,
)


@pytest.fixture(autouse=True)
def declared_lab_ledger(monkeypatch, tmp_path):
    from tools.meterproof.p4_cut_registry import bootstrap

    monkeypatch.setenv("METERPROOF_P4_CUT_REGISTRY", str(tmp_path / "declared.sqlite3"))
    bootstrap(legacy_namespaces=["test-connector"])


FIELDS = {
    "billable_units": 1,
    "customer_charge_usd": "0.05",
    "known_provider_spend_usd": "0.012000000000",
    "unattributed_known_spend_usd": "0.000000000000",
    "invoice_amount_usd": None,
    "invoice_delta": None,
    "provider_generation_ids_counted": ["g"],
    "counted_invoice_source_event_ids": [],
    "unresolved_items": [],
    "source_exclusions": [],
}


def fixture():
    rows = [{"case_id": "CASE", "origin": "SYNTHETIC", "facts": deepcopy(FIELDS)}]
    descriptor = seal_descriptor(
        {
            "schema": "meterproof.p4.input.v1",
            "source_manifest_sha256": "a" * 64,
            "bundle_digest": "b" * 64,
            "tenant_id": "t",
            "origin": "SYNTHETIC",
            "case_ids": ["CASE"],
            "policy_sha256": "c" * 64,
            "flink_code_sha": "d" * 40,
            "jar_sha256": "e" * 64,
            "metadata_sha256": "f" * 64,
            "postgres_snapshot": "1:2:",
            "postgres_lsn": "0/123",
            "cdc_handoff": {
                "connector": "test-connector",
                "identity_sha256": "a" * 64,
                "capture_provenance": ["c"],
            },
            "offsets": [{"topic": "app", "partition": 0, "start": 2, "end": 3}],
            "topics": [{"topic": "app", "topic_id": "identity-1", "partitions": [0]}],
        }
    )
    batch = {"manifest_sha256": "a" * 64, "bundle_digest": "b" * 64, "rows": deepcopy(rows)}
    completion = {
        "descriptor_sha256": descriptor["descriptor_sha256"],
        "source_manifest_sha256": "a" * 64,
        "execution_id": "exec",
        "job_id": "1" * 32,
        "checkpoint_id": 5,
        "covering_checkpoint_id": 5,
        "covering_snapshot_finalized": True,
        "finalized": True,
        "final_watermark_ms": 9223372036854775807,
        "canonical_digest": canonical_sha256(rows),
        "candidates": deepcopy(rows),
        "endpoints": descriptor["offsets"],
        "sink_commit_seq": 7,
    }
    job = {"jid": "1" * 32, "state": "FINISHED"}
    checkpoints = {"history": [{"id": 5, "status": "COMPLETED"}]}
    sink = {
        "execution_id": "exec",
        "tenant_id": descriptor["tenant_id"],
        "last_committed_offset_vector": deepcopy(descriptor["offsets"]),
        "commit_seq": 7,
        "descriptor_sha256": descriptor["descriptor_sha256"],
        "source_manifest_sha256": "a" * 64,
        "canonical_digest": canonical_sha256(rows),
        "case_count": 1,
        "finalized_watermark_ms": 9223372036854775807,
    }
    return descriptor, batch, completion, job, checkpoints, sink


def test_comparable_inputs_call_real_unchanged_comparator():
    values = fixture()
    assert compare_completed(*values) == ("EQUAL", [])
    values[1]["rows"][0]["facts"]["billable_units"] = 2
    assert compare_completed(*values) == ("DIFFERENT", ["billable_units"])


@pytest.mark.parametrize(
    "boundary",
    [
        "descriptor",
        "manifest",
        "bundle",
        "duplicate_case",
        "missing_field",
        "extra_field",
        "pending_checkpoint",
        "before_finalization",
        "wrong_job",
        "wrong_sink",
        "endpoints",
    ],
)
def test_preflight_blocks_false_equality(boundary):
    d, b, c, j, p, s = fixture()
    if boundary == "descriptor":
        d["tenant_id"] = "changed"
    elif boundary == "manifest":
        b["manifest_sha256"] = "0" * 64
    elif boundary == "bundle":
        b["bundle_digest"] = "0" * 64
    elif boundary == "duplicate_case":
        b["rows"].append(deepcopy(b["rows"][0]))
    elif boundary == "missing_field":
        del b["rows"][0]["facts"]["unresolved_items"]
    elif boundary == "extra_field":
        b["rows"][0]["facts"]["answer"] = 42
    elif boundary == "pending_checkpoint":
        p["history"][0]["status"] = "IN_PROGRESS"
    elif boundary == "before_finalization":
        c["covering_checkpoint_id"] = 6
    elif boundary == "wrong_job":
        j["jid"] = "other"
    elif boundary == "wrong_sink":
        s["canonical_digest"] = "0" * 64
    elif boundary == "endpoints":
        c["endpoints"][0]["end"] = 4
    with pytest.raises(CutBlocked):
        compare_completed(d, b, c, j, p, s)


def test_topology_recreation_missing_partition_and_unavailable_start_block():
    d, *_ = fixture()
    live = [
        {
            "topic": "app",
            "topic_id": "identity-1",
            "partitions": [0],
            "start_offsets": {"0": 0},
            "end_offsets": {"0": 4},
        }
    ]
    validate_topology(d, live)
    for field, value in [
        ("topic_id", "recreated"),
        ("partitions", [1]),
        ("start_offsets", {"0": 3}),
    ]:
        changed = deepcopy(live)
        changed[0][field] = value
        with pytest.raises(CutBlocked):
            validate_topology(d, changed)


def test_source_reconciliation_uses_full_identities_not_counts():
    identity = ("t", "APP", "event", "receipt", "a" * 64)
    expected = [identity]
    records = [{"identity": identity, "topic": "app", "partition": 0, "offset": 2}]
    assert reconcile_identities(expected, records, tenant_id="t")["duplicates"] == 0
    assert reconcile_identities(expected, records * 2, tenant_id="t")["duplicates"] == 1
    foreign = {
        "identity": ("foreign", "APP", "outside", "other", "b" * 64),
        "topic": "app",
        "partition": 0,
        "offset": 3,
    }
    assert reconcile_identities(expected, [*records, foreign], tenant_id="t")["out_of_scope"] == 1
    for wrong in [
        [],
        [
            {
                "identity": ("t", "APP", "event", "receipt", "b" * 64),
                "topic": "app",
                "partition": 0,
                "offset": 2,
            }
        ],
        [
            *records,
            {
                "identity": ("t", "APP", "undeclared", "extra", "c" * 64),
                "topic": "app",
                "partition": 0,
                "offset": 3,
            },
        ],
    ]:
        with pytest.raises(CutBlocked):
            reconcile_identities(expected, wrong, tenant_id="t")


def test_missing_handoff_evidence_cannot_be_sealed_as_comparable():
    descriptor, *_ = fixture()
    descriptor["cdc_handoff"] = {}
    descriptor = seal_descriptor(descriptor)
    with pytest.raises(CutBlocked):
        validate_topology(
            descriptor,
            [
                {
                    "topic": "app",
                    "topic_id": "identity-1",
                    "partitions": [0],
                    "start_offsets": {"0": 0},
                    "end_offsets": {"0": 4},
                }
            ],
        )


def test_sink_receipt_wrong_tenant_blocks_before_comparator():
    descriptor, batch, completion, job, checkpoints, sink = fixture()
    sink["tenant_id"] = "different-tenant"
    with pytest.raises(CutBlocked, match="tenant"):
        compare_completed(descriptor, batch, completion, job, checkpoints, sink)


def test_sink_receipt_wrong_committed_vector_blocks_before_comparator():
    descriptor, batch, completion, job, checkpoints, sink = fixture()
    sink["last_committed_offset_vector"] = []
    with pytest.raises(CutBlocked, match="vector"):
        compare_completed(descriptor, batch, completion, job, checkpoints, sink)
