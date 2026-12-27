"""L3.1 release hygiene, reproducible sdist/wheel and SBOM verification tests."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tarfile
import zipfile
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load_lite_module(name: str, filename: str) -> ModuleType:
    path = ROOT / "packaging" / "lite" / filename
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


backend: Any = _load_lite_module("lite_packaging_backend_test", "backend.py")
release_prep: Any = _load_lite_module("lite_release_prep_test", "release_prep.py")

WHEEL_NAME = "meterproof_lite-0.1.0-py3-none-any.whl"
SDIST_NAME = "meterproof_lite-0.1.0.tar.gz"
SDIST_PREFIX = "meterproof_lite-0.1.0"
DIST_INFO = "meterproof_lite-0.1.0.dist-info"
RECORD_NAME = f"{DIST_INFO}/RECORD"


def _record_hash(data: bytes) -> str:
    digest = hashlib.sha256(data).digest()
    return "sha256=" + base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _read_zip(path: Path) -> list[tuple[str, bytes]]:
    with zipfile.ZipFile(path) as archive:
        return [(info.filename, archive.read(info.filename)) for info in archive.infolist()]


def _write_zip(path: Path, items: list[tuple[str, bytes]]) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in items:
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)


def _write_with_valid_record(target: Path, items: list[tuple[str, bytes]]) -> None:
    record_lines = [f"{name},{_record_hash(data)},{len(data)}" for name, data in sorted(items)]
    record_lines.append(f"{RECORD_NAME},,")
    payload = sorted(items) + [(RECORD_NAME, ("\n".join(record_lines) + "\n").encode("utf-8"))]
    _write_zip(target, payload)


def _rewrite_with_valid_record(
    source: Path, target: Path, mutate: Callable[[str, bytes], bytes]
) -> None:
    items = [(name, data) for name, data in _read_zip(source) if name != RECORD_NAME]
    mutated = [(name, mutate(name, data)) for name, data in items]
    _write_with_valid_record(target, mutated)


def _load_backend_from(path: Path, module_name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_root_governance_documents_exist_with_required_honest_markers() -> None:
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "Apache License" in license_text
    assert "Version 2.0" in license_text

    security = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
    for marker in (
        "GitHub Security Advisory",
        "zero-custody",
        "provider API keys",
        "customer invoices",
        "raw production prompts",
        "PII",
        "docs/lite/L0_3_PACKAGING_AND_SECURITY.md",
        "zero network calls",
        "zero default telemetry",
        "local-file-only",
        "HTML escaping",
        "Content-Security-Policy",
        "atomic",
        "no-clobber",
        "| `Core` | `v2.0.0`",
        "| `Lite` | `0.1.0` |",
        "not yet published to PyPI",
        "| `Atlas` | `v1.0.0` |",
        "atlas-v1.0.0",
    ):
        assert marker in security, marker

    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    for marker in (
        "Keep a Changelog",
        "Semantic Versioning",
        "SemVer",
        "[Unreleased]",
        "[2.0.0] - 2026-12-27",
        "[1.0.0] - 2026-12-24",
        "efd6a4c",
        "Lite `0.1.0`",
        "not published",
        "PyPI",
    ):
        assert marker in changelog, marker

    contributing = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    is_surface_b = (ROOT / "docs" / "ops" / "PROJECT_STATUS.md").is_file()
    markers = [
        "Python 3.13",
        "uv",
        "pytest",
        "ruff",
        "mypy",
        "check_adr_scores.py",
        "package boundary",
        "products/lite",
        "products/atlas",
        "no new dependencies",
        "ADR",
        "secret",
        "PII",
        "Apache-2.0",
        "LICENSE",
    ]
    if is_surface_b:
        markers.extend(("validate_overlay.py", "check_repo_hygiene.py"))
    for marker in markers:
        assert marker in contributing, marker


def test_l3_1_doc_documents_build_verification_and_unpublished_gate_status() -> None:
    doc = (ROOT / "docs" / "lite" / "L3_1_RELEASE_HYGIENE_AND_REPRODUCIBLE_BUILD.md").read_text(
        encoding="utf-8"
    )
    for marker in (
        "release_prep.py",
        WHEEL_NAME,
        SDIST_NAME,
        "CycloneDX 1.5",
        "lite_sbom.cdx.json",
        "SHA256SUMS.txt",
        "release_prep_manifest.json",
        "SHA-256",
        "duckdb==2.0.1",
        "jsonschema==4.23.0",
        "rfc3339-validator==0.1.4",
        "tzdata==2026.6",
        "attrs==26.1.0",
        "jsonschema-specifications==2025.9.1",
        "referencing==0.37.0",
        "rpds-py==2026.9.1",
        "six==1.17.0",
        "runtime_direct_and_transitive_py313_from_uv_lock",
        "hashes",
        "gitleaks",
        "UTF-16",
        "NOT_PUBLISHED",
        "NOT_RUN",
        "PyPI",
        "uvx",
        "outside the repository",
    ):
        assert marker in doc, marker


def test_backend_reproducible_wheel_and_deterministic_sdist(tmp_path: Path) -> None:
    wheel_a = tmp_path / "wheel-a"
    wheel_b = tmp_path / "wheel-b"
    wheel_a.mkdir()
    wheel_b.mkdir()
    first = backend.build_wheel(str(wheel_a))
    second = backend.build_wheel(str(wheel_b))
    assert first == WHEEL_NAME
    assert second == WHEEL_NAME
    assert (wheel_a / first).read_bytes() == (wheel_b / second).read_bytes()

    assert backend.get_requires_for_build_sdist() == []
    assert backend.get_requires_for_build_sdist({}) == []
    sdist_a = tmp_path / "sdist-a"
    sdist_b = tmp_path / "sdist-b"
    sdist_a.mkdir()
    sdist_b.mkdir()
    sdist_first = backend.build_sdist(str(sdist_a))
    sdist_second = backend.build_sdist(str(sdist_b))
    assert sdist_first == SDIST_NAME
    assert sdist_second == SDIST_NAME
    sdist_bytes = (sdist_a / sdist_first).read_bytes()
    assert sdist_bytes == (sdist_b / sdist_second).read_bytes()

    with tarfile.open(sdist_a / sdist_first, "r:gz") as archive:
        members = archive.getmembers()
        names = [member.name for member in members]
        assert names == sorted(names)
        assert all(name.startswith(f"{SDIST_PREFIX}/") for name in names)
        assert {name.split("/", 1)[0] for name in names} == {SDIST_PREFIX}
        required = {
            f"{SDIST_PREFIX}/{name}"
            for name in (
                "PKG-INFO",
                "pyproject.toml",
                "backend.py",
                "LICENSE",
                "SECURITY.md",
                "CHANGELOG.md",
                "products/lite/cli.py",
                "contracts/jsonschema/lite_audit_report.v1.schema.json",
            )
        }
        assert required.issubset(set(names))
        expected_modules = {
            f"{SDIST_PREFIX}/products/lite/{path.name}"
            for path in (ROOT / "products" / "lite").glob("*.py")
        }
        assert expected_modules.issubset(set(names))
        for member in members:
            assert member.isfile()
            assert member.mtime == 315532800
            assert member.uid == 0
            assert member.gid == 0
            assert member.uname == ""
            assert member.gname == ""
            assert member.mode == 0o644
        schema_member = archive.extractfile(
            f"{SDIST_PREFIX}/contracts/jsonschema/lite_audit_report.v1.schema.json"
        )
        assert schema_member is not None
        assert (
            schema_member.read()
            == (ROOT / "contracts" / "jsonschema" / "lite_audit_report.v1.schema.json").read_bytes()
        )
        pkg_info = archive.extractfile(f"{SDIST_PREFIX}/PKG-INFO")
        assert pkg_info is not None
        metadata = pkg_info.read().decode("utf-8")
        assert "Name: meterproof-lite" in metadata
        assert "Version: 0.1.0" in metadata
        assert "License-Expression: Apache-2.0" in metadata
        assert "License-File: LICENSE" in metadata
        assert "\nLicense:" not in "\n" + metadata


def test_prepare_metadata_for_build_wheel_writes_licenses_license(tmp_path: Path) -> None:
    metadata_dir = tmp_path / "metadata"
    metadata_dir.mkdir()
    dist_info = backend.prepare_metadata_for_build_wheel(str(metadata_dir))
    assert dist_info == DIST_INFO
    license_path = metadata_dir / DIST_INFO / "licenses" / "LICENSE"
    assert license_path.is_file()
    assert license_path.read_bytes() == (ROOT / "LICENSE").read_bytes()
    assert (metadata_dir / DIST_INFO / "WHEEL").read_text(encoding="utf-8") == backend._wheel()
    assert (metadata_dir / DIST_INFO / "METADATA").read_text(encoding="utf-8") == (
        backend._metadata()
    )


def test_sdist_single_top_level_builds_identical_wheel_direct_and_uv(tmp_path: Path) -> None:
    canonical_dir = tmp_path / "canonical"
    canonical_dir.mkdir()
    canonical_name = backend.build_wheel(str(canonical_dir))
    canonical_bytes = (canonical_dir / canonical_name).read_bytes()

    sdist_dir = tmp_path / "sdist"
    sdist_dir.mkdir()
    sdist_name = backend.build_sdist(str(sdist_dir))
    sdist_path = sdist_dir / sdist_name

    result = release_prep.verify_sdist_archive(sdist_path, expected_wheel_bytes=canonical_bytes)
    assert result["sdist_verified"] is True
    assert result["top_level"] == SDIST_PREFIX

    extract_dir = tmp_path / "extract"
    extract_dir.mkdir()
    with tarfile.open(sdist_path, "r:gz") as archive:
        names = [member.name for member in archive.getmembers()]
        assert all(name.startswith(f"{SDIST_PREFIX}/") for name in names)
        assert {name.split("/", 1)[0] for name in names} == {SDIST_PREFIX}
        archive.extractall(extract_dir, filter="data")
    extracted_root = extract_dir / SDIST_PREFIX
    assert extracted_root.is_dir()

    direct_out = tmp_path / "direct-wheel"
    direct_out.mkdir()
    extracted_backend = _load_backend_from(
        extracted_root / "backend.py", "lite_extracted_backend_direct"
    )
    direct_name = extracted_backend.build_wheel(str(direct_out))
    assert direct_name == WHEEL_NAME
    assert (direct_out / direct_name).read_bytes() == canonical_bytes

    uv_path = shutil.which("uv")
    assert uv_path is not None, "uv CLI is required for extracted-sdist build verification"
    uv_out = tmp_path / "uv-wheel"
    uv_out.mkdir()
    env = os.environ.copy()
    env["UV_CACHE_DIR"] = str(tmp_path / "uv-cache")
    env["UV_NO_PROGRESS"] = "1"
    completed = subprocess.run(
        [
            uv_path,
            "build",
            "--wheel",
            "--no-build-isolation",
            "--offline",
            "--out-dir",
            str(uv_out),
            str(extracted_root),
        ],
        cwd=str(tmp_path),
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    uv_wheels = list(uv_out.glob("*.whl"))
    assert len(uv_wheels) == 1
    assert uv_wheels[0].name == WHEEL_NAME
    assert uv_wheels[0].read_bytes() == canonical_bytes


def test_sdist_extracted_build_never_reads_decoy_grandparent(tmp_path: Path) -> None:
    canonical_dir = tmp_path / "canonical"
    canonical_dir.mkdir()
    canonical_name = backend.build_wheel(str(canonical_dir))
    canonical_bytes = (canonical_dir / canonical_name).read_bytes()

    sdist_dir = tmp_path / "sdist"
    sdist_dir.mkdir()
    sdist_path = sdist_dir / backend.build_sdist(str(sdist_dir))

    decoy_repo = tmp_path / "decoy_repo"
    decoy_lite = decoy_repo / "products" / "lite"
    decoy_lite.mkdir(parents=True)
    (decoy_lite / "__init__.py").write_text("DECOY = True\n", encoding="utf-8")
    decoy_schema = decoy_repo / "contracts" / "jsonschema"
    decoy_schema.mkdir(parents=True)
    (decoy_schema / "lite_audit_report.v1.schema.json").write_text(
        '{"decoy": true}\n', encoding="utf-8"
    )
    (decoy_repo / "LICENSE").write_text("DECOY LICENSE\n", encoding="utf-8")

    extracted_dir = decoy_repo / "sub" / "extracted"
    extracted_dir.mkdir(parents=True)
    with tarfile.open(sdist_path, "r:gz") as archive:
        archive.extractall(extracted_dir, filter="data")
    sdist_root = extracted_dir / SDIST_PREFIX
    if not sdist_root.is_dir():
        sdist_root = extracted_dir

    decoy_out = tmp_path / "decoy-wheel"
    decoy_out.mkdir()
    extracted_backend = _load_backend_from(
        sdist_root / "backend.py", "lite_extracted_decoy_backend"
    )
    built_name = extracted_backend.build_wheel(str(decoy_out))
    built_path = decoy_out / built_name
    assert built_path.read_bytes() == canonical_bytes
    with zipfile.ZipFile(built_path) as archive:
        assert b"DECOY = True" not in archive.read("meterproof_lite/__init__.py")
        assert b'"decoy"' not in archive.read("meterproof_lite/lite_audit_report.v1.schema.json")
        assert b"DECOY LICENSE" not in archive.read(f"{DIST_INFO}/licenses/LICENSE")

    shutil.rmtree(sdist_root / "products" / "lite")
    broken_backend = _load_backend_from(
        sdist_root / "backend.py", "lite_extracted_decoy_broken_backend"
    )
    with pytest.raises(RuntimeError, match="Lite source or schema source is missing in build root"):
        broken_backend.build_wheel(str(tmp_path / "decoy-must-fail"))


def test_verify_wheel_archive_passes_and_rejects_tampering(tmp_path: Path) -> None:
    wheel_dir = tmp_path / "wheel"
    wheel_dir.mkdir()
    filename = backend.build_wheel(str(wheel_dir))
    wheel = wheel_dir / filename
    result = release_prep.verify_wheel_archive(wheel)
    assert result["record_verified"] is True
    assert result["dependencies"] == list(backend.DEPENDENCIES)

    tampered = tmp_path / "tampered.whl"
    items = _read_zip(wheel)
    changed = [
        (name, (b"#" + data[1:]) if name == "meterproof_lite/cli.py" else data)
        for name, data in items
    ]
    _write_zip(tampered, changed)
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(tampered)

    extra = tmp_path / "extra.whl"
    _write_zip(extra, items + [("meterproof_lite/extra.py", b"x = 1\n")])
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(extra)

    missing = tmp_path / "missing.whl"
    _write_zip(missing, [(name, data) for name, data in items if name != "meterproof_lite/cli.py"])
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(missing)

    unpinned = tmp_path / "unpinned.whl"

    def _unpin(name: str, data: bytes) -> bytes:
        if name == f"{DIST_INFO}/METADATA":
            return data.replace(b"Requires-Dist: duckdb==2.0.1", b"Requires-Dist: duckdb>=2.0.1")
        return data

    _rewrite_with_valid_record(wheel, unpinned, _unpin)
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(unpinned)

    bad_schema = tmp_path / "bad-schema.whl"

    def _bad_schema(name: str, data: bytes) -> bytes:
        if name == "meterproof_lite/lite_audit_report.v1.schema.json":
            return data + b" "
        return data

    _rewrite_with_valid_record(wheel, bad_schema, _bad_schema)
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(bad_schema)

    bad_license = tmp_path / "bad-license.whl"

    def _bad_license(name: str, data: bytes) -> bytes:
        if name == f"{DIST_INFO}/licenses/LICENSE":
            return data + b" "
        return data

    _rewrite_with_valid_record(wheel, bad_license, _bad_license)
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(bad_license)


def test_verify_wheel_archive_rejects_six_attack_classes_with_valid_record(
    tmp_path: Path,
) -> None:
    wheel_dir = tmp_path / "wheel"
    wheel_dir.mkdir()
    wheel = wheel_dir / backend.build_wheel(str(wheel_dir))
    base_items = [(name, data) for name, data in _read_zip(wheel) if name != RECORD_NAME]

    traversal = tmp_path / "traversal.whl"
    _write_with_valid_record(traversal, base_items + [("../evil.py", b"EVIL = True\n")])
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(traversal)

    duplicate_case = tmp_path / "duplicate-case.whl"
    _write_with_valid_record(
        duplicate_case, base_items + [("meterproof_lite/CLI.py", b"EVIL = True\n")]
    )
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(duplicate_case)

    tampered_wheel_tag = tmp_path / "tampered-wheel-tag.whl"
    _rewrite_with_valid_record(
        wheel,
        tampered_wheel_tag,
        lambda name, data: (
            data.replace(b"Tag: py3-none-any", b"Tag: win_amd64")
            if name == f"{DIST_INFO}/WHEEL"
            else data
        ),
    )
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(tampered_wheel_tag)

    tampered_entry_points = tmp_path / "tampered-entry-points.whl"
    _rewrite_with_valid_record(
        wheel,
        tampered_entry_points,
        lambda name, data: (
            b"[console_scripts]\nevil = os:system\n"
            if name == f"{DIST_INFO}/entry_points.txt"
            else data
        ),
    )
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(tampered_entry_points)

    wrong_name = tmp_path / "wrong-name.whl"
    _rewrite_with_valid_record(
        wheel,
        wrong_name,
        lambda name, data: (
            data.replace(b"Name: meterproof-lite", b"Name: evil-pkg")
            if name == f"{DIST_INFO}/METADATA"
            else data
        ),
    )
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(wrong_name)

    wrong_version = tmp_path / "wrong-version.whl"
    _rewrite_with_valid_record(
        wheel,
        wrong_version,
        lambda name, data: (
            data.replace(b"Version: 0.1.0", b"Version: 9.9.9")
            if name == f"{DIST_INFO}/METADATA"
            else data
        ),
    )
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(wrong_version)


def test_verify_wheel_archive_rejects_legacy_license_header_and_bad_project_urls(
    tmp_path: Path,
) -> None:
    wheel_dir = tmp_path / "wheel"
    wheel_dir.mkdir()
    wheel = wheel_dir / backend.build_wheel(str(wheel_dir))

    legacy = tmp_path / "legacy-license.whl"
    _rewrite_with_valid_record(
        wheel,
        legacy,
        lambda name, data: (
            data.replace(b"License-Expression: Apache-2.0", b"License: Apache-2.0")
            if name == f"{DIST_INFO}/METADATA"
            else data
        ),
    )
    with pytest.raises(ValueError, match="legacy|License"):
        release_prep.verify_wheel_archive(legacy)

    missing_expression = tmp_path / "missing-license-expression.whl"
    _rewrite_with_valid_record(
        wheel,
        missing_expression,
        lambda name, data: (
            data.replace(b"License-Expression: Apache-2.0\n", b"")
            if name == f"{DIST_INFO}/METADATA"
            else data
        ),
    )
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(missing_expression)

    wrong_expression = tmp_path / "wrong-license-expression.whl"
    _rewrite_with_valid_record(
        wheel,
        wrong_expression,
        lambda name, data: (
            data.replace(b"License-Expression: Apache-2.0", b"License-Expression: MIT")
            if name == f"{DIST_INFO}/METADATA"
            else data
        ),
    )
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(wrong_expression)

    missing_license_file = tmp_path / "missing-license-file.whl"
    _rewrite_with_valid_record(
        wheel,
        missing_license_file,
        lambda name, data: (
            data.replace(b"License-File: LICENSE\n", b"")
            if name == f"{DIST_INFO}/METADATA"
            else data
        ),
    )
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(missing_license_file)

    missing_project_url = tmp_path / "missing-project-url.whl"
    _rewrite_with_valid_record(
        wheel,
        missing_project_url,
        lambda name, data: (
            data.replace(
                b"Project-URL: Changelog, "
                b"https://github.com/Dat071104/Meterproof/blob/main/CHANGELOG.md\n",
                b"",
            )
            if name == f"{DIST_INFO}/METADATA"
            else data
        ),
    )
    with pytest.raises(ValueError, match="Project-URL"):
        release_prep.verify_wheel_archive(missing_project_url)

    wrong_project_url = tmp_path / "wrong-project-url.whl"
    _rewrite_with_valid_record(
        wheel,
        wrong_project_url,
        lambda name, data: (
            data.replace(
                b"Project-URL: Issues, https://github.com/Dat071104/Meterproof/issues",
                b"Project-URL: Issues, https://example.invalid/issues",
            )
            if name == f"{DIST_INFO}/METADATA"
            else data
        ),
    )
    with pytest.raises(ValueError, match="Project-URL"):
        release_prep.verify_wheel_archive(wrong_project_url)


def _tok(*parts: str) -> str:
    return "".join(parts)


def test_sample_secret_scanner_clean_on_repo_and_detects_sentinels_without_echo(
    tmp_path: Path,
) -> None:
    assert release_prep.scan_sample_trees_for_secrets() == []

    sentinels = [
        _tok("sk-or-v1-", "SECRETSENTINELOR1234567890"),
        _tok("sk-proj-", "SECRETSENTINELPROJ1234567890"),
        _tok("sk-", "SECRETSENTINELOPENAI1234567890"),
        _tok("AKIA", "IOSFODNN7EXAMPLE"),
        _tok("-----BEGIN ", "RSA PRIVATE KEY-----"),
        _tok("ghp_", "SECRETSENTINELGITHUB1234567890"),
        _tok("Bearer ", "SECRETSENTINELBEARER1234567890"),
        "OPENROUTER_API_KEY=SECRETSENTINELENV123",
        "OPENAI_API_KEY=SECRETSENTINELENV456",
    ]
    sample = tmp_path / "sample-secrets.txt"
    sample.write_text("\n".join(sentinels) + "\n", encoding="utf-8")
    findings = release_prep.scan_sample_trees_for_secrets([tmp_path])
    assert len(findings) >= len(sentinels)
    patterns = {finding["pattern"] for finding in findings}
    assert {
        "openrouter_key",
        "openai_project_key",
        "openai_key",
        "aws_access_key_id",
        "private_key_pem",
        "github_pat",
        "bearer_token",
        "openrouter_env",
        "openai_env",
    }.issubset(patterns)
    serialized = json.dumps(findings, sort_keys=True)
    for sentinel in sentinels:
        assert sentinel not in serialized
    for token in ("SECRETSENTINELOR", "SECRETSENTINELPROJ", "SECRETSENTINELOPENAI"):
        assert token not in serialized
    for finding in findings:
        assert set(finding) == {"path", "line", "pattern"}
        assert finding["line"] >= 1


def test_sample_secret_scanner_broadened_patterns_and_utf16_without_echo(
    tmp_path: Path,
) -> None:
    sentinels = [
        _tok("sk-ant-", "api03-SECRETSENTINELANTHROPIC1234567890"),
        _tok("sk_", "live_", "SECRETSENTINELSTRIPE1234567890"),
        _tok("ASIA", "IOSFODNN7EXAMPLE"),
        _tok("github_", "pat_", "SECRETSENTINELGITHUBPAT1234567890"),
        _tok("gho_", "SECRETSENTINELGHOAUTH1234567890"),
        _tok("AIza", "SySECRETSENTINELGOOGLE1234567890"),
        _tok("xox", "b-SECRETSENTINELSLACK-1234567890"),
        _tok("bearer ", "SECRETSENTINELBEARERLOWER1234567890"),
        _tok("Bearer\t", "SECRETSENTINELBEARERTAB1234567890"),
        _tok("Bearer: ", "SECRETSENTINELBEARERCOLON1234567890"),
        _tok("Bearer ", "abcd+efgh/ijkl+mnop==1234"),
        '{"OPENROUTER_API_KEY": "SECRETSENTINELJSON123"}',
        "OPENAI_API_KEY: SECRETSENTINELCOLON123",
        "ANTHROPIC_API_KEY=SECRETSENTINELANTH123",
        "AWS_SECRET_ACCESS_KEY=SECRETSENTINELAWS123",
    ]
    sample = tmp_path / "sample-broad-secrets.txt"
    sample.write_text("\n".join(sentinels) + "\n", encoding="utf-8")

    utf16_sentinel = _tok("sk-or-v1-", "SECRETSENTINELUTF16LE1234567890")
    utf16_sample = tmp_path / "sample-utf-16le.txt"
    utf16_sample.write_bytes(f"synthetic header\nutf16 {utf16_sentinel}\n".encode("utf-16-le"))
    utf16_bom_sentinel = _tok("sk-or-v1-", "SECRETSENTINELUTF16BOM1234567890")
    utf16_bom_sample = tmp_path / "sample-utf-16-bom.txt"
    utf16_bom_sample.write_bytes(
        b"\xff\xfe" + f"bom header\nbom {utf16_bom_sentinel}\n".encode("utf-16-le")
    )

    findings = release_prep.scan_sample_trees_for_secrets([tmp_path])
    patterns = {finding["pattern"] for finding in findings}
    assert {
        "anthropic_key",
        "stripe_key",
        "aws_sts_access_key_id",
        "github_fine_grained_pat",
        "github_oauth_token",
        "google_api_key",
        "slack_token",
        "bearer_token",
        "openrouter_env",
        "openai_env",
        "anthropic_env",
        "aws_secret_access_key_env",
        "openrouter_key",
    }.issubset(patterns)
    utf16_findings = [finding for finding in findings if finding["path"].endswith("utf-16le.txt")]
    assert any(finding["line"] == 2 for finding in utf16_findings)
    utf16_bom_findings = [
        finding for finding in findings if finding["path"].endswith("utf-16-bom.txt")
    ]
    assert any(finding["line"] == 2 for finding in utf16_bom_findings)
    serialized = json.dumps(findings, sort_keys=True)
    encoded_sentinel = utf16_sentinel.encode("utf-16-le")
    for sentinel in sentinels + [utf16_sentinel, utf16_bom_sentinel]:
        assert sentinel not in serialized
    assert encoded_sentinel not in serialized.encode("utf-8", errors="ignore")
    for token in (
        "SECRETSENTINELANTHROPIC",
        "SECRETSENTINELSTRIPE",
        "SECRETSENTINELGITHUBPAT",
        "SECRETSENTINELGOOGLE",
        "SECRETSENTINELSLACK",
        "SECRETSENTINELUTF16LE",
        "SECRETSENTINELUTF16BOM",
    ):
        assert token not in serialized
    for finding in findings:
        assert set(finding) == {"path", "line", "pattern"}
        assert finding["line"] >= 1


def test_prepare_release_stages_and_verifies_before_writing_out_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir = tmp_path / "atomic-out"

    def _fake_findings(*_: Any, **__: Any) -> list[dict[str, Any]]:
        return [{"path": "synthetic-sample", "line": 1, "pattern": "synthetic_hit"}]

    monkeypatch.setattr(release_prep, "scan_sample_trees_for_secrets", _fake_findings)
    with pytest.raises(ValueError, match="secret-like"):
        release_prep.prepare_release(out_dir, source_commit="abc123")
    assert out_dir.is_dir()
    assert list(out_dir.iterdir()) == []


def test_prepare_release_refuses_repo_internal_out_dir(tmp_path: Path) -> None:
    internal = ROOT / "dist"
    with pytest.raises(ValueError):
        release_prep.prepare_release(internal, source_commit="abc123")
    assert not internal.exists()
    assert release_prep.main(["--out-dir", str(internal)]) == 2
    assert not internal.exists()


def test_prepare_release_outputs_deterministic_and_manifest_honest(tmp_path: Path) -> None:
    out_one = tmp_path / "out-one"
    out_two = tmp_path / "out-two"
    source_commit = "c648964d997e6b23def069f2102d90d746b5f404"
    manifest_one = release_prep.prepare_release(out_one, source_commit=source_commit)
    manifest_two = release_prep.prepare_release(out_two, source_commit=source_commit)

    expected_names = sorted(
        [
            WHEEL_NAME,
            SDIST_NAME,
            "SHA256SUMS.txt",
            "lite_sbom.cdx.json",
            "release_prep_manifest.json",
        ]
    )
    assert sorted(path.name for path in out_one.iterdir()) == expected_names
    for name in expected_names:
        assert (out_one / name).read_bytes() == (out_two / name).read_bytes(), name

    wheel_bytes = (out_one / WHEEL_NAME).read_bytes()
    sdist_bytes = (out_one / SDIST_NAME).read_bytes()
    wheel_sha = hashlib.sha256(wheel_bytes).hexdigest()
    sdist_sha = hashlib.sha256(sdist_bytes).hexdigest()

    checksum_text = (out_one / "SHA256SUMS.txt").read_text(encoding="utf-8")
    assert "\r" not in checksum_text
    lines = checksum_text.splitlines()
    parsed: dict[str, str] = {}
    filenames: list[str] = []
    for line in lines:
        digest, name = line.split("  ", 1)
        assert len(digest) == 64
        assert digest == digest.lower()
        assert name not in parsed
        filenames.append(name)
        parsed[name] = digest
        actual = hashlib.sha256((out_one / name).read_bytes()).hexdigest()
        assert digest == actual
    assert filenames == sorted(filenames)
    assert WHEEL_NAME in parsed and SDIST_NAME in parsed
    assert parsed[WHEEL_NAME] == wheel_sha
    assert parsed[SDIST_NAME] == sdist_sha
    assert "lite_sbom.cdx.json" in parsed
    assert "release_prep_manifest.json" in parsed

    sbom = json.loads((out_one / "lite_sbom.cdx.json").read_text(encoding="utf-8"))
    assert sbom["bomFormat"] == "CycloneDX"
    assert sbom["specVersion"] == "1.5"
    root_component = sbom["metadata"]["component"]
    assert root_component["name"] == "meterproof-lite"
    assert root_component["version"] == "0.1.0"
    assert root_component["purl"] == "pkg:pypi/meterproof-lite@0.1.0"
    licenses = root_component["licenses"]
    assert {"license": {"id": "Apache-2.0"}} in licenses
    assert root_component["hashes"] == [{"alg": "SHA-256", "content": wheel_sha}]
    properties = {item["name"]: item["value"] for item in root_component.get("properties", [])}
    assert properties["artifact:wheel:sha256"] == wheel_sha
    assert properties["artifact:sdist:sha256"] == sdist_sha
    assert properties["sbom:scope"] == "runtime_direct_and_transitive_py313_from_uv_lock"
    sbom_text = json.dumps(sbom, sort_keys=True)
    assert wheel_sha in sbom_text
    assert sdist_sha in sbom_text
    assert "timestamp" not in sbom_text
    components = {
        (component["name"], component["version"]): component for component in sbom["components"]
    }
    assert set(components) == {
        ("attrs", "26.1.0"),
        ("duckdb", "2.0.1"),
        ("jsonschema", "4.23.0"),
        ("jsonschema-specifications", "2025.9.1"),
        ("referencing", "0.37.0"),
        ("rfc3339-validator", "0.1.4"),
        ("rpds-py", "2026.9.1"),
        ("six", "1.17.0"),
        ("tzdata", "2026.6"),
    }
    for (name, version), component in components.items():
        expected_purl = f"pkg:pypi/{name}@{version}"
        assert component["bom-ref"] == expected_purl
        assert component["purl"] == expected_purl
        assert component["version"] == version
    component_names = [component["name"] for component in sbom["components"]]
    assert component_names == sorted(component_names)
    edges = {entry["ref"]: entry["dependsOn"] for entry in sbom["dependencies"]}
    root_ref = "pkg:pypi/meterproof-lite@0.1.0"
    assert edges[root_ref] == sorted(
        [
            "pkg:pypi/duckdb@2.0.1",
            "pkg:pypi/jsonschema@4.23.0",
            "pkg:pypi/rfc3339-validator@0.1.4",
            "pkg:pypi/tzdata@2026.6",
        ]
    )
    assert edges["pkg:pypi/jsonschema@4.23.0"] == sorted(
        [
            "pkg:pypi/attrs@26.1.0",
            "pkg:pypi/jsonschema-specifications@2025.9.1",
            "pkg:pypi/referencing@0.37.0",
            "pkg:pypi/rpds-py@2026.9.1",
        ]
    )
    assert edges["pkg:pypi/jsonschema-specifications@2025.9.1"] == ["pkg:pypi/referencing@0.37.0"]
    assert edges["pkg:pypi/referencing@0.37.0"] == sorted(
        ["pkg:pypi/attrs@26.1.0", "pkg:pypi/rpds-py@2026.9.1"]
    )
    assert edges["pkg:pypi/rfc3339-validator@0.1.4"] == ["pkg:pypi/six@1.17.0"]
    assert "pkg:pypi/typing-extensions@4.16.0" not in sbom_text

    assert manifest_one == manifest_two
    manifest = json.loads((out_one / "release_prep_manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "meterproof.lite_release_prep.v1"
    assert manifest["package_name"] == "meterproof-lite"
    assert manifest["package_version"] == "0.1.0"
    assert manifest["source_commit"] == source_commit
    assert manifest["wheel_sha256"] == wheel_sha
    assert manifest["sdist_sha256"] == sdist_sha
    assert manifest["wheel_reproducible"] is True
    assert manifest["sdist_reproducible"] is True
    assert manifest["record_verified"] is True
    assert manifest["deps_strictly_pinned"] is True
    assert manifest["sample_secret_findings"] == 0
    assert manifest["pypi_published"] is False
    assert manifest["uvx_remote_verified"] is False
    assert manifest["git_tag_created"] is False
    assert manifest["guarantee_tier"] == "LITE_LOCAL_EXPORT_ONLY"

    cli_out = tmp_path / "cli-out"
    assert release_prep.main(["--out-dir", str(cli_out), "--source-commit", "deadbeef1234"]) == 0
    cli_manifest = json.loads((cli_out / "release_prep_manifest.json").read_text(encoding="utf-8"))
    assert cli_manifest["source_commit"] == "deadbeef1234"
    assert cli_manifest["pypi_published"] is False


def test_wave18_fix1_m1_rejects_duplicate_summary_and_extra_license_file(tmp_path: Path) -> None:
    wheel_dir = tmp_path / "wheel"
    wheel_dir.mkdir()
    wheel = wheel_dir / backend.build_wheel(str(wheel_dir))

    duplicate_summary = tmp_path / "duplicate-summary.whl"
    _rewrite_with_valid_record(
        wheel,
        duplicate_summary,
        lambda name, data: (
            data.replace(
                b"Summary: METERPROOF Lite local-only usage audit CLI\n",
                b"Summary: METERPROOF Lite local-only usage audit CLI\nSummary: extra\n",
            )
            if name == f"{DIST_INFO}/METADATA"
            else data
        ),
    )
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(duplicate_summary)

    base_items = [(name, data) for name, data in _read_zip(wheel) if name != RECORD_NAME]
    extra_license = tmp_path / "extra-license.whl"
    _write_with_valid_record(
        extra_license,
        base_items + [(f"{DIST_INFO}/licenses/EXTRA.txt", b"extra\n")],
    )
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(extra_license)


def test_wave18_fix1_m1_rejects_folded_header_and_missing_root_license(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wheel_dir = tmp_path / "wheel"
    wheel_dir.mkdir()
    wheel = wheel_dir / backend.build_wheel(str(wheel_dir))
    folded = tmp_path / "folded-header.whl"
    _rewrite_with_valid_record(
        wheel,
        folded,
        lambda name, data: (
            data.replace(
                b"Summary: METERPROOF Lite local-only usage audit CLI\n",
                b"Summary: METERPROOF Lite local-only usage audit CLI\n continuation: folded\n",
            )
            if name == f"{DIST_INFO}/METADATA"
            else data
        ),
    )
    with pytest.raises(ValueError):
        release_prep.verify_wheel_archive(folded)

    fake_root = tmp_path / "fake-root"
    (fake_root / "products" / "lite").mkdir(parents=True)
    schema_dir = fake_root / "contracts" / "jsonschema"
    schema_dir.mkdir(parents=True)
    (schema_dir / backend.SCHEMA_NAME).write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(backend, "HERE", fake_root)
    missing_license_out = tmp_path / "missing-license-out"
    missing_license_out.mkdir()
    with pytest.raises(RuntimeError, match="Root LICENSE file is missing in build root"):
        backend.build_wheel(str(missing_license_out))
    metadata_out = tmp_path / "metadata-out"
    metadata_out.mkdir()
    with pytest.raises(RuntimeError, match="Root LICENSE file is missing in build root"):
        backend.prepare_metadata_for_build_wheel(str(metadata_out))
