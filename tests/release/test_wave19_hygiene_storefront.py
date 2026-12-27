"""WAVE-19A public Surface A hygiene, release-notes guard, and README storefront tests."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[2]

LEAK_MARKERS = (
    "CODEX_START_PROMPT",
    "ai-agent-workspace-pack",
    "OpenAI Codex",
    "Claude Opus",
    "for Codex",
    "Codex must scaffold",
    "Surface B internal checkouts only",
)
LEAK_SCAN_EXCLUDED_PREFIXES = (
    "docs/gates/",
    "docs/adr/",
    "docs/milestones/",
)
LEAK_SCAN_EXCLUDED_EXACT = frozenset(
    {
        "docs/evidence/evidence_index.v1.json",
        "docs/contracts/P4_STREAM_ADDENDUM.md",
        # Test modules that intentionally contain anti-leak sentinel strings.
        "tests/release/test_wave18_online_release.py",
        "tests/release/test_wave19_hygiene_storefront.py",
    }
)
PINNED_USES_RE = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def _is_git_checkout() -> bool:
    return (ROOT / ".git").exists()


def _require_git_checkout() -> None:
    if not _is_git_checkout():
        pytest.skip("Surface A materialization tests require a git checkout (Surface B)")


def _prepare_surface_a(out: Path) -> dict[str, Any]:
    from tools.release import prepare_surface_a

    return prepare_surface_a.prepare_surface_a(out)


def _surface_files(root: Path) -> list[str]:
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file())


def _is_leak_scan_excluded(relative: str) -> bool:
    return relative in LEAK_SCAN_EXCLUDED_EXACT or any(
        relative.startswith(prefix) for prefix in LEAK_SCAN_EXCLUDED_PREFIXES
    )


def _claims_targets(base: Path) -> dict[str, str]:
    rels = [
        "README.md",
        "docs/ops/OPERATIONS_MANUAL.md",
        "services/verification_api/html.py",
        "docs/milestones/core/P6.md",
    ]
    g6_dir = base / "docs" / "gates" / "G6"
    if g6_dir.is_dir():
        rels.extend(path.relative_to(base).as_posix() for path in sorted(g6_dir.glob("*.md")))
    return {rel: (base / rel).read_text(encoding="utf-8") for rel in rels}


def _markdown_relative_links(markdown: str) -> list[str]:
    links: list[str] = []
    for match in MD_LINK_RE.finditer(markdown):
        raw = match.group(1).strip().strip("<>")
        if not raw or raw.startswith("#"):
            continue
        if raw.lower().startswith(("http://", "https://", "mailto:", "data:")):
            continue
        target = raw.split("#", 1)[0].split("?", 1)[0]
        if target:
            links.append(target)
    return links


def _collect_uses(node: Any) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "uses" and isinstance(value, str):
                found.append(value)
            else:
                found.extend(_collect_uses(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_collect_uses(item))
    return found


# --- Subphase 1.1: Surface A anti-leak and cleanliness -----------------------


def test_surface_a_excludes_internal_ops_and_review_paths(tmp_path: Path) -> None:
    _require_git_checkout()
    out = tmp_path / "surface-a"
    _prepare_surface_a(out)

    files = _surface_files(out)
    assert not (out / "docs" / "ops" / "reviews").exists()
    for absent in (
        "docs/ops/PROJECT_STATUS.md",
        "docs/ops/DEV_BOOTSTRAP.md",
        "docs/ops/REPO_OWNERSHIP_MAP.md",
        "docs/METERPROOF_START_HERE.md",
        "AGENTS.md",
        "CLAUDE.md",
        "GEMINI.md",
        "docs/ops/CODEX_START_PROMPT.md",
        "docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md",
        "docs/ops/PAUSE_RESUME.md",
        "docs/AGENTS_METERPROOF_SECTION.md",
        "tools/meterproof/validate_overlay.py",
        "tests/unit/test_repo_hygiene_placeholder.py",
    ):
        assert absent not in files, absent
        assert not (out / absent).exists(), absent
    assert not any(path.startswith("docs/ops/reviews/") for path in files)
    assert not any(path.startswith("docs/ops/prompts/") for path in files)
    assert not any(path.startswith("ai-agent-workspace-pack/") for path in files)
    assert not any(path.startswith(".agents/") for path in files)
    assert not any(path.startswith(".claude/") for path in files)
    assert not any(path.startswith(".codex/") for path in files)


def test_surface_a_has_zero_internal_agent_leaks_in_non_historical_files(
    tmp_path: Path,
) -> None:
    _require_git_checkout()
    out = tmp_path / "surface-a"
    _prepare_surface_a(out)

    leaks: list[str] = []
    scanned = 0
    for relative in _surface_files(out):
        if relative == "surface_a_manifest.json" or _is_leak_scan_excluded(relative):
            continue
        path = out / relative
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        scanned += 1
        for marker in LEAK_MARKERS:
            if marker in text:
                leaks.append(f"{relative}: contains {marker!r}")
    assert scanned > 0
    assert leaks == []


def test_surface_a_sanitized_gitleaks_contributing_reproduce_references_and_boundaries(
    tmp_path: Path,
) -> None:
    _require_git_checkout()
    out = tmp_path / "surface-a"
    _prepare_surface_a(out)

    gitleaks_text = (out / ".gitleaks.toml").read_text(encoding="utf-8")
    parsed = tomllib.loads(gitleaks_text)
    assert "ai-agent-workspace-pack" not in gitleaks_text
    assert "PACK_MANIFEST" not in gitleaks_text
    assert "useDefault" in parsed.get("extend", {})
    allowlists = parsed.get("allowlists", [])
    assert isinstance(allowlists, list) and len(allowlists) == 4
    allowlist_blob = json.dumps(allowlists)
    for preserved in (
        "MeterproofApi429Rate",
        "Benchmark results.v1.json",
        "t01-duplicate-redelivery",
        "synthetic",
    ):
        assert preserved.lower() in allowlist_blob.lower(), preserved

    workflow_path = out / ".github" / "workflows" / "meterproof-ci.yml"
    workflow_text = workflow_path.read_text(encoding="utf-8")
    document = yaml.safe_load(workflow_text)
    assert isinstance(document, dict)
    assert document.get("permissions") == {"contents": "read"}
    uses = _collect_uses(document)
    assert uses
    for reference in uses:
        if reference.startswith("./"):
            continue
        assert PINNED_USES_RE.fullmatch(reference), reference
    for forbidden in ("ai-agent-workspace-pack", "AGENTS.md", "validate_overlay.py"):
        assert forbidden not in workflow_text, forbidden

    contributing = (out / "CONTRIBUTING.md").read_text(encoding="utf-8")
    for forbidden in (
        "ai-agent-workspace-pack",
        "AGENTS.md",
        "validate_overlay.py",
        "Surface B internal",
    ):
        assert forbidden not in contributing, forbidden

    reproduce = (out / "docs" / "REPRODUCE.md").read_text(encoding="utf-8")
    assert "--branch main" in reproduce
    assert "--branch p7/wave-09-p7" not in reproduce
    assert "ai-agent-workspace-pack/_agent_ops/tools/check_repo_hygiene.py" not in reproduce

    references = (out / "docs" / "REFERENCES.md").read_text(encoding="utf-8")
    assert "OpenAI Codex" not in references
    assert ".agents/skills" not in references

    boundaries = sorted(out.rglob("ARCHITECTURE_BOUNDARY.md"))
    assert len(boundaries) == 17
    for boundary in boundaries:
        assert "for Codex" not in boundary.read_text(encoding="utf-8"), boundary


def test_surface_a_tree_passes_targeted_release_atlas_lite_suite(tmp_path: Path) -> None:
    _require_git_checkout()
    out = tmp_path / "surface-a"
    _prepare_surface_a(out)

    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    completed = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "tests/atlas/test_a5_unified_ux.py",
            "tests/lite/test_l3_release_audit.py",
            "tests/release",
            "-q",
            "--no-header",
        ],
        cwd=str(out),
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_release_notes_guard_accepts_inline_backticks_and_rejects_unclosed_fence() -> None:
    from tools.release import release_notes_guard

    inline = release_notes_guard.validate_release_notes_bytes(
        b"Use ```inline here.\n", label="inline"
    )
    assert inline == [], inline

    inline_plus_unclosed = release_notes_guard.validate_release_notes_bytes(
        b"Use ```inline here.\n\n```bash\necho unclosed\n", label="inline-unclosed"
    )
    assert any("fence" in error.lower() for error in inline_plus_unclosed), inline_plus_unclosed

    four_backtick = release_notes_guard.validate_release_notes_bytes(
        b"````markdown\n```bash\necho nested\n```\n````\n", label="four-backtick"
    )
    assert four_backtick == [], four_backtick


def test_surface_a_generated_ci_commands_succeed_on_already_sanitized_checkout(
    tmp_path: Path,
) -> None:
    _require_git_checkout()
    materialized = tmp_path / "surface-a"
    _prepare_surface_a(materialized)

    repo = tmp_path / "surface-a-repo"
    repo.mkdir()
    for relative in _surface_files(materialized):
        source = materialized / relative
        target = repo / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())

    def git(*args: str) -> None:
        completed = subprocess.run(
            ["git", *args],
            cwd=str(repo),
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0, completed.stdout + completed.stderr

    git("init")
    git("config", "user.name", "Surface A Test")
    git("config", "user.email", "surface-a-test@example.invalid")
    git("add", ".")
    git("commit", "-m", "Materialized Surface A")

    workflow_text = (repo / ".github" / "workflows" / "meterproof-ci.yml").read_text(
        encoding="utf-8"
    )
    assert "tools/release/prepare_surface_a.py --out-dir" in workflow_text
    assert "--verify-only" in workflow_text

    out2 = tmp_path / "surface-a-ci-out"
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    for args in (
        ["--out-dir", str(out2)],
        ["--out-dir", str(out2), "--verify-only"],
    ):
        completed = subprocess.run(
            [
                sys.executable,
                "-B",
                "tools/release/prepare_surface_a.py",
                *args,
            ],
            cwd=str(repo),
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        assert completed.returncode == 0, completed.stdout + completed.stderr

    for relative in (
        ".gitleaks.toml",
        "CONTRIBUTING.md",
        ".github/workflows/meterproof-ci.yml",
        "infra/compose/.dockerignore",
    ):
        assert (out2 / relative).read_bytes() == (materialized / relative).read_bytes(), relative


def test_surface_a_sanitizer_edge_cases_fail_closed_and_preserve_tables(tmp_path: Path) -> None:
    from tools.release import prepare_surface_a

    truncated_workflow = (
        "jobs:\n"
        "  python-checks:\n"
        "    steps:\n"
        "      - name: Validate overlay and repository hygiene (Surface-A/B compatible)\n"
        "        run: echo legacy-step\n"
    )
    with pytest.raises(ValueError, match="Check ADR scores"):
        prepare_surface_a._sanitize_workflow(truncated_workflow)

    gitleaks_with_rules = (
        "[extend]\n"
        "useDefault = true\n\n"
        "[[allowlists]]\n"
        'description = "PACK_MANIFEST.json values are SHA-256 file digests"\n'
        'condition = "AND"\n'
        "paths = ['''^ai-agent-workspace-pack/PACK_MANIFEST\\.json$''']\n\n"
        "[rules]\n"
        'important = "keep"\n'
    )
    sanitized = prepare_surface_a._sanitize_gitleaks_toml(gitleaks_with_rules)
    parsed = tomllib.loads(sanitized)
    assert parsed["rules"]["important"] == "keep"
    assert "PACK_MANIFEST" not in sanitized
    assert "ai-agent-workspace-pack" not in sanitized

    leak_root = tmp_path / "leak-root"
    leak_root.mkdir()
    (leak_root / "ok.txt").write_text("clean text\n", encoding="utf-8")
    (leak_root / "image.png").write_bytes(b"\xff\xfe\x00\x81")
    assert prepare_surface_a._audit_no_agent_leaks(leak_root) == 1

    (leak_root / "bad.md").write_bytes(b"clean prefix \xff\xfe PACK_MANIFEST\n")
    with pytest.raises(ValueError, match="non-UTF-8"):
        prepare_surface_a._audit_no_agent_leaks(leak_root)


# --- Subphase 1.2: release notes encoding and markdown integrity -------------


def test_release_notes_guard_rejects_bom_controls_and_unbalanced_fences() -> None:
    from tools.release import release_notes_guard

    assert release_notes_guard.validate_release_notes_bytes(b"# Clean notes\n", label="ok") == []

    bom_errors = release_notes_guard.validate_release_notes_bytes(
        b"\xef\xbb\xbf# BOM notes\n", label="bom"
    )
    assert any("BOM" in error for error in bom_errors), bom_errors

    control_errors = release_notes_guard.validate_release_notes_bytes(
        b"`\x08ash\necho broken\n", label="control"
    )
    assert any("control" in error.lower() for error in control_errors), control_errors

    fence_errors = release_notes_guard.validate_release_notes_bytes(
        b"```bash\necho unbalanced\n", label="fence"
    )
    assert any("fence" in error.lower() for error in fence_errors), fence_errors

    invalid_utf8 = release_notes_guard.validate_release_notes_bytes(b"\xff\xfe", label="utf8")
    assert any("UTF-8" in error for error in invalid_utf8), invalid_utf8


def test_release_notes_guard_write_clean_and_cli_exit_codes(tmp_path: Path) -> None:
    from tools.release import release_notes_guard

    clean_path = tmp_path / "clean-notes.md"
    clean_text = "# Release notes\n\n```bash\nuvx --python 3.13 meterproof --version\n```\n"
    release_notes_guard.write_clean_release_notes(clean_path, clean_text)
    raw = clean_path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    decoded = raw.decode("utf-8")
    assert not any(ord(ch) < 0x20 and ch not in {"\n", "\r", "\t"} for ch in decoded)
    assert release_notes_guard.validate_release_notes_bytes(raw, label=str(clean_path)) == []

    bom_path = tmp_path / "bom-notes.md"
    bom_path.write_bytes(b"\xef\xbb\xbf# BOM\n")
    control_path = tmp_path / "control-notes.md"
    control_path.write_bytes(b"# Broken\n\n`\x08ash\n")
    fence_path = tmp_path / "fence-notes.md"
    fence_path.write_bytes(b"```bash\necho open fence\n")

    script = ROOT / "tools" / "release" / "release_notes_guard.py"
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    clean_run = subprocess.run(
        [sys.executable, "-B", str(script), "--check", str(clean_path)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert clean_run.returncode == 0, clean_run.stdout + clean_run.stderr

    for corrupt in (bom_path, control_path, fence_path):
        corrupt_run = subprocess.run(
            [sys.executable, "-B", str(script), "--check", str(corrupt)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        assert corrupt_run.returncode == 2, corrupt_run.stdout + corrupt_run.stderr


# --- Subphase 1.3: flagship README storefront --------------------------------


def test_readme_above_the_fold_is_a_clean_hiring_manager_storefront() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    above_fold = "\n".join(readme.splitlines()[:35])

    for required in (
        "https://dat071104.github.io/Meterproof/",
        "uvx",
        "lite-v0.1.0",
        "meterproof_lite-0.1.0-py3-none-any.whl",
        "100%",
        "15/15",
        "33.3%",
        "5/15",
        "6.7%",
        "1/15",
        "0/10",
        "12/12",
    ):
        assert required in above_fold, required
    for jargon in (
        "DEC-004",
        "HUMAN_CONDITIONAL_GO",
        "U0.2",
        "L1.4",
        "P0–P7",
        "LG0",
        "AG0",
        "Official Plan",
    ):
        assert jargon not in above_fold, jargon


def test_readme_full_file_claims_links_honest_details_and_no_langgraph_claim() -> None:
    from tools.meterproof.claims_audit import audit_claims_texts
    from tools.release import prepare_surface_a

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert audit_claims_texts(_claims_targets(ROOT)) == []

    checked = 0
    for target in _markdown_relative_links(readme):
        checked += 1
        assert not prepare_surface_a._is_excluded(target), f"README links excluded path {target}"
        resolved = (ROOT / target).resolve()
        resolved.relative_to(ROOT.resolve())
        assert resolved.exists(), target
    assert checked > 0

    for excluded_link in (
        "docs/METERPROOF_START_HERE.md",
        "docs/ops/PROJECT_STATUS.md",
        "docs/ops/reviews/",
        "docs/ops/DEV_BOOTSTRAP.md",
        "docs/ops/REPO_OWNERSHIP_MAP.md",
    ):
        assert excluded_link not in readme, excluded_link

    details_index = readme.find("<details>")
    assert details_index != -1
    details = readme[details_index:]
    assert "Verification Receipts, Governance & Honest Scope Boundaries" in details
    for disclosure in (
        "local demo",
        "no public deployment",
        "Flink lab on demand",
        "SYNTHETIC",
        "G0, G2–G7 PASS",
        "G1 HUMAN_CONDITIONAL_GO",
        "AG0–AG5 PASS",
        "atlas-v1.0.0",
        "LG0, LG2, LG3 PASS",
        "DEC-0042",
        "lite-v0.1.0",
        "LG1 HUMAN_CONDITIONAL_GO",
        "L1.4 NOT_RUN",
        "PyPI NOT_PUBLISHED",
        "U0.2 NOT_STARTED",
        "U1–U2 NOT_STARTED",
        "UNMEASURED",
        "No production-ready, uptime, money-saved, or global-completeness claim is made",
    ):
        assert disclosure in details, disclosure
    assert "zero-dependency" in readme
    assert "7-node" in readme
    assert "no external `langgraph` runtime dependency" in readme
    assert "pip install langgraph" not in readme.lower()
