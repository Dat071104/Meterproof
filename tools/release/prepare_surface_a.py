"""Clean Surface A release materializer and auditor (WAVE-18A 18.4).

Materializes tracked git files (current HEAD index) into an external directory,
excluding only internal agent scaffolding, then audits the tree:
excluded-path absence, relative Markdown links, claims honesty, workflow YAML
permissions/pinning, and reproducible Lite wheel+sdist construction from the
materialized tree. Zero network calls; writes nothing inside the repository.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Imports below follow the repository-root sys.path setup so the script works
# when invoked directly as `python -B tools/release/prepare_surface_a.py`.
import yaml  # type: ignore[import-untyped]

from tools.meterproof.claims_audit import audit_claims_texts

MANIFEST_NAME = "surface_a_manifest.json"
MANIFEST_SCHEMA_VERSION = "meterproof.surface_a_manifest.v1"
_PACK_DIGEST_MANIFEST = "PACK_" + "MANIFEST"
_WORKSPACE_PACK = "ai-agent-" + "workspace-pack"
_SURFACE_B_INTERNAL = "Surface B " + "internal "
_BINARY_AUDIT_EXTENSIONS = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".pdf",
        ".whl",
        ".gz",
        ".zip",
        ".jar",
    }
)
EXCLUDED_PREFIXES = (
    _WORKSPACE_PACK + "/",
    ".agents/",
    ".claude/",
    ".codex/",
    "docs/ops/prompts/",
    "docs/ops/reviews/",
)
EXCLUDED_EXACT = frozenset(
    {
        MANIFEST_NAME,
        "AGENTS.md",
        "CLAUDE.md",
        "GEMINI.md",
        ".github/workflows/meterproof-overlay-contracts.yml",
        "docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md",
        "docs/ops/CODEX_" + "START_PROMPT.md",
        "docs/ops/PAUSE_RESUME.md",
        "docs/ops/PROJECT_STATUS.md",
        "docs/ops/DEV_BOOTSTRAP.md",
        "docs/ops/REPO_OWNERSHIP_MAP.md",
        "docs/METERPROOF_START_HERE.md",
        "docs/AGENTS_METERPROOF_SECTION.md",
        "tools/meterproof/validate_overlay.py",
        "tests/unit/test_repo_hygiene_placeholder.py",
    }
)
LINK_AUDIT_FILES = (
    "README.md",
    "SECURITY.md",
    "CHANGELOG.md",
    "CONTRIBUTING.md",
    "docs/lite/QUICKSTART.md",
)
PINNED_USES_RE = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")
_MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")

FORBIDDEN_AGENT_MARKERS = (
    "CODEX_" + "START_PROMPT",
    _WORKSPACE_PACK,
    "OpenAI " + "Codex",
    "Claude " + "Opus",
    "for " + "Codex",
    "Codex must " + "scaffold",
    _SURFACE_B_INTERNAL + "checkouts only",
)
LEAK_AUDIT_EXCLUDED_PREFIXES = (
    "docs/gates/",
    "docs/adr/",
    "docs/milestones/",
)
LEAK_AUDIT_EXCLUDED_EXACT = frozenset(
    {
        "docs/evidence/evidence_index.v1.json",
        "docs/contracts/P4_STREAM_ADDENDUM.md",
        # Regression tests that intentionally hold anti-leak sentinel strings.
        "tests/release/test_wave18_online_release.py",
        "tests/release/test_wave19_hygiene_storefront.py",
    }
)
SURFACE_A_STEP_REPLACEMENT = (
    "      - name: Verify Surface A release hygiene\n"
    "        shell: bash\n"
    "        run: |\n"
    "          set -euo pipefail\n"
    '          uv run --locked python -B tools/release/prepare_surface_a.py --out-dir "$RUNNER_TEMP/surface-a"\n'
    '          uv run --locked python -B tools/release/prepare_surface_a.py --out-dir "$RUNNER_TEMP/surface-a" --verify-only\n'
)


def _is_excluded(relative_path: str) -> bool:
    return relative_path in EXCLUDED_EXACT or any(
        relative_path.startswith(prefix) for prefix in EXCLUDED_PREFIXES
    )


def _sanitize_gitleaks_toml(text: str) -> str:
    lines = text.splitlines(keepends=True)
    preamble: list[str] = []
    segments: list[list[str]] = []
    current: list[str] | None = None
    for line in lines:
        if line.lstrip().startswith("["):
            if current is not None:
                segments.append(current)
            current = [line]
        elif current is None:
            preamble.append(line)
        else:
            current.append(line)
    if current is not None:
        segments.append(current)

    kept: list[list[str]] = []
    removed = 0
    for segment in segments:
        blob = "".join(segment)
        if segment[0].lstrip().startswith("[[allowlists]]") and (
            _PACK_DIGEST_MANIFEST in blob or _WORKSPACE_PACK in blob
        ):
            removed += 1
            continue
        kept.append(segment)
    if removed > 1:
        raise ValueError(f"expected at most one pack allowlist block, removed {removed}")
    if removed == 0:
        sanitized = text
    else:
        sanitized = (
            "".join(preamble) + "".join("".join(segment) for segment in kept)
        ).strip() + "\n"
    try:
        tomllib.loads(sanitized)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"sanitized gitleaks TOML is invalid: {exc}") from exc
    if _PACK_DIGEST_MANIFEST in sanitized or any(
        marker in sanitized for marker in FORBIDDEN_AGENT_MARKERS
    ):
        raise ValueError("sanitized gitleaks TOML still contains forbidden agent markers")
    return sanitized


def _sanitize_contributing(text: str) -> str:
    lines = text.splitlines(keepends=True)
    kept: list[str] = []
    removed = 0
    for line in lines:
        if (
            (_SURFACE_B_INTERNAL + "checkouts only") in line
            or "validate_overlay.py" in line
            or "check_repo_hygiene.py" in line
        ):
            removed += 1
            continue
        kept.append(line)
    if removed not in (0, 3):
        raise ValueError(
            f"expected zero or three Surface B-only CONTRIBUTING lines, removed {removed}"
        )
    sanitized = "".join(kept)
    if any(marker in sanitized for marker in FORBIDDEN_AGENT_MARKERS) or any(
        token in sanitized for token in ("validate_overlay.py", "check_repo_hygiene.py")
    ):
        raise ValueError("sanitized CONTRIBUTING.md still contains forbidden agent markers")
    return sanitized


def _sanitize_workflow(text: str) -> str:
    lines = text.splitlines(keepends=True)
    output: list[str] = []
    index = 0
    replaced = 0
    marker = "Validate overlay and repository hygiene (Surface-A/B compatible)"
    stop_marker = "      - name: Check ADR scores"
    while index < len(lines):
        line = lines[index]
        if marker in line:
            output.append(SURFACE_A_STEP_REPLACEMENT)
            replaced += 1
            index += 1
            found_stop = False
            while index < len(lines):
                if lines[index].startswith(stop_marker):
                    found_stop = True
                    break
                index += 1
            if not found_stop:
                raise ValueError(
                    "workflow hygiene step stop marker 'Check ADR scores' was not found before EOF"
                )
            continue
        output.append(line)
        index += 1
    sanitized = "".join(output)
    if replaced == 0:
        if SURFACE_A_STEP_REPLACEMENT not in text:
            raise ValueError(
                "expected Surface A/B workflow hygiene step or already-sanitized "
                "Surface A step was not found"
            )
    elif replaced != 1:
        raise ValueError(
            f"expected exactly one Surface A/B workflow hygiene step, found {replaced}"
        )
    if any(marker in sanitized for marker in FORBIDDEN_AGENT_MARKERS):
        raise ValueError("sanitized workflow still contains forbidden agent markers")
    return sanitized


def _sanitize_dockerignore(text: str) -> str:
    marker = _WORKSPACE_PACK
    lines = text.splitlines(keepends=True)
    kept: list[str] = []
    removed = 0
    for line in lines:
        if line.strip() == marker:
            removed += 1
            continue
        kept.append(line)
    if removed > 1:
        raise ValueError(f"expected at most one pack line in .dockerignore, removed {removed}")
    sanitized = "".join(kept)
    if marker in sanitized:
        raise ValueError("sanitized .dockerignore still contains the pack marker")
    return sanitized


SURFACE_A_SANITIZERS = {
    ".gitleaks.toml": _sanitize_gitleaks_toml,
    "CONTRIBUTING.md": _sanitize_contributing,
    ".github/workflows/meterproof-ci.yml": _sanitize_workflow,
    "infra/compose/.dockerignore": _sanitize_dockerignore,
}


def _apply_surface_a_sanitizers(root: Path) -> None:
    for relative, sanitizer in sorted(SURFACE_A_SANITIZERS.items()):
        path = root / Path(*relative.split("/"))
        if not path.is_file():
            raise ValueError(f"Surface A sanitizer target is missing: {relative}")
        original = path.read_text(encoding="utf-8")
        sanitized = sanitizer(original)
        if sanitized != original:
            path.write_bytes(sanitized.encode("utf-8"))


def _resolve_external(out_dir: str | Path, *, require_existing: bool) -> Path:
    resolved = Path(out_dir).expanduser().resolve()
    root_resolved = ROOT.resolve()
    try:
        resolved.relative_to(root_resolved)
    except ValueError:
        pass
    else:
        raise ValueError("surface A output directory must be outside the repository")
    if resolved.exists():
        if not resolved.is_dir():
            raise ValueError("surface A output path must be a directory")
    elif require_existing:
        raise ValueError("surface A output directory does not exist")
    return resolved


def _git_tracked_files() -> tuple[list[str], list[str], list[str]]:
    completed = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=str(ROOT),
        capture_output=True,
        check=True,
    )
    tracked = [item for item in completed.stdout.decode("utf-8").split("\0") if item]
    tracked = sorted(tracked)
    included = [path for path in tracked if not _is_excluded(path)]
    excluded = [path for path in tracked if _is_excluded(path)]
    return tracked, included, excluded


def _git_head_commit() -> str:
    completed = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=str(ROOT),
        capture_output=True,
        check=True,
        text=True,
    )
    commit = completed.stdout.strip()
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("could not resolve current git HEAD commit")
    return commit


def _iter_files(root: Path) -> list[str]:
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file())


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _markdown_relative_links(markdown: str) -> list[str]:
    links: list[str] = []
    for match in _MD_LINK_RE.finditer(markdown):
        raw = match.group(1).strip().strip("<>")
        if not raw or raw.startswith("#"):
            continue
        if raw.lower().startswith(("http://", "https://", "mailto:", "data:")):
            continue
        target = raw.split("#", 1)[0].split("?", 1)[0]
        if target:
            links.append(target)
    return links


def _audit_relative_links(root: Path) -> tuple[int, list[str]]:
    checked = 0
    errors: list[str] = []
    root_resolved = root.resolve()
    for relative_path in LINK_AUDIT_FILES:
        markdown_path = root / Path(*relative_path.split("/"))
        if not markdown_path.is_file():
            errors.append(f"{relative_path}: required link-audit file is missing")
            continue
        markdown = markdown_path.read_text(encoding="utf-8")
        for target in _markdown_relative_links(markdown):
            checked += 1
            resolved = (markdown_path.parent / target).resolve()
            try:
                resolved.relative_to(root_resolved)
            except ValueError:
                errors.append(f"{relative_path}: link escapes Surface A root: {target}")
                continue
            if not resolved.exists():
                errors.append(f"{relative_path}: broken relative link: {target}")
    return checked, errors


def _audit_claims(root: Path) -> None:
    relative_paths = [
        "README.md",
        "docs/ops/OPERATIONS_MANUAL.md",
        "services/verification_api/html.py",
        "docs/milestones/core/P6.md",
    ]
    g6_dir = root / "docs" / "gates" / "G6"
    if g6_dir.is_dir():
        relative_paths.extend(
            path.relative_to(root).as_posix() for path in sorted(g6_dir.glob("*.md"))
        )
    texts: dict[str, str] = {}
    for relative_path in relative_paths:
        path = root / Path(*relative_path.split("/"))
        if not path.is_file():
            raise ValueError(f"claims audit input is missing: {relative_path}")
        texts[relative_path] = path.read_text(encoding="utf-8")
    errors = audit_claims_texts(texts)
    if errors:
        raise ValueError("claims audit failed: " + "; ".join(errors[:5]))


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


def _audit_workflows(root: Path) -> int:
    workflow_dir = root / ".github" / "workflows"
    workflows = sorted(workflow_dir.glob("*.yml"))
    if not workflows:
        raise ValueError("Surface A tree contains no workflow YAML files")
    for workflow in workflows:
        try:
            document = yaml.safe_load(workflow.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise ValueError(f"workflow YAML failed to parse: {workflow.name}") from exc
        if not isinstance(document, dict):
            raise TypeError(f"workflow YAML root is not a mapping: {workflow.name}")
        if document.get("permissions") is None:
            raise ValueError(f"workflow lacks explicit permissions: {workflow.name}")
        for reference in _collect_uses(document):
            if reference.startswith("./"):
                continue
            if not PINNED_USES_RE.fullmatch(reference):
                raise ValueError(
                    f"workflow has an unpinned action reference: {workflow.name}: {reference}"
                )
    return len(workflows)


def _build_and_verify_lite(root: Path, source_commit: str) -> tuple[str, str]:
    release_prep_path = root / "packaging" / "lite" / "release_prep.py"
    if not release_prep_path.is_file():
        raise ValueError("Surface A tree is missing packaging/lite/release_prep.py")
    with tempfile.TemporaryDirectory(prefix="meterproof-surface-a-lite-") as temp_dir:
        out_dir = Path(temp_dir) / "dist"
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        completed = subprocess.run(
            [
                sys.executable,
                "-B",
                str(release_prep_path),
                "--out-dir",
                str(out_dir),
                "--source-commit",
                source_commit,
            ],
            cwd=str(root),
            check=False,
            capture_output=True,
            text=True,
            env=env,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout).strip().splitlines()
            message = detail[-1] if detail else f"exit {completed.returncode}"
            raise ValueError(f"Surface A Lite release verification failed: {message}")
        manifest_path = out_dir / "release_prep_manifest.json"
        if not manifest_path.is_file():
            raise ValueError("Surface A Lite release prep manifest is missing")
        release_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        wheels = sorted(out_dir.glob("*.whl"))
        sdists = sorted(out_dir.glob("*.tar.gz"))
        if len(wheels) != 1 or len(sdists) != 1:
            raise ValueError("Surface A Lite release prep did not emit one wheel and one sdist")
        wheel_sha256 = _sha256(wheels[0].read_bytes())
        sdist_sha256 = _sha256(sdists[0].read_bytes())
        if (
            release_manifest.get("wheel_sha256") != wheel_sha256
            or release_manifest.get("sdist_sha256") != sdist_sha256
            or release_manifest.get("wheel_reproducible") is not True
            or release_manifest.get("sdist_reproducible") is not True
            or release_manifest.get("record_verified") is not True
            or release_manifest.get("sample_secret_findings") != 0
        ):
            raise ValueError("Surface A Lite release verification evidence is incomplete")
        return wheel_sha256, sdist_sha256


def _audit_no_agent_leaks(root: Path) -> int:
    scanned = 0
    findings: list[str] = []
    for relative in _iter_files(root):
        if relative == MANIFEST_NAME:
            continue
        if relative in LEAK_AUDIT_EXCLUDED_EXACT or any(
            relative.startswith(prefix) for prefix in LEAK_AUDIT_EXCLUDED_PREFIXES
        ):
            continue
        path = root / Path(*relative.split("/"))
        if path.suffix.lower() in _BINARY_AUDIT_EXTENSIONS:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(
                f"Surface A internal-agent leak audit found non-UTF-8 text file: {relative}"
            ) from exc
        scanned += 1
        for marker in FORBIDDEN_AGENT_MARKERS:
            if marker in text:
                findings.append(f"{relative}: contains {marker!r}")
    if findings:
        raise ValueError("Surface A internal-agent leak audit failed: " + "; ".join(findings[:5]))
    if scanned == 0:
        raise ValueError("Surface A internal-agent leak audit scanned no text files")
    return scanned


def _audit_sanitized_surface(root: Path) -> None:
    gitleaks_text = (root / ".gitleaks.toml").read_text(encoding="utf-8")
    try:
        gitleaks_data = tomllib.loads(gitleaks_text)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"Surface A .gitleaks.toml is invalid TOML: {exc}") from exc
    if any(marker in gitleaks_text for marker in FORBIDDEN_AGENT_MARKERS):
        raise ValueError("Surface A .gitleaks.toml contains forbidden agent markers")
    if _PACK_DIGEST_MANIFEST in gitleaks_text:
        raise ValueError(f"Surface A .gitleaks.toml still references {_PACK_DIGEST_MANIFEST}")
    allowlists = gitleaks_data.get("allowlists")
    if not isinstance(allowlists, list) or len(allowlists) != 4:
        raise ValueError("Surface A .gitleaks.toml must preserve four non-pack allowlists")
    for preserved in (
        "MeterproofApi429Rate",
        "Benchmark results.v1.json",
        "t01-duplicate-redelivery",
        "Synthetic redaction/security",
    ):
        if preserved not in gitleaks_text:
            raise ValueError(f"Surface A .gitleaks.toml lost allowlist marker: {preserved}")

    contributing = (root / "CONTRIBUTING.md").read_text(encoding="utf-8")
    for forbidden in (
        *FORBIDDEN_AGENT_MARKERS,
        "AGENTS.md",
        "validate_overlay.py",
        "check_repo_hygiene.py",
    ):
        if forbidden in contributing:
            raise ValueError(f"Surface A CONTRIBUTING.md contains forbidden reference: {forbidden}")

    workflow_path = root / ".github" / "workflows" / "meterproof-ci.yml"
    workflow_text = workflow_path.read_text(encoding="utf-8")
    try:
        workflow_document = yaml.safe_load(workflow_text)
    except yaml.YAMLError as exc:
        raise ValueError("Surface A CI workflow YAML failed to parse") from exc
    if not isinstance(workflow_document, dict) or workflow_document.get("permissions") is None:
        raise ValueError("Surface A CI workflow lacks an explicit permissions block")
    for reference in _collect_uses(workflow_document):
        if reference.startswith("./"):
            continue
        if not PINNED_USES_RE.fullmatch(reference):
            raise ValueError(f"Surface A CI workflow has an unpinned action reference: {reference}")
    for forbidden in (*FORBIDDEN_AGENT_MARKERS, "AGENTS.md", "validate_overlay.py"):
        if forbidden in workflow_text:
            raise ValueError(f"Surface A CI workflow contains forbidden reference: {forbidden}")

    dockerignore = (root / "infra" / "compose" / ".dockerignore").read_text(encoding="utf-8")
    if any(marker in dockerignore for marker in FORBIDDEN_AGENT_MARKERS):
        raise ValueError("Surface A infra/compose/.dockerignore contains forbidden agent markers")


def _audit_surface_tree(root: Path) -> dict[str, Any]:
    source_commit = _git_head_commit()
    _tracked, included, excluded = _git_tracked_files()
    actual = [path for path in _iter_files(root) if path != MANIFEST_NAME]
    if actual != included:
        missing = sorted(set(included) - set(actual))
        extra = sorted(set(actual) - set(included))
        raise ValueError(
            f"Surface A tree file set mismatch (missing={missing[:5]}, extra={extra[:5]})"
        )
    for relative_path in actual:
        if _is_excluded(relative_path):
            raise ValueError(f"excluded internal-agent path present: {relative_path}")

    _audit_no_agent_leaks(root)
    _audit_sanitized_surface(root)
    link_check_count, link_errors = _audit_relative_links(root)
    if link_errors:
        raise ValueError("Surface A link audit failed: " + "; ".join(link_errors[:5]))
    _audit_claims(root)
    workflow_count = _audit_workflows(root)
    wheel_sha256, sdist_sha256 = _build_and_verify_lite(root, source_commit)

    payload: dict[str, Any] = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "source_commit": source_commit,
        "file_count": len(included),
        "excluded_count": len(excluded),
        "link_check_count": link_check_count,
        "claims_audit_passed": True,
        "workflows_pinned": True,
        "workflow_count": workflow_count,
        "lite_wheel_sha256": wheel_sha256,
        "lite_sdist_sha256": sdist_sha256,
        "lite_release_verified": True,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    result = dict(payload)
    result["manifest_sha256"] = _sha256(canonical)
    return result


def _manifest_bytes(manifest: dict[str, Any]) -> bytes:
    return (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")


def prepare_surface_a(out_dir: str | Path) -> dict[str, Any]:
    """Materialize and audit the clean Surface A tree into an external directory."""
    resolved = _resolve_external(out_dir, require_existing=False)
    if resolved.exists() and any(resolved.iterdir()):
        raise ValueError("Surface A output directory must be new or empty")
    resolved.mkdir(parents=True, exist_ok=True)
    _tracked, included, _excluded = _git_tracked_files()
    for relative_path in included:
        source = ROOT / Path(*relative_path.split("/"))
        if not source.is_file():
            raise ValueError(f"tracked file is missing from the working tree: {relative_path}")
        target = resolved / Path(*relative_path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())
    _apply_surface_a_sanitizers(resolved)
    manifest = _audit_surface_tree(resolved)
    (resolved / MANIFEST_NAME).write_bytes(_manifest_bytes(manifest))
    return manifest


def verify_surface_a(out_dir: str | Path) -> dict[str, Any]:
    """Re-run all Surface A audits on an existing materialized tree without modifying it."""
    resolved = _resolve_external(out_dir, require_existing=True)
    manifest_path = resolved / MANIFEST_NAME
    if not manifest_path.is_file():
        raise ValueError("surface A manifest is missing")
    manifest = _audit_surface_tree(resolved)
    existing = json.loads(manifest_path.read_text(encoding="utf-8"))
    if existing != manifest:
        raise ValueError("surface A manifest does not match audited tree")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Materialize and audit clean Surface A tree")
    parser.add_argument("--out-dir", required=True, help="External output directory")
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify an existing materialized Surface A tree without rewriting it",
    )
    args = parser.parse_args(argv)
    try:
        if args.verify_only:
            verify_surface_a(args.out_dir)
        else:
            prepare_surface_a(args.out_dir)
    except (TypeError, ValueError) as exc:
        print(f"prepare_surface_a: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
