"""Offline release preparation tooling for METERPROOF Lite (L3.1).

Builds a reproducible wheel and sdist, verifies wheel archive integrity and
strict dependency pins, scans sample trees for secret-like patterns, and writes
deterministic checksums, a CycloneDX 1.5 SBOM, and a release manifest to an
explicit external output directory. No network calls are made.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
import zlib
from collections.abc import Iterable, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

MANIFEST_SCHEMA_VERSION = "meterproof.lite_release_prep.v1"
SBOM_SPEC_VERSION = "1.5"
SBOM_SCOPE = "runtime_direct_and_transitive_py313_from_uv_lock"
STRICT_PIN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*==[A-Za-z0-9][A-Za-z0-9.+!_-]*$")
MARKER_CLAUSE_RE = re.compile(
    r"^\s*(python_version|python_full_version)\s*(==|!=|<=|>=|<|>)\s*['\"]([^'\"]+)['\"]\s*$"
)
SDIST_FIXED_MTIME = 315532800

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("openrouter_key", re.compile(r"sk-or-v1-[A-Za-z0-9_-]{4,}")),
    ("openai_project_key", re.compile(r"sk-proj-[A-Za-z0-9_-]{4,}")),
    ("openai_key", re.compile(r"sk-[A-Za-z0-9]{20,}")),
    ("anthropic_key", re.compile(r"sk-ant-api03-[A-Za-z0-9_-]{4,}")),
    ("stripe_key", re.compile(r"sk_(?:live|test)_[A-Za-z0-9]{16,}")),
    ("aws_access_key_id", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("aws_sts_access_key_id", re.compile(r"ASIA[0-9A-Z]{16}")),
    ("private_key_pem", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("github_pat", re.compile(r"ghp_[A-Za-z0-9]{20,}")),
    ("github_fine_grained_pat", re.compile(r"github_pat_[A-Za-z0-9_]{20,}")),
    ("github_oauth_token", re.compile(r"gho_[A-Za-z0-9]{20,}")),
    ("google_api_key", re.compile(r"AIza[0-9A-Za-z_-]{20,}")),
    ("slack_token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
    ("bearer_token", re.compile(r"(?i)\bbearer\s*:?\s*[A-Za-z0-9._+/=-]{16,}")),
    ("openrouter_env", re.compile(r"(?i)[\"']?OPENROUTER_API_KEY[\"']?\s*[:=]")),
    ("openai_env", re.compile(r"(?i)[\"']?OPENAI_API_KEY[\"']?\s*[:=]")),
    ("anthropic_env", re.compile(r"(?i)[\"']?ANTHROPIC_API_KEY[\"']?\s*[:=]")),
    ("aws_secret_access_key_env", re.compile(r"(?i)[\"']?AWS_SECRET_ACCESS_KEY[\"']?\s*[:=]")),
)
DEFAULT_SAMPLE_ROOTS = (
    ROOT / "docs" / "lite" / "examples",
    ROOT / "tests" / "fixtures" / "lite",
)


def _load_backend() -> ModuleType:
    backend_path = HERE / "backend.py"
    spec = importlib.util.spec_from_file_location("_meterproof_lite_backend", backend_path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Lite build backend could not be loaded")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


backend: Any = _load_backend()


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ensure_external_out_dir(out_dir: str | Path) -> Path:
    """Resolve and create an output directory strictly outside the repository."""
    resolved = Path(out_dir).expanduser().resolve()
    root_resolved = ROOT.resolve()
    try:
        resolved.relative_to(root_resolved)
    except ValueError:
        pass
    else:
        raise ValueError("release prep output directory must be outside the repository")
    if resolved.exists() and not resolved.is_dir():
        raise ValueError("release prep output path must be a directory")
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def _record_hash(data: bytes) -> str:
    digest = hashlib.sha256(data).digest()
    return "sha256=" + base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _validate_wheel_member_paths(names: list[str]) -> None:
    seen_lower: set[str] = set()
    for name in names:
        if not name or name.startswith("/") or "\\" in name:
            raise ValueError("wheel archive contains an unsafe member path")
        segments = name.split("/")
        if any(segment in ("", ".", "..") for segment in segments):
            raise ValueError("wheel archive contains an unsafe member path")
        if ":" in segments[0]:
            raise ValueError("wheel archive contains an unsafe member path")
        lowered = name.lower()
        if lowered in seen_lower:
            raise ValueError("wheel archive contains case-insensitive duplicate members")
        seen_lower.add(lowered)


def _parse_metadata_headers(text: str) -> dict[str, list[str]]:
    headers: dict[str, list[str]] = {}
    for line in text.splitlines():
        if not line:
            break
        if line.startswith((" ", "\t")):
            raise ValueError("wheel METADATA contains a folded continuation header line")
        if ":" not in line:
            raise ValueError("wheel METADATA contains a malformed header line")
        field_name, field_value = line.split(":", 1)
        headers.setdefault(field_name.strip().lower(), []).append(field_value.strip())
    return headers


def verify_wheel_archive(wheel_path: str | Path) -> dict[str, Any]:
    """Verify RECORD hashes/lengths, paths, schema, license, metadata and pins."""
    path = Path(wheel_path)
    try:
        with zipfile.ZipFile(path) as archive:
            names = [info.filename for info in archive.infolist()]
            _validate_wheel_member_paths(names)
            data = {name: archive.read(name) for name in names}
    except (zipfile.BadZipFile, OSError, EOFError, zlib.error) as exc:
        raise ValueError("wheel archive is unreadable or corrupt") from exc

    dist_info = f"{backend.IMPORT_NAME}-{backend.VERSION}.dist-info"
    license_name = f"{dist_info}/licenses/LICENSE"
    license_members = sorted(name for name in data if name.startswith(f"{dist_info}/licenses/"))
    if license_members != [license_name]:
        raise ValueError("wheel dist-info/licenses must contain only LICENSE")
    record_name = f"{dist_info}/RECORD"
    if record_name not in data:
        raise ValueError("wheel RECORD is missing")
    try:
        record_text = data[record_name].decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("wheel RECORD is not valid UTF-8") from exc
    entries: dict[str, tuple[str, str]] = {}
    for line in record_text.splitlines():
        if not line:
            continue
        parts = line.split(",")
        if len(parts) != 3:
            raise ValueError("wheel RECORD contains a malformed line")
        member, hash_value, size_text = parts
        if member in entries:
            raise ValueError("wheel RECORD contains a duplicate entry")
        entries[member] = (hash_value, size_text)
    if entries.get(record_name) != ("", ""):
        raise ValueError("wheel RECORD must list itself without hash or size")
    archive_members = set(data) - {record_name}
    recorded_members = set(entries) - {record_name}
    if archive_members != recorded_members:
        raise ValueError("wheel RECORD member set does not match archive members")
    for member in sorted(archive_members):
        hash_value, size_text = entries[member]
        member_data = data[member]
        if hash_value != _record_hash(member_data):
            raise ValueError("wheel RECORD hash mismatch")
        if size_text != str(len(member_data)):
            raise ValueError("wheel RECORD size mismatch")

    schema_name = f"{backend.IMPORT_NAME}/{backend.SCHEMA_NAME}"
    expected_schema = (ROOT / "contracts" / "jsonschema" / str(backend.SCHEMA_NAME)).read_bytes()
    if data.get(schema_name) != expected_schema:
        raise ValueError("wheel bundled report schema does not match source schema")

    if data.get(license_name) != (ROOT / "LICENSE").read_bytes():
        raise ValueError("wheel bundled LICENSE does not match root LICENSE")

    wheel_metadata_name = f"{dist_info}/WHEEL"
    if data.get(wheel_metadata_name) != str(backend._wheel()).encode("utf-8"):
        raise ValueError("wheel WHEEL metadata does not match expected purelib wheel")
    entry_points_name = f"{dist_info}/entry_points.txt"
    if data.get(entry_points_name) != str(backend._entry_points()).encode("utf-8"):
        raise ValueError("wheel entry_points.txt does not match expected console script")

    metadata_bytes = data.get(f"{dist_info}/METADATA")
    if metadata_bytes is None:
        raise ValueError("wheel METADATA is missing")
    try:
        metadata_text = metadata_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("wheel METADATA is not valid UTF-8") from exc
    headers = _parse_metadata_headers(metadata_text)

    def _require_single_header(field_name: str, expected: str) -> None:
        values = headers.get(field_name.lower(), [])
        if values != [expected]:
            raise ValueError(
                f"wheel METADATA {field_name} header does not match expected {expected}"
            )

    _require_single_header("Metadata-Version", "2.4")
    _require_single_header("Name", str(backend.NAME))
    _require_single_header("Version", str(backend.VERSION))
    _require_single_header("Summary", "METERPROOF Lite local-only usage audit CLI")
    _require_single_header("Description-Content-Type", "text/markdown")
    _require_single_header(
        "Keywords", "llm,ai,billing,reconciliation,audit,finops,duckdb,verification"
    )
    _require_single_header("License-Expression", "Apache-2.0")
    _require_single_header("License-File", "LICENSE")
    if "license" in headers:
        raise ValueError("wheel METADATA contains deprecated legacy License header")
    required_project_urls = (
        "Homepage, https://github.com/Dat071104/Meterproof",
        "Repository, https://github.com/Dat071104/Meterproof",
        (
            "Documentation, "
            "https://github.com/Dat071104/Meterproof/blob/main/docs/lite/QUICKSTART.md"
        ),
        "Issues, https://github.com/Dat071104/Meterproof/issues",
        ("Changelog, https://github.com/Dat071104/Meterproof/blob/main/CHANGELOG.md"),
    )
    project_urls = headers.get("project-url", [])
    if sorted(project_urls) != sorted(required_project_urls):
        raise ValueError("wheel METADATA Project-URL headers do not match required entries")
    _require_single_header("Requires-Python", str(backend.PYTHON_REQUIRES))
    dependencies: list[str] = []
    for dependency in headers.get("requires-dist", []):
        if not STRICT_PIN_RE.fullmatch(dependency):
            raise ValueError("wheel Requires-Dist is not strictly pinned with ==")
        dependencies.append(dependency)
    if tuple(dependencies) != tuple(str(dep) for dep in backend.DEPENDENCIES):
        raise ValueError("wheel Requires-Dist does not match the pinned dependency set")

    return {
        "record_verified": True,
        "members": len(data),
        "dependencies": dependencies,
        "dist_info": dist_info,
        "wheel": str(path),
    }


def _load_extracted_backend(backend_path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location("_meterproof_lite_sdist_backend", backend_path)
    if spec is None or spec.loader is None:
        raise ValueError("extracted sdist backend could not be loaded")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verify_sdist_archive(
    sdist_path: str | Path, expected_wheel_bytes: bytes | None = None
) -> dict[str, Any]:
    """Verify PEP 625 sdist layout/metadata and rebuild the canonical wheel."""
    path = Path(sdist_path)
    prefix = f"{backend.SDIST_PREFIX}/"
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ValueError("sdist archive is unreadable or corrupt") from exc
    if len(raw) < 10 or raw[:2] != b"\x1f\x8b":
        raise ValueError("sdist archive is not a gzip stream")
    if int.from_bytes(raw[4:8], "little") != 0:
        raise ValueError("sdist gzip header mtime is not fixed at 0")

    try:
        with tarfile.open(path, "r:gz") as archive:
            members = archive.getmembers()
            names = [member.name for member in members]
            if not names:
                raise ValueError("sdist archive is empty")
            if names != sorted(names):
                raise ValueError("sdist archive members are not sorted deterministically")
            for name in names:
                if (
                    not name.startswith(prefix)
                    or "\\" in name
                    or ":" in name.split("/", 1)[0]
                    or name.startswith("/")
                ):
                    raise ValueError(
                        "sdist archive does not use the required single top-level directory"
                    )
                relative = name[len(prefix) :]
                segments = relative.split("/")
                if any(segment in ("", ".", "..") for segment in segments):
                    raise ValueError("sdist archive contains an unsafe member path")
            top_levels = {name.split("/", 1)[0] for name in names}
            if top_levels != {str(backend.SDIST_PREFIX)}:
                raise ValueError("sdist archive must have a single top-level directory")
            relative_names = [name[len(prefix) :] for name in names]
            if len({name.lower() for name in relative_names}) != len(relative_names):
                raise ValueError("sdist archive contains duplicate members")
            required = {
                "PKG-INFO",
                "pyproject.toml",
                "backend.py",
                "LICENSE",
                "SECURITY.md",
                "CHANGELOG.md",
                "products/lite/__init__.py",
                "products/lite/cli.py",
                "contracts/jsonschema/" + str(backend.SCHEMA_NAME),
            }
            missing = sorted(required - set(relative_names))
            if missing:
                raise ValueError(f"sdist archive is missing required files: {', '.join(missing)}")
            for member in members:
                if (
                    not member.isfile()
                    or member.mtime != SDIST_FIXED_MTIME
                    or member.uid != 0
                    or member.gid != 0
                    or member.uname != ""
                    or member.gname != ""
                    or member.mode != 0o644
                ):
                    raise ValueError("sdist archive member metadata is not deterministic")

            with tempfile.TemporaryDirectory(prefix="meterproof-sdist-verify-") as extract_dir:
                root = Path(extract_dir)
                for member in members:
                    relative = member.name[len(prefix) :]
                    target_path = root / Path(*relative.split("/"))
                    target_path.parent.mkdir(parents=True, exist_ok=True)
                    extracted = archive.extractfile(member)
                    if extracted is None:
                        raise ValueError("sdist archive contains an unreadable member")
                    target_path.write_bytes(extracted.read())

                extracted_backend = _load_extracted_backend(root / "backend.py")
                with tempfile.TemporaryDirectory(prefix="meterproof-sdist-wheel-") as wheel_dir:
                    wheel_name = str(extracted_backend.build_wheel(wheel_dir))
                    wheel_path = Path(wheel_dir) / wheel_name
                    wheel_bytes = wheel_path.read_bytes()
                    if expected_wheel_bytes is not None and wheel_bytes != expected_wheel_bytes:
                        raise ValueError("rebuilt sdist wheel does not match expected wheel bytes")
                    verify_wheel_archive(wheel_path)
    except (tarfile.TarError, OSError, EOFError, zlib.error) as exc:
        raise ValueError("sdist archive is unreadable or corrupt") from exc

    return {
        "sdist_verified": True,
        "top_level": str(backend.SDIST_PREFIX),
        "members": len(members),
        "rebuilt_wheel": wheel_name,
        "rebuilt_wheel_sha256": _sha256_hex(wheel_bytes),
    }


def _iter_sample_files(roots: Iterable[Path]) -> list[Path]:
    files: list[Path] = []
    seen: set[Path] = set()
    for root in roots:
        if not root.exists():
            continue
        candidates = [root] if root.is_file() else sorted(root.rglob("*"))
        for candidate in candidates:
            if not candidate.is_file():
                continue
            resolved = candidate.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            files.append(candidate)
    return files


def _decode_sample_bytes(raw: bytes) -> str:
    if raw.startswith(b"\xff\xfe"):
        return raw[2:].decode("utf-16-le", errors="ignore")
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="ignore")
    if b"\x00" in raw:
        even_nuls = sum(1 for index in range(0, len(raw), 2) if raw[index] == 0)
        odd_nuls = sum(1 for index in range(1, len(raw), 2) if raw[index] == 0)
        if odd_nuls > even_nuls:
            return raw.decode("utf-16-le", errors="ignore")
        if even_nuls > odd_nuls:
            return raw.decode("utf-16-be", errors="ignore")
    return raw.decode("utf-8", errors="ignore")


def scan_sample_trees_for_secrets(
    paths: Iterable[str | Path] | None = None,
) -> list[dict[str, Any]]:
    """Find secret-like patterns in sample trees without ever echoing values."""
    roots = list(DEFAULT_SAMPLE_ROOTS)
    if paths is not None:
        roots.extend(Path(item) for item in paths)
    root_resolved = ROOT.resolve()
    findings: list[dict[str, Any]] = []
    for file_path in _iter_sample_files(roots):
        try:
            display_path = file_path.resolve().relative_to(root_resolved).as_posix()
        except ValueError:
            display_path = file_path.as_posix()
        try:
            content = _decode_sample_bytes(file_path.read_bytes())
        except OSError:
            continue
        for line_number, line in enumerate(content.splitlines(), start=1):
            for name, pattern in SECRET_PATTERNS:
                if pattern.search(line):
                    findings.append({"path": display_path, "line": line_number, "pattern": name})
    findings.sort(key=lambda item: (item["path"], item["line"], item["pattern"]))
    return findings


def _normalize_package_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _version_tuple(text: str) -> tuple[int, ...]:
    numbers = [int(part) for part in re.findall(r"\d+", text)]
    return tuple(numbers) if numbers else (0,)


def _compare_version(left: str, operator: str, right: str) -> bool:
    left_parts = _version_tuple(left)
    right_parts = _version_tuple(right)
    width = max(len(left_parts), len(right_parts))
    left_padded = left_parts + (0,) * (width - len(left_parts))
    right_padded = right_parts + (0,) * (width - len(right_parts))
    if operator == "==":
        return left_padded == right_padded
    if operator == "!=":
        return left_padded != right_padded
    if operator == "<":
        return left_padded < right_padded
    if operator == "<=":
        return left_padded <= right_padded
    if operator == ">":
        return left_padded > right_padded
    if operator == ">=":
        return left_padded >= right_padded
    return True


def _marker_matches_python_313(marker: str) -> bool:
    text = marker.strip()
    if not text:
        return True
    for disjunct in text.split(" or "):
        matches_all = True
        for clause in disjunct.split(" and "):
            match = MARKER_CLAUSE_RE.match(clause)
            if match is None:
                continue
            variable, operator, target = match.groups()
            actual = "3.13.9" if variable == "python_full_version" else "3.13"
            if not _compare_version(actual, operator, target):
                matches_all = False
                break
        if matches_all:
            return True
    return False


def _runtime_dependency_graph() -> tuple[list[dict[str, Any]], dict[str, list[str]], list[str]]:
    lock_path = ROOT / "uv.lock"
    with lock_path.open("rb") as handle:
        lock_document = tomllib.load(handle)
    raw_packages = lock_document.get("package", [])
    if not isinstance(raw_packages, list):
        raise ValueError("uv.lock package table is malformed")  # noqa: TRY004
    packages: dict[str, dict[str, Any]] = {}
    for record in raw_packages:
        if not isinstance(record, dict):
            continue
        name = record.get("name")
        version = record.get("version")
        if isinstance(name, str) and isinstance(version, str):
            packages[_normalize_package_name(name)] = record

    direct_names: list[str] = []
    for dependency in backend.DEPENDENCIES:
        name, version = str(dependency).split("==", 1)
        normalized = _normalize_package_name(name)
        record = packages.get(normalized)
        if record is None:
            raise ValueError(f"pinned dependency is missing from uv.lock: {dependency}")
        if str(record.get("version")) != version:
            raise ValueError(f"uv.lock version mismatch for pinned dependency: {dependency}")
        direct_names.append(normalized)

    selected: dict[str, dict[str, Any]] = {}
    edges_by_package: dict[str, list[str]] = {}
    queue = list(direct_names)
    while queue:
        normalized = queue.pop(0)
        if normalized in selected:
            continue
        record = packages.get(normalized)
        if record is None:
            raise ValueError(f"transitive dependency is missing from uv.lock: {normalized}")
        selected[normalized] = record
        dependency_edges: list[str] = []
        raw_dependencies = record.get("dependencies", [])
        if isinstance(raw_dependencies, list):
            for raw_dependency in raw_dependencies:
                if not isinstance(raw_dependency, dict):
                    continue
                raw_name = raw_dependency.get("name")
                if not isinstance(raw_name, str):
                    continue
                marker = raw_dependency.get("marker")
                if isinstance(marker, str) and not _marker_matches_python_313(marker):
                    continue
                dep_normalized = _normalize_package_name(raw_name)
                if dep_normalized not in packages:
                    raise ValueError(f"transitive dependency is missing from uv.lock: {raw_name}")
                dependency_edges.append(dep_normalized)
                if dep_normalized not in selected and dep_normalized not in queue:
                    queue.append(dep_normalized)
        edges_by_package[normalized] = sorted(set(dependency_edges))

    def _purl(normalized: str) -> str:
        record = selected[normalized]
        return f"pkg:pypi/{record['name']}@{record['version']}"

    components: list[dict[str, Any]] = []
    for normalized in sorted(selected, key=lambda item: (str(selected[item]["name"]), item)):
        record = selected[normalized]
        purl = _purl(normalized)
        components.append(
            {
                "type": "library",
                "bom-ref": purl,
                "name": str(record["name"]),
                "version": str(record["version"]),
                "purl": purl,
            }
        )
    component_edges: dict[str, list[str]] = {}
    for normalized, dependency_names in edges_by_package.items():
        dependency_refs = sorted({_purl(dep) for dep in dependency_names})
        if dependency_refs:
            component_edges[_purl(normalized)] = dependency_refs
    direct_refs = sorted({_purl(name) for name in direct_names})
    return components, component_edges, direct_refs


def _build_reproducibly() -> tuple[str, bytes, str, bytes]:
    with (
        tempfile.TemporaryDirectory(prefix="meterproof-wheel-a-") as wheel_a_dir,
        tempfile.TemporaryDirectory(prefix="meterproof-wheel-b-") as wheel_b_dir,
        tempfile.TemporaryDirectory(prefix="meterproof-sdist-a-") as sdist_a_dir,
        tempfile.TemporaryDirectory(prefix="meterproof-sdist-b-") as sdist_b_dir,
    ):
        wheel_name = str(backend.build_wheel(wheel_a_dir))
        second_wheel_name = str(backend.build_wheel(wheel_b_dir))
        if wheel_name != second_wheel_name:
            raise ValueError("wheel filename is not deterministic")
        wheel_bytes = (Path(wheel_a_dir) / wheel_name).read_bytes()
        second_wheel_bytes = (Path(wheel_b_dir) / second_wheel_name).read_bytes()
        if wheel_bytes != second_wheel_bytes:
            raise ValueError("wheel build is not reproducible")

        sdist_name = str(backend.build_sdist(sdist_a_dir))
        second_sdist_name = str(backend.build_sdist(sdist_b_dir))
        if sdist_name != second_sdist_name:
            raise ValueError("sdist filename is not deterministic")
        sdist_bytes = (Path(sdist_a_dir) / sdist_name).read_bytes()
        second_sdist_bytes = (Path(sdist_b_dir) / second_sdist_name).read_bytes()
        if sdist_bytes != second_sdist_bytes:
            raise ValueError("sdist build is not reproducible")
        return wheel_name, wheel_bytes, sdist_name, sdist_bytes


def _sbom_document(
    *, wheel_name: str, wheel_sha: str, sdist_name: str, sdist_sha: str
) -> dict[str, Any]:
    package_name = str(backend.NAME)
    package_version = str(backend.VERSION)
    root_ref = f"pkg:pypi/{package_name}@{package_version}"
    components, component_edges, direct_refs = _runtime_dependency_graph()
    properties = [
        {"name": "artifact:sdist:filename", "value": sdist_name},
        {"name": "artifact:sdist:sha256", "value": sdist_sha},
        {"name": "artifact:wheel:filename", "value": wheel_name},
        {"name": "artifact:wheel:sha256", "value": wheel_sha},
        {"name": "sbom:scope", "value": SBOM_SCOPE},
    ]
    dependencies = [{"ref": root_ref, "dependsOn": direct_refs}]
    for ref in sorted(component_edges):
        dependencies.append({"ref": ref, "dependsOn": component_edges[ref]})
    dependencies.sort(key=lambda item: str(item["ref"]))
    return {
        "bomFormat": "CycloneDX",
        "specVersion": SBOM_SPEC_VERSION,
        "version": 1,
        "metadata": {
            "component": {
                "type": "application",
                "bom-ref": root_ref,
                "name": package_name,
                "version": package_version,
                "purl": root_ref,
                "licenses": [{"license": {"id": "Apache-2.0"}}],
                "hashes": [{"alg": "SHA-256", "content": wheel_sha}],
                "properties": properties,
            }
        },
        "components": components,
        "dependencies": dependencies,
    }


def _manifest_document(*, source_commit: str, wheel_sha: str, sdist_sha: str) -> dict[str, Any]:
    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "package_name": str(backend.NAME),
        "package_version": str(backend.VERSION),
        "source_commit": source_commit,
        "wheel_sha256": wheel_sha,
        "sdist_sha256": sdist_sha,
        "wheel_reproducible": True,
        "sdist_reproducible": True,
        "record_verified": True,
        "deps_strictly_pinned": True,
        "sample_secret_findings": 0,
        "pypi_published": False,
        "uvx_remote_verified": False,
        "git_tag_created": False,
        "guarantee_tier": "LITE_LOCAL_EXPORT_ONLY",
    }


def _default_source_commit() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(ROOT),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        return ""
    if result.returncode != 0:
        return ""
    return result.stdout.strip()


def _json_bytes(document: dict[str, Any]) -> bytes:
    return (json.dumps(document, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode(
        "utf-8"
    )


def prepare_release(out_dir: str | Path, source_commit: str | None = None) -> dict[str, Any]:
    """Write reproducible release artifacts and return the manifest document."""
    target = ensure_external_out_dir(out_dir)
    wheel_name, wheel_bytes, sdist_name, sdist_bytes = _build_reproducibly()
    with tempfile.TemporaryDirectory(prefix="meterproof-release-stage-") as stage_dir:
        stage = Path(stage_dir)
        staged_wheel = stage / wheel_name
        staged_sdist = stage / sdist_name
        staged_wheel.write_bytes(wheel_bytes)
        staged_sdist.write_bytes(sdist_bytes)
        verify_wheel_archive(staged_wheel)
        verify_sdist_archive(staged_sdist, expected_wheel_bytes=wheel_bytes)
        findings = scan_sample_trees_for_secrets()
        if findings:
            raise ValueError("sample trees contain secret-like patterns")

        commit = _default_source_commit() if source_commit is None else source_commit
        wheel_sha = _sha256_hex(wheel_bytes)
        sdist_sha = _sha256_hex(sdist_bytes)
        sbom_bytes = _json_bytes(
            _sbom_document(
                wheel_name=wheel_name,
                wheel_sha=wheel_sha,
                sdist_name=sdist_name,
                sdist_sha=sdist_sha,
            )
        )
        manifest = _manifest_document(
            source_commit=commit, wheel_sha=wheel_sha, sdist_sha=sdist_sha
        )
        manifest_bytes = _json_bytes(manifest)
        artifacts = {
            wheel_name: wheel_bytes,
            sdist_name: sdist_bytes,
            "lite_sbom.cdx.json": sbom_bytes,
            "release_prep_manifest.json": manifest_bytes,
        }
        checksum_lines = [f"{_sha256_hex(artifacts[name])}  {name}" for name in sorted(artifacts)]
        checksum_bytes = ("\n".join(checksum_lines) + "\n").encode("utf-8")

    for name, data in artifacts.items():
        (target / name).write_bytes(data)
    (target / "SHA256SUMS.txt").write_bytes(checksum_bytes)
    return manifest


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Build reproducible METERPROOF Lite wheel/sdist, verify integrity, "
            "and emit deterministic SBOM/checksums outside the repository."
        )
    )
    parser.add_argument("--out-dir", required=True, help="New/existing directory outside repo")
    parser.add_argument(
        "--source-commit", default=None, help="Source commit SHA recorded in manifest"
    )
    args = parser.parse_args(argv)
    try:
        manifest = prepare_release(args.out_dir, source_commit=args.source_commit)
    except ValueError as exc:
        sys.stderr.write(f"release_prep: error: {exc}\n")
        return 2
    sys.stdout.write(
        f"wheel_sha256={manifest['wheel_sha256']} sdist_sha256={manifest['sdist_sha256']}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
