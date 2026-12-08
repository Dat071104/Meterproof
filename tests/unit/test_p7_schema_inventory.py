"""Offline unit and causal controls for p7_schema_inventory (D3e)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tools.meterproof.p7_schema_inventory import verify_docs_match_inventory

ROOT = Path(__file__).resolve().parents[2]


def _sample_inventory() -> dict[str, Any]:
    return {
        "schema": "meterproof.schema_inventory.v1",
        "relations": {
            "meterproof.source_receipts": {
                "type": "BASE TABLE",
                "columns": [
                    {"name": "tenant_id", "data_type": "text", "is_nullable": False},
                    {"name": "source_receipt_id", "data_type": "text", "is_nullable": False},
                ],
            },
            "meterproof_read_model.v_published_reports": {
                "type": "VIEW",
                "columns": [
                    {"name": "tenant_id", "data_type": "text", "is_nullable": True},
                    {"name": "report_version_id", "data_type": "text", "is_nullable": True},
                ],
            },
        },
        "roles": {
            "meterproof_view_owner": {"rolcanlogin": False, "rolbypassrls": False},
            "meterproof_read": {"rolcanlogin": True, "rolbypassrls": False},
        },
        "policies": [
            {
                "schemaname": "meterproof_read_model",
                "tablename": "tenant_demo_settings",
                "policyname": "p6_view_owner_tenant_select",
                "cmd": "SELECT",
                "roles": ["meterproof_view_owner"],
            }
        ],
    }


def test_schema_inventory_doc_matcher_and_causal_diffs() -> None:
    inv = _sample_inventory()
    erd_ok = """# ERD
## Implemented Database Schema, Role, and Policy Inventory
- `meterproof.source_receipts` (BASE TABLE): `tenant_id`, `source_receipt_id`
- `meterproof_read_model.v_published_reports` (VIEW): `tenant_id`, `report_version_id`
- Role `meterproof_view_owner` (login=False, bypassrls=False, comment=None)
- Role `meterproof_read` (login=True, bypassrls=False, comment=None)
- Policy `p6_view_owner_tenant_select` on `meterproof_read_model.tenant_demo_settings` (`SELECT` to `meterproof_view_owner`)
"""
    lineage_ok = """# Lineage
- `verification_api` reads `meterproof_read_model.v_published_reports` via `meterproof_read` and `p6_view_owner_tenant_select`
- CAS pointer `report_pointers` / `pointer_movements`
- Source cut `source_manifests`
"""
    res = verify_docs_match_inventory(inv, erd_text=erd_ok, lineage_text=lineage_ok)
    assert res["matched"] is True
    assert res["diffs"] == []

    # Missing column in ERD -> non-empty diff
    erd_missing_col = erd_ok.replace("`source_receipt_id`", "`other_col`")
    res_col = verify_docs_match_inventory(inv, erd_text=erd_missing_col, lineage_text=lineage_ok)
    assert res_col["matched"] is False
    assert any("source_receipt_id" in d for d in res_col["diffs"])

    # Missing role in ERD -> non-empty diff
    erd_missing_role = erd_ok.replace("meterproof_read", "other_role")
    res_role = verify_docs_match_inventory(inv, erd_text=erd_missing_role, lineage_text=lineage_ok)
    assert res_role["matched"] is False
    assert any("meterproof_read" in d for d in res_role["diffs"])

    # Missing policy in ERD -> non-empty diff
    erd_missing_pol = erd_ok.replace("p6_view_owner_tenant_select", "other_policy")
    res_pol = verify_docs_match_inventory(inv, erd_text=erd_missing_pol, lineage_text=lineage_ok)
    assert res_pol["matched"] is False
    assert any("p6_view_owner_tenant_select" in d for d in res_pol["diffs"])


def test_schema_inventory_rejects_prose_bypass_and_attribute_changes() -> None:
    """S3 causal controls: prose-only mention, type/role/policy attribute changes, and view deletion."""
    inv = _sample_inventory()
    erd_ok = """# ERD
## Implemented Database Schema, Role, and Policy Inventory
- `meterproof.source_receipts` (BASE TABLE): `tenant_id`, `source_receipt_id`
- `meterproof_read_model.v_published_reports` (VIEW): `tenant_id`, `report_version_id`
- Role `meterproof_view_owner` (login=False, bypassrls=False, comment=None)
- Role `meterproof_read` (login=True, bypassrls=False, comment=None)
- Policy `p6_view_owner_tenant_select` on `meterproof_read_model.tenant_demo_settings` (`SELECT` to `meterproof_view_owner`)
"""
    lineage_ok = """# Lineage
- `verification_api` reads `meterproof_read_model.v_published_reports` and `meterproof_read_model.v_approved_incidents`
- CAS pointer `report_pointers` / `source_manifests`
"""
    inv["relations"]["meterproof_read_model.v_approved_incidents"] = {
        "type": "VIEW",
        "columns": [{"name": "tenant_id", "data_type": "text", "is_nullable": True}],
    }
    erd_ok = erd_ok.replace(
        "- `meterproof_read_model.v_published_reports` (VIEW): `tenant_id`, `report_version_id`\n",
        "- `meterproof_read_model.v_approved_incidents` (VIEW): `tenant_id`\n"
        "- `meterproof_read_model.v_published_reports` (VIEW): `tenant_id`, `report_version_id`\n",
    )

    ok = verify_docs_match_inventory(inv, erd_text=erd_ok, lineage_text=lineage_ok)
    assert ok["matched"] is True, ok
    assert "checked_scope" in ok

    # 1. Prose-only mention of relation without structured declaration must fail (not bypass columns)
    erd_prose_only = erd_ok.replace(
        "- `meterproof.source_receipts` (BASE TABLE): `tenant_id`, `source_receipt_id`\n",
        "Prose mention of `meterproof.source_receipts` only.\n",
    )
    r1 = verify_docs_match_inventory(inv, erd_text=erd_prose_only, lineage_text=lineage_ok)
    assert r1["matched"] is False

    # 2. Relation type change (BASE TABLE -> VIEW) must fail
    erd_bad_type = erd_ok.replace(
        "`meterproof.source_receipts` (BASE TABLE)",
        "`meterproof.source_receipts` (VIEW)",
    )
    r2 = verify_docs_match_inventory(inv, erd_text=erd_bad_type, lineage_text=lineage_ok)
    assert r2["matched"] is False

    # 3. Role attribute change (login=True -> login=False) must fail
    erd_bad_role = erd_ok.replace(
        "Role `meterproof_read` (login=True, bypassrls=False, comment=None)",
        "Role `meterproof_read` (login=False, bypassrls=False, comment=None)",
    )
    r3 = verify_docs_match_inventory(inv, erd_text=erd_bad_role, lineage_text=lineage_ok)
    assert r3["matched"] is False

    # 4. Policy command change (SELECT -> ALL) must fail
    erd_bad_pol = erd_ok.replace("(`SELECT` to", "(`ALL` to")
    r4 = verify_docs_match_inventory(inv, erd_text=erd_bad_pol, lineage_text=lineage_ok)
    assert r4["matched"] is False

    # 5. Deleting a non-v_published_reports read view from LINEAGE_AND_TRACE must fail
    lineage_missing_view = lineage_ok.replace(
        "`meterproof_read_model.v_approved_incidents`", "other"
    )
    r5 = verify_docs_match_inventory(inv, erd_text=erd_ok, lineage_text=lineage_missing_view)
    assert r5["matched"] is False
