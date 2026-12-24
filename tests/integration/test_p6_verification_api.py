"""P6.1 real-PostgreSQL integration tests: view parity, read-client isolation, anonymous demo, incident projection, and least privilege."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import secrets
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import jsonschema  # type: ignore[import-untyped]
import psycopg
import pytest
from conftest import DATABASE_URL
from p3_support import freeze, oracle_for, seed

from core.publication.publisher import begin_execution, publish, read_report
from core.publication.verification import finalize_execution
from core.replay.isolated import load_verified_snapshot, replay_bundle
from services.ingestion_api.app import create_app as create_ingestion_app
from services.verification_api.app import create_app as create_verification_app
from tools.meterproof.p6_read_model import (
    record_sanitized_incident_projection,
    redact_reference_id,
    set_public_demo_tenant,
    upsert_published_scope_summary,
)

ROOT = Path(__file__).resolve().parents[2]
REPORT_SCHEMA = json.loads(
    (ROOT / "contracts" / "jsonschema" / "published_read_report.v1.schema.json").read_text(
        encoding="utf-8"
    )
)
REPORT_VALIDATOR = jsonschema.Draft202012Validator(
    REPORT_SCHEMA, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER
)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in"),
]


def _seed_two_versions_for_tenant(
    api_harness: Any,
    artifacts: Path,
    *,
    scope: str = "P3-F1",
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    artifacts.mkdir(parents=True, exist_ok=True)
    population = seed(api_harness, artifacts)
    tenant = population["tenant"]
    bundle1 = artifacts / "v1"
    frozen1, digest1 = freeze(population, bundle1)
    snap1 = load_verified_snapshot(bundle1, ROOT)
    with psycopg.connect(DATABASE_URL) as db:
        run1 = begin_execution(db, frozen1.manifest, scope)
    cand1 = replay_bundle(bundle1, ROOT, DATABASE_URL, artifacts, run_id=run1)
    with psycopg.connect(DATABASE_URL) as db:
        dec1 = finalize_execution(db, snap1, cand1, run1, scope, oracle_for(snap1))
        assert dec1["published_eligible"]
        v1 = publish(db, tenant_id=tenant, run_id=run1, scope=scope)
    upsert_published_scope_summary(
        DATABASE_URL,
        tenant_id=tenant,
        report_version_id=v1["report_version_id"],
        run_id=run1,
        scope=scope,
        billing_period_id=v1["billing_period_id"],
        origin="SYNTHETIC",
        source_manifest_sha256=v1["source_manifest_sha256"],
        receipt_count=len(population["ids"]),
    )

    # Second published version for lineage/previous_report_version_id verification.
    bundle2 = artifacts / "v2"
    frozen2, _ = freeze(population, bundle2, parent=digest1)
    snap2 = load_verified_snapshot(bundle2, ROOT)
    with psycopg.connect(DATABASE_URL) as db:
        run2 = begin_execution(db, frozen2.manifest, scope)
    cand2 = replay_bundle(bundle2, ROOT, DATABASE_URL, artifacts, run_id=run2)
    with psycopg.connect(DATABASE_URL) as db:
        dec2 = finalize_execution(db, snap2, cand2, run2, scope, oracle_for(snap2))
        assert dec2["published_eligible"]
        v2 = publish(db, tenant_id=tenant, run_id=run2, scope=scope)
    upsert_published_scope_summary(
        DATABASE_URL,
        tenant_id=tenant,
        report_version_id=v2["report_version_id"],
        run_id=run2,
        scope=scope,
        billing_period_id=v2["billing_period_id"],
        origin="SYNTHETIC",
        source_manifest_sha256=v2["source_manifest_sha256"],
        receipt_count=len(population["ids"]),
    )
    return tenant, v1, v2


def test_p6_view_parity_auth_isolation_anonymous_incidents_and_least_privilege(
    api_harness: Any,
    p6_read_dsn: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # Seed primary tenant (two versions) + foreign tenant (one version via second harness values).
    tenant_a, v1, v2 = _seed_two_versions_for_tenant(api_harness, tmp_path / "tenant_a")
    foreign_tenant = api_harness.foreign_tenant_id

    # Seed foreign tenant published report directly through existing Core API/publisher.
    foreign_tokens_file = tmp_path / "foreign-ingest-clients.json"
    foreign_ingest_token = secrets.token_urlsafe(24)
    foreign_tokens_file.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(foreign_ingest_token.encode()).hexdigest(),
                        "tenant_id": foreign_tenant,
                        "provider_binding": {
                            "provider_id": "openrouter",
                            "provider_account_ref": "openrouter-sandbox-01",
                        },
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    # Plant an approved + an unapproved incident for tenant_a, and an approved incident for foreign_tenant.
    approved_inc_id = f"inc-approved-{uuid4().hex[:8]}"
    unapproved_inc_id = f"inc-unapproved-{uuid4().hex[:8]}"
    foreign_inc_id = f"inc-foreign-{uuid4().hex[:8]}"
    record_sanitized_incident_projection(
        DATABASE_URL,
        tenant_id=tenant_a,
        incident_id=approved_inc_id,
        run_id=f"run-inc-{uuid4().hex[:8]}",
        scope="MP004-BILLED",
        billing_period_id="2026-11-01_UTC",
        origin="SYNTHETIC",
        source_manifest_sha256="d" * 64,
        comparison_status="DIFFERENT",
        business_verdict="UNDETERMINED",
        affected_business_keys=["MP004-BILLED.customer_charge_usd"],
        coverage_reasons=["COMPARISON_MISMATCH"],
        diff_digest="e" * 64,
        row_diffs={
            "sql_flink": [
                {
                    "case_id": "MP004-BILLED",
                    "field": "customer_charge_usd",
                    "origin": "SYNTHETIC",
                    "left": {"present": True, "value": "0.10"},
                    "right": {"present": True, "value": "0.05"},
                }
            ]
        },
        redacted_references=[redact_reference_id("APP", "raw-secret-logical-req-1")],
        summary_note="COMPARISON_MISMATCH",
        approved_for_explorer=True,
        approved_by="operator-local",
    )
    record_sanitized_incident_projection(
        DATABASE_URL,
        tenant_id=tenant_a,
        incident_id=unapproved_inc_id,
        run_id=f"run-inc-{uuid4().hex[:8]}",
        scope="MP004-UNAPPROVED",
        billing_period_id="2026-11-01_UTC",
        origin="SYNTHETIC",
        source_manifest_sha256="f" * 64,
        comparison_status="DIFFERENT",
        business_verdict="UNDETERMINED",
        affected_business_keys=["MP004-UNAPPROVED.billable_units"],
        coverage_reasons=["EVIDENCE_UNDETERMINED"],
        diff_digest="1" * 64,
        summary_note="EVIDENCE_UNDETERMINED",
        approved_for_explorer=False,
    )
    record_sanitized_incident_projection(
        DATABASE_URL,
        tenant_id=foreign_tenant,
        incident_id=foreign_inc_id,
        run_id=f"run-inc-{uuid4().hex[:8]}",
        scope="FOREIGN-SCOPE",
        billing_period_id="2026-11-01_UTC",
        origin="SYNTHETIC",
        source_manifest_sha256="2" * 64,
        comparison_status="EQUAL",
        business_verdict="MISMATCH",
        affected_business_keys=["FOREIGN-SCOPE.invoice_delta"],
        coverage_reasons=["EVIDENCE_UNDETERMINED"],
        diff_digest="3" * 64,
        summary_note="EVIDENCE_UNDETERMINED",
        approved_for_explorer=True,
        approved_by="operator-local",
    )

    # Confirm G3: incident approval did NOT alter report_versions or report_pointers.
    with psycopg.connect(DATABASE_URL) as db:
        assert db.execute(
            "SELECT count(*) FROM meterproof.report_versions WHERE tenant_id=%s", (tenant_a,)
        ).fetchone() == (2,)
        assert db.execute(
            "SELECT current_report_version_id, pointer_version FROM meterproof.report_pointers "
            "WHERE tenant_id=%s AND scope='P3-F1'",
            (tenant_a,),
        ).fetchone() == (v2["report_version_id"], 2)

    # Configure separate verification read-client registry (read tokens only).
    read_token_a = secrets.token_urlsafe(24)
    read_token_foreign = secrets.token_urlsafe(24)
    verify_registry = tmp_path / "verification-clients.json"
    verify_registry.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(read_token_a.encode()).hexdigest(),
                        "tenant_id": tenant_a,
                        "scope": "read",
                    },
                    {
                        "token_sha256": hashlib.sha256(read_token_foreign.encode()).hexdigest(),
                        "tenant_id": foreign_tenant,
                        "scope": "read",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("METERPROOF_VERIFICATION_API_CLIENTS_FILE", str(verify_registry))
    monkeypatch.delenv("METERPROOF_PUBLIC_DEMO_TENANT", raising=False)

    verify_app = create_verification_app()
    ingest_app = create_ingestion_app()

    def _req(
        app: Any,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> httpx.Response:
        async def _send() -> httpx.Response:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://meterproof.test"
            ) as cli:
                return await cli.request(
                    method, path, headers=headers, params=params, json=json_body
                )

        return asyncio.run(_send())

    # 1) Readiness + Health
    assert _req(verify_app, "GET", "/healthz").status_code == 200
    assert _req(verify_app, "GET", "/readyz").status_code == 200

    # 2) G1: Byte-equivalent v1 wire output between read_report and view-backed verification_api.
    with psycopg.connect(DATABASE_URL) as admin_db:
        expected_v1 = read_report(admin_db, tenant_a, v1["report_version_id"])
        expected_v2 = read_report(admin_db, tenant_a, v2["report_version_id"])

    got_v1 = _req(
        verify_app,
        "GET",
        f"/v1/reports/{v1['report_version_id']}",
        headers={"Authorization": f"Bearer {read_token_a}"},
    )
    got_v2 = _req(
        verify_app,
        "GET",
        f"/v1/reports/{v2['report_version_id']}",
        headers={"Authorization": f"Bearer {read_token_a}"},
    )
    got_current = _req(
        verify_app,
        "GET",
        "/v1/reports/current",
        params={
            "scope": "P3-F1",
            "billing_period_id": v2["billing_period_id"],
            "origin": "SYNTHETIC",
        },
        headers={"Authorization": f"Bearer {read_token_a}"},
    )
    assert (
        got_v1.status_code == 200 and got_v2.status_code == 200 and got_current.status_code == 200
    )
    assert json.dumps(got_v1.json(), sort_keys=True) == json.dumps(expected_v1, sort_keys=True)
    assert json.dumps(got_v2.json(), sort_keys=True) == json.dumps(expected_v2, sort_keys=True)
    assert json.dumps(got_current.json(), sort_keys=True) == json.dumps(expected_v2, sort_keys=True)
    REPORT_VALIDATOR.validate(got_v1.json())
    REPORT_VALIDATOR.validate(got_v2.json())

    # G1: Previous-version link derived from pointer_movements + historical retention.
    detail_v2 = _req(
        verify_app,
        "GET",
        f"/v1/reports/{v2['report_version_id']}/detail",
        headers={"Authorization": f"Bearer {read_token_a}"},
    )
    assert detail_v2.status_code == 200
    assert detail_v2.json()["is_current"] is True
    assert detail_v2.json()["previous_report_version_id"] == v1["report_version_id"]

    cov_v2 = _req(
        verify_app,
        "GET",
        f"/v1/reports/{v2['report_version_id']}/coverage",
        headers={"Authorization": f"Bearer {read_token_a}"},
    )
    assert cov_v2.status_code == 200
    assert cov_v2.json()["evidence_state"] == "COMPLETE"

    # 3) G2: Cross-tenant denial + query-param tenant spoof ignored + read token cannot write ingestion.
    foreign_read = _req(
        verify_app,
        "GET",
        f"/v1/reports/{v2['report_version_id']}",
        params={"tenant_id": tenant_a},
        headers={"Authorization": f"Bearer {read_token_foreign}"},
    )
    assert foreign_read.status_code == 404

    spoof_list = _req(
        verify_app,
        "GET",
        "/v1/reports",
        params={"tenant_id": tenant_a},
        headers={"Authorization": f"Bearer {read_token_foreign}"},
    )
    assert spoof_list.status_code == 200
    assert spoof_list.json()["items"] == []

    # Read token rejected by ingestion_api with 401 and zero writes.
    rcpt = api_harness.receipt(origin="SYNTHETIC")
    ingest_with_read_tok = _req(
        ingest_app,
        "POST",
        "/v1/source-receipts",
        headers={"Authorization": f"Bearer {read_token_a}"},
        json_body=rcpt,
    )
    assert ingest_with_read_tok.status_code == 401
    assert api_harness.count_event_rows(str(rcpt["source_event_id"]), tenant_a) == (0, 0)

    # Ingestion token rejected by verification_api with 401.
    assert (
        _req(
            verify_app,
            "GET",
            "/v1/reports",
            headers={"Authorization": f"Bearer {api_harness.tokens['app']}"},
        ).status_code
        == 401
    )

    # 4) TEST-FIRST + G2: Anonymous access without public_demo returns 404; invalid creds return 401.
    assert _req(verify_app, "GET", "/v1/reports").status_code == 404
    assert _req(verify_app, "GET", f"/v1/reports/{v2['report_version_id']}").status_code == 404

    # Enable public_demo for tenant_a and set METERPROOF_PUBLIC_DEMO_TENANT.
    set_public_demo_tenant(DATABASE_URL, tenant_id=tenant_a, public_demo=True)
    monkeypatch.setenv("METERPROOF_PUBLIC_DEMO_TENANT", tenant_a)

    # Invalid credentials STILL return 401 and NEVER downgrade to anonymous!
    assert (
        _req(
            verify_app,
            "GET",
            "/v1/reports",
            headers={"Authorization": "Bearer wrong-read-token"},
        ).status_code
        == 401
    )
    assert (
        _req(
            verify_app,
            "GET",
            "/v1/reports",
            headers={"Authorization": f"Bearer {api_harness.tokens['app']}"},
        ).status_code
        == 401
    )

    # Anonymous allowed for public_demo tenant (SYNTHETIC only), caller ?tenant_id cannot switch tenant!
    anon_reports = _req(verify_app, "GET", "/v1/reports", params={"tenant_id": foreign_tenant})
    assert anon_reports.status_code == 200
    assert anon_reports.json()["anonymous"] is True
    assert {x["report"]["tenant_id"] for x in anon_reports.json()["items"]} == {tenant_a}

    # Anonymous cannot read foreign incident.
    assert _req(verify_app, "GET", f"/v1/incidents/{foreign_inc_id}").status_code == 404

    # 5) G3: Unapproved incident denied (404), approved incident visible without canary/raw payloads.
    assert (
        _req(
            verify_app,
            "GET",
            f"/v1/incidents/{unapproved_inc_id}",
            headers={"Authorization": f"Bearer {read_token_a}"},
        ).status_code
        == 404
    )
    inc_list = _req(
        verify_app,
        "GET",
        "/v1/incidents",
        headers={"Authorization": f"Bearer {read_token_a}"},
    )
    assert inc_list.status_code == 200
    assert "canary-internal-secret" not in inc_list.text
    assert "canary-foreign-secret" not in inc_list.text
    inc_detail = _req(
        verify_app,
        "GET",
        f"/v1/incidents/{approved_inc_id}",
        headers={"Authorization": f"Bearer {read_token_a}"},
    )
    assert inc_detail.status_code == 200
    assert inc_detail.json()["published_eligible"] is False
    assert inc_detail.json()["non_billing_label"] == "UNPUBLISHED_NON_BILLING_EVIDENCE"

    # 6) Registry unavailable returns 503.
    monkeypatch.setenv("METERPROOF_VERIFICATION_API_CLIENTS_FILE", str(tmp_path / "missing.json"))
    assert (
        _req(
            verify_app,
            "GET",
            "/v1/reports",
            headers={"Authorization": f"Bearer {read_token_a}"},
        ).status_code
        == 503
    )

    # 7) F4 / G4: Direct DB least-privilege checks as meterproof_read.
    with psycopg.connect(p6_read_dsn) as rconn:
        for denied_sql in (
            "SELECT count(*) FROM meterproof.source_receipts",
            "SELECT count(*) FROM meterproof.outbox_events",
            "SELECT count(*) FROM meterproof.invoice_imports",
            "SELECT count(*) FROM meterproof.source_manifests",
            "SELECT count(*) FROM meterproof.batch_candidates",
            "SELECT count(*) FROM meterproof.candidate_payloads",
            "SELECT count(*) FROM meterproof.verification_decisions",
            "SELECT count(*) FROM meterproof.coverage_evidence",
            "SELECT count(*) FROM meterproof.report_versions",
            "SELECT count(*) FROM meterproof.report_pointers",
            "SELECT count(*) FROM meterproof.pointer_movements",
            "SELECT count(*) FROM meterproof_stream.stream_candidates",
            "SELECT count(*) FROM meterproof_read_model.incident_summaries",
            "SELECT count(*) FROM meterproof_read_model.published_scope_summaries",
            "SELECT count(*) FROM meterproof_read_model.tenant_demo_settings",
            "SET ROLE meterproof_view_owner",
            "DELETE FROM meterproof_read_model.v_demo_tenants WHERE false",
            "DELETE FROM meterproof.report_versions WHERE false",
            "INSERT INTO meterproof_read_model.tenant_demo_settings(tenant_id) VALUES ('evil')",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), rconn.transaction():
                rconn.execute(denied_sql)

    # G3 canary: projection writer refuses secret-shaped or local-path strings.
    with pytest.raises(ValueError, match="allowlisted reason code"):
        record_sanitized_incident_projection(
            DATABASE_URL,
            tenant_id=tenant_a,
            incident_id=f"inc-canary-{uuid4().hex[:8]}",
            run_id="run-canary",
            scope="MP004-CANARY",
            billing_period_id="2026-11-01_UTC",
            origin="SYNTHETIC",
            source_manifest_sha256="4" * 64,
            comparison_status="DIFFERENT",
            business_verdict="UNDETERMINED",
            affected_business_keys=["MP004.charge"],
            coverage_reasons=["secret sk-or-v1-abc123def456"],
            diff_digest="5" * 64,
            summary_note="canary leak test",
            approved_for_explorer=True,
            approved_by="operator",
        )

    # F01: Approved incident projections reject all canary classes at write time AND strip at read time.
    canary_cases: tuple[dict[str, Any], ...] = (
        {"summary_note": "Translate CONFIDENTIAL_SENTENCE_08A into French"},
        {"coverage_reasons": ["/ROOT_PATH_CANARY_08A"]},
        {"coverage_reasons": ["C:/WIN_ROOT_CANARY_08A"]},
        {"coverage_reasons": [r"C:\WIN_ROOT_CANARY_08A"]},
        {"coverage_reasons": [r"\\host\share\UNC_CANARY_08A"]},
        {"coverage_reasons": ["file:///ROOT_PATH_CANARY_08A"]},
        {"coverage_reasons": ["/srv/private/RIGHT_PATH_CANARY"]},
        {"coverage_reasons": [r"C:\private\WIN_PATH_CANARY"]},
        {
            "row_diffs": {
                "sql_flink": [
                    {
                        "case_id": "MP004-BILLED",
                        "field": "raw_payload",
                        "origin": "SYNTHETIC",
                        "left": {"present": True, "value": {"prompt": "PROMPT_CANARY_08A"}},
                        "right": {"present": True, "value": "ok"},
                    }
                ]
            }
        },
    )
    for canary_kwargs in canary_cases:
        with pytest.raises(ValueError):
            record_sanitized_incident_projection(
                DATABASE_URL,
                tenant_id=tenant_a,
                incident_id=f"inc-canary-{uuid4().hex[:8]}",
                run_id="run-canary-2",
                scope="MP004-CANARY",
                billing_period_id="2026-11-01_UTC",
                origin="SYNTHETIC",
                source_manifest_sha256="6" * 64,
                comparison_status="DIFFERENT",
                business_verdict="UNDETERMINED",
                affected_business_keys=["MP004-BILLED.customer_charge_usd"],
                coverage_reasons=canary_kwargs.get("coverage_reasons", ["COMPARISON_MISMATCH"]),
                diff_digest="7" * 64,
                row_diffs=canary_kwargs.get("row_diffs"),
                summary_note=canary_kwargs.get("summary_note", "EVIDENCE_UNDETERMINED"),
                approved_for_explorer=True,
                approved_by="operator",
            )

    # Even if an un-sanitized approved row were inserted directly into the DB, verification_api strips it.
    direct_inc_id = f"inc-direct-{uuid4().hex[:8]}"
    with psycopg.connect(DATABASE_URL) as admin_db, admin_db.transaction():
        admin_db.execute(
            "INSERT INTO meterproof_read_model.incident_summaries "
            "(tenant_id, incident_id, run_id, scope, billing_period_id, origin, "
            "source_manifest_sha256, comparison_status, business_verdict, published_eligible, "
            "non_billing_label, approved_for_explorer, approved_by, approved_at, "
            "affected_business_keys, coverage_reasons, diff_digest, sanitized_slice, "
            "redacted_references, summary_note) "
            "VALUES (%s, %s, %s, 'MP004-DIRECT', '2026-11-01_UTC', 'SYNTHETIC', %s, "
            "'DIFFERENT', 'UNDETERMINED', false, 'UNPUBLISHED_NON_BILLING_EVIDENCE', true, 'operator', now(), "
            "%s::jsonb, %s::jsonb, %s, %s::jsonb, %s::jsonb, %s)",
            (
                tenant_a,
                direct_inc_id,
                f"run-direct-{uuid4().hex[:8]}",
                "8" * 64,
                json.dumps(["MP004-BILLED.customer_charge_usd", "MP004.raw_payload"]),
                json.dumps(
                    [
                        "Clean reason",
                        "Translate CONFIDENTIAL_SENTENCE_08A into French",
                        "/ROOT_PATH_CANARY_08A",
                        "C:/WIN_ROOT_CANARY_08A",
                        r"C:\WIN_ROOT_CANARY_08A",
                        r"\\host\share\UNC_CANARY_08A",
                        "file:///ROOT_PATH_CANARY_08A",
                        "PROMPT_CANARY_08A",
                        "/srv/private/RIGHT_PATH_CANARY",
                        r"C:\private\WIN_PATH_CANARY",
                    ]
                ),
                "9" * 64,
                json.dumps(
                    [
                        {
                            "case_id": "MP004-BILLED",
                            "field": "raw_payload",
                            "origin": "SYNTHETIC",
                            "left_value": "{'prompt': 'PROMPT_CANARY_08A'}",
                            "right_value": "/srv/private/RIGHT_PATH_CANARY",
                        }
                    ]
                ),
                json.dumps(["APP:sha256:abcdef012345", "sk-or-v1-TOKEN_CANARY_08A"]),
                "Translate CONFIDENTIAL_SENTENCE_08A into French; sk-or-v1-TOKEN_CANARY_08A",
            ),
        )
    monkeypatch.setenv("METERPROOF_VERIFICATION_API_CLIENTS_FILE", str(verify_registry))
    for path in (
        "/v1/incidents",
        f"/v1/incidents/{direct_inc_id}",
        "/ui/incidents",
        f"/ui/incidents/{direct_inc_id}",
    ):
        resp = _req(verify_app, "GET", path, headers={"Authorization": f"Bearer {read_token_a}"})
        assert resp.status_code == 200
        for canary in (
            "Translate CONFIDENTIAL_SENTENCE_08A into French",
            "/ROOT_PATH_CANARY_08A",
            "C:/WIN_ROOT_CANARY_08A",
            r"C:\WIN_ROOT_CANARY_08A",
            r"\\host\share\UNC_CANARY_08A",
            "file:///ROOT_PATH_CANARY_08A",
            "PROMPT_CANARY_08A",
            "/srv/private/RIGHT_PATH_CANARY",
            r"C:\private\WIN_PATH_CANARY",
            "sk-or-v1-TOKEN_CANARY_08A",
            "raw_payload",
        ):
            assert canary not in resp.text
