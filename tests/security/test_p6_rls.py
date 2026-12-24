"""F5 / G4 PostgreSQL Row-Level Security (RLS) controls and disposable negative controls."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql

from core.publication.publisher import begin_execution, publish
from core.publication.verification import finalize_execution
from core.replay.isolated import load_verified_snapshot, replay_bundle
from tools.meterproof.p6_read_model import (
    provision_ephemeral_read_login,
    record_sanitized_incident_projection,
    set_public_demo_tenant,
    upsert_published_scope_summary,
)

ROOT = Path(__file__).resolve().parents[2]

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in"),
]


def _seed_report(
    api_harness: Any,
    admin_dsn: str,
    artifacts: Path,
    *,
    scope: str,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[str, str]:
    import p3_support

    from tests.security import conftest

    monkeypatch.setenv("METERPROOF_DATABASE_URL", admin_dsn)
    monkeypatch.setattr(conftest._INTEGRATION_CONFTEST, "DATABASE_URL", admin_dsn)
    monkeypatch.setattr(conftest, "DATABASE_URL", admin_dsn)
    monkeypatch.setattr(p3_support, "DATABASE_URL", admin_dsn)
    artifacts.mkdir(parents=True, exist_ok=True)
    population = p3_support.seed(api_harness, artifacts)
    tenant = str(population["tenant"])
    bundle = artifacts / "bundle"
    frozen, _ = p3_support.freeze(population, bundle, scope=scope)
    snapshot = load_verified_snapshot(bundle, ROOT)
    with psycopg.connect(admin_dsn) as db:
        run_id = begin_execution(db, frozen.manifest, scope)
    candidate = replay_bundle(bundle, ROOT, admin_dsn, artifacts, run_id=run_id)
    with psycopg.connect(admin_dsn) as db:
        decision = finalize_execution(
            db, snapshot, candidate, run_id, scope, p3_support.oracle_for(snapshot, scope=scope)
        )
        assert decision["published_eligible"]
        published = publish(db, tenant_id=tenant, run_id=run_id, scope=scope)
    upsert_published_scope_summary(
        admin_dsn,
        tenant_id=tenant,
        report_version_id=published["report_version_id"],
        run_id=run_id,
        scope=scope,
        billing_period_id=published["billing_period_id"],
        origin="SYNTHETIC",
        source_manifest_sha256=published["source_manifest_sha256"],
        receipt_count=len(population["ids"]),
    )
    set_public_demo_tenant(admin_dsn, tenant_id=tenant, public_demo=True)
    record_sanitized_incident_projection(
        admin_dsn,
        tenant_id=tenant,
        incident_id=f"rls-inc-{uuid4().hex[:8]}",
        run_id=f"rls-run-{uuid4().hex[:8]}",
        scope=scope,
        billing_period_id=published["billing_period_id"],
        origin="SYNTHETIC",
        source_manifest_sha256=published["source_manifest_sha256"],
        comparison_status="DIFFERENT",
        business_verdict="UNDETERMINED",
        affected_business_keys=[f"{scope}.customer_charge_usd"],
        coverage_reasons=["TENANT_ISOLATION_CONTROL"],
        diff_digest="a" * 64,
        summary_note="TENANT_ISOLATION_CONTROL",
        approved_for_explorer=True,
        approved_by="rls-test",
    )
    return tenant, str(published["report_version_id"])


def test_rls_cross_tenant_fail_closed_pooled_and_disposable_bypass_control(
    api_harness: Any,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from tests.security import conftest

    base = conftest.DATABASE_URL.rsplit("/", 1)[0]
    disp_name = f"p6_rls_{uuid4().hex[:10]}"
    disp_dsn = f"{base}/{disp_name}"
    with psycopg.connect(base + "/postgres", autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(disp_name)))

    try:
        up = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", "infra/db/alembic.ini", "upgrade", "head"],
            cwd=ROOT,
            env={**os.environ, "METERPROOF_DATABASE_URL": disp_dsn},
            capture_output=True,
            text=True,
            check=False,
        )
        assert up.returncode == 0, up.stderr

        read_dsn = provision_ephemeral_read_login(disp_dsn, password="rls-ephemeral-password-1")

        # Seed two distinct tenants in the same disposable DB.
        tenant_a, _ver_a = _seed_report(
            api_harness, disp_dsn, tmp_path / "ta", scope="P3-F1", monkeypatch=monkeypatch
        )
        # Seed tenant B into the same disposable DB via a dedicated harness.
        tenant_b = api_harness.foreign_tenant_id
        import hashlib
        import json
        import secrets

        from services.ingestion_api.app import create_app as create_ingest_app
        from tests.security.conftest import PROVIDER_BINDING, APIHarness

        tok_b = secrets.token_urlsafe(24)
        reg_b = tmp_path / "reg-b.json"
        reg_b.write_text(
            json.dumps(
                {
                    "clients": [
                        {
                            "token_sha256": hashlib.sha256(tok_b.encode()).hexdigest(),
                            "tenant_id": tenant_b,
                            "provider_binding": PROVIDER_BINDING,
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setenv("METERPROOF_API_CLIENTS_FILE", str(reg_b))
        harness_b = APIHarness(
            create_ingest_app(),
            tenant_b,
            tenant_a,
            {"app": tok_b, "provider": tok_b},
            reg_b,
        )
        _, ver_b = _seed_report(
            harness_b, disp_dsn, tmp_path / "tb", scope="P3-F1", monkeypatch=monkeypatch
        )

        # (a) Cross-tenant query WITH NO WHERE CLAUSE (app filter deliberately bypassed) +
        # (b) Missing/empty tenant setting fail-closed +
        # (c) Pooled connection tenant A -> tenant B -> unset.
        views = (
            "v_published_reports",
            "v_report_pointers",
            "v_pointer_movements",
            "v_published_scope_summaries",
            "v_approved_incidents",
            "v_demo_tenants",
        )
        with psycopg.connect(read_dsn) as pooled:
            # 1) Missing setting -> 0 rows across every view.
            with pooled.transaction():
                for view in views:
                    rows = pooled.execute(
                        f"SELECT tenant_id FROM meterproof_read_model.{view}"
                    ).fetchall()
                    assert rows == [], f"{view} returned rows without tenant setting"

            # 2) Empty string setting -> 0 rows across every view.
            with pooled.transaction():
                pooled.execute("SELECT set_config('meterproof.tenant_id', '', true)")
                for view in views:
                    rows = pooled.execute(
                        f"SELECT tenant_id FROM meterproof_read_model.{view}"
                    ).fetchall()
                    assert rows == [], f"{view} returned rows with empty tenant setting"

            # 3) Pooled Tenant A -> returns ONLY Tenant A rows (even with no WHERE filter!).
            with pooled.transaction():
                pooled.execute("SELECT set_config('meterproof.tenant_id', %s, true)", (tenant_a,))
                for view in views:
                    tenants = {
                        r[0]
                        for r in pooled.execute(
                            f"SELECT tenant_id FROM meterproof_read_model.{view}"
                        ).fetchall()
                    }
                    assert tenants == {tenant_a}, f"{view} leaked tenants {tenants}"

            # 4) Same pooled connection switched to Tenant B -> returns ONLY Tenant B rows.
            with pooled.transaction():
                pooled.execute("SELECT set_config('meterproof.tenant_id', %s, true)", (tenant_b,))
                for view in views:
                    tenants = {
                        r[0]
                        for r in pooled.execute(
                            f"SELECT tenant_id FROM meterproof_read_model.{view}"
                        ).fetchall()
                    }
                    assert tenants == {tenant_b}, f"{view} leaked tenants {tenants}"

            # 5) Same pooled connection after transaction-local reset (unset) -> 0 rows!
            with pooled.transaction():
                for view in views:
                    rows = pooled.execute(
                        f"SELECT tenant_id FROM meterproof_read_model.{view}"
                    ).fetchall()
                    assert rows == [], f"{view} retained tenant setting across pooled tx"

        # (d) G4 second disposable control: drop RLS policy protection -> planted foreign row IS exposed!
        with psycopg.connect(disp_dsn) as admin_db, admin_db.transaction():
            admin_db.execute(
                "DROP POLICY p6_view_owner_tenant_select ON meterproof.report_versions"
            )
            admin_db.execute("ALTER TABLE meterproof.report_versions DISABLE ROW LEVEL SECURITY")

        with psycopg.connect(read_dsn) as rconn, rconn.transaction():
            rconn.execute("SELECT set_config('meterproof.tenant_id', %s, true)", (tenant_a,))
            exposed = {
                r[0]
                for r in rconn.execute(
                    "SELECT tenant_id FROM meterproof_read_model.v_published_reports"
                ).fetchall()
            }
            assert tenant_b in exposed, "disabling RLS must expose planted foreign row"
            # Verify specific foreign report_version_id is exposed when RLS disabled:
            exposed_ids = {
                r[0]
                for r in rconn.execute(
                    "SELECT report_version_id FROM meterproof_read_model.v_published_reports"
                ).fetchall()
            }
            assert ver_b in exposed_ids

        # Restore RLS policy -> foreign row disappears again!
        with psycopg.connect(disp_dsn) as admin_db, admin_db.transaction():
            admin_db.execute("ALTER TABLE meterproof.report_versions ENABLE ROW LEVEL SECURITY")
            admin_db.execute(
                "CREATE POLICY p6_view_owner_tenant_select ON meterproof.report_versions "
                "FOR SELECT TO meterproof_view_owner "
                "USING (tenant_id = NULLIF(current_setting('meterproof.tenant_id', true), ''))"
            )

        with psycopg.connect(read_dsn) as rconn, rconn.transaction():
            rconn.execute("SELECT set_config('meterproof.tenant_id', %s, true)", (tenant_a,))
            restored = {
                r[0]
                for r in rconn.execute(
                    "SELECT tenant_id FROM meterproof_read_model.v_published_reports"
                ).fetchall()
            }
            assert restored == {tenant_a}
    finally:
        with psycopg.connect(base + "/postgres", autocommit=True) as admin:
            admin.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(disp_name))
            )
