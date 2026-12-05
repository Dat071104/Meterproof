"""G8 live backup/restore drill into a distinct fresh PostgreSQL cluster/volume + negative control."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import subprocess
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from conftest import DATABASE_URL, PROVIDER_BINDING, APIHarness
from test_p6_verification_api import _seed_two_versions_for_tenant

from services.ingestion_api.app import create_app as create_ingest_app
from tools.meterproof.p6_backup_restore import (
    RestoreVerificationError,
    ensure_cluster_roles_for_restore,
    pg_dump_consistent,
    pg_restore_into_cluster,
    verify_restored_database,
)
from tools.meterproof.p6_read_model import record_sanitized_incident_projection

ROOT = Path(__file__).resolve().parents[2]
MAIN_COMPOSE = ROOT / "infra" / "compose" / "compose.yaml"
DRILL_COMPOSE = ROOT / "infra" / "compose" / "compose.p6-drill.yaml"
DRILL_PROJECT = f"meterproof_p6_restore_{uuid4().hex[:8]}"
DRILL_PORT = "54339"

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in"),
]


def test_p6_backup_restore_fresh_cluster_and_negative_controls(
    api_harness,
    p6_read_dsn: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    del p6_read_dsn  # ensures 0011 + role exists on source DB
    from tools.meterproof.p4_setup import ensure_p4_database_setup

    ensure_p4_database_setup(
        DATABASE_URL,
        cdc_password=secrets.token_urlsafe(24),
        sink_password=secrets.token_urlsafe(24),
        create_cdc_slot=False,
    )
    tenant_a, _v1, v2 = _seed_two_versions_for_tenant(api_harness, tmp_path / "seed")
    record_sanitized_incident_projection(
        DATABASE_URL,
        tenant_id=tenant_a,
        incident_id=f"br-inc-{uuid4().hex[:8]}",
        run_id=f"br-run-{uuid4().hex[:8]}",
        scope="MP004-BILLED",
        billing_period_id=v2["billing_period_id"],
        origin="SYNTHETIC",
        source_manifest_sha256=v2["source_manifest_sha256"],
        comparison_status="DIFFERENT",
        business_verdict="UNDETERMINED",
        affected_business_keys=["MP004-BILLED.customer_charge_usd"],
        coverage_reasons=["RESTORE_CONTROL"],
        diff_digest="a" * 64,
        summary_note="RESTORE_CONTROL",
        approved_for_explorer=True,
        approved_by="operator",
    )

    # Plant populated foreign tenant (tenant_b) with published versions + approved incident.
    tenant_b = api_harness.foreign_tenant_id
    tok_b = secrets.token_urlsafe(24)
    reg_b = tmp_path / "ingest-b.json"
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
    _, _bv1, bv2 = _seed_two_versions_for_tenant(harness_b, tmp_path / "seed_b")
    record_sanitized_incident_projection(
        DATABASE_URL,
        tenant_id=tenant_b,
        incident_id=f"br-inc-b-{uuid4().hex[:8]}",
        run_id=f"br-run-b-{uuid4().hex[:8]}",
        scope="MP004-FOREIGN",
        billing_period_id=bv2["billing_period_id"],
        origin="SYNTHETIC",
        source_manifest_sha256=bv2["source_manifest_sha256"],
        comparison_status="DIFFERENT",
        business_verdict="UNDETERMINED",
        affected_business_keys=["MP004-FOREIGN.customer_charge_usd"],
        coverage_reasons=["RESTORE_CONTROL"],
        diff_digest="b" * 64,
        summary_note="RESTORE_CONTROL",
        approved_for_explorer=True,
        approved_by="operator",
    )

    read_token = secrets.token_urlsafe(24)
    read_token_b = secrets.token_urlsafe(24)
    clients_file = tmp_path / "restore-verify-clients.json"
    clients_file.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(read_token.encode()).hexdigest(),
                        "tenant_id": tenant_a,
                        "scope": "read",
                    },
                    {
                        "token_sha256": hashlib.sha256(read_token_b.encode()).hexdigest(),
                        "tenant_id": tenant_b,
                        "scope": "read",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    dump_path = tmp_path / "meterproof-p6-backup.dump"
    dump_sha = pg_dump_consistent(
        compose_file=MAIN_COMPOSE,
        pg_service="postgres",
        pg_user=os.getenv("METERPROOF_POSTGRES_USER", "meterproof_local"),
        pg_db=os.getenv("METERPROOF_POSTGRES_DB", "meterproof"),
        output_dump_path=dump_path,
    )
    assert len(dump_sha) == 64

    drill_env = {
        **os.environ,
        "METERPROOF_DRILL_POSTGRES_PORT": DRILL_PORT,
    }
    try:
        up = subprocess.run(
            [
                "docker",
                "compose",
                "-p",
                DRILL_PROJECT,
                "-f",
                str(DRILL_COMPOSE),
                "up",
                "-d",
                "--wait",
            ],
            env=drill_env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert up.returncode == 0, up.stderr

        restored_admin_dsn = (
            f"postgresql://meterproof_local:meterproof_local_only@127.0.0.1:{DRILL_PORT}/meterproof"
        )
        restored_read_dsn = ensure_cluster_roles_for_restore(
            restored_admin_dsn,
            read_password="restore-ephemeral-password-1",
            source_admin_dsn=DATABASE_URL,
        )

        # Negative control 1: corrupted dump copy must fail pg_restore without dirtying fresh DB.
        corrupt_path = tmp_path / "corrupt.dump"
        corrupt_bytes = bytearray(dump_path.read_bytes())
        corrupt_bytes[len(corrupt_bytes) // 2 :] = b"\x00" * (
            len(corrupt_bytes) - len(corrupt_bytes) // 2
        )
        corrupt_path.write_bytes(bytes(corrupt_bytes))
        corrupt_base = restored_admin_dsn.rsplit("/", 1)[0]
        with psycopg.connect(corrupt_base + "/postgres", autocommit=True) as d_admin:
            d_admin.execute("CREATE DATABASE corrupt_probe")
        bad_restore = pg_restore_into_cluster(
            compose_file=DRILL_COMPOSE,
            project_name=DRILL_PROJECT,
            pg_service="drill-postgres",
            pg_user="meterproof_local",
            pg_db="corrupt_probe",
            dump_path=corrupt_path,
        )
        assert bad_restore.returncode != 0

        # Valid restore into fresh cluster/volume.
        ok_restore = pg_restore_into_cluster(
            compose_file=DRILL_COMPOSE,
            project_name=DRILL_PROJECT,
            pg_service="drill-postgres",
            pg_user="meterproof_local",
            pg_db="meterproof",
            dump_path=dump_path,
        )
        assert ok_restore.returncode == 0, ok_restore.stderr.decode(errors="replace")

        # Negative control 2: omit RLS policy on restored DB -> verify_restored_database MUST FAIL.
        with psycopg.connect(restored_admin_dsn) as r_admin, r_admin.transaction():
            r_admin.execute("DROP POLICY p6_view_owner_tenant_select ON meterproof.report_versions")
        with pytest.raises(RestoreVerificationError, match="RLS policy"):
            verify_restored_database(
                source_admin_dsn=DATABASE_URL,
                restored_admin_dsn=restored_admin_dsn,
                restored_read_dsn=restored_read_dsn,
                tenant_id=tenant_a,
                foreign_tenant_id=tenant_b,
                read_clients_file=clients_file,
                read_token=read_token,
                foreign_read_token=read_token_b,
            )

        # Restore policy and verify negative control 3: disabled trigger MUST FAIL verification.
        with psycopg.connect(restored_admin_dsn) as r_admin, r_admin.transaction():
            r_admin.execute(
                "CREATE POLICY p6_view_owner_tenant_select ON meterproof.report_versions "
                "FOR SELECT TO meterproof_view_owner "
                "USING (tenant_id = NULLIF(current_setting('meterproof.tenant_id', true), ''))"
            )
            r_admin.execute(
                "ALTER TABLE meterproof.report_versions DISABLE TRIGGER trg_report_versions_immutable"
            )
        with pytest.raises(RestoreVerificationError, match="trigger"):
            verify_restored_database(
                source_admin_dsn=DATABASE_URL,
                restored_admin_dsn=restored_admin_dsn,
                restored_read_dsn=restored_read_dsn,
                tenant_id=tenant_a,
                foreign_tenant_id=tenant_b,
                read_clients_file=clients_file,
                read_token=read_token,
                foreign_read_token=read_token_b,
            )

        # Re-enable trigger and verify a restored-only column grant is visible in the ACL map.
        with psycopg.connect(restored_admin_dsn) as r_admin, r_admin.transaction():
            r_admin.execute(
                "ALTER TABLE meterproof.report_versions ENABLE TRIGGER trg_report_versions_immutable"
            )
            r_admin.execute(
                "GRANT SELECT(provider_account_ref) ON meterproof.source_receipts "
                "TO meterproof_cdc_reader"
            )
        with pytest.raises(RestoreVerificationError, match="column ACL map"):
            verify_restored_database(
                source_admin_dsn=DATABASE_URL,
                restored_admin_dsn=restored_admin_dsn,
                restored_read_dsn=restored_read_dsn,
                tenant_id=tenant_a,
                foreign_tenant_id=tenant_b,
                read_clients_file=clients_file,
                read_token=read_token,
                foreign_read_token=read_token_b,
            )

        # The grant is confined to the disposable restore; revocation restores parity.
        with psycopg.connect(restored_admin_dsn) as r_admin, r_admin.transaction():
            r_admin.execute(
                "REVOKE SELECT(provider_account_ref) ON meterproof.source_receipts "
                "FROM meterproof_cdc_reader"
            )
        post_column_revoke = verify_restored_database(
            source_admin_dsn=DATABASE_URL,
            restored_admin_dsn=restored_admin_dsn,
            restored_read_dsn=restored_read_dsn,
            tenant_id=tenant_a,
            foreign_tenant_id=tenant_b,
            read_clients_file=clients_file,
            read_token=read_token,
            foreign_read_token=read_token_b,
        )
        assert post_column_revoke["verified"] is True

        # Negative control 5: extra table grant MUST FAIL verification.
        with psycopg.connect(restored_admin_dsn) as r_admin, r_admin.transaction():
            r_admin.execute("GRANT SELECT ON meterproof.source_receipts TO meterproof_read")
        with pytest.raises(RestoreVerificationError, match="ACL map|meterproof_read"):
            verify_restored_database(
                source_admin_dsn=DATABASE_URL,
                restored_admin_dsn=restored_admin_dsn,
                restored_read_dsn=restored_read_dsn,
                tenant_id=tenant_a,
                foreign_tenant_id=tenant_b,
                read_clients_file=clients_file,
                read_token=read_token,
                foreign_read_token=read_token_b,
            )

        # Revoke extra grant and run full positive restore verification on both populated tenants.
        with psycopg.connect(restored_admin_dsn) as r_admin, r_admin.transaction():
            r_admin.execute("REVOKE SELECT ON meterproof.source_receipts FROM meterproof_read")

        summary = verify_restored_database(
            source_admin_dsn=DATABASE_URL,
            restored_admin_dsn=restored_admin_dsn,
            restored_read_dsn=restored_read_dsn,
            tenant_id=tenant_a,
            foreign_tenant_id=tenant_b,
            read_clients_file=clients_file,
            read_token=read_token,
            foreign_read_token=read_token_b,
        )
        assert summary["verified"] is True
        assert summary["verified_report_versions"] >= 4
        assert "Logical DB/report recovery only" in summary["scope_limit"]
    finally:
        subprocess.run(
            [
                "docker",
                "compose",
                "-p",
                DRILL_PROJECT,
                "-f",
                str(DRILL_COMPOSE),
                "down",
                "-v",
                "--remove-orphans",
            ],
            env=drill_env,
            capture_output=True,
            check=False,
        )
