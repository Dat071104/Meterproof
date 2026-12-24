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
    """Verify structured relation/column/role/policy declarations in ERD.md and read views in LINEAGE_AND_TRACE.md."""
    diffs: list[str] = []

    # Parse structured relation lines in ERD.md: - `schema.table` (TYPE): `col1`, `col2`, ...
    erd_relations: dict[str, tuple[str, set[str]]] = {}
    # Parse structured role lines in ERD.md: - Role `name` (login=True/False, bypassrls=True/False, comment=...)
    erd_roles: dict[str, dict[str, Any]] = {}
    # Parse structured policy lines in ERD.md: - Policy `pol` on `schema.table` (`CMD` to `roles`)
    erd_policies: set[tuple[str, str, str, tuple[str, ...]]] = set()

    for line in erd_text.splitlines():
        m_rel = re.match(r"^\s*-\s*`([a-z0-9_]+\.[a-z0-9_]+)`\s*\(([^)]+)\):\s*(.+)$", line)
        if m_rel:
            rel_name = m_rel.group(1)
            rel_type = m_rel.group(2).strip()
            cols = set(re.findall(r"`([a-z0-9_]+)`", m_rel.group(3)))
            erd_relations[rel_name] = (rel_type, cols)
            continue

        m_role = re.match(
            r"^\s*-\s*Role\s+`([a-z0-9_]+)`\s*\(\s*login=(True|False)\s*,\s*bypassrls=(True|False)\s*,\s*comment=(.+?)\s*\)\s*$",
            line,
        )
        if m_role:
            rname = m_role.group(1)
            raw_comment = m_role.group(4).strip()
            if raw_comment == "None":
                parsed_comment: str | None = None
            elif (raw_comment.startswith("'") and raw_comment.endswith("'")) or (
                raw_comment.startswith('"') and raw_comment.endswith('"')
            ):
                parsed_comment = raw_comment[1:-1]
            else:
                parsed_comment = raw_comment
            erd_roles[rname] = {
                "rolcanlogin": m_role.group(2) == "True",
                "rolbypassrls": m_role.group(3) == "True",
                "comment": parsed_comment,
            }
            continue

        m_pol = re.match(
            r"^\s*-\s*Policy\s+`([^`]+)`\s+on\s+`([a-z0-9_]+\.[a-z0-9_]+)`\s*\(\s*`([^`]+)`\s+to\s+`([^`]*)`\s*\)\s*$",
            line,
        )
        if m_pol:
            pname = m_pol.group(1)
            tname = m_pol.group(2)
            cmd = m_pol.group(3).strip()
            pol_roles = tuple(sorted(r.strip() for r in m_pol.group(4).split(",") if r.strip()))
            erd_policies.add((tname, pname, cmd, pol_roles))

    for rel_name, info in sorted(inventory.get("relations", {}).items()):
        if rel_name not in erd_relations:
            diffs.append(f"ERD.md missing structured relation declaration: {rel_name}")
            continue
        doc_type, doc_cols = erd_relations[rel_name]
        expected_type = str(info.get("type", "")).strip()
        if doc_type != expected_type:
            diffs.append(
                f"ERD.md relation type mismatch for {rel_name}: doc={doc_type!r} db={expected_type!r}"
            )
        expected_cols = {c["name"] for c in info.get("columns", [])}
        missing_cols = sorted(expected_cols - doc_cols)
        extra_cols = sorted(doc_cols - expected_cols)
        for col in missing_cols:
            diffs.append(f"ERD.md missing column: {rel_name}.{col}")
        for col in extra_cols:
            diffs.append(f"ERD.md extra undocumented column: {rel_name}.{col}")

    for extra_rel in sorted(set(erd_relations) - set(inventory.get("relations", {}))):
        diffs.append(f"ERD.md extra relation absent from DB: {extra_rel}")

    inv_roles = inventory.get("roles", {})
    for role_name, rinfo in sorted(inv_roles.items()):
        if role_name not in erd_roles:
            diffs.append(f"ERD.md missing structured role declaration: {role_name}")
            continue
        doc_r = erd_roles[role_name]
        for attr in ("rolcanlogin", "rolbypassrls", "comment"):
            exp_val = rinfo.get(attr)
            if doc_r.get(attr) != exp_val:
                diffs.append(
                    f"ERD.md role attribute mismatch for {role_name}.{attr}: "
                    f"doc={doc_r.get(attr)!r} db={exp_val!r}"
                )

    for extra_role in sorted(set(erd_roles) - set(inv_roles)):
        diffs.append(f"ERD.md extra role absent from DB: {extra_role}")

    inv_policies: set[tuple[str, str, str, tuple[str, ...]]] = set()
    for pol in inventory.get("policies", []):
        tname = f"{pol['schemaname']}.{pol['tablename']}"
        pname = str(pol["policyname"])
        cmd = str(pol["cmd"])
        pol_roles = tuple(sorted(str(r) for r in pol.get("roles", [])))
        inv_policies.add((tname, pname, cmd, pol_roles))

    for pol_tuple in sorted(inv_policies - erd_policies):
        diffs.append(
            f"ERD.md missing or mismatched structured RLS policy: {pol_tuple[1]} on {pol_tuple[0]} "
            f"({pol_tuple[2]} to {', '.join(pol_tuple[3])})"
        )
    for extra_pol in sorted(erd_policies - inv_policies):
        diffs.append(
            f"ERD.md extra RLS policy absent from DB: {extra_pol[1]} on {extra_pol[0]} "
            f"({extra_pol[2]} to {', '.join(extra_pol[3])})"
        )

    # LINEAGE_AND_TRACE.md must reference key implemented read/CAS/source-cut boundaries and EVERY read-model view
    for required_token in ("verification_api", "report_pointers", "source_manifests"):
        if required_token not in lineage_text:
            diffs.append(f"LINEAGE_AND_TRACE.md missing implemented entity: {required_token}")
    for rel_name in sorted(inventory.get("relations", {})):
        if rel_name.startswith("meterproof_read_model.v_") and rel_name not in lineage_text:
            diffs.append(f"LINEAGE_AND_TRACE.md missing read-model view reference: {rel_name}")

    return {
        "matched": len(diffs) == 0,
        "diff_count": len(diffs),
        "diffs": diffs,
        "checked_scope": {
            "erd_relations": "relation_name, table_type, exact column_name set (structured lines only)",
            "erd_roles": "role_name, rolcanlogin, rolbypassrls, comment (structured lines only)",
            "erd_policies": "schemaname.tablename, policyname, cmd, sorted roles (structured lines only)",
            "lineage": "required boundary tokens + every meterproof_read_model.v_* view name",
            "not_compared_in_markdown": [
                "column data_type and is_nullable",
                "other role flags (rolsuper, rolinherit, rolcreaterole, rolcreatedb, rolreplication)",
                "RLS policy USING/WITH CHECK qual expressions",
            ],
        },
    }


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
