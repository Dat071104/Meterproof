"""Minimal stdlib PEP 517 backend for the meterproof-lite wheel (L1.1/L1.8).

The wheel import package is `meterproof_lite`; the report schema is copied into
the wheel at build time from contracts/jsonschema (its single source).
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import io
import tarfile
import zipfile
from pathlib import Path

NAME = "meterproof-lite"
VERSION = "0.1.0"
IMPORT_NAME = "meterproof_lite"
PYTHON_REQUIRES = "==3.13.*"
DEPENDENCIES = (
    "duckdb==2.0.1",
    "jsonschema==4.23.0",
    "rfc3339-validator==0.1.4",
    "tzdata==2026.6",
)
SCHEMA_NAME = "lite_audit_report.v1.schema.json"
HERE = Path(__file__).resolve().parent
SDIST_PREFIX = f"{IMPORT_NAME}-{VERSION}"
DIST_INFO = f"{IMPORT_NAME}-{VERSION}.dist-info"


def _resolve_root() -> Path:
    """Resolve the build root strictly for extracted-sdist or repo layout."""
    if (HERE / "products" / "lite").is_dir() and (
        HERE / "contracts" / "jsonschema" / SCHEMA_NAME
    ).is_file():
        return HERE
    if (
        HERE.name == "lite"
        and HERE.parent.name == "packaging"
        and len(HERE.parents) > 1
        and (HERE.parents[1] / "products" / "lite").is_dir()
        and (HERE.parents[1] / "contracts" / "jsonschema" / SCHEMA_NAME).is_file()
    ):
        return HERE.parents[1]
    raise RuntimeError("Lite source or schema source is missing in build root")


def _resolve_paths() -> tuple[Path, Path, Path]:
    root = _resolve_root()
    source_dir = root / "products" / "lite"
    schema_path = root / "contracts" / "jsonschema" / SCHEMA_NAME
    if not source_dir.is_dir() or not schema_path.is_file():
        raise RuntimeError("Lite source or schema source is missing in build root")
    return root, source_dir, schema_path


def _metadata() -> str:
    lines = [
        "Metadata-Version: 2.4",
        f"Name: {NAME}",
        f"Version: {VERSION}",
        "Summary: METERPROOF Lite local-only usage audit CLI",
        "Description-Content-Type: text/markdown",
        "License-Expression: Apache-2.0",
        "License-File: LICENSE",
        "Project-URL: Homepage, https://github.com/Dat071104/Meterproof",
        "Project-URL: Repository, https://github.com/Dat071104/Meterproof",
        (
            "Project-URL: Documentation, "
            "https://github.com/Dat071104/Meterproof/blob/main/docs/lite/QUICKSTART.md"
        ),
        "Project-URL: Issues, https://github.com/Dat071104/Meterproof/issues",
        ("Project-URL: Changelog, https://github.com/Dat071104/Meterproof/blob/main/CHANGELOG.md"),
        "Classifier: Development Status :: 4 - Beta",
        "Classifier: Intended Audience :: Developers",
        "Classifier: Operating System :: OS Independent",
        "Classifier: Programming Language :: Python :: 3",
        "Classifier: Programming Language :: Python :: 3.13",
        "Classifier: Topic :: Software Development :: Quality Assurance",
        "Keywords: llm,ai,billing,reconciliation,audit,finops,duckdb,verification",
        f"Requires-Python: {PYTHON_REQUIRES}",
    ]
    lines.extend(f"Requires-Dist: {dependency}" for dependency in DEPENDENCIES)
    lines.extend(
        [
            "",
            "# METERPROOF Lite",
            "",
            (
                "METERPROOF Lite is a local-only audit CLI for user-supplied `app_logs.v1`, "
                "`provider_records.v1`, `invoice_export.v1` and `policy.v1` exports."
            ),
            "",
            "## One-command local audit",
            "",
            "- `meterproof audit` — run a local-only audit and emit JSON/HTML reports.",
            (
                "- `meterproof convert` — narrow offline adapters for OpenRouter generations "
                "and LiteLLM spend logs."
            ),
            (
                "- `meterproof gate` — CI verification gate with JSON, HTML, SARIF 2.1.0, "
                "and JUnit outputs."
            ),
            (
                "- `meterproof playground` — four synthetic MP-004 failure slices (covered and "
                "billed, timeout and unlinked, pricing mismatch, partial coverage)."
            ),
            "- `meterproof doctor` — offline readiness and diagnostics summary (`--json`).",
            (
                "- `meterproof --version` — print the pinned package, schema, and guarantee "
                "tier identifiers."
            ),
            "",
            "## Honest local boundaries",
            "",
            (
                "- Guarantee tier is `LITE_LOCAL_EXPORT_ONLY`; Core streaming replay is not "
                "executed (`core_streaming_replay_executed: false`)."
            ),
            (
                "- Zero network calls are made at runtime and zero default telemetry is "
                "collected (`telemetry_default: DISABLED`)."
            ),
            (
                "- DuckDB is the default local store with a stdlib SQLite fallback that "
                "produces byte-identical JSON and HTML reports when DuckDB is unavailable."
            ),
            (
                "- Unlinked timeouts are never priced as zero; missing coverage is reported "
                "as `INCOMPLETE` or `UNDETERMINED`, never guessed."
            ),
            "",
            "## Full repository",
            "",
            (
                "METERPROOF Core (dual-path SQL/dbt + CDC/Flink reconciliation, pure-Python "
                "oracle) and METERPROOF Atlas (strictly read-only KPI mart and grounded "
                "incident analyst) live at https://github.com/Dat071104/Meterproof."
            ),
            "",
            (
                "Licensed under the Apache License, Version 2.0; see the bundled LICENSE file "
                "or the repository LICENSE file."
            ),
        ]
    )
    lines.append("")
    return "\n".join(lines)


def _wheel() -> str:
    return (
        "Wheel-Version: 1.0\n"
        "Generator: meterproof-lite-backend\n"
        "Root-Is-Purelib: true\n"
        "Tag: py3-none-any\n"
    )


def _entry_points() -> str:
    return "[console_scripts]\nmeterproof = meterproof_lite.cli:main\n"


def _record_hash(data: bytes) -> str:
    digest = hashlib.sha256(data).digest()
    return "sha256=" + base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _payload_files() -> dict[str, bytes]:
    root, source_dir, schema_path = _resolve_paths()
    files: dict[str, bytes] = {}
    for path in sorted(source_dir.glob("*.py")):
        files[f"{IMPORT_NAME}/{path.name}"] = path.read_bytes()
    files[f"{IMPORT_NAME}/{SCHEMA_NAME}"] = schema_path.read_bytes()
    license_path = root / "LICENSE"
    if not license_path.is_file():
        raise RuntimeError("Root LICENSE file is missing in build root")
    files[f"{DIST_INFO}/licenses/LICENSE"] = license_path.read_bytes()
    files[f"{DIST_INFO}/METADATA"] = _metadata().encode("utf-8")
    files[f"{DIST_INFO}/WHEEL"] = _wheel().encode("utf-8")
    files[f"{DIST_INFO}/entry_points.txt"] = _entry_points().encode("utf-8")
    return files


def _sdist_files() -> dict[str, bytes]:
    root, source_dir, schema_path = _resolve_paths()
    files: dict[str, bytes] = {
        "PKG-INFO": _metadata().encode("utf-8"),
        "pyproject.toml": (HERE / "pyproject.toml").read_bytes(),
        "backend.py": Path(__file__).resolve().read_bytes(),
        "contracts/jsonschema/" + SCHEMA_NAME: schema_path.read_bytes(),
    }
    for name in ("LICENSE", "SECURITY.md", "CHANGELOG.md"):
        source = root / name
        if not source.is_file():
            raise RuntimeError(f"required release document is missing: {name}")
        files[name] = source.read_bytes()
    for path in sorted(source_dir.glob("*.py")):
        files[f"products/lite/{path.name}"] = path.read_bytes()
    return files


def _write_zip(path: Path, files: dict[str, bytes]) -> None:
    record_lines: list[str] = []
    for name in sorted(files):
        data = files[name]
        record_lines.append(f"{name},{_record_hash(data)},{len(data)}")
    record_name = f"{DIST_INFO}/RECORD"
    record_lines.append(f"{record_name},,")
    files = {**files, record_name: ("\n".join(record_lines) + "\n").encode("utf-8")}
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, files[name])


def get_requires_for_build_wheel(config_settings: object = None) -> list[str]:
    return []


def get_requires_for_build_sdist(config_settings: object = None) -> list[str]:
    return []


def build_sdist(sdist_directory: str, config_settings: object = None) -> str:
    """Build a deterministic PEP 625 sdist (fixed mtime/uid/gid/mode/order)."""
    filename = f"{IMPORT_NAME}-{VERSION}.tar.gz"
    target = Path(sdist_directory)
    target.mkdir(parents=True, exist_ok=True)
    files = _sdist_files()
    with (
        (target / filename).open("wb") as handle,
        gzip.GzipFile(
            filename="", mode="wb", fileobj=handle, mtime=0, compresslevel=9
        ) as gzip_handle,
        tarfile.open(fileobj=gzip_handle, mode="w", format=tarfile.USTAR_FORMAT) as archive,
    ):
        for name in sorted(files):
            data = files[name]
            info = tarfile.TarInfo(name=f"{SDIST_PREFIX}/{name}")
            info.size = len(data)
            info.mtime = 315532800
            info.mode = 0o644
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            info.type = tarfile.REGTYPE
            archive.addfile(info, io.BytesIO(data))
    return filename


def prepare_metadata_for_build_wheel(
    metadata_directory: str, config_settings: object = None
) -> str:
    root, _source_dir, _schema_path = _resolve_paths()
    target = Path(metadata_directory) / DIST_INFO
    target.mkdir(parents=True, exist_ok=True)
    (target / "METADATA").write_text(_metadata(), encoding="utf-8")
    (target / "WHEEL").write_text(_wheel(), encoding="utf-8")
    (target / "entry_points.txt").write_text(_entry_points(), encoding="utf-8")
    license_path = root / "LICENSE"
    if not license_path.is_file():
        raise RuntimeError("Root LICENSE file is missing in build root")
    licenses_dir = target / "licenses"
    licenses_dir.mkdir(parents=True, exist_ok=True)
    (licenses_dir / "LICENSE").write_bytes(license_path.read_bytes())
    return DIST_INFO


def build_wheel(
    wheel_directory: str,
    config_settings: object = None,
    metadata_directory: str | None = None,
) -> str:
    filename = f"{IMPORT_NAME}-{VERSION}-py3-none-any.whl"
    target = Path(wheel_directory)
    target.mkdir(parents=True, exist_ok=True)
    _write_zip(target / filename, _payload_files())
    return filename
