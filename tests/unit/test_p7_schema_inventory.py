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
- Role `meterproof_view_owner`
- Role `meterproof_read`
- Policy `p6_view_owner_tenant_select` on `meterproof_read_model.tenant_demo_settings`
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
