"""Offline unit, golden adapter, and negative-control tests for p7_evidence_index (D3d/H14)."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from tools.meterproof.p7_evidence_index import (
    ADAPTER_VERSIONS,
    build_evidence_index,
    parse_receipt_file,
    render_evidence_index_markdown,
    validate_evidence_index,
)

ROOT = Path(__file__).resolve().parents[2]


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _init_mini_repo(tmp_path: Path) -> dict[str, Any]:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test User")

    code_file = repo / "core" / "sample.py"
    code_file.parent.mkdir(parents=True)
    code_file.write_text("VALUE = 1\n", encoding="utf-8")
    _git(repo, "add", "core/sample.py")
    _git(repo, "commit", "-m", "v1")
    sha1 = _git(repo, "rev-parse", "HEAD")
    hash1 = hashlib.sha256(b"VALUE = 1\n").hexdigest()

    code_file.write_text("VALUE = 2\n", encoding="utf-8")
    _git(repo, "add", "core/sample.py")
    _git(repo, "commit", "-m", "v2")
    sha2 = _git(repo, "rev-parse", "HEAD")
    hash2 = hashlib.sha256(b"VALUE = 2\n").hexdigest()

    ext_root = tmp_path / "external"
    (ext_root / "wave08").mkdir(parents=True)
    local_log = ext_root / "wave08" / "sample.log"
    local_log.write_bytes(b"ok-log\n")
    local_hash = hashlib.sha256(b"ok-log\n").hexdigest()

    receipt = repo / "docs" / "gates" / "G6" / "P6.1_receipt.md"
    receipt.parent.mkdir(parents=True)
    receipt.write_text(
        "# P6.1 Receipt\n\n"
        "Status: IN_PROGRESS - evidence complete; advisor review pending.\n\n"
        "| Field | Observed value |\n"
        "|---|---|\n"
        "| Subphase / Gate / Tier | `P6.1` / `G6` / `Unit+DB` |\n"
        f"| Tested Code SHA | `{sha2}` (prior `{sha1}`) |\n"
        "| Origin | `SYNTHETIC` |\n"
        f"| Artifact SHA-256 bindings | `core/sample.py`: `{hash2}`; `wave08/sample.log`: `{local_hash}` |\n",
        encoding="utf-8",
    )
    _git(repo, "add", "docs/gates/G6/P6.1_receipt.md")
    _git(repo, "commit", "-m", "receipt")
    index_sha = _git(repo, "rev-parse", "HEAD")
    blob_sha = _git(repo, "rev-parse", f"{index_sha}:docs/gates/G6/P6.1_receipt.md")

    return {
        "repo": repo,
        "ext_root": ext_root,
        "sha1": sha1,
        "sha2": sha2,
        "hash1": hash1,
        "hash2": hash2,
        "local_hash": local_hash,
        "index_sha": index_sha,
        "blob_sha": blob_sha,
    }


def test_golden_adapters_cover_p0_g1_g5_tmatrix_and_g6_amendments() -> None:
    assert {"p0_table.v1", "g1_spike.v1", "g5_tmatrix.v1", "g6_amendment.v1"} <= set(
        ADAPTER_VERSIONS
    )

    # P0 golden
    p0 = parse_receipt_file(ROOT, Path("docs/gates/G0/P0.1_receipt.md"))
    assert p0["adapter_id"] == "p0_table.v1"
    assert p0["normalized"]["current_status"] == "IN_PROGRESS"
    assert p0["normalized"]["origin"] == "SYNTHETIC"
    assert p0["raw_fields"]["Status"]["line_span"][0] >= 1
    assert p0["normalized"]["fresh_or_reused"]["status"] == "NOT_APPLICABLE"

    # G1 golden: CONDITIONAL_GO with condition CLOSED
    g1 = parse_receipt_file(ROOT, Path("docs/gates/G1/G1_GATE_RECEIPT.md"))
    assert g1["adapter_id"] == "g1_spike.v1"
    assert g1["normalized"]["current_status"] == "CONDITIONAL_GO"
    assert g1["normalized"]["condition_status"] == "CLOSED"
    assert "SANDBOX" in g1["normalized"]["origin"]

    # G5 T01 golden: reused + multiple SHAs + per-assertion bindings
    t01 = parse_receipt_file(ROOT, Path("docs/gates/G5/T01_receipt.md"))
    assert t01["adapter_id"] == "g5_tmatrix.v1"
    assert t01["normalized"]["fresh_or_reused"] == "REUSED"
    shas = [item["sha"] for item in t01["normalized"]["tested_source_shas"]]
    assert "2a4a2c70586eb9c881dfd978f98e2f1d527647e3" in shas
    assert "64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311" in shas
    assert len(t01["normalized"]["assertion_bindings"]) >= 1

    # G6 amendment golden: current precedence + preserved historical statuses + multiple SHAs
    p62 = parse_receipt_file(ROOT, Path("docs/gates/G6/P6.2_receipt.md"))
    assert p62["adapter_id"] == "g6_amendment.v1"
    assert p62["normalized"]["current_status"] == "IN_PROGRESS"
    assert len(p62["normalized"]["historical_statuses"]) >= 1
    p62_shas = [item["sha"] for item in p62["normalized"]["tested_source_shas"]]
    assert "0a9c38f766246b079b416269b1db6a196e4296b5" in p62_shas
    assert "fae1bf6a2b65a577c6bc4e50e52e91513df6acfd" in p62_shas
    assert any(b["location_class"] == "OWNER_LOCAL" for b in p62["artifact_bindings"])
    assert any(b["location_class"] == "IN_REPO" for b in p62["artifact_bindings"])

    g6 = parse_receipt_file(ROOT, Path("docs/gates/G6/G6_GATE_RECEIPT.md"))
    assert g6["adapter_id"] == "g6_amendment.v1"
    assert g6["normalized"]["current_status"] == "PASS"
    assert len(g6["normalized"]["historical_statuses"]) >= 1


def test_evidence_index_public_sanitization_and_validator_controls(tmp_path: Path) -> None:
    env = _init_mini_repo(tmp_path)
    repo: Path = env["repo"]
    ext_root: Path = env["ext_root"]
    index_sha: str = env["index_sha"]

    index_doc = build_evidence_index(
        repo_root=repo,
        index_ref=index_sha,
        receipt_paths=[Path("docs/gates/G6/P6.1_receipt.md")],
    )
    md = render_evidence_index_markdown(index_doc)
    raw_json = json.dumps(index_doc)
    assert "D:\\" not in md and "D:/" not in md
    assert str(ext_root) not in raw_json
    assert "<EVIDENCE_ROOT>/wave08/sample.log" in raw_json

    # Positive validation passes
    ok = validate_evidence_index(
        index_doc=index_doc,
        repo_root=repo,
        index_ref=index_sha,
        external_root=ext_root,
    )
    assert ok["passed"] is True
    assert ok["errors"] == []
    assert ok["missing_local"] == []

    # Negative 1: swapped ref (sha1 instead of sha2 for core/sample.py)
    swapped = json.loads(raw_json)
    for b in swapped["entries"][0]["artifact_bindings"]:
        if b["relative_path"] == "core/sample.py":
            b["git_ref"] = env["sha1"]
    res_swap = validate_evidence_index(
        index_doc=swapped, repo_root=repo, index_ref=index_sha, external_root=ext_root
    )
    assert res_swap["passed"] is False
    assert any("mismatch" in e.lower() for e in res_swap["errors"])

    # Negative 2: broken in-repo path
    broken = json.loads(raw_json)
    broken["entries"][0]["artifact_bindings"].append(
        {
            "path": "core/does_not_exist.py",
            "relative_path": "core/does_not_exist.py",
            "location_class": "IN_REPO",
            "sha256": env["hash2"],
            "git_ref": env["sha2"],
            "binding_role": "code",
            "line_span": [1, 1],
        }
    )
    res_broken = validate_evidence_index(
        index_doc=broken, repo_root=repo, index_ref=index_sha, external_root=ext_root
    )
    assert res_broken["passed"] is False

    # Negative 3: blob SHA mismatch
    bad_blob = json.loads(raw_json)
    bad_blob["entries"][0]["receipt_git_blob_sha"] = "0" * 40
    res_blob = validate_evidence_index(
        index_doc=bad_blob, repo_root=repo, index_ref=index_sha, external_root=ext_root
    )
    assert res_blob["passed"] is False

    # Negative 4: unresolvable / non-commit / abbreviated SHA
    bad_sha = json.loads(raw_json)
    bad_sha["entries"][0]["artifact_bindings"][0]["git_ref"] = env["blob_sha"]  # blob, not commit!
    res_non_commit = validate_evidence_index(
        index_doc=bad_sha, repo_root=repo, index_ref=index_sha, external_root=ext_root
    )
    assert res_non_commit["passed"] is False

    abbrev = json.loads(raw_json)
    abbrev["entries"][0]["artifact_bindings"][0]["sha256"] = env["hash2"][:16] + "..."
    res_abbrev = validate_evidence_index(
        index_doc=abbrev, repo_root=repo, index_ref=index_sha, external_root=ext_root
    )
    assert res_abbrev["passed"] is False

    # Negative 5: missing OWNER_LOCAL -> reported explicitly as MISSING_LOCAL (never silent pass!)
    missing_res = validate_evidence_index(
        index_doc=index_doc,
        repo_root=repo,
        index_ref=index_sha,
        external_root=tmp_path / "absent-external",
    )
    assert missing_res["passed"] is False
    assert missing_res["verification_incomplete"] is True
    assert any("MISSING_LOCAL" in item for item in missing_res["missing_local"])

    # Negative 6: OWNER_LOCAL hash mismatch when file is present -> error
    (ext_root / "wave08" / "sample.log").write_bytes(b"corrupted\n")
    corrupt_res = validate_evidence_index(
        index_doc=index_doc, repo_root=repo, index_ref=index_sha, external_root=ext_root
    )
    assert corrupt_res["passed"] is False
    assert any("mismatch" in e.lower() for e in corrupt_res["errors"])
