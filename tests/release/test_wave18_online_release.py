"""WAVE-18A online release engineering, CI matrix, showcase, and Surface A tests."""

from __future__ import annotations

import ast
import contextlib
import hashlib
import importlib.util
import json
import os
import re
import socket
import subprocess
import sys
import zipfile
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"

CHECKOUT_SHA = "3d3c42e5aac5ba805825da76410c181273ba90b1"
SETUP_UV_SHA = "68559e99cc807c1eb7e9238fd43a15bba460eec2"
SETUP_PYTHON_SHA = "a26af69be951a213d495a4c3e4e4022e16d87065"
CONFIGURE_PAGES_SHA = "983d7736d9b0ae728b81ab479565c72886d7745b"
UPLOAD_PAGES_SHA = "56afc609e74202658d3ffba0e8f6dda462b719fa"
DEPLOY_PAGES_SHA = "d6db90164ac5ed86f2b6aed7e0febac5b3c0c03e"
ALLOWED_ACTION_SHAS = {
    CHECKOUT_SHA,
    SETUP_UV_SHA,
    SETUP_PYTHON_SHA,
    CONFIGURE_PAGES_SHA,
    UPLOAD_PAGES_SHA,
    DEPLOY_PAGES_SHA,
}
PINNED_USES_RE = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")

TRACE_SHA256 = "b5a465f401bf969e815db51e43988c3ebb28719c388ae7f5e2ace93bf99dec12"
SYNTHETIC_BANNER = "SYNTHETIC DEMO — READ-ONLY — NO PUBLIC BACKEND"
INDEX_BANNER = "SYNTHETIC DEMO — READ-ONLY STATIC SHOWCASE (USD 0/month, NO PUBLIC BACKEND)"
SHOWCASE_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; "
    "form-action 'none'; base-uri 'none'"
)
SHOWCASE_CSP_META = f'<meta http-equiv="Content-Security-Policy" content="{SHOWCASE_CSP}">'
EXCLUDED_PREFIXES = (
    "ai-agent-workspace-pack/",
    ".agents/",
    ".claude/",
    ".codex/",
    "docs/ops/prompts/",
    "docs/ops/reviews/",
)
EXCLUDED_EXACT = {
    "AGENTS.md",
    "CLAUDE.md",
    "GEMINI.md",
    ".github/workflows/meterproof-overlay-contracts.yml",
    "docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md",
    "docs/ops/CODEX_START_PROMPT.md",
    "docs/ops/PAUSE_RESUME.md",
    "docs/ops/PROJECT_STATUS.md",
    "docs/ops/DEV_BOOTSTRAP.md",
    "docs/ops/REPO_OWNERSHIP_MAP.md",
    "docs/METERPROOF_START_HERE.md",
    "docs/AGENTS_METERPROOF_SECTION.md",
    "tools/meterproof/validate_overlay.py",
    "tests/unit/test_repo_hygiene_placeholder.py",
}
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def _load_module_from_path(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _load_backend() -> Any:
    return _load_module_from_path("wave18_backend", ROOT / "packaging" / "lite" / "backend.py")


def _load_release_prep() -> Any:
    return _load_module_from_path(
        "wave18_release_prep", ROOT / "packaging" / "lite" / "release_prep.py"
    )


def _import_build_showcase() -> Any:
    from tools.release import build_showcase

    return build_showcase


def _import_prepare_surface_a() -> Any:
    from tools.release import prepare_surface_a

    return prepare_surface_a


def _workflow_doc(name: str) -> tuple[str, Any]:
    path = WORKFLOWS / name
    assert path.is_file(), name
    text = path.read_text(encoding="utf-8")
    doc = yaml.safe_load(text)
    assert isinstance(doc, dict), name
    return text, doc


def _triggers(doc: Any) -> Any:
    if "on" in doc:
        return doc["on"]
    return doc.get(True)


def _trigger_names(doc: Any) -> set[str]:
    triggers = _triggers(doc)
    if isinstance(triggers, str):
        return {triggers}
    if isinstance(triggers, dict):
        return {str(key) for key in triggers}
    return set()


def _collect_strings(node: Any, key_name: str) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == key_name and isinstance(value, str):
                found.append(value)
            else:
                found.extend(_collect_strings(value, key_name))
    elif isinstance(node, list):
        for item in node:
            found.extend(_collect_strings(item, key_name))
    return found


def _workflow_runs(doc: Any) -> str:
    return "\n".join(_collect_strings(doc, "run"))


def _assert_pinned_uses(doc: Any, label: str) -> None:
    uses = _collect_strings(doc, "uses")
    assert uses, label
    for ref in uses:
        if ref.startswith("./"):
            continue
        assert PINNED_USES_RE.fullmatch(ref), f"{label}: unpinned uses {ref!r}"
        sha = ref.rsplit("@", 1)[1]
        assert sha in ALLOWED_ACTION_SHAS, f"{label}: unverified action SHA {ref!r}"


def _excluded(relative: str) -> bool:
    return relative in EXCLUDED_EXACT or any(
        relative.startswith(prefix) for prefix in EXCLUDED_PREFIXES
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
        for path in sorted(g6_dir.glob("*.md")):
            rels.append(path.relative_to(base).as_posix())
    return {rel: (base / rel).read_text(encoding="utf-8") for rel in rels}


def _markdown_relative_links(markdown: str) -> list[str]:
    links: list[str] = []
    for match in MD_LINK_RE.finditer(markdown):
        raw = match.group(1).strip().strip("<>")
        if not raw or raw.startswith("#"):
            continue
        lowered = raw.lower()
        if lowered.startswith(("http://", "https://", "mailto:", "data:")):
            continue
        target = raw.split("#", 1)[0].split("?", 1)[0]
        if target:
            links.append(target)
    return links


def _check_relative_links(base: Path, markdown_rel: str) -> tuple[int, list[str]]:
    markdown_path = base / markdown_rel
    markdown = markdown_path.read_text(encoding="utf-8")
    errors: list[str] = []
    checked = 0
    for target in _markdown_relative_links(markdown):
        checked += 1
        resolved = (markdown_path.parent / target).resolve()
        try:
            resolved.relative_to(base.resolve())
        except ValueError:
            errors.append(f"{markdown_rel}: link escapes root: {target}")
            continue
        if not resolved.exists():
            errors.append(f"{markdown_rel}: broken link: {target}")
    return checked, errors


@contextlib.contextmanager
def _offline_sockets(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex

    def blocked_create_connection(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("network create_connection is forbidden")

    def blocked_getaddrinfo(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("network getaddrinfo is forbidden")

    def _is_loopback(address: Any) -> bool:
        if isinstance(address, tuple) and address:
            return str(address[0]) in {"127.0.0.1", "::1", "localhost"}
        return address in {"127.0.0.1", "::1", "localhost"}

    def loopback_only_connect(self: socket.socket, address: Any) -> Any:
        if not _is_loopback(address):
            raise AssertionError(f"non-loopback socket connect is forbidden: {address!r}")
        return original_connect(self, address)

    def loopback_only_connect_ex(self: socket.socket, address: Any) -> Any:
        if not _is_loopback(address):
            raise AssertionError(f"non-loopback socket connect_ex is forbidden: {address!r}")
        return original_connect_ex(self, address)

    monkeypatch.setattr(socket, "create_connection", blocked_create_connection)
    monkeypatch.setattr(socket, "getaddrinfo", blocked_getaddrinfo)
    monkeypatch.setattr(socket.socket, "connect", loopback_only_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", loopback_only_connect_ex)
    yield


# --- 18.1 PEP 639 metadata and Trusted Publishing -------------------------------


def test_pep639_wheel_metadata_and_negative_controls(tmp_path: Path) -> None:
    backend = _load_backend()
    release_prep = _load_release_prep()
    wheel_dir = tmp_path / "wheel"
    wheel_dir.mkdir()
    wheel_name = str(backend.build_wheel(str(wheel_dir)))
    wheel = wheel_dir / wheel_name
    with zipfile.ZipFile(wheel) as archive:
        metadata = archive.read("meterproof_lite-0.1.0.dist-info/METADATA").decode("utf-8")
    assert "Metadata-Version: 2.4\n" in metadata
    assert "License-Expression: Apache-2.0\n" in metadata
    assert "License-File: LICENSE\n" in metadata
    assert "\nLicense:" not in "\n" + metadata
    for project_url in (
        "Project-URL: Homepage, https://github.com/Dat071104/Meterproof",
        "Project-URL: Repository, https://github.com/Dat071104/Meterproof",
        (
            "Project-URL: Documentation, "
            "https://github.com/Dat071104/Meterproof/blob/main/docs/lite/QUICKSTART.md"
        ),
        "Project-URL: Issues, https://github.com/Dat071104/Meterproof/issues",
        "Project-URL: Changelog, https://github.com/Dat071104/Meterproof/blob/main/CHANGELOG.md",
    ):
        assert project_url in metadata
    for classifier in (
        "Classifier: Development Status :: 4 - Beta",
        "Classifier: Intended Audience :: Developers",
        "Classifier: Operating System :: OS Independent",
        "Classifier: Programming Language :: Python :: 3",
        "Classifier: Programming Language :: Python :: 3.13",
        "Classifier: Topic :: Software Development :: Quality Assurance",
    ):
        assert classifier in metadata
    assert "Keywords: llm,ai,billing,reconciliation,audit,finops,duckdb,verification\n" in metadata
    assert release_prep.verify_wheel_archive(wheel)["record_verified"] is True

    dist_info = "meterproof_lite-0.1.0.dist-info"
    record_name = f"{dist_info}/RECORD"

    def _write_with_valid_record(target: Path, items: list[tuple[str, bytes]]) -> None:
        lines = []
        for name, data in sorted(items):
            digest = hashlib.sha256(data).digest()
            import base64

            encoded = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
            lines.append(f"{name},sha256={encoded},{len(data)}")
        lines.append(f"{record_name},,")
        encoded_record = ("\n".join(lines) + "\n").encode("utf-8")
        payload = sorted(items) + [(record_name, encoded_record)]
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, data in payload:
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, data)

    with zipfile.ZipFile(wheel) as archive:
        items = [
            (info.filename, archive.read(info.filename))
            for info in archive.infolist()
            if info.filename != record_name
        ]
    legacy = tmp_path / "legacy-license.whl"
    _write_with_valid_record(
        legacy,
        [
            (
                name,
                data.replace(b"License-Expression: Apache-2.0", b"License: Apache-2.0")
                if name == f"{dist_info}/METADATA"
                else data,
            )
            for name, data in items
        ],
    )
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(legacy)


def test_publish_lite_workflow_uses_trusted_publishing_oidc_and_pinned_actions() -> None:
    text, doc = _workflow_doc("publish-lite.yml")
    assert _trigger_names(doc) == {"release", "workflow_dispatch"}
    triggers = _triggers(doc)
    assert triggers["release"]["types"] == ["published"]
    inputs = triggers["workflow_dispatch"]["inputs"]
    assert inputs["target"]["default"] == "testpypi"
    assert "pypi" in inputs["target"]["options"]
    assert doc["permissions"] == {"contents": "read"}
    jobs = doc["jobs"]
    assert isinstance(jobs, dict) and jobs
    publish_jobs = [
        job
        for job in jobs.values()
        if isinstance(job, dict)
        and isinstance(job.get("permissions"), dict)
        and job["permissions"].get("id-token") == "write"
    ]
    assert len(publish_jobs) == 1
    job = publish_jobs[0]
    assert set(job["permissions"]) <= {"contents", "id-token"}
    environment = job.get("environment")
    assert isinstance(environment, dict)
    env_name = str(environment.get("name", ""))
    assert "target" in env_name and "pypi" in env_name
    assert "startsWith(github.event.release.tag_name, 'lite-v')" in text
    runs = _workflow_runs(doc)
    assert (
        'packaging/lite/release_prep.py --out-dir "$RUNNER_TEMP/dist" --source-commit "$GITHUB_SHA"'
    ) in runs
    assert "uv build --wheel --no-build-isolation --offline" in runs
    assert "SHA256SUMS.txt" in runs
    assert "uv publish --trusted-publishing always" in runs
    assert "uvx" in runs
    assert "*.whl" in runs and "*.tar.gz" in runs
    lowered = text.lower()
    for forbidden in (
        "pypi_api_token",
        "twine_password",
        "twine_username",
        "password:",
        "${{ secrets.",
    ):
        assert forbidden not in lowered
    _assert_pinned_uses(doc, "publish-lite.yml")


def test_l3_2_error_catalog_nested_backticks_render_cleanly_with_markers_preserved() -> None:
    text = (ROOT / "docs" / "lite" / "L3_2_ONBOARDING_DIAGNOSTICS_AND_ERROR_CATALOG.md").read_text(
        encoding="utf-8"
    )
    assert "`active_store_backend: `unavailable```" not in text
    assert "(`checks.self_check: `SKIP```" not in text
    assert "active_store_backend: `unavailable`" in text
    assert "self_check: `SKIP`" in text
    assert "``active_store_backend: `unavailable` ``" in text
    assert "``checks.self_check: `SKIP` ``" in text


# --- 18.2 Full-matrix CI and live action smoke ----------------------------------


def test_ci_workflow_full_matrix_guards_and_action_smoke() -> None:
    text, doc = _workflow_doc("meterproof-ci.yml")
    assert doc["permissions"] == {"contents": "read"}
    jobs = doc["jobs"]
    assert isinstance(jobs, dict)
    for required_job in ("python-checks", "lite-wheel-smoke", "lite-action-smoke"):
        assert required_job in jobs, required_job

    python_checks = jobs["python-checks"]
    runs = _workflow_runs(python_checks)
    assert (
        "ruff check infra core services tools tests independent_oracle pipelines products "
        "packaging/lite"
    ) in runs
    assert (
        "ruff format --check infra core services tools tests independent_oracle pipelines "
        "products packaging/lite"
    ) in runs
    mypy_lines = [line for line in runs.splitlines() if "mypy" in line]
    assert mypy_lines
    assert any(
        "infra core services tools tests independent_oracle products packaging/lite" in line
        and "pipelines" not in line
        for line in mypy_lines
    )
    assert "pytest tests/contracts tests/unit tests/lite tests/atlas tests/release -q" in runs
    if (ROOT / "AGENTS.md").is_file():
        assert "test -f tools/meterproof/validate_overlay.py" in runs
        assert "test -f AGENTS.md" in runs
        assert "test -f ai-agent-workspace-pack/scripts/check_repo_hygiene.py" in runs
        assert "--warn-only-artifacts" in runs
        assert "infra/compose/.env.example" in runs
    else:
        assert "tools/meterproof/validate_overlay.py" not in text
        assert "AGENTS.md" not in text
        assert "ai-agent-workspace-pack" not in text
        assert "--warn-only-artifacts" not in text
    assert "_agent_ops/tools/check_repo_hygiene.py" not in text
    steps = python_checks["steps"]
    adr_steps = [
        step for step in steps if "check_adr_scores.py --root ." in str(step.get("run", ""))
    ]
    assert len(adr_steps) == 1
    assert "if" not in adr_steps[0]

    wheel_smoke = jobs["lite-wheel-smoke"]
    matrix = wheel_smoke["strategy"]["matrix"]["os"]
    assert matrix == ["ubuntu-latest", "windows-latest", "macos-latest"]
    wheel_runs = _workflow_runs(wheel_smoke)
    for expected in (
        (
            'packaging/lite/release_prep.py --out-dir "$RUNNER_TEMP/dist" '
            '--source-commit "$GITHUB_SHA"'
        ),
        "uv build --wheel --no-build-isolation --offline",
        "test ! -e dist",
        "meterproof --version",
        "meterproof --help",
        "meterproof doctor --json",
        "telemetry_default",
        'uvx --offline --python 3.13 --from "$WHEEL_PATH" meterproof --version',
        'playground run --scenario all --output-dir "$RUNNER_TEMP/playground"',
        "cmp -s",
        "meterproof gate",
        "NOT VERIFIED",
    ):
        assert expected in wheel_runs, expected

    action_smoke = jobs["lite-action-smoke"]
    assert action_smoke["runs-on"] == "ubuntu-latest"
    action_steps = action_smoke["steps"]
    gate_uses = [
        step
        for step in action_steps
        if isinstance(step, dict)
        and str(step.get("uses", "")) == "./.github/actions/meterproof-lite-gate"
    ]
    assert len(gate_uses) >= 2
    action_runs = _workflow_runs(action_smoke)
    action_text = yaml.safe_dump(action_smoke, sort_keys=True)
    assert "docs/lite/examples/synthetic/" in action_text
    assert "mp004-timeout-unlinked" in action_text
    assert "outcome" in action_runs and "failure" in action_runs
    assert "NOT VERIFIED" in action_runs
    assert any(
        step.get("continue-on-error") is True for step in action_steps if isinstance(step, dict)
    )

    compose_runs = _workflow_runs(jobs["compose-and-migrations"])
    assert "for profile in db cdc stream full obs schema-registry; do" in compose_runs
    _assert_pinned_uses(doc, "meterproof-ci.yml")


# --- 18.3 README storefront and static showcase ---------------------------------


def test_readme_flagship_storefront_claims_links_and_honest_posture() -> None:
    from tools.meterproof.claims_audit import audit_claims_texts

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert audit_claims_texts(_claims_targets(ROOT)) == []
    checked, errors = _check_relative_links(ROOT, "README.md")
    assert checked > 0
    assert errors == []
    links = _markdown_relative_links(readme)
    for link in links:
        assert not _excluded(link), f"README links to Surface B path {link}"
    above_fold = "\n".join(readme.splitlines()[:35])
    for storefront_marker in (
        "https://dat071104.github.io/Meterproof/",
        "uvx",
        "lite-v0.1.0",
        "100%",
        "15/15",
        "33.3%",
        "5/15",
        "6.7%",
        "1/15",
        "0/10",
        "12/12",
    ):
        assert storefront_marker in above_fold, storefront_marker
    for above_fold_jargon in (
        "DEC-004",
        "HUMAN_CONDITIONAL_GO",
        "U0.2",
        "L1.4",
        "P0–P7",
        "LG0",
        "AG0",
        "Official Plan",
    ):
        assert above_fold_jargon not in above_fold, above_fold_jargon
    assert "<details>" in readme
    assert "Verification Receipts, Governance & Honest Scope Boundaries" in readme
    assert "zero-dependency" in readme
    assert "no external `langgraph` runtime dependency" in readme

    for marker in (
        "local demo",
        "no public deployment",
        "Flink lab on demand",
        "Track 1",
        "Track 2",
        "Track 3",
        "SQL/dbt",
        "Debezium 3.7.1",
        "Kafka 4.3.2",
        "Flink 2.2.1",
        "Java 17",
        "pure-Python oracle",
        "12/12",
        "29/29",
        "Apicurio Registry 3.4.1",
        "T13",
        "streaming_latency_throughput.png",
        "streaming_backpressure_checkpoint.png",
        "meterproof audit",
        "meterproof convert",
        "meterproof gate",
        "meterproof playground",
        "meterproof doctor",
        "SARIF 2.1.0",
        "JUnit",
        "DuckDB",
        "SQLite",
        "CycloneDX 1.5",
        "LITE_LOCAL_EXPORT_ONLY",
        "core_streaming_replay_executed: false",
        "18 canonical metrics",
        "7-node",
        "30/30",
        "NI-1..NI-12",
        TRACE_SHA256,
        "METERPROOF_CORE_ATLAS_LITE.drawio",
        "G0, G2–G7 PASS",
        "G1 HUMAN_CONDITIONAL_GO",
        "AG0–AG5 PASS",
        "atlas-v1.0.0",
        "LG0, LG2, LG3 PASS",
        "DEC-0042",
        "lite-v0.1.0",
        "LG1 HUMAN_CONDITIONAL_GO",
        "L1.4",
        "NOT_RUN",
        "NOT_PUBLISHED",
        "U0.2",
        "NOT_STARTED",
        "U1–U2",
        "UNMEASURED",
    ):
        assert marker in readme, marker
    lowered = readme.lower()
    for forbidden in (
        "published to pypi",
        "we saved $",
    ):
        assert forbidden not in lowered, forbidden


def test_build_showcase_refuses_repo_internal_out_dir() -> None:
    build_showcase = _import_build_showcase()
    internal = ROOT / "showcase-must-not-be-written"
    assert not internal.exists()
    assert build_showcase.main(["--out-dir", str(internal)]) == 2
    assert not internal.exists()
    with pytest.raises(ValueError):
        build_showcase.build_showcase(internal, source_commit="0" * 40)
    assert not internal.exists()


def test_build_showcase_offline_deterministic_complete_and_honest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    build_showcase = _import_build_showcase()
    release_prep = _load_release_prep()
    source_commit = "62f97d4d88aaf0acf3371a12e8f81c65789933ea"
    run_a = tmp_path / "showcase-a"
    run_b = tmp_path / "showcase-b"
    with _offline_sockets(monkeypatch):
        assert build_showcase.main(["--out-dir", str(run_a), "--source-commit", source_commit]) == 0
        assert build_showcase.main(["--out-dir", str(run_b), "--source-commit", source_commit]) == 0

    files_a = sorted(
        path.relative_to(run_a).as_posix() for path in run_a.rglob("*") if path.is_file()
    )
    files_b = sorted(
        path.relative_to(run_b).as_posix() for path in run_b.rglob("*") if path.is_file()
    )
    assert files_a == files_b
    for relative in files_a:
        assert (run_a / relative).read_bytes() == (run_b / relative).read_bytes(), relative

    manifest_bytes = (run_a / "showcase_manifest.json").read_bytes()
    assert manifest_bytes == (run_b / "showcase_manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    assert manifest["origin"] == "SYNTHETIC"
    assert manifest["static_only"] is True
    assert manifest["network_calls_made"] == 0
    assert manifest["trace_sha256"] == TRACE_SHA256
    assert manifest["source_commit"] == source_commit
    recorded = {entry["path"]: entry for entry in manifest["files"]}
    generated = [relative for relative in files_a if relative != "showcase_manifest.json"]
    assert sorted(recorded) == generated
    for relative in generated:
        data = (run_a / relative).read_bytes()
        assert recorded[relative]["sha256"] == hashlib.sha256(data).hexdigest()
        assert recorded[relative]["bytes"] == len(data)

    expected_files = {
        "index.html",
        "lite/01_covered_billed.html",
        "lite/02_timeout_unlinked.html",
        "lite/03_pricing_mismatch.html",
        "lite/04_partial_coverage.html",
        "atlas/overview.html",
        "atlas/investigate_mp004.html",
        "atlas/incident_timeout_draft.html",
        "atlas/capstone_walkthrough.json",
        "assets/streaming_latency_throughput.png",
        "assets/streaming_backpressure_checkpoint.png",
    }
    assert expected_files <= set(files_a)
    for chart in (
        "streaming_latency_throughput.png",
        "streaming_backpressure_checkpoint.png",
    ):
        assert (run_a / "assets" / chart).read_bytes() == (
            ROOT / "docs" / "benchmarks" / "assets" / chart
        ).read_bytes()

    html_files = [relative for relative in files_a if relative.endswith(".html")]
    assert "index.html" in html_files
    for relative in html_files:
        html = (run_a / relative).read_text(encoding="utf-8")
        assert SYNTHETIC_BANNER in html, relative
        assert SHOWCASE_CSP_META in html, relative
        assert "<script" not in html.lower(), relative
        assert not re.search(
            r"(?i)<(?:script|link|img|iframe|object|embed)[^>]+"
            r"(?:src|href)\s*=\s*[\"']https?://",
            html,
        ), relative
        assert "@import" not in html.lower(), relative
        assert "url(http" not in html.lower(), relative
        for name, pattern in release_prep.SECRET_PATTERNS:
            assert pattern.search(html) is None, (relative, name)
        assert "tok-mp004-synthetic-readonly" not in html, relative

    verdicts = {
        "lite/01_covered_billed.html": "VERIFIED_LOCAL_SCOPE",
        "lite/02_timeout_unlinked.html": "UNDETERMINED",
        "lite/03_pricing_mismatch.html": "MISMATCH",
        "lite/04_partial_coverage.html": "INCOMPLETE",
    }
    for relative, verdict in verdicts.items():
        text = (run_a / relative).read_text(encoding="utf-8")
        assert "METERPROOF Lite local audit report" in text, relative
        assert "LITE_LOCAL_EXPORT_ONLY" in text, relative
        assert verdict in text, relative

    overview = (run_a / "atlas" / "overview.html").read_text(encoding="utf-8")
    assert "READ-ONLY" in overview
    assert "rep-mp004-v1" in overview
    assert "0.021000000000" in overview
    investigate = (run_a / "atlas" / "investigate_mp004.html").read_text(encoding="utf-8")
    assert "READ-ONLY" in investigate
    assert "GROUNDED" in investigate
    assert "ai_enabled=false" in investigate
    assert "0.021000000000" in investigate
    draft = (run_a / "atlas" / "incident_timeout_draft.html").read_text(encoding="utf-8")
    assert "READ-ONLY" in draft
    assert "UNPUBLISHED_NON_BILLING_EVIDENCE" in draft
    assert "draft_only=true" in draft
    assert "published_eligible=false" in draft
    assert "UNKNOWN_PROVIDER_OUTCOME" in draft
    for relative in (
        "atlas/overview.html",
        "atlas/investigate_mp004.html",
        "atlas/incident_timeout_draft.html",
    ):
        text = (run_a / relative).read_text(encoding="utf-8")
        assert 'href="/' not in text, relative
        assert "tok-mp004-synthetic-readonly" not in text, relative
        assert "Bearer" not in text and "bearer" not in text, relative

    walkthrough_text = (run_a / "atlas" / "capstone_walkthrough.json").read_text(encoding="utf-8")
    walkthrough = json.loads(walkthrough_text)
    assert walkthrough["step_count"] == 13
    assert len(walkthrough["steps"]) == 13
    assert walkthrough["trace_sha256"] == TRACE_SHA256
    assert walkthrough["origin"] == "SYNTHETIC"
    assert walkthrough["ai_enabled"] is False
    assert walkthrough["usd_cost"] == "0.00"
    assert "tok-mp004-synthetic-readonly" not in walkthrough_text
    for name, pattern in release_prep.SECRET_PATTERNS:
        assert pattern.search(walkthrough_text) is None, name

    index = (run_a / "index.html").read_text(encoding="utf-8")
    assert INDEX_BANNER in index
    for marker in (
        "Core",
        "Lite",
        "Atlas",
        TRACE_SHA256,
        "NOT_RUN",
        "UNMEASURED",
        "NOT_PUBLISHED",
        "DEC-0042",
        "0.1.0",
        "USD 0",
        'src="assets/streaming_latency_throughput.png"',
        'src="assets/streaming_backpressure_checkpoint.png"',
    ):
        assert marker in index, marker
    for href in re.findall(r'href="([^"]+)"', index):
        if href.startswith(("http://", "https://", "#")):
            assert not href.startswith(("http://", "https://"))
            continue
        target = (run_a / href.split("#", 1)[0]).resolve()
        assert target.is_file(), href
        for required_page in (
            "lite/01_covered_billed.html",
            "lite/02_timeout_unlinked.html",
            "lite/03_pricing_mismatch.html",
            "lite/04_partial_coverage.html",
            "atlas/overview.html",
            "atlas/investigate_mp004.html",
            "atlas/incident_timeout_draft.html",
            "atlas/capstone_walkthrough.json",
        ):
            assert f'href="{required_page}"' in index, required_page

    assert release_prep.scan_sample_trees_for_secrets([run_a]) == []


def test_pages_showcase_workflow_manual_only_builds_and_pins_actions() -> None:
    text, doc = _workflow_doc("pages-showcase.yml")
    assert _trigger_names(doc) == {"workflow_dispatch"}
    assert doc["permissions"] == {"contents": "read"}
    runs = _workflow_runs(doc)
    assert (
        'tools/release/build_showcase.py --out-dir "$RUNNER_TEMP/showcase" '
        '--source-commit "$GITHUB_SHA"'
    ) in runs
    assert "showcase_manifest.json" in runs
    assert "workflow_dispatch" in text
    assert "actions/configure-pages@" in text
    assert "actions/upload-pages-artifact@" in text
    assert "actions/deploy-pages@" in text
    deploy_job = doc["jobs"]["deploy-showcase"]
    assert deploy_job["permissions"] == {"pages": "write", "id-token": "write"}
    _assert_pinned_uses(doc, "pages-showcase.yml")


# --- 18.4 Surface A materializer, link/workflow auditor, import boundary --------


def test_prepare_surface_a_materializes_clean_tree_audits_and_rebuilds_wheel(
    tmp_path: Path,
) -> None:
    from tools.meterproof.claims_audit import audit_claims_texts

    prepare_surface_a = _import_prepare_surface_a()
    release_prep = _load_release_prep()

    git_check = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    is_git_worktree = git_check.returncode == 0 and git_check.stdout.strip() == "true"

    if not is_git_worktree:
        # B3b: a materialized clean Surface A tree has no .git metadata, so audit
        # the tree directly instead of invoking git-based materialization.
        materialized_tree = sorted(
            path.relative_to(ROOT).as_posix() for path in ROOT.rglob("*") if path.is_file()
        )
        assert materialized_tree
        assert not any(_excluded(path) for path in materialized_tree)
        for required in (
            "README.md",
            "packaging/lite/backend.py",
            "products/lite/cli.py",
            "docs/lite/QUICKSTART.md",
            "tools/release/prepare_surface_a.py",
            "tools/release/build_showcase.py",
            "tests/release/test_wave18_online_release.py",
        ):
            assert (ROOT / required).is_file(), required
        for link_target in (
            "README.md",
            "SECURITY.md",
            "CHANGELOG.md",
            "CONTRIBUTING.md",
            "docs/lite/QUICKSTART.md",
        ):
            _, errors = _check_relative_links(ROOT, link_target)
            assert errors == [], link_target
        assert audit_claims_texts(_claims_targets(ROOT)) == []
        for workflow in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
            doc = yaml.safe_load(workflow.read_text(encoding="utf-8"))
            assert isinstance(doc, dict), workflow.name
            assert "permissions" in doc and doc["permissions"] is not None, workflow.name
            _assert_pinned_uses(doc, workflow.name)
        wheel_sha, sdist_sha = prepare_surface_a._build_and_verify_lite(ROOT, "0" * 40)
        assert re.fullmatch(r"[0-9a-f]{64}", wheel_sha)
        assert re.fullmatch(r"[0-9a-f]{64}", sdist_sha)
        return

    internal = ROOT / "surface-a-must-not-exist"
    assert not internal.exists()
    assert prepare_surface_a.main(["--out-dir", str(internal)]) == 2
    assert not internal.exists()

    out = tmp_path / "surface-a"
    assert prepare_surface_a.main(["--out-dir", str(out)]) == 0
    manifest_path = out / "surface_a_manifest.json"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    listed = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=str(ROOT),
        capture_output=True,
        check=True,
    )
    tracked = [item for item in listed.stdout.decode("utf-8").split("\0") if item]
    expected_included = sorted(path for path in tracked if not _excluded(path))
    expected_excluded = [path for path in tracked if _excluded(path)]
    materialized = sorted(
        path.relative_to(out).as_posix()
        for path in out.rglob("*")
        if path.is_file() and path != manifest_path
    )
    assert materialized == expected_included
    assert not any(_excluded(path) for path in materialized)
    if (ROOT / "AGENTS.md").is_file():
        assert expected_excluded
    else:
        assert expected_excluded == []
    for absent in (
        "AGENTS.md",
        "CLAUDE.md",
        "GEMINI.md",
        "ai-agent-workspace-pack",
        ".agents",
        ".claude",
        ".codex",
        "docs/ops/prompts",
        ".github/workflows/meterproof-overlay-contracts.yml",
        "docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md",
        "docs/ops/CODEX_START_PROMPT.md",
        "docs/ops/PAUSE_RESUME.md",
        "docs/AGENTS_METERPROOF_SECTION.md",
        "tools/meterproof/validate_overlay.py",
        "tests/unit/test_repo_hygiene_placeholder.py",
    ):
        assert not (out / absent).exists(), absent
    assert (out / "README.md").is_file()
    assert (out / "packaging/lite/backend.py").is_file()
    assert (out / "products/lite/cli.py").is_file()
    assert (out / "docs/lite/QUICKSTART.md").is_file()

    for link_target in (
        "README.md",
        "SECURITY.md",
        "CHANGELOG.md",
        "CONTRIBUTING.md",
        "docs/lite/QUICKSTART.md",
    ):
        _, errors = _check_relative_links(out, link_target)
        assert errors == [], link_target
    assert audit_claims_texts(_claims_targets(out)) == []

    for workflow in sorted((out / ".github" / "workflows").glob("*.yml")):
        doc = yaml.safe_load(workflow.read_text(encoding="utf-8"))
        assert isinstance(doc, dict), workflow.name
        assert "permissions" in doc and doc["permissions"] is not None, workflow.name
        _assert_pinned_uses(doc, workflow.name)

    assert manifest["file_count"] == len(expected_included)
    assert manifest["excluded_count"] == len(expected_excluded)
    assert manifest["link_check_count"] > 0
    assert manifest["claims_audit_passed"] is True
    assert manifest["workflows_pinned"] is True
    assert manifest["workflow_count"] >= 1
    assert re.fullmatch(r"[0-9a-f]{64}", manifest["manifest_sha256"])
    payload = {key: value for key, value in manifest.items() if key != "manifest_sha256"}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    assert manifest["manifest_sha256"] == hashlib.sha256(canonical).hexdigest()

    canonical_dir = tmp_path / "canonical-wheel"
    canonical_dir.mkdir()
    repo_backend = _load_backend()
    repo_wheel_name = str(repo_backend.build_wheel(str(canonical_dir)))
    repo_wheel = (canonical_dir / repo_wheel_name).read_bytes()
    surface_backend = _load_module_from_path(
        "wave18_surface_backend", out / "packaging" / "lite" / "backend.py"
    )
    surface_dir = tmp_path / "surface-wheel"
    surface_dir.mkdir()
    surface_wheel_name = str(surface_backend.build_wheel(str(surface_dir)))
    surface_wheel = (surface_dir / surface_wheel_name).read_bytes()
    assert surface_wheel_name == repo_wheel_name
    assert surface_wheel == repo_wheel
    assert release_prep.verify_wheel_archive(surface_dir / surface_wheel_name)["record_verified"]
    assert manifest["lite_wheel_sha256"] == hashlib.sha256(surface_wheel).hexdigest()

    surface_sdist_dir = tmp_path / "surface-sdist"
    surface_sdist_dir.mkdir()
    surface_sdist_name = str(surface_backend.build_sdist(str(surface_sdist_dir)))
    surface_sdist = (surface_sdist_dir / surface_sdist_name).read_bytes()
    assert manifest["lite_sdist_sha256"] == hashlib.sha256(surface_sdist).hexdigest()
    assert manifest["lite_release_verified"] is True

    manifest_before = manifest_path.read_bytes()
    assert prepare_surface_a.main(["--out-dir", str(out), "--verify-only"]) == 0
    assert manifest_path.read_bytes() == manifest_before

    if (ROOT / "AGENTS.md").is_file():
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        collect = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "pytest",
                "-p",
                "no:cacheprovider",
                "--collect-only",
                "-q",
                "tests/contracts",
                "tests/unit",
                "tests/lite",
                "tests/atlas",
                "tests/release",
            ],
            cwd=str(out),
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        assert collect.returncode == 0, collect.stdout + collect.stderr
        surface_release = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "pytest",
                "-p",
                "no:cacheprovider",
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
        assert surface_release.returncode == 0, surface_release.stdout + surface_release.stderr

    (out / "README.md").write_text(
        (out / "README.md").read_text(encoding="utf-8") + "\n[broken](missing-file.md)\n",
        encoding="utf-8",
    )
    assert prepare_surface_a.main(["--out-dir", str(out), "--verify-only"]) == 2


def test_tools_meterproof_has_zero_products_imports_and_release_package_exists() -> None:
    scanned = 0
    for path in sorted((ROOT / "tools" / "meterproof").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            for module in modules:
                assert not (module == "products" or module.startswith("products.")), (
                    f"{path.relative_to(ROOT)} imports {module}"
                )
        scanned += 1
    assert scanned > 0
    release_dir = ROOT / "tools" / "release"
    assert (release_dir / "__init__.py").is_file()
    assert (release_dir / "build_showcase.py").is_file()
    assert (release_dir / "prepare_surface_a.py").is_file()


# --- WAVE-18A FIX1 failing-first regression tests (B1-B3, M1-M3, m1) ----------


def test_wave18_fix1_b1_m4_m2_ci_workflow_uvx_shell_and_tarfile() -> None:
    text, doc = _workflow_doc("meterproof-ci.yml")
    jobs = doc["jobs"]
    wheel_runs = _workflow_runs(jobs["lite-wheel-smoke"])
    assert 'uvx --offline --no-cache --from "$WHEEL_PATH" meterproof --version' not in wheel_runs
    assert 'uvx --offline --python 3.13 --from "$WHEEL_PATH" meterproof --version' in wheel_runs
    smoke_steps = jobs["lite-wheel-smoke"]["steps"]
    smoke_runs = "\n".join(str(step.get("run", "")) for step in smoke_steps)
    assert "set -euo pipefail" in smoke_runs
    assert "set -u\n" not in smoke_runs
    assert 'test "$?" -eq 0' not in smoke_runs
    assert "extractall(sys.argv[2], filter='data')" in wheel_runs
    if (ROOT / "AGENTS.md").is_file():
        assert "tools/release/hygiene_filter.py" in text
    else:
        assert "tools/release/hygiene_filter.py" not in text


def test_wave18_fix1_b2_hygiene_filter_parser_rules() -> None:
    from tools.release import hygiene_filter

    passes, unexpected = hygiene_filter.evaluate_hygiene_output(
        "Root: /repo\nTracked files checked: 1\nPASS: No forbidden tracked files found.\n", 0
    )
    assert passes is True
    assert unexpected == []

    real_output = (
        "Root: /repo\nTracked files checked: 1\n"
        "FAIL: Forbidden tracked files found:\n"
        "- infra/compose/.env.example matches .env.*\n"
        "Filesystem artifact scan findings: 1\n"
        "WARN: Generated/private filesystem artifacts found:\n"
        "- infra/compose/.env.example matches file pattern .env.*\n"
    )
    passes, unexpected = hygiene_filter.evaluate_hygiene_output(real_output, 1)
    assert passes is True
    assert unexpected == []

    baseline_plus_extra = (
        "Root: /repo\nTracked files checked: 1\n"
        "FAIL: Forbidden tracked files found:\n"
        "- infra/compose/.env.example matches .env.*\n"
        "- secrets.env matches .env.*\n"
        "Filesystem artifact scan findings: 1\n"
        "WARN: Generated/private filesystem artifacts found:\n"
        "- infra/compose/.env.example matches file pattern .env.*\n"
    )
    passes, unexpected = hygiene_filter.evaluate_hygiene_output(baseline_plus_extra, 1)
    assert passes is False
    assert any("secrets.env" in item for item in unexpected)

    other_section = (
        "Root: /repo\nTracked files checked: 1\n"
        "FAIL: Forbidden cache directories found:\n"
        "- .cache/ matches directory pattern\n"
    )
    passes, unexpected = hygiene_filter.evaluate_hygiene_output(other_section, 1)
    assert passes is False
    assert any("Forbidden cache directories found" in item for item in unexpected)

    two_fail_sections = (
        "Root: /repo\nTracked files checked: 1\n"
        "FAIL: Forbidden tracked files found:\n"
        "- infra/compose/.env.example matches .env.*\n"
        "FAIL: Forbidden tracked files found:\n"
        "- infra/compose/.env.example matches .env.*\n"
    )
    passes, unexpected = hygiene_filter.evaluate_hygiene_output(two_fail_sections, 1)
    assert passes is False
    assert "multiple FAIL sections present" in unexpected

    passes, unexpected = hygiene_filter.evaluate_hygiene_output(
        "Root: /repo\nTracked files checked: 1\nPASS: No forbidden tracked files found.\n", 1
    )
    assert passes is False
    assert unexpected == ["hygiene exit 1 without a recognized FAIL section"]


def test_wave18_fix2_b2_surface_b_live_hygiene_filter_integration(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    hygiene_script = ROOT / "ai-agent-workspace-pack" / "scripts" / "check_repo_hygiene.py"
    if not hygiene_script.is_file():
        pytest.skip("Surface B check_repo_hygiene.py is not present in this checkout")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    completed = subprocess.run(
        [
            sys.executable,
            "-B",
            str(hygiene_script),
            "--root",
            str(ROOT),
            "--warn-only-artifacts",
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    from tools.release import hygiene_filter

    passes, unexpected = hygiene_filter.evaluate_hygiene_output(
        completed.stdout, completed.returncode
    )
    assert passes is True, completed.stdout
    assert unexpected == []

    output_file = tmp_path / "hygiene.txt"
    output_file.write_text(completed.stdout, encoding="utf-8")
    assert hygiene_filter.main([str(output_file), str(completed.returncode)]) == 0
    captured = capsys.readouterr()
    assert "Repository hygiene failed with unexpected findings:" not in captured.out
    if completed.returncode == 0:
        assert "Repository hygiene passed with no findings." in captured.out
    else:
        assert (
            "Known baseline only: pre-existing frozen tracked infra/compose/.env.example"
            in captured.out
        )


def test_wave18_fix2_n1_hygiene_filter_main_messages(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.release import hygiene_filter

    clean_file = tmp_path / "hygiene-clean.txt"
    clean_file.write_text(
        "Root: /repo\nTracked files checked: 1\nPASS: No forbidden tracked files found.\n",
        encoding="utf-8",
    )
    assert hygiene_filter.main([str(clean_file), "0"]) == 0
    assert capsys.readouterr().out.strip() == "Repository hygiene passed with no findings."

    baseline_file = tmp_path / "hygiene-baseline.txt"
    baseline_file.write_text(
        "Root: /repo\nTracked files checked: 1\n"
        "FAIL: Forbidden tracked files found:\n"
        "- infra/compose/.env.example matches .env.*\n",
        encoding="utf-8",
    )
    assert hygiene_filter.main([str(baseline_file), "1"]) == 0
    assert (
        capsys.readouterr().out.strip()
        == "Known baseline only: pre-existing frozen tracked infra/compose/.env.example"
    )


def test_wave18_fix1_b3a_m1_surface_a_excludes_leaked_docs_and_guards_hygiene_test() -> None:
    prepare_surface_a = _import_prepare_surface_a()
    required_exclusions = {
        "docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md",
        "docs/ops/CODEX_START_PROMPT.md",
        "docs/ops/PAUSE_RESUME.md",
        "docs/ops/PROJECT_STATUS.md",
        "docs/ops/DEV_BOOTSTRAP.md",
        "docs/ops/REPO_OWNERSHIP_MAP.md",
        "docs/METERPROOF_START_HERE.md",
        "docs/AGENTS_METERPROOF_SECTION.md",
        "tools/meterproof/validate_overlay.py",
        "tests/unit/test_repo_hygiene_placeholder.py",
    }
    assert required_exclusions <= set(prepare_surface_a.EXCLUDED_EXACT)
    for relative in required_exclusions:
        assert prepare_surface_a._is_excluded(relative), relative
    assert "docs/ops/reviews/" in prepare_surface_a.EXCLUDED_PREFIXES
    assert prepare_surface_a._is_excluded("docs/ops/reviews/WAVE-18A_FIX2_REVIEW.md")

    placeholder_path = ROOT / "tests" / "unit" / "test_repo_hygiene_placeholder.py"
    if placeholder_path.is_file():
        placeholder = placeholder_path.read_text(encoding="utf-8")
        assert "pytest.skip" in placeholder
        assert "allow_module_level=True" in placeholder
    contributing = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    if (ROOT / "AGENTS.md").is_file():
        assert "Surface B internal checkouts only" in contributing
    else:
        assert "Surface B internal checkouts only" not in contributing
        assert "ai-agent-workspace-pack" not in contributing


def test_wave18_fix1_m2_m3_publish_lite_dynamic_version_paths_and_retry() -> None:
    text, doc = _workflow_doc("publish-lite.yml")
    assert doc.get("concurrency") == {
        "group": "publish-lite-${{ github.ref }}",
        "cancel-in-progress": False,
    }
    runs = _workflow_runs(doc)
    assert "UV_CACHE_DIR=$RUNNER_TEMP/uv-cache" in runs
    assert "UV_PROJECT_ENVIRONMENT=$RUNNER_TEMP/meterproof-venv" in runs
    assert "$RUNNER_TEMP/dist/release_prep_manifest.json" in runs
    for variable in ("PKG_VERSION", "WHEEL_FILE", "SDIST_FILE", "SDIST_DIR"):
        assert variable in runs, variable
    assert "lite-v${PKG_VERSION}" in runs
    assert "github.event.release.tag_name" in text
    assert "filter='data'" in runs
    assert "0.1.0.dev0" not in text
    assert "--index-url" not in text
    assert "--extra-index-url" not in text
    assert '--default-index "https://pypi.org/simple/"' in runs
    assert '--default-index "https://test.pypi.org/simple/"' in runs
    assert '--index "https://pypi.org/simple/"' in runs
    assert "max_attempts=6" in runs
    assert "sleep 10" in runs
    assert "while" in runs


def test_wave18_fix1_m3_m5_showcase_source_commit_validation_and_escaping(
    tmp_path: Path,
) -> None:
    build_showcase = _import_build_showcase()
    rejected = tmp_path / "showcase-xss"
    assert (
        build_showcase.main(
            ["--out-dir", str(rejected), "--source-commit", "<script>alert(1)</script>"]
        )
        == 2
    )
    assert not rejected.exists()

    existing_empty = tmp_path / "showcase-xss-existing"
    existing_empty.mkdir()
    assert (
        build_showcase.main(
            ["--out-dir", str(existing_empty), "--source-commit", "<script>alert(1)</script>"]
        )
        == 2
    )
    assert list(existing_empty.iterdir()) == []

    rendered = build_showcase._index_html(
        trace_sha256=TRACE_SHA256, source_commit="<script>alert(1)</script>"
    )
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered
    assert "<script" not in rendered.lower()

    rewritten = build_showcase._rewrite_atlas_html(
        '<!DOCTYPE html><html><head><meta http-equiv="Content-Security-Policy" content="x">'
        '</head><body><a href="/atlas/ui/reports/rep-mp004-v1">Report</a>'
        '<a href="/atlas/ui/incidents/inc-mp004-timeout">Incident</a>'
        '<a href="/atlas/ui/investigate">Investigate</a></body></html>'
    )
    assert 'href="/' not in rewritten
    assert 'title="Static read-only snapshot"' in rewritten
    assert "Static read-only snapshot" in rewritten
