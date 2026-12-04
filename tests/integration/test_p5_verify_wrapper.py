"""Real DB integration controls for the public P5 verify_execution wrapper."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from conftest import DATABASE_URL
from jsonschema import Draft202012Validator  # type: ignore[import-untyped]
from p3_support import freeze, oracle_for, seed

from core.comparator import canonical_sha256
from core.publication.publisher import PublicationDenied, begin_execution, publish
from core.replay.sealed_bundle import verify_bundle
from services.ingestion_api.contracts import canonical_payload_sha256
from tools.meterproof.p4_cut_registry import bootstrap, retire
from tools.meterproof.p4_handshake import reconcile_identities, seal_descriptor
from tools.meterproof.p4_setup import BUSINESS_TOPICS
from tools.meterproof.p5_verify import verify_execution

_DIFF_SCHEMA = json.loads(
    (
        Path(__file__).resolve().parents[2] / "contracts/jsonschema/verifier_diff.v1.schema.json"
    ).read_text(encoding="utf-8")
)

pytestmark = pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in")


def _prepare_wrapper_artifacts(
    snapshot: dict[str, Any],
    bundle_digest: str,
    artifacts: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Path:
    manifest = snapshot["source_manifest"]
    tables = snapshot["tables"]
    tenant = manifest["tenant_id"]

    captures: list[dict[str, Any]] = []
    deliveries: list[dict[str, Any]] = []
    for offset, event in enumerate(tables["outbox_events"]):
        payload = event["payload"]
        topic = BUSINESS_TOPICS[payload["source_kind"]]
        payload_sha = canonical_payload_sha256(payload)
        envelope = {
            "envelope_schema": "meterproof.cdc.transport.v1",
            "source_identity": {
                "tenant_id": payload["tenant_id"],
                "source_kind": payload["source_kind"],
                "source_event_id": payload["source_event_id"],
                "payload_sha256": payload_sha,
            },
            "debezium": {
                "op": "c",
                "lsn_provenance": "source.lsn",
                "tx_id_provenance": "source.txId",
            },
            "payload": payload,
        }
        captures.append({"topic": topic, "partition": 0, "offset": offset, "value": envelope})
        deliveries.append(
            {
                "identity": (
                    payload["tenant_id"],
                    payload["source_kind"],
                    payload["source_event_id"],
                    payload["source_receipt_id"],
                    payload_sha,
                ),
                "topic": topic,
                "partition": 0,
                "offset": offset,
            }
        )

    expected = [
        (
            r["tenant_id"],
            r["source_kind"],
            r["source_event_id"],
            r["source_receipt_id"],
            r["payload_sha256"],
        )
        for r in tables["source_receipts"]
    ]
    reconciled = reconcile_identities(expected, deliveries, tenant_id=tenant)

    offsets: list[dict[str, Any]] = []
    topics: list[dict[str, Any]] = []
    live_topics: list[dict[str, Any]] = []
    for idx, topic in enumerate(BUSINESS_TOPICS.values()):
        selected = [c["offset"] for c in captures if c["topic"] == topic]
        start = min(selected) if selected else 0
        end = max(selected) + 1 if selected else 0
        offsets.append({"topic": topic, "partition": 0, "start": start, "end": end})
        topic_id = f"topic-{idx:02d}-{uuid4().hex[:8]}"
        topics.append({"topic": topic, "topic_id": topic_id, "partitions": [0]})
        live_topics.append(
            {
                "topic": topic,
                "topic_id": topic_id,
                "partitions": [0],
                "start_offsets": {"0": start},
                "end_offsets": {"0": end},
            }
        )

    admissions = {r["source_receipt_id"]: r for r in tables["source_admissions"]}
    revisions = {r["source_receipt_id"]: r for r in tables["provider_observation_revisions"]}
    outbox = {r["payload"]["source_receipt_id"]: r for r in tables["outbox_events"]}
    receipt_metadata = {
        r["source_receipt_id"]: {
            "provider_id": r["provider_id"],
            "provider_account_ref": r["provider_account_ref"],
            "admitted_at": admissions[r["source_receipt_id"]]["admitted_at"],
            "revision_number": revisions.get(r["source_receipt_id"], {}).get("revision_number"),
            "invoice_import_id": outbox[r["source_receipt_id"]]["invoice_import_id"],
            "payload_sha256": r["payload_sha256"],
        }
        for r in tables["source_receipts"]
    }
    invoice_imports = {
        imp["invoice_import_id"]: {
            **imp,
            "coverage_evidence": {
                **imp["coverage_evidence"],
                "status": imp["coverage_evidence"]["evidence_state"],
            },
            "expected_source_event_ids": sorted(
                r["source_event_id"]
                for r in tables["outbox_events"]
                if r["invoice_import_id"] == imp["invoice_import_id"]
            ),
        }
        for imp in tables["invoice_imports"]
    }
    metadata = {
        "schema": "meterproof.p4.flink-sidecar.v1",
        "tenant_id": tenant,
        "origin": manifest["origin"],
        "billing_period": manifest["billing_period"],
        "as_known_at": manifest["as_known_at"],
        "price_policy": tables["price_policies"][0],
        "candidate_receipt_ids": manifest["candidate_receipt_ids"],
        "candidate_source_exclusions": manifest["candidate_source_exclusions"],
        "external_provider_scope": manifest["external_provider_scope"],
        "receipt_metadata": receipt_metadata,
        "invoice_imports": invoice_imports,
        "source_manifest_sha256": manifest["manifest_sha256"],
    }

    jar = artifacts / "dummy.jar"
    jar.write_bytes(b"dummy-flink-jar")
    descriptor = seal_descriptor(
        {
            "schema": "meterproof.p4.input.v1",
            "source_manifest_sha256": manifest["manifest_sha256"],
            "bundle_digest": bundle_digest,
            "tenant_id": tenant,
            "origin": manifest["origin"],
            "case_ids": sorted(manifest["candidate_receipt_ids"]),
            "policy_sha256": canonical_sha256(metadata["price_policy"]),
            "flink_code_sha": manifest["sql_git_sha"],
            "jar_sha256": hashlib.sha256(jar.read_bytes()).hexdigest(),
            "metadata_sha256": canonical_sha256(metadata),
            "postgres_snapshot": manifest["app_source_cut"]["postgres_snapshot_cut"],
            "postgres_lsn": manifest["app_source_cut"]["postgres_lsn"],
            "cdc_handoff": {
                "connector": "wave07-fix1-test",
                "identity_sha256": reconciled["identity_sha256"],
                "capture_provenance": ["c"],
            },
            "offsets": offsets,
            "topics": topics,
        }
    )
    (artifacts / "captures.json").write_text(json.dumps(captures), encoding="utf-8")
    (artifacts / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    (artifacts / "descriptor.json").write_text(json.dumps(descriptor), encoding="utf-8")

    ledger = artifacts / "scratch.sqlite3"
    monkeypatch.setenv("METERPROOF_P4_CUT_REGISTRY", str(ledger))
    bootstrap(legacy_namespaces=["wave07-fix1-test"])
    monkeypatch.setattr("tools.meterproof.p5_proof.live_topology", lambda _topics: live_topics)
    return jar


@pytest.mark.parametrize(
    ("mode", "expected_error_type"),
    [
        ("oracle-raises", "RuntimeError"),
        ("missing-completion", "FileNotFoundError"),
        ("malformed-completion", "JSONDecodeError"),
        ("descriptor-failure", "FileNotFoundError"),
    ],
)
def test_verify_execution_persists_error_after_trusted_context(
    api_harness, monkeypatch, mode, expected_error_type
):
    artifacts = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07/fix1-wrapper") / uuid4().hex
    artifacts.mkdir(parents=True)
    run_dir = artifacts / "run"
    run_dir.mkdir()
    population = seed(api_harness, artifacts)
    frozen, bundle_digest = freeze(population, artifacts / "sealed")
    snapshot = json.loads(verify_bundle(artifacts / "sealed")["snapshot.json"])
    rows = oracle_for(snapshot)
    jar = _prepare_wrapper_artifacts(snapshot, bundle_digest, artifacts, monkeypatch)

    expected_message = ""
    if mode == "oracle-raises":
        expected_message = "injected oracle internal failure"

        def _boom(_snapshot: dict) -> list[dict]:
            raise RuntimeError(expected_message)

        monkeypatch.setattr("tools.meterproof.p5_verify.oracle_rows_for_snapshot", _boom)
    elif mode == "malformed-completion":
        (run_dir / "completion.json").write_text("{malformed-json", encoding="utf-8")
    elif mode == "descriptor-failure":
        (artifacts / "descriptor.json").unlink()

    with psycopg.connect(DATABASE_URL) as db:
        run_id = begin_execution(db, frozen.manifest, "P3-F1")
        candidate = {
            "rows": rows,
            "run_id": run_id,
            "manifest_sha256": frozen.manifest["manifest_sha256"],
            "candidate_digest": canonical_sha256(rows),
        }
        result = verify_execution(
            directory=artifacts,
            run=run_dir,
            jar=jar,
            connection=db,
            candidate=candidate,
            run_id=run_id,
            scope="P3-F1",
        )

        assert result["comparison_status"] == "ERROR"
        assert result["business_verdict"] != "VERIFIED"
        assert result["published_eligible"] is False
        Draft202012Validator(_DIFF_SCHEMA).validate(result["diff"])

        decision = db.execute(
            "SELECT comparison_status, business_verdict, published_eligible, coverage_summary, unresolved_items "
            "FROM meterproof.verification_decisions WHERE tenant_id=%s AND run_id=%s AND scope=%s",
            (population["tenant"], run_id, "P3-F1"),
        ).fetchone()
        assert decision is not None
        status, verdict, eligible, coverage_summary, unresolved_items = decision
        assert status == "ERROR"
        assert verdict != "VERIFIED"
        assert eligible is False
        persisted_diagnostic = str(coverage_summary.get("diagnostic", ""))
        assert expected_error_type in persisted_diagnostic
        if expected_message:
            assert expected_message in persisted_diagnostic
        assert any(expected_error_type in str(item) for item in unresolved_items), unresolved_items

        verified_count = db.execute(
            "SELECT count(*) FROM meterproof.verification_decisions "
            "WHERE tenant_id=%s AND business_verdict='VERIFIED'",
            (population["tenant"],),
        ).fetchone()
        assert verified_count == (0,)

        with pytest.raises(PublicationDenied):
            publish(db, tenant_id=population["tenant"], run_id=run_id, scope="P3-F1")

        assert db.execute(
            "SELECT count(*) FROM meterproof.report_versions WHERE tenant_id=%s",
            (population["tenant"],),
        ).fetchone() == (0,)
        assert db.execute(
            "SELECT pointer_version FROM meterproof.report_pointers WHERE tenant_id=%s",
            (population["tenant"],),
        ).fetchone() == (0,)

        run_row = db.execute(
            "SELECT state, completed_at FROM meterproof.replay_runs WHERE tenant_id=%s AND run_id=%s",
            (population["tenant"], run_id),
        ).fetchone()
        assert run_row is not None
        assert run_row[0] != "RUNNING"
        assert run_row[1] is not None


def test_verify_execution_trusted_context_boundary(api_harness):
    from tools.meterproof.p5_verify import TrustedContextError

    artifacts = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07/fix1-wrapper") / uuid4().hex
    artifacts.mkdir(parents=True)
    run_dir = artifacts / "run"
    run_dir.mkdir()
    population = seed(api_harness, artifacts)
    frozen, _ = freeze(population, artifacts / "sealed")
    snapshot = json.loads(verify_bundle(artifacts / "sealed")["snapshot.json"])
    rows = oracle_for(snapshot)

    # Corrupt sealed bundle so load_proof_snapshot fails before any trusted context exists.
    (artifacts / "sealed" / "bundle.json").write_text('{"corrupt":true}', encoding="utf-8")

    with psycopg.connect(DATABASE_URL) as db:
        run_id = begin_execution(db, frozen.manifest, "P3-F1")
        candidate = {
            "rows": rows,
            "run_id": run_id,
            "manifest_sha256": frozen.manifest["manifest_sha256"],
            "candidate_digest": canonical_sha256(rows),
        }
        with pytest.raises(TrustedContextError):
            verify_execution(
                directory=artifacts,
                run=run_dir,
                jar=artifacts / "absent.jar",
                connection=db,
                candidate=candidate,
                run_id=run_id,
                scope="P3-F1",
            )

        assert db.execute(
            "SELECT count(*) FROM meterproof.verification_decisions WHERE tenant_id=%s",
            (population["tenant"],),
        ).fetchone() == (0,)
        with pytest.raises(PublicationDenied):
            publish(db, tenant_id=population["tenant"], run_id=run_id, scope="P3-F1")
        assert db.execute(
            "SELECT count(*) FROM meterproof.report_versions WHERE tenant_id=%s",
            (population["tenant"],),
        ).fetchone() == (0,)
        assert db.execute(
            "SELECT pointer_version FROM meterproof.report_pointers WHERE tenant_id=%s",
            (population["tenant"],),
        ).fetchone() == (0,)


@pytest.mark.parametrize("refusal_kind", ["cut-blocked", "retired-cut"])
def test_verify_execution_preserves_not_comparable_on_cut_refusal(
    api_harness, monkeypatch, refusal_kind
):
    artifacts = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07/fix1-wrapper") / uuid4().hex
    artifacts.mkdir(parents=True)
    run_dir = artifacts / "run"
    run_dir.mkdir()
    population = seed(api_harness, artifacts)
    frozen, bundle_digest = freeze(population, artifacts / "sealed")
    snapshot = json.loads(verify_bundle(artifacts / "sealed")["snapshot.json"])
    rows = oracle_for(snapshot)
    jar = _prepare_wrapper_artifacts(snapshot, bundle_digest, artifacts, monkeypatch)

    descriptor = json.loads((artifacts / "descriptor.json").read_text(encoding="utf-8"))
    if refusal_kind == "cut-blocked":
        descriptor["postgres_lsn"] = "0/DEADBEEF"
        descriptor = seal_descriptor(descriptor)
        (artifacts / "descriptor.json").write_text(json.dumps(descriptor), encoding="utf-8")
    else:
        retire(
            retired_connector="wave07-fix1-test",
            connector="wave07-fix1-test",
            old_cut=descriptor["source_manifest_sha256"],
            old_descriptor=descriptor["descriptor_sha256"],
            new_cut="new-fix1-cut",
        )

    with psycopg.connect(DATABASE_URL) as db:
        run_id = begin_execution(db, frozen.manifest, "P3-F1")
        candidate = {
            "rows": rows,
            "run_id": run_id,
            "manifest_sha256": frozen.manifest["manifest_sha256"],
            "candidate_digest": canonical_sha256(rows),
        }
        result = verify_execution(
            directory=artifacts,
            run=run_dir,
            jar=jar,
            connection=db,
            candidate=candidate,
            run_id=run_id,
            scope="P3-F1",
        )

        assert result["comparison_status"] == "NOT_COMPARABLE"
        assert result["business_verdict"] == "UNDETERMINED"
        assert result["published_eligible"] is False
        Draft202012Validator(_DIFF_SCHEMA).validate(result["diff"])

        with pytest.raises(PublicationDenied):
            publish(db, tenant_id=population["tenant"], run_id=run_id, scope="P3-F1")
        assert db.execute(
            "SELECT count(*) FROM meterproof.report_versions WHERE tenant_id=%s",
            (population["tenant"],),
        ).fetchone() == (0,)
        assert db.execute(
            "SELECT pointer_version FROM meterproof.report_pointers WHERE tenant_id=%s",
            (population["tenant"],),
        ).fetchone() == (0,)
        run_row = db.execute(
            "SELECT state FROM meterproof.replay_runs WHERE tenant_id=%s AND run_id=%s",
            (population["tenant"], run_id),
        ).fetchone()
        assert run_row is not None and run_row[0] != "RUNNING"
