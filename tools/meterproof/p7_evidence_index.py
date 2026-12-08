"""Versioned receipt-format evidence indexer and git-object/local artifact validator (D3d/H14)."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_EXTERNAL_ROOT = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof")
DEFAULT_INDEX_JSON = ROOT / "docs" / "evidence" / "evidence_index.v1.json"
DEFAULT_INDEX_MD = ROOT / "docs" / "evidence" / "TEST_EVIDENCE_INDEX.md"

ADAPTER_VERSIONS: tuple[str, ...] = (
    "p0_table.v1",
    "g1_spike.v1",
    "prose_packet.v1",
    "g5_tmatrix.v1",
    "mp004_capsule.v1",
    "g6_amendment.v1",
    "g7_receipt.v1",
)

_COMMIT_SHA_RE = re.compile(r"\b[0-9a-f]{40}\b")
_SHORT_OR_FULL_SHA_RE = re.compile(r"\b[0-9a-f]{7,40}\b")
_BINDING_RE = re.compile(r"`([^`]+)`:\s*`([0-9a-fA-F.]+)`")
_ABBREV_SHA256_RE = re.compile(r"(?<!@)(?:sha256:|SHA-256:\s*)([0-9a-fA-F.]+)", re.IGNORECASE)
_OWNER_LOCAL_PREFIXES = ("wave05/", "wave06/", "wave07/", "wave07b/", "wave08/", "wave09/")

_STATUS_PRECEDENCE_RE = re.compile(
    r"^[ \t]*(?:\*\*)?(?:Gate status|Status)(?:\*\*)?:(?:\*\*)?[ \t]*(.*)$",
    re.MULTILINE,
)
_HISTORICAL_STATUS_RE = re.compile(
    r"\b(PASS|CONDITIONAL_GO|HUMAN_CONDITIONAL_GO|IN_PROGRESS|PENDING_OWNER_SIGNOFF|PENDING|BLOCKED|FAILED|NOT_STARTED)\b"
)


def _read_text_preserving_legacy(path: Path) -> str:
    """Decode receipt text safely without mutating frozen legacy bytes (H14)."""
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _git_cmd(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _git_bytes(repo_root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", *args],
        cwd=repo_root,
        capture_output=True,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _sanitize_external_path(raw_path: str) -> tuple[str, str, str]:
    """Classify a binding path as IN_REPO or OWNER_LOCAL and strip any local drive prefix."""
    norm = raw_path.strip().replace("\\", "/")
    lower = norm.lower()
    marker = ".meterproof/"
    if marker in lower:
        rel = norm[lower.index(marker) + len(marker) :]
        return "OWNER_LOCAL", f"<EVIDENCE_ROOT>/{rel}", rel
    if norm.startswith(_OWNER_LOCAL_PREFIXES):
        return "OWNER_LOCAL", f"<EVIDENCE_ROOT>/{norm}", norm
    return "IN_REPO", norm, norm


def _select_adapter(rel_path: Path) -> str:
    posix = rel_path.as_posix()
    if "/G0/" in posix:
        return "p0_table.v1"
    if "/G1/" in posix:
        return "g1_spike.v1"
    if "/G5/MP-004/" in posix:
        return "mp004_capsule.v1"
    if re.search(r"/G5/T\d{2}_receipt\.md$", posix):
        return "g5_tmatrix.v1"
    if "/G6/" in posix:
        return "g6_amendment.v1"
    if "/G7/" in posix:
        return "g7_receipt.v1"
    return "prose_packet.v1"


def _not_stated(reason: str) -> dict[str, str]:
    return {"status": "NOT_STATED", "reason": reason}


def _not_applicable(reason: str) -> dict[str, str]:
    return {"status": "NOT_APPLICABLE", "reason": reason}


def _normalize_status_token(raw_value: str) -> str:
    cleaned = raw_value.strip().strip("`*").strip()
    if not cleaned:
        return "NOT_STATED"
    lead = cleaned.split()[0].strip("*`.,;:()")
    for tok in (
        "CONDITIONAL_GO",
        "HUMAN_CONDITIONAL_GO",
        "HUMAN_GO",
        "HUMAN_NO_GO",
        "PENDING_OWNER_SIGNOFF",
        "IN_PROGRESS",
        "BLOCKED",
        "FAILED",
        "NOT_STARTED",
        "READY_FOR_REVIEW",
        "PASS",
    ):
        if lead == tok:
            return tok
    if "CONDITIONAL_GO" in cleaned:
        return "CONDITIONAL_GO"
    if "checkpoint passed" in cleaned.lower():
        return "IN_PROGRESS"
    for tok in (
        "PENDING_OWNER_SIGNOFF",
        "IN_PROGRESS",
        "BLOCKED",
        "FAILED",
        "NOT_STARTED",
        "READY_FOR_REVIEW",
    ):
        if re.search(rf"\b{re.escape(tok)}\b", cleaned):
            return tok
    if re.search(r"\bPASS\b", cleaned) and not re.search(
        r"\bnot\s+(?:a\s+gate\s+)?PASS\b", cleaned, re.IGNORECASE
    ):
        return "PASS"
    return lead


def _parse_markdown_table_fields(lines: list[str]) -> dict[str, dict[str, Any]]:
    fields: dict[str, dict[str, Any]] = {}
    for idx, line in enumerate(lines, 1):
        stripped = line.strip()
        if not (stripped.startswith("|") and stripped.endswith("|")):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) != 2:
            continue
        key, val = cells[0].strip("* "), cells[1]
        if key in ("Field", "---", "Metric", "Check", "Row", "Subphase", "Binding", "Item"):
            continue
        if set(key) <= {"-", ":"}:
            continue
        if key not in fields:
            fields[key] = {"raw_value": val, "line_span": [idx, idx]}
    return fields


def _extract_tested_shas(
    lines: list[str],
    fields: dict[str, dict[str, Any]],
    *,
    repo_root: Path | None = None,
) -> list[dict[str, Any]]:
    seen: set[str] = set()
    shas: list[dict[str, Any]] = []

    def _add_from_text(text: str, role: str, span: list[int]) -> None:
        for m in _COMMIT_SHA_RE.finditer(text):
            sha = m.group(0)
            if sha not in seen:
                if repo_root is not None:
                    chk = _git_cmd(repo_root, "cat-file", "-t", sha)
                    if chk.returncode != 0 or chk.stdout.strip() != "commit":
                        continue
                seen.add(sha)
                shas.append({"sha": sha, "role": role, "line_span": span})

    for key, info in fields.items():
        lk = key.lower()
        if any(k in lk for k in ("sha", "branch", "freeze", "source", "commit")):
            _add_from_text(info["raw_value"], key, info["line_span"])

    for idx, line in enumerate(lines, 1):
        lower = line.lower()
        if any(
            k in lower
            for k in (
                "tested code sha",
                "tested source",
                "tested commit",
                "current freeze commit",
                "freeze v",
                "final source",
                "source sha",
                "signed source",
                "commit ",
            )
        ):
            _add_from_text(line, "line_reference", [idx, idx])
    return shas


def _extract_origin(text: str, fields: dict[str, dict[str, Any]]) -> Any:
    for key, info in fields.items():
        if "origin" in key.lower():
            found = list(
                dict.fromkeys(
                    re.findall(r"\b(PRODUCTION|PILOT|SANDBOX|SYNTHETIC)\b", info["raw_value"])
                )
            )
            if found:
                return ", ".join(found)
    # Scan lines excluding the template field name "Origin PRODUCTION/PILOT/SANDBOX/SYNTHETIC"
    filtered = "\n".join(
        line for line in text.splitlines() if "PRODUCTION/PILOT/SANDBOX/SYNTHETIC" not in line
    )
    found_all = list(
        dict.fromkeys(re.findall(r"\b(PRODUCTION|PILOT|SANDBOX|SYNTHETIC)\b", filtered))
    )
    if found_all:
        return ", ".join(found_all)
    return _not_stated("Origin not explicitly stated in receipt")


def _extract_fresh_or_reused(
    adapter_id: str, lines: list[str], fields: dict[str, dict[str, Any]]
) -> Any:
    for key, info in fields.items():
        if "fresh" in key.lower() or "reused" in key.lower():
            rv = info["raw_value"].lower()
            has_reused = "reused" in rv
            has_fresh = "fresh" in rv
            if has_reused and has_fresh and "reused from" not in rv:
                return "MIXED"
            if "reused" in rv:
                return "REUSED"
            if "fresh" in rv:
                return "FRESH"
    if adapter_id in ("p0_table.v1", "g1_spike.v1"):
        return _not_applicable("Pre-P5 receipt does not carry T-matrix fresh/reused classification")
    joined = "\n".join(lines[:40]).lower()
    if "reused" in joined and "fresh" in joined:
        return "MIXED"
    if "reused" in joined:
        return "REUSED"
    if "fresh" in joined:
        return "FRESH"
    return _not_stated("Fresh/reused classification not explicitly stated")


def _extract_artifact_bindings(
    lines: list[str],
    *,
    default_git_ref: str | None,
) -> list[dict[str, Any]]:
    bindings: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    for idx, line in enumerate(lines, 1):
        if "Artifact SHA-256 bindings" not in line and "Git-object SHA-256 bindings" not in line:
            continue
        for raw_rel, digest in _BINDING_RE.findall(line):
            loc_class, public_path, rel = _sanitize_external_path(raw_rel)
            key = (loc_class, rel)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            bindings.append(
                {
                    "path": public_path,
                    "relative_path": rel,
                    "location_class": loc_class,
                    "sha256": digest.lower(),
                    "git_ref": default_git_ref if loc_class == "IN_REPO" else None,
                    "binding_role": "owner_local" if loc_class == "OWNER_LOCAL" else "code",
                    "line_span": [idx, idx],
                }
            )
    return bindings


def parse_receipt_file(
    repo_root: Path,
    rel_path: Path,
    *,
    index_ref: str | None = None,
) -> dict[str, Any]:
    """Parse a single gate/subphase/T-row/MP-004/fix receipt via its versioned adapter."""
    full_path = repo_root / rel_path
    text = _read_text_preserving_legacy(full_path)
    lines = text.splitlines()
    adapter_id = _select_adapter(rel_path)

    fields = _parse_markdown_table_fields(lines)
    raw_fields: dict[str, dict[str, Any]] = dict(fields)

    # Capture Status / Gate status header lines explicitly
    header_matches: list[tuple[int, str, str]] = []
    for idx, line in enumerate(lines, 1):
        m = _STATUS_PRECEDENCE_RE.match(line)
        if m:
            header_matches.append((idx, line.strip(), m.group(1).strip()))

    if "Status" not in raw_fields and header_matches:
        raw_fields["Status"] = {
            "raw_value": header_matches[0][2],
            "line_span": [header_matches[0][0], header_matches[0][0]],
        }

    # Resolve current status precedence while preserving historical statuses
    historical_statuses: list[dict[str, Any]] = []
    in_historical_section = False
    for idx, line in enumerate(lines, 1):
        if line.lstrip().startswith("## "):
            h_low = line.lower()
            in_historical_section = any(
                k in h_low for k in ("historical", "prior", "superseded", "earlier")
            )
        if (
            in_historical_section
            or any(
                k in line.lower() for k in ("historical", "superseded", "sections below", "earlier")
            )
            or line.startswith("| Reviewer status |")
        ):
            for tok_m in _HISTORICAL_STATUS_RE.finditer(line):
                historical_statuses.append({"status": tok_m.group(1), "line_span": [idx, idx]})

    if adapter_id == "g6_amendment.v1":
        # Current disposition at top / header precedes historical table rows
        if header_matches:
            current_status = _normalize_status_token(header_matches[0][2])
        elif "Status" in fields:
            current_status = _normalize_status_token(fields["Status"]["raw_value"])
        else:
            current_status = "NOT_STATED"
    elif "Status" in fields:
        current_status = _normalize_status_token(fields["Status"]["raw_value"])
    elif header_matches:
        current_status = _normalize_status_token(header_matches[0][2])
    else:
        current_status = "NOT_STATED"

    # Also capture any earlier blocked/stopped header lines as historical when superseded
    for idx, _raw_line, tail in header_matches[1:]:
        tok = _normalize_status_token(tail)
        if tok != current_status:
            historical_statuses.append({"status": tok, "line_span": [idx, idx]})

    tested_shas = _extract_tested_shas(lines, raw_fields, repo_root=repo_root)
    primary_ref = tested_shas[0]["sha"] if tested_shas else None

    tier_val: Any = _not_stated("Tier not explicitly tabulated")
    for k, info in raw_fields.items():
        if "tier" in k.lower():
            parts = [p.strip(" `") for p in info["raw_value"].split("/")]
            tier_val = parts[-1] if parts else info["raw_value"]
            break

    fresh_reused = _extract_fresh_or_reused(adapter_id, lines, raw_fields)

    assertion_bindings: list[dict[str, Any]] = []
    if adapter_id == "g5_tmatrix.v1":
        assertion_bindings.append(
            {
                "assertion_id": rel_path.stem.replace("_receipt", ""),
                "fresh_or_reused": fresh_reused if isinstance(fresh_reused, str) else "NOT_STATED",
                "tested_sha": primary_ref or "NOT_STATED",
                "all_tested_shas": [s["sha"] for s in tested_shas],
            }
        )
    elif adapter_id == "g6_amendment.v1":
        for item in tested_shas:
            assertion_bindings.append(
                {
                    "assertion_id": f"{rel_path.stem}:{item['role']}",
                    "fresh_or_reused": "FRESH",
                    "tested_sha": item["sha"],
                    "line_span": item["line_span"],
                }
            )

    normalized: dict[str, Any] = {
        "current_status": current_status,
        "historical_statuses": historical_statuses,
        "tested_source_shas": tested_shas,
        "origin": _extract_origin(text, raw_fields),
        "tier": tier_val,
        "fresh_or_reused": fresh_reused,
        "assertion_bindings": assertion_bindings,
    }
    if adapter_id == "g1_spike.v1" and rel_path.name == "G1_GATE_RECEIPT.md":
        if "CLOSED" in text and "condition" in text.lower():
            normalized["condition_status"] = "CLOSED"
        else:
            normalized["condition_status"] = "OPEN"

    artifact_bindings = _extract_artifact_bindings(lines, default_git_ref=primary_ref)

    blob_sha = ""
    if index_ref:
        proc = _git_cmd(repo_root, "rev-parse", f"{index_ref}:{rel_path.as_posix()}")
        if proc.returncode == 0:
            blob_sha = proc.stdout.strip()

    return {
        "entry_id": rel_path.stem.replace("_receipt", ""),
        "adapter_id": adapter_id,
        "receipt_path": rel_path.as_posix(),
        "receipt_git_blob_sha": blob_sha,
        "raw_fields": raw_fields,
        "normalized": normalized,
        "artifact_bindings": artifact_bindings,
    }


def discover_indexed_receipt_paths(repo_root: Path) -> list[Path]:
    """Return deterministic list of G0-G6 gate, subphase, T01-T12, MP-004, G6 fix, and G7 receipts."""
    gates_dir = repo_root / "docs" / "gates"
    selected: list[Path] = []
    for gate in ("G0", "G1", "G2", "G3", "G4", "G5", "G6", "G7"):
        gdir = gates_dir / gate
        if not gdir.is_dir():
            continue
        for p in sorted(gdir.glob("*.md")):
            name = p.name
            if (
                name == f"{gate}_GATE_RECEIPT.md"
                or re.match(r"^P\d+\.\d+_receipt\.md$", name)
                or re.match(r"^T\d{2}_receipt\.md$", name)
                or name
                in ("G1C_receipt.md", "WAVE-08B_FIX3_receipt.md", "WAVE-08B_FIX4_receipt.md")
                or (gate == "G7" and name.endswith("_receipt.md"))
            ):
                selected.append(p.relative_to(repo_root))
        if gate == "G5" and (gdir / "MP-004" / "README.md").is_file():
            selected.append((gdir / "MP-004" / "README.md").relative_to(repo_root))
    return selected


def build_evidence_index(
    *,
    repo_root: Path = ROOT,
    index_ref: str = "HEAD",
    receipt_paths: list[Path] | None = None,
) -> dict[str, Any]:
    """Build version-1 evidence index bound to index_ref."""
    resolved = _git_cmd(repo_root, "rev-parse", "--verify", f"{index_ref}^{{commit}}")
    if resolved.returncode != 0:
        raise ValueError(f"Unresolvable commit index_ref: {index_ref!r}")
    index_commit = resolved.stdout.strip()

    paths = (
        receipt_paths if receipt_paths is not None else discover_indexed_receipt_paths(repo_root)
    )
    entries = [parse_receipt_file(repo_root, rel, index_ref=index_commit) for rel in paths]

    return {
        "schema": "meterproof.evidence_index.v1",
        "version": 1,
        "index_ref": index_commit,
        "adapter_versions": list(ADAPTER_VERSIONS),
        "entry_count": len(entries),
        "entries": entries,
    }


def render_evidence_index_markdown(index_doc: dict[str, Any]) -> str:
    """Render public sanitized docs/evidence/TEST_EVIDENCE_INDEX.md from evidence_index.v1.json."""
    lines = [
        "# METERPROOF Core Evidence Index (v1)",
        "",
        f"- **Index commit ref:** `{index_doc['index_ref']}`",
        f"- **Entries indexed:** `{index_doc['entry_count']}`",
        "- **Owner-local evidence convention:** Files outside the public repository under `.meterproof/` are cited as `OWNER_LOCAL` under `<EVIDENCE_ROOT>/...` with SHA-256 digests; absent local files report `MISSING_LOCAL` during validation and never pass silently.",
        "",
        "| Entry | Adapter | Receipt Path | Blob SHA | Status | Origin | Tested SHA(s) | Bindings |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for e in index_doc["entries"]:
        norm = e["normalized"]
        status = norm["current_status"]
        if norm.get("condition_status"):
            status = f"{status} (condition {norm['condition_status']})"
        origin = norm["origin"]
        if isinstance(origin, dict):
            origin = origin.get("status", "NOT_STATED")
        shas = ", ".join(f"`{s['sha'][:12]}`" for s in norm["tested_source_shas"]) or "`NOT_STATED`"
        blob_short = (
            f"`{e['receipt_git_blob_sha'][:12]}`" if e["receipt_git_blob_sha"] else "`NONE`"
        )
        lines.append(
            f"| `{e['entry_id']}` | `{e['adapter_id']}` | `{e['receipt_path']}` | {blob_short} | "
            f"`{status}` | `{origin}` | {shas} | {len(e['artifact_bindings'])} |"
        )
    lines.append("")
    return "\n".join(lines)


def validate_evidence_index(
    *,
    index_doc: dict[str, Any],
    repo_root: Path = ROOT,
    index_ref: str = "HEAD",
    external_root: Path = DEFAULT_EXTERNAL_ROOT,
) -> dict[str, Any]:
    """Validate receipt blobs at --index-ref, per-binding code refs, and OWNER_LOCAL hashes (H14)."""
    errors: list[str] = []
    missing_local: list[str] = []
    checked_blobs = 0
    checked_in_repo = 0
    checked_owner_local = 0

    ref_chk = _git_cmd(repo_root, "cat-file", "-t", index_ref)
    if ref_chk.returncode != 0 or ref_chk.stdout.strip() != "commit":
        return {
            "passed": False,
            "verification_incomplete": True,
            "errors": [f"Unresolvable or non-commit --index-ref: {index_ref!r}"],
            "missing_local": [],
            "checked_blobs": 0,
            "checked_in_repo": 0,
            "checked_owner_local": 0,
        }
    resolved_index = _git_cmd(repo_root, "rev-parse", index_ref).stdout.strip()

    for entry in index_doc.get("entries", []):
        rel_receipt = str(entry["receipt_path"])
        declared_blob = str(entry.get("receipt_git_blob_sha", ""))
        if not re.fullmatch(r"[0-9a-f]{40}", declared_blob):
            errors.append(
                f"{rel_receipt}: invalid/abbreviated receipt_git_blob_sha {declared_blob!r}"
            )
        else:
            blob_proc = _git_cmd(repo_root, "rev-parse", f"{resolved_index}:{rel_receipt}")
            if blob_proc.returncode != 0:
                errors.append(f"{rel_receipt}: missing at index_ref {resolved_index}")
            else:
                actual_blob = blob_proc.stdout.strip()
                if actual_blob != declared_blob:
                    errors.append(
                        f"{rel_receipt}: blob mismatch declared={declared_blob} actual={actual_blob}"
                    )
                else:
                    checked_blobs += 1

        # Also inspect receipt text at index_ref for abbreviated SHA-256 tokens inside binding rows
        raw_receipt = _git_bytes(repo_root, "show", f"{resolved_index}:{rel_receipt}")
        if raw_receipt.returncode == 0:
            r_text = raw_receipt.stdout.decode("utf-8", errors="replace")
            for line in r_text.splitlines():
                if "Artifact SHA-256 bindings" in line or "Git-object SHA-256 bindings" in line:
                    for _p, tok in _BINDING_RE.findall(line):
                        if not re.fullmatch(r"[0-9a-fA-F]{64}", tok):
                            errors.append(
                                f"{rel_receipt}: abbreviated/invalid binding sha256 {tok!r}"
                            )
                for m in _ABBREV_SHA256_RE.finditer(line):
                    val = m.group(1)
                    if "." in val or len(val) != 64:
                        errors.append(f"{rel_receipt}: abbreviated SHA-256 token {val!r}")

        for binding in entry.get("artifact_bindings", []):
            digest = str(binding.get("sha256", ""))
            loc_class = str(binding.get("location_class", ""))
            rel_art = str(binding.get("relative_path", ""))
            if not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
                errors.append(f"{rel_receipt} -> {rel_art}: invalid/abbreviated sha256 {digest!r}")
                continue
            if loc_class == "IN_REPO":
                git_ref = binding.get("git_ref")
                if not isinstance(git_ref, str) or not re.fullmatch(r"[0-9a-f]{40}", git_ref):
                    errors.append(
                        f"{rel_receipt} -> {rel_art}: invalid/non-commit git_ref {git_ref!r}"
                    )
                    continue
                tchk = _git_cmd(repo_root, "cat-file", "-t", git_ref)
                if tchk.returncode != 0 or tchk.stdout.strip() != "commit":
                    errors.append(
                        f"{rel_receipt} -> {rel_art}: unresolvable/non-commit git_ref {git_ref!r}"
                    )
                    continue
                obj = _git_bytes(repo_root, "show", f"{git_ref}:{rel_art}")
                if obj.returncode != 0:
                    errors.append(f"{rel_receipt} -> {rel_art}: missing at git_ref {git_ref}")
                    continue
                actual = hashlib.sha256(obj.stdout).hexdigest()
                if actual != digest.lower():
                    errors.append(
                        f"{rel_receipt} -> {rel_art}@{git_ref[:12]}: sha256 mismatch "
                        f"declared={digest.lower()} actual={actual}"
                    )
                else:
                    checked_in_repo += 1
            elif loc_class == "OWNER_LOCAL":
                local_path = external_root / rel_art
                if not local_path.is_file():
                    missing_local.append(
                        f"MISSING_LOCAL: <EVIDENCE_ROOT>/{rel_art} (from {rel_receipt})"
                    )
                else:
                    actual = hashlib.sha256(local_path.read_bytes()).hexdigest()
                    if actual != digest.lower():
                        errors.append(
                            f"{rel_receipt} -> <EVIDENCE_ROOT>/{rel_art}: sha256 mismatch "
                            f"declared={digest.lower()} actual={actual}"
                        )
                    else:
                        checked_owner_local += 1
            else:
                errors.append(f"{rel_receipt} -> {rel_art}: unknown location_class {loc_class!r}")

    verification_incomplete = len(missing_local) > 0
    passed = len(errors) == 0 and not verification_incomplete
    return {
        "passed": passed,
        "verification_incomplete": verification_incomplete,
        "index_ref": resolved_index,
        "checked_blobs": checked_blobs,
        "checked_in_repo": checked_in_repo,
        "checked_owner_local": checked_owner_local,
        "missing_local": missing_local,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    b_p = sub.add_parser(
        "build", help="Generate docs/evidence/evidence_index.v1.json and TEST_EVIDENCE_INDEX.md"
    )
    b_p.add_argument("--root", type=Path, default=ROOT)
    b_p.add_argument("--index-ref", default="HEAD")
    b_p.add_argument("--out-json", type=Path, default=DEFAULT_INDEX_JSON)
    b_p.add_argument("--out-md", type=Path, default=DEFAULT_INDEX_MD)

    v_p = sub.add_parser("validate", help="Validate indexed receipts and bindings")
    v_p.add_argument("--root", type=Path, default=ROOT)
    v_p.add_argument("--index-ref", default="HEAD")
    v_p.add_argument("--external-root", type=Path, default=DEFAULT_EXTERNAL_ROOT)
    v_p.add_argument("--index-json", type=Path, default=DEFAULT_INDEX_JSON)

    args = parser.parse_args(argv)
    if args.cmd == "build":
        doc = build_evidence_index(repo_root=args.root, index_ref=args.index_ref)
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        args.out_md.write_text(render_evidence_index_markdown(doc), encoding="utf-8")
        print(f"BUILT evidence_index.v1 entries={doc['entry_count']} index_ref={doc['index_ref']}")
        return 0

    if args.cmd == "validate":
        doc = json.loads(args.index_json.read_text(encoding="utf-8"))
        res = validate_evidence_index(
            index_doc=doc,
            repo_root=args.root,
            index_ref=args.index_ref,
            external_root=args.external_root,
        )
        print(json.dumps(res, indent=2))
        return 0 if res["passed"] else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
