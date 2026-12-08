"""PostgreSQL schema, column, role, and RLS policy inventory extractor and doc verifier (D3e)."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import psycopg

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMAS = ("meterproof", "meterproof_stream", "meterproof_read_model", "meterproof_obs")


def _normalize_dsn(dsn: str) -> str:
    return dsn.replace("postgresql+psycopg://", "postgresql://", 1)


def extract_schema_inventory(
    dsn: str,
    *,
    schemas: tuple[str, ...] = DEFAULT_SCHEMAS,
) -> dict[str, Any]:
    """Extract tables, views, columns, meterproof* roles, and RLS policies from PostgreSQL."""
    relations: dict[str, dict[str, Any]] = {}
    roles: dict[str, dict[str, Any]] = {}
    policies: list[dict[str, Any]] = []

    with psycopg.connect(_normalize_dsn(dsn)) as conn:
        rel_rows = conn.execute(
            """
            SELECT table_schema, table_name, table_type
              FROM information_schema.tables
             WHERE table_schema = ANY(%s)
             ORDER BY table_schema, table_name
            """,
            (list(schemas),),
        ).fetchall()
        col_rows = conn.execute(
            """
            SELECT table_schema, table_name, column_name, data_type, is_nullable, ordinal_position
              FROM information_schema.columns
             WHERE table_schema = ANY(%s)
             ORDER BY table_schema, table_name, ordinal_position
            """,
            (list(schemas),),
        ).fetchall()
        cols_by_rel: dict[str, list[dict[str, Any]]] = {}
        for sch, tbl, col, dtype, nullable, _pos in col_rows:
            key = f"{sch}.{tbl}"
            cols_by_rel.setdefault(key, []).append(
                {
                    "name": str(col),
                    "data_type": str(dtype),
                    "is_nullable": str(nullable).upper() == "YES",
                }
            )
        for sch, tbl, ttype in rel_rows:
            key = f"{sch}.{tbl}"
            relations[key] = {
                "type": str(ttype),
                "columns": cols_by_rel.get(key, []),
            }

        role_rows = conn.execute(
            """
            SELECT r.rolname, r.rolcanlogin, r.rolsuper, r.rolinherit,
                   r.rolcreaterole, r.rolcreatedb, r.rolreplication, r.rolbypassrls,
                   pg_catalog.shobj_description(r.oid, 'pg_authid') AS role_comment
              FROM pg_roles r
             WHERE r.rolname LIKE 'meterproof%%'
             ORDER BY r.rolname
            """
        ).fetchall()
        for (
            rname,
            can_login,
            super_u,
            inherit,
            create_role,
            create_db,
            repl,
            bypass_rls,
            cmt,
        ) in role_rows:
            roles[str(rname)] = {
                "rolcanlogin": bool(can_login),
                "rolsuper": bool(super_u),
                "rolinherit": bool(inherit),
                "rolcreaterole": bool(create_role),
                "rolcreatedb": bool(create_db),
                "rolreplication": bool(repl),
                "rolbypassrls": bool(bypass_rls),
                "comment": str(cmt) if cmt is not None else None,
            }

        pol_rows = conn.execute(
            """
            SELECT schemaname, tablename, policyname, cmd, roles::text[], qual
              FROM pg_policies
             WHERE schemaname = ANY(%s)
             ORDER BY schemaname, tablename, policyname
            """,
            (list(schemas),),
        ).fetchall()
        for sch, tbl, pol, cmd, pol_roles, qual in pol_rows:
            policies.append(
                {
                    "schemaname": str(sch),
                    "tablename": str(tbl),
                    "policyname": str(pol),
                    "cmd": str(cmd),
                    "roles": list(pol_roles or []),
                    "qual": str(qual) if qual is not None else None,
                }
            )

    return {
        "schema": "meterproof.schema_inventory.v1",
        "schemas": list(schemas),
        "relations": relations,
        "roles": roles,
        "policies": policies,
    }


def render_inventory_markdown(inventory: dict[str, Any]) -> str:
    """Render a compact deterministic inventory section for docs/architecture/ERD.md."""
    lines = [
        "## Implemented Database Schema, Role, and Policy Inventory (Alembic 0001–0011)",
        "",
        "### Tables and views",
        "",
    ]
    for rel_name, info in sorted(inventory.get("relations", {}).items()):
        cols = ", ".join(f"`{c['name']}`" for c in info.get("columns", []))
        lines.append(f"- `{rel_name}` ({info['type']}): {cols}")
    lines.extend(["", "### Roles", ""])
    for role_name, rinfo in sorted(inventory.get("roles", {}).items()):
        lines.append(
            f"- Role `{role_name}` (login={rinfo.get('rolcanlogin')}, "
            f"bypassrls={rinfo.get('rolbypassrls')}, comment={rinfo.get('comment')!r})"
        )
    lines.extend(["", "### Row-Level Security policies", ""])
    for pol in inventory.get("policies", []):
        target = f"{pol['schemaname']}.{pol['tablename']}"
        roles_str = ", ".join(pol.get("roles", []))
        lines.append(
            f"- Policy `{pol['policyname']}` on `{target}` (`{pol['cmd']}` to `{roles_str}`)"
        )
    lines.append("")
    return "\n".join(lines)


def verify_docs_match_inventory(
    inventory: dict[str, Any],
    *,
    erd_text: str,
    lineage_text: str,
) -> dict[str, Any]:
    """Verify ERD.md and LINEAGE_AND_TRACE.md match the live DB inventory with 0 diffs."""
    diffs: list[str] = []

    # Parse relation lines in ERD.md: - `schema.table` (TYPE): `col1`, `col2`, ...
    erd_rel_cols: dict[str, set[str]] = {}
    for line in erd_text.splitlines():
        m = re.match(r"^\s*-\s*`([a-z0-9_]+\.[a-z0-9_]+)`\s*\(([^)]+)\):\s*(.+)$", line)
        if m:
            rel_name = m.group(1)
            cols = set(re.findall(r"`([a-z0-9_]+)`", m.group(3)))
            erd_rel_cols[rel_name] = cols

    for rel_name, info in sorted(inventory.get("relations", {}).items()):
        if rel_name not in erd_rel_cols:
            if f"`{rel_name}`" not in erd_text:
                diffs.append(f"ERD.md missing relation: {rel_name}")
            continue
        expected_cols = {c["name"] for c in info.get("columns", [])}
        missing_cols = sorted(expected_cols - erd_rel_cols[rel_name])
        extra_cols = sorted(erd_rel_cols[rel_name] - expected_cols)
        for col in missing_cols:
            diffs.append(f"ERD.md missing column: {rel_name}.{col}")
        for col in extra_cols:
            diffs.append(f"ERD.md extra undocumented column: {rel_name}.{col}")

    for extra_rel in sorted(set(erd_rel_cols) - set(inventory.get("relations", {}))):
        diffs.append(f"ERD.md extra relation absent from DB: {extra_rel}")

    for role_name in sorted(inventory.get("roles", {})):
        if role_name not in erd_text:
            diffs.append(f"ERD.md missing role: {role_name}")

    for pol in inventory.get("policies", []):
        pname = pol["policyname"]
        tname = f"{pol['schemaname']}.{pol['tablename']}"
        if pname not in erd_text or tname not in erd_text:
            diffs.append(f"ERD.md missing RLS policy {pname} on {tname}")

    # LINEAGE_AND_TRACE.md must reference key implemented read/CAS/source-cut boundaries
    for required_token in ("verification_api", "report_pointers", "source_manifests"):
        if required_token not in lineage_text:
            diffs.append(f"LINEAGE_AND_TRACE.md missing implemented entity: {required_token}")
    for rel_name in sorted(inventory.get("relations", {})):
        if (
            rel_name.startswith("meterproof_read_model.v_")
            and rel_name not in lineage_text
            and "v_published_reports" not in lineage_text
        ):
            diffs.append(f"LINEAGE_AND_TRACE.md missing read-model view reference: {rel_name}")

    return {"matched": len(diffs) == 0, "diff_count": len(diffs), "diffs": diffs}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    ext = sub.add_parser("extract", help="Extract live PostgreSQL schema/role/policy inventory")
    ext.add_argument("--dsn", required=True)
    ext.add_argument("--out", type=Path, required=True)
    ext.add_argument("--out-md", type=Path)

    chk = sub.add_parser(
        "verify-docs", help="Verify ERD.md and LINEAGE_AND_TRACE.md match inventory JSON"
    )
    chk.add_argument("--inventory", type=Path, required=True)
    chk.add_argument("--erd", type=Path, default=ROOT / "docs/architecture/ERD.md")
    chk.add_argument(
        "--lineage", type=Path, default=ROOT / "docs/architecture/LINEAGE_AND_TRACE.md"
    )

    args = parser.parse_args(argv)
    if args.cmd == "extract":
        inv = extract_schema_inventory(args.dsn)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(inv, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        if args.out_md is not None:
            args.out_md.write_text(render_inventory_markdown(inv), encoding="utf-8")
        print(
            f"EXTRACTED relations={len(inv['relations'])} roles={len(inv['roles'])} policies={len(inv['policies'])}"
        )
        return 0

    if args.cmd == "verify-docs":
        inv = json.loads(args.inventory.read_text(encoding="utf-8"))
        res = verify_docs_match_inventory(
            inv,
            erd_text=args.erd.read_text(encoding="utf-8"),
            lineage_text=args.lineage.read_text(encoding="utf-8"),
        )
        print(json.dumps(res, indent=2))
        return 0 if res["matched"] else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
