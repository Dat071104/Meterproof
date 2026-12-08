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
_SHA256_HEX_RE = re.compile(r"\b[0-9a-fA-F]{64}\b")
_BINDING_RE = re.compile(r"`([^`]+)`:\s*`([0-9a-fA-F.]+)`")
_ABBREV_SHA256_RE = re.compile(r"(?<!@)(?:sha256:|SHA-256:\s*)([0-9a-fA-F.]+)", re.IGNORECASE)
_OWNER_LOCAL_PREFIXES = ("wave05/", "wave06/", "wave07/", "wave07b/", "wave08/", "wave09/")

_DRIVE_PATH_RE = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]:[/\\][^\s`'\")\]}>,;]*")
_KNOWN_LOCAL_PREFIXES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"[dD]:[/\\]DATA_ENGINEER[/\\]METERPROOF[/\\]\.meterproof"), "<EVIDENCE_ROOT>"),
    (re.compile(r"[dD]:[/\\]DATA_ENGINEER[/\\]METERPROOF[/\\]Meterproof"), "<REPO_ROOT>"),
    (re.compile(r"[dD]:[/\\]DATA_ENGINEER[/\\]METERPROOF"), "<WORKSPACE_ROOT>"),
    (re.compile(r"[dD]:[/\\]Research"), "<RESEARCH_ROOT>"),
    (re.compile(r"[cC]:[/\\]Users[/\\][^/\\\s`'\")\]}>,;]+"), "<USER_HOME>"),
    (re.compile(r"[cC]:[/\\]Python\d+[/\\]python\.exe", re.IGNORECASE), "<PYTHON_313>"),
)

_STATUS_PRECEDENCE_RE = re.compile(
    r"^[ \t]*(?:\*\*)?(?:Gate status|Status)(?:\*\*)?:(?:\*\*)?[ \t]*(.*)$",
    re.MULTILINE,
)
_HISTORICAL_STATUS_RE = re.compile(
    r"\b(PASS|CONDITIONAL_GO|HUMAN_CONDITIONAL_GO|IN_PROGRESS|PENDING_OWNER_SIGNOFF|PENDING|BLOCKED|FAILED|NOT_STARTED)\b"
)


def _sanitize_public_text(text: str) -> str:
    """Replace machine-specific local drive paths with canonical placeholders (S4)."""

    def _replace_drive(match: re.Match[str]) -> str:
        raw = match.group(0)
        for pat, placeholder in _KNOWN_LOCAL_PREFIXES:
            m = pat.match(raw)
            if m:
                rest = raw[m.end() :].replace("\\", "/")
                return f"{placeholder}{rest}"
        return "<LOCAL_PATH>"

    return _DRIVE_PATH_RE.sub(_replace_drive, text)


def _sanitize_recursive(obj: Any) -> Any:
    """Recursively sanitize all dict keys and string values in a JSON-compatible object."""
    if isinstance(obj, dict):
        return {_sanitize_public_text(str(k)): _sanitize_recursive(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_recursive(item) for item in obj]
    if isinstance(obj, str):
        return _sanitize_public_text(obj)
    return obj


def find_unsanitized_paths(obj: Any, path: str = "$") -> list[str]:
    """Return paths to any keys or string values containing raw local drive paths (S4)."""
    hits: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and _DRIVE_PATH_RE.search(k):
                hits.append(f"{path}.<key:{k}>")
            hits.extend(find_unsanitized_paths(v, f"{path}.{k}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(find_unsanitized_paths(item, f"{path}[{idx}]"))
    elif isinstance(obj, str) and _DRIVE_PATH_RE.search(obj):
        hits.append(f"{path}={obj}")
    return hits


def _read_text_preserving_legacy(
    repo_root: Path, rel_path: Path, *, index_ref: str | None = None
) -> str:
    """Decode receipt text from index_ref git object (or disk when index_ref is None) safely."""
    if index_ref is not None:
        proc = _git_bytes(repo_root, "show", f"{index_ref}:{rel_path.as_posix()}")
        if proc.returncode != 0:
            raise FileNotFoundError(
                f"Receipt {rel_path.as_posix()} not found at git ref {index_ref}: "
                f"{proc.stderr.decode('utf-8', errors='replace').strip()}"
            )
        raw = proc.stdout
    else:
        raw = (repo_root / rel_path).read_bytes()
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


def _classify_line_scope(line: str, current_section_scope: str) -> str:
    low = line.lower()
    if current_section_scope == "signoff":
        return "signoff"
    if current_section_scope == "historical":
        return "historical"
    if any(
        tok in low
        for tok in (
            "remains historical",
            "historical only",
            "prior checkpoints",
            "prior baseline",
            "superseded in fix",
            "superseded by",
            "historical;",
        )
    ):
        return "historical"
    return "current"


def _classify_sha_role(context_before: str, context_full: str, field_key: str | None) -> str:
    # Restrict role matching to the local clause immediately preceding this SHA
    clause = re.split(r"[;|]", context_before)[-1].lower()
    if any(
        k in clause
        for k in (
            "original main",
            "main sha",
            "baseline",
            "base commit",
            "branched from",
            "from main",
            "initial state",
            "recent history",
            "root commit",
        )
    ):
        return "baseline"
    if any(
        k in clause
        for k in (
            "packet commit",
            "unsigned b1 packet",
            "docs commit",
            "receipt-only",
            "evidence-index",
            "evidence index",
            "docs head",
        )
    ):
        return "docs"
    if any(k in clause for k in ("reused from", "reuse", "freeze v", "carried")):
        return "reuse"
    if any(
        k in clause
        for k in (
            "checks ran at",
            "self-check commit",
            "regression",
            "reviewed head",
            "full c3",
            "c3 ",
            "verified",
        )
    ):
        return "test"
    return "implementation"


def _infer_assertion_freshness(
    *,
    adapter_id: str,
    line_text: str,
    scope: str,
    role: str,
    receipt_fresh_reused: Any,
) -> tuple[str, str | None]:
    low = line_text.lower()
    if scope == "signoff":
        return "NOT_APPLICABLE", "Owner signoff or review reference"
    if role in ("baseline", "docs"):
        return "NOT_APPLICABLE", f"Non-execution {role} commit reference"
    if scope == "historical":
        if "reused" in low or "remain bound" in low or "carried" in low:
            return "REUSED", None
        return (
            "NOT_STATED",
            "Historical/superseded reference; fresh/reused status not asserted for current disposition",
        )
    if "fresh" in low and "reused" not in low:
        return "FRESH", None
    if "reused" in low and "fresh" not in low:
        return "REUSED", None
    if adapter_id == "g5_tmatrix.v1" and isinstance(receipt_fresh_reused, str):
        return receipt_fresh_reused, None
    return "NOT_STATED", "Fresh/reused classification not explicitly stated in assertion context"


def _build_commit_lookup(repo_root: Path) -> tuple[set[str], dict[str, str | None]]:
    """Preload reachable commit SHAs once per run to avoid spawning thousands of git subprocesses."""
    proc = _git_cmd(repo_root, "rev-list", "--all")
    commits = {line.strip() for line in proc.stdout.splitlines() if len(line.strip()) == 40}
    return commits, {}


def _resolve_commit_token(
    repo_root: Path,
    tok: str,
    commits: set[str],
    cache: dict[str, str | None],
) -> str | None:
    if tok in cache:
        return cache[tok]
    if len(tok) == 40 and tok in commits:
        cache[tok] = tok
        return tok
    if 7 <= len(tok) < 40:
        matches = [c for c in commits if c.startswith(tok)]
        if len(matches) == 1:
            cache[tok] = matches[0]
            return matches[0]
        if len(matches) > 1:
            cache[tok] = None
            return None
    chk = _git_cmd(repo_root, "rev-parse", "--verify", f"{tok}^{{commit}}")
    resolved = chk.stdout.strip() if chk.returncode == 0 else None
    cache[tok] = resolved
    return resolved


def _extract_commit_references(
    lines: list[str],
    *,
    repo_root: Path | None = None,
    commit_lookup: tuple[set[str], dict[str, str | None]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract and resolve commit SHAs with role, section scope, line span, and assertion freshness."""
    current_refs: list[dict[str, Any]] = []
    historical_refs: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    seen_shas: set[str] = set()
    if repo_root is not None and commit_lookup is None:
        commit_lookup = _build_commit_lookup(repo_root)

    section_scope = "current"
    for idx, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("## "):
            h_low = stripped.lower()
            if any(k in h_low for k in ("historical", "prior", "superseded", "earlier")):
                section_scope = "historical"
            elif any(k in h_low for k in ("owner block", "owner signoff", "release boxes")):
                section_scope = "signoff"
            else:
                section_scope = "current"

        # Determine if line is a table row with key | val or prose
        field_key: str | None = None
        if stripped.startswith("|") and stripped.endswith("|"):
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if len(cells) == 2:
                field_key = cells[0].strip("* ")

        line_scope = _classify_line_scope(line, section_scope)

        # Collect 64-hex spans and non-commit digest spans so we do not mistake SHA-256 prefixes for commits
        ignored_spans: list[tuple[int, int]] = [
            (m.start(), m.end()) for m in _SHA256_HEX_RE.finditer(line)
        ]
        for pat in (
            r"(?:sha256|SHA-256|manifest|bundle|descriptor|blob|tree|jar|checkpoint|p44-run-)[a-zA-Z0-9_:\-` ]{0,20}[0-9a-fA-F]{7,40}",
        ):
            for dm in re.finditer(pat, line, re.IGNORECASE):
                ignored_spans.append((dm.start(), dm.end()))

        low_line = line.lower()
        explicit_commit_ctx = bool(
            (
                field_key
                and any(
                    k in field_key.lower()
                    for k in ("sha", "branch", "freeze", "source", "commit", "head")
                )
            )
            or any(
                k in low_line
                for k in (
                    "commit",
                    "tested code sha",
                    "tested source",
                    "tested commit",
                    "current freeze",
                    "freeze v",
                    "final source",
                    "source sha",
                    "signed source",
                    "reviewed head",
                    "fix-up",
                    "fixed at",
                    "branch / head",
                    "git branch",
                    "main sha",
                )
            )
        )
        if not explicit_commit_ctx:
            continue

        for m in _SHORT_OR_FULL_SHA_RE.finditer(line):
            start, end = m.span()
            if any(s <= start and end <= e for s, e in ignored_spans):
                continue
            tok = m.group(0)
            if tok.isdigit():
                continue
            if len(tok) < 40 and not any(c.isdigit() for c in tok):
                # Avoid matching plain hex-alphabet English words like "decaded"
                continue
            # Skip immediately followed by '...' for non-commit digests or preceded by '@' (URL/digest)
            before_slice = line[max(0, start - 60) : start]
            if before_slice.rstrip().endswith(
                ("sha256:", "sha256", "jar", "digest", "blob", "tree")
            ):
                continue

            resolved_sha = tok
            if repo_root is not None and commit_lookup is not None:
                commits_set, commit_cache = commit_lookup
                maybe_sha = _resolve_commit_token(repo_root, tok, commits_set, commit_cache)
                if maybe_sha is None:
                    if len(tok) == 40 or any(
                        w in before_slice.lower()
                        for w in ("commit", "head", "sha", "freeze", "fix")
                    ):
                        unresolved.append(
                            {
                                "raw_ref": tok,
                                "line_span": [idx, idx],
                                "reason": "Unresolvable or ambiguous commit reference in repository",
                            }
                        )
                    continue
                resolved_sha = maybe_sha
            elif len(tok) < 40:
                unresolved.append(
                    {
                        "raw_ref": tok,
                        "line_span": [idx, idx],
                        "reason": "Abbreviated commit SHA without repository handle",
                    }
                )
                continue

            if resolved_sha in seen_shas:
                continue
            seen_shas.add(resolved_sha)

            role = _classify_sha_role(before_slice, line, field_key)
            ref_obj: dict[str, Any] = {
                "sha": resolved_sha,
                "role": role,
                "raw_role": field_key or "line_reference",
                "scope": line_scope,
                "line_span": [idx, idx],
                "line_text": line.strip(),
            }
            if tok != resolved_sha:
                ref_obj["raw_ref"] = tok
            if line_scope == "current":
                current_refs.append(ref_obj)
            else:
                historical_refs.append(ref_obj)

    ordered_all = current_refs + historical_refs
    tested_shas = [r for r in ordered_all if r["role"] not in ("baseline", "docs")]
    return ordered_all, tested_shas, unresolved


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
    commit_refs: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    bindings: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    tested_refs = [r for r in (commit_refs or []) if r.get("role") not in ("baseline", "docs")]
    section_scope = "current"
    for idx, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("## "):
            h_low = stripped.lower()
            if any(k in h_low for k in ("historical", "prior", "superseded", "earlier")):
                section_scope = "historical"
            elif any(k in h_low for k in ("owner block", "owner signoff", "release boxes")):
                section_scope = "signoff"
            else:
                section_scope = "current"
        if "Artifact SHA-256 bindings" not in line and "Git-object SHA-256 bindings" not in line:
            continue
        line_scope = _classify_line_scope(line, section_scope)
        # Prefer the tested SHA declared in the same section/table preceding this binding row
        scoped_before = [
            r for r in tested_refs if r.get("scope") == line_scope and r["line_span"][0] <= idx
        ]
        if scoped_before:
            git_ref_for_line: str | None = scoped_before[0]["sha"]
        else:
            scoped_any = [r for r in tested_refs if r.get("scope") == line_scope]
            git_ref_for_line = scoped_any[0]["sha"] if scoped_any else default_git_ref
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
                    "git_ref": git_ref_for_line if loc_class == "IN_REPO" else None,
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
    commit_lookup: tuple[set[str], dict[str, str | None]] | None = None,
) -> dict[str, Any]:
    """Parse a single gate/subphase/T-row/MP-004/fix receipt via its versioned adapter."""
    text = _read_text_preserving_legacy(repo_root, rel_path, index_ref=index_ref)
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

    all_refs_raw, tested_shas_raw, unresolved_refs = _extract_commit_references(
        lines, repo_root=repo_root, commit_lookup=commit_lookup
    )
    all_commit_references = [
        {k: v for k, v in item.items() if k != "line_text"} for item in all_refs_raw
    ]
    tested_shas = [{k: v for k, v in item.items() if k != "line_text"} for item in tested_shas_raw]
    primary_ref = (
        tested_shas[0]["sha"]
        if tested_shas
        else (all_commit_references[0]["sha"] if all_commit_references else None)
    )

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
                "assertion_scope": "current",
                "fresh_or_reused": fresh_reused if isinstance(fresh_reused, str) else "NOT_STATED",
                "tested_sha": primary_ref or "NOT_STATED",
                "all_tested_shas": [s["sha"] for s in tested_shas],
            }
        )
    elif adapter_id in ("g6_amendment.v1", "g7_receipt.v1"):
        for item in all_refs_raw:
            f_state, f_reason = _infer_assertion_freshness(
                adapter_id=adapter_id,
                line_text=item.get("line_text", ""),
                scope=item["scope"],
                role=item["role"],
                receipt_fresh_reused=fresh_reused,
            )
            binding_entry: dict[str, Any] = {
                "assertion_id": f"{rel_path.stem}:{item['role']}:{item['line_span'][0]}",
                "assertion_scope": item["scope"],
                "role": item["role"],
                "fresh_or_reused": f_state,
                "tested_sha": item["sha"],
                "line_span": item["line_span"],
            }
            if f_reason:
                binding_entry["fresh_or_reused_reason"] = f_reason
            assertion_bindings.append(binding_entry)

    normalized: dict[str, Any] = {
        "current_status": current_status,
        "historical_statuses": historical_statuses,
        "tested_source_shas": tested_shas,
        "all_commit_references": all_commit_references,
        "unresolved_sha_references": unresolved_refs,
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

    artifact_bindings = _extract_artifact_bindings(
        lines, default_git_ref=primary_ref, commit_refs=all_refs_raw
    )

    blob_sha = ""
    if index_ref:
        proc = _git_cmd(repo_root, "rev-parse", f"{index_ref}:{rel_path.as_posix()}")
        if proc.returncode == 0:
            blob_sha = proc.stdout.strip()

    entry = {
        "entry_id": rel_path.stem.replace("_receipt", ""),
        "adapter_id": adapter_id,
        "receipt_path": rel_path.as_posix(),
        "receipt_git_blob_sha": blob_sha,
        "raw_fields": raw_fields,
        "normalized": normalized,
        "artifact_bindings": artifact_bindings,
    }
    return _sanitize_recursive(entry)


def _is_indexed_receipt_relpath(rel_posix: str) -> bool:
    m = re.match(r"^docs/gates/(G[0-7])/(.+)$", rel_posix)
    if not m:
        return False
    gate, tail = m.group(1), m.group(2)
    if "/" not in tail:
        return bool(
            tail == f"{gate}_GATE_RECEIPT.md"
            or re.match(r"^P\d+\.\d+_receipt\.md$", tail)
            or re.match(r"^T\d{2}_receipt\.md$", tail)
            or tail in ("G1C_receipt.md", "WAVE-08B_FIX3_receipt.md", "WAVE-08B_FIX4_receipt.md")
            or (gate == "G7" and tail.endswith("_receipt.md"))
        )
    return gate == "G5" and tail == "MP-004/README.md"


def discover_indexed_receipt_paths(repo_root: Path, *, index_ref: str | None = None) -> list[Path]:
    """Return deterministic list of indexed receipts from index_ref git tree (or disk when None)."""
    if index_ref is not None:
        proc = _git_cmd(repo_root, "ls-tree", "-r", "--name-only", index_ref, "--", "docs/gates")
        if proc.returncode != 0:
            raise ValueError(f"Unable to list docs/gates at git ref {index_ref!r}: {proc.stderr}")
        rel_paths = [
            Path(line.strip())
            for line in proc.stdout.splitlines()
            if line.strip() and _is_indexed_receipt_relpath(line.strip())
        ]
        return sorted(rel_paths, key=lambda p: p.as_posix())

    gates_dir = repo_root / "docs" / "gates"
    selected: list[Path] = []
    for gate in ("G0", "G1", "G2", "G3", "G4", "G5", "G6", "G7"):
        gdir = gates_dir / gate
        if not gdir.is_dir():
            continue
        for p in sorted(gdir.glob("*.md")):
            rel = p.relative_to(repo_root)
            if _is_indexed_receipt_relpath(rel.as_posix()):
                selected.append(rel)
        if gate == "G5" and (gdir / "MP-004" / "README.md").is_file():
            selected.append((gdir / "MP-004" / "README.md").relative_to(repo_root))
    return sorted(selected, key=lambda p: p.as_posix())


def build_evidence_index(
    *,
    repo_root: Path = ROOT,
    index_ref: str = "HEAD",
    receipt_paths: list[Path] | None = None,
) -> dict[str, Any]:
    """Build version-1 evidence index bound strictly to index_ref git objects."""
    resolved = _git_cmd(repo_root, "rev-parse", "--verify", f"{index_ref}^{{commit}}")
    if resolved.returncode != 0:
        raise ValueError(f"Unresolvable commit index_ref: {index_ref!r}")
    index_commit = resolved.stdout.strip()

    commit_lookup = _build_commit_lookup(repo_root)
    paths = (
        receipt_paths
        if receipt_paths is not None
        else discover_indexed_receipt_paths(repo_root, index_ref=index_commit)
    )
    entries = [
        parse_receipt_file(repo_root, rel, index_ref=index_commit, commit_lookup=commit_lookup)
        for rel in paths
    ]

    doc = {
        "schema": "meterproof.evidence_index.v1",
        "version": 1,
        "index_ref": index_commit,
        "adapter_versions": list(ADAPTER_VERSIONS),
        "entry_count": len(entries),
        "entries": entries,
    }
    return _sanitize_recursive(doc)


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
    """Validate receipt blobs, completeness, correspondence, tested refs, sanitization, and OWNER_LOCAL hashes (H14/M8/S4)."""
    errors: list[str] = []
    missing_local: list[str] = []
    checked_blobs = 0
    checked_in_repo = 0
    checked_owner_local = 0
    checked_tested_refs = 0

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
            "checked_tested_refs": 0,
        }
    resolved_index = _git_cmd(repo_root, "rev-parse", index_ref).stdout.strip()
    commit_lookup = _build_commit_lookup(repo_root)
    commits_set, commit_cache = commit_lookup

    # S4: reject any unsanitized raw drive path in keys or string values
    unsanitized = find_unsanitized_paths(index_doc)
    for hit in unsanitized[:20]:
        errors.append(f"Unsanitized local path in evidence index: {hit}")

    entries = index_doc.get("entries", [])
    if not isinstance(entries, list):
        errors.append("index_doc['entries'] must be a list")
        entries = []

    if index_doc.get("entry_count") != len(entries):
        errors.append(
            f"entry_count mismatch: declared={index_doc.get('entry_count')!r} actual={len(entries)}"
        )

    # M8: check complete receipt set discovered directly at resolved_index
    expected_paths = {
        p.as_posix() for p in discover_indexed_receipt_paths(repo_root, index_ref=resolved_index)
    }
    seen_paths: list[str] = [str(e.get("receipt_path", "")) for e in entries]
    if len(seen_paths) != len(set(seen_paths)):
        errors.append("Duplicate receipt_path entries in evidence index")
    actual_paths = set(seen_paths)
    for missing_p in sorted(expected_paths - actual_paths):
        errors.append(f"Missing required indexed receipt at {resolved_index}: {missing_p}")
    for extra_p in sorted(actual_paths - expected_paths):
        errors.append(f"Unexpected extra receipt in evidence index: {extra_p}")

    for entry in entries:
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

            # M8: regenerate normalized/raw metadata from receipt bytes at resolved_index and compare
            expected_entry = parse_receipt_file(
                repo_root, Path(rel_receipt), index_ref=resolved_index, commit_lookup=commit_lookup
            )
            for key in ("entry_id", "adapter_id", "raw_fields", "normalized", "artifact_bindings"):
                if entry.get(key) != expected_entry.get(key):
                    errors.append(
                        f"{rel_receipt}: {key} correspondence mismatch vs receipt bytes at {resolved_index[:12]}"
                    )

        # M8: validate every declared commit ref in tested_source_shas and all_commit_references
        norm_section = (
            entry.get("normalized", {}) if isinstance(entry.get("normalized"), dict) else {}
        )
        for ref_list_name in ("tested_source_shas", "all_commit_references"):
            for ref_item in norm_section.get(ref_list_name, []) or []:
                ref_sha = str(ref_item.get("sha", ""))
                if not re.fullmatch(r"[0-9a-f]{40}", ref_sha):
                    errors.append(
                        f"{rel_receipt}: invalid/abbreviated {ref_list_name} sha {ref_sha!r}"
                    )
                    continue
                if _resolve_commit_token(repo_root, ref_sha, commits_set, commit_cache) != ref_sha:
                    errors.append(
                        f"{rel_receipt}: unresolvable/non-commit {ref_list_name} sha {ref_sha!r}"
                    )
                else:
                    checked_tested_refs += 1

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
        "checked_tested_refs": checked_tested_refs,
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
