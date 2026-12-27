"""L3.4 pre-release audit, Core invariance and unsigned LG3 packet honesty tests."""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from products.lite.boundary import (
    check_lite_import_boundaries,
    load_lite_report_schema,
    scan_python_imports,
)

ROOT = Path(__file__).resolve().parents[2]
LG3_RECEIPT_PATH = ROOT / "docs" / "gates" / "LG3" / "LG3_GATE_RECEIPT.md"
ALWAYS_FORBIDDEN_CLAIMS = (
    "Published to PyPI",
    "We saved $10,000",
    "100% global accuracy",
)
UNSIGNED_ONLY_FORBIDDEN_CLAIMS = (
    "LG3 PASS",
    "L3 PASS",
    "Gate status: PASS",
)
FORBIDDEN_CLAIMS = UNSIGNED_ONLY_FORBIDDEN_CLAIMS + ALWAYS_FORBIDDEN_CLAIMS


def _lg3_is_owner_signed() -> bool:
    receipt = LG3_RECEIPT_PATH.read_text(encoding="utf-8")
    return (
        "**Gate status: PASS**" in receipt
        and "**L3 status: PASS**" in receipt
        and "**Decision:** PASS" in receipt
        and "**Owner:** Dat" in receipt
        and "DEC-0042" in receipt
    )


def validate_release_honesty(text: str, *, allow_signed_lg3: bool = False) -> list[str]:
    """Return forbidden fabricated-claim errors for an honest release artifact."""
    lowered = text.lower()
    errors: list[str] = []
    phrases = ALWAYS_FORBIDDEN_CLAIMS if allow_signed_lg3 else FORBIDDEN_CLAIMS
    for phrase in phrases:
        if phrase.lower() in lowered:
            errors.append(f"forbidden claim: {phrase}")
    return errors


def _load_backend() -> ModuleType:
    path = ROOT / "packaging" / "lite" / "backend.py"
    spec = importlib.util.spec_from_file_location("lite_release_audit_backend", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _section(text: str, heading_fragment: str) -> str:
    lines = text.splitlines()
    start: int | None = None
    for index, line in enumerate(lines):
        if line.startswith("#") and heading_fragment.lower() in line.lower():
            start = index
            break
    assert start is not None, heading_fragment
    end = len(lines)
    for index in range(start + 1, len(lines)):
        if lines[index].startswith("## "):
            end = index
            break
    return "\n".join(lines[start:end])


def test_lite_import_boundaries_and_diagnostics_imports_are_clean() -> None:
    assert check_lite_import_boundaries(ROOT) == []
    diagnostics = ROOT / "products" / "lite" / "diagnostics.py"
    assert diagnostics.is_file()
    imports = scan_python_imports(diagnostics)
    forbidden_prefixes = (
        "independent_oracle",
        "pipelines",
        "services",
        "core.comparator",
        "core.replay",
        "core.publication",
        "products.atlas",
        "psycopg",
        "sqlalchemy",
        "alembic",
        "socket",
        "urllib",
        "http",
        "httpx",
        "requests",
        "aiohttp",
        "ssl",
        "ftplib",
        "smtplib",
        "importlib",
    )
    for module in imports:
        for prefix in forbidden_prefixes:
            assert not (module == prefix or module.startswith(prefix + ".")), (module, prefix)
    source = diagnostics.read_text(encoding="utf-8")
    assert "os.environ" not in source
    assert "getenv" not in source


def test_core_packages_have_zero_products_imports() -> None:
    violations: list[tuple[str, str]] = []
    for package in ("core", "services", "pipelines", "independent_oracle", "tools/meterproof"):
        directory = ROOT / package
        assert directory.is_dir(), package
        for path in sorted(directory.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                modules: list[str] = []
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    modules = [node.module]
                for module in modules:
                    if module == "products" or module.startswith("products."):
                        violations.append((path.relative_to(ROOT).as_posix(), module))
    assert violations == []


def test_schema_is_valid_draft_2020_12_and_matches_wheel_bundle(tmp_path: Path) -> None:
    schema = load_lite_report_schema()
    Draft202012Validator.check_schema(schema)
    assert schema["$schema"].endswith("2020-12/schema")
    contract = (ROOT / "contracts" / "jsonschema" / "lite_audit_report.v1.schema.json").read_bytes()
    backend: Any = _load_backend()
    wheel_name = str(backend.build_wheel(str(tmp_path)))
    with zipfile.ZipFile(tmp_path / wheel_name) as archive:
        bundled = archive.read("meterproof_lite/lite_audit_report.v1.schema.json")
    assert bundled == contract


def test_release_notes_are_honest_and_match_lg3_signoff() -> None:
    notes_path = ROOT / "docs" / "release" / "LITE_V1_RELEASE_NOTES.md"
    assert notes_path.is_file()
    notes = notes_path.read_text(encoding="utf-8")
    signed = _lg3_is_owner_signed()
    assert validate_release_honesty(notes, allow_signed_lg3=signed) == []
    for marker in (
        "NOT_PUBLISHED",
        "NOT_RUN",
        "UNMEASURED",
        "LITE_LOCAL_EXPORT_ONLY",
        "core_streaming_replay_executed",
        "USD 0",
        "0.00000099",
        "0.21",
        "LG3",
        "PyPI",
        "uvx",
        "lite-v0.1.0",
        "L3.1",
        "L3.2",
        "L3.3",
        "L3.4",
        "Core G7",
        "invariance",
        "CycloneDX",
        "SHA256SUMS",
        "meterproof doctor",
        "--version",
        "support rubric",
        "zero-custody",
        "L1.4",
        "U0.2",
        "U1",
        "U2",
        "macOS",
        "remote GitHub Actions CI",
        "external median onboarding time",
        "NOT_STARTED",
    ):
        assert marker in notes, marker
    if signed:
        assert "DEC-0042" in notes
    else:
        assert "PENDING_OWNER_SIGNOFF" in notes
        assert "IN_PROGRESS" in notes
        assert "NOT created" in notes


def test_lg3_gate_receipt_signoff_integrity() -> None:
    assert LG3_RECEIPT_PATH.is_file()
    receipt = LG3_RECEIPT_PATH.read_text(encoding="utf-8")
    signed = _lg3_is_owner_signed()
    assert validate_release_honesty(receipt, allow_signed_lg3=signed) == []
    release_section = _section(receipt, "release")
    owner_section = _section(receipt, "Owner block")
    if signed:
        assert "**Gate status: PASS**" in receipt
        assert "**L3 status: PASS**" in receipt
        assert "Gate status: PENDING_OWNER_SIGNOFF" not in receipt
        assert release_section.count("- [x]") == 4
        assert "- [ ]" not in release_section
        assert "**Decision:** PASS" in owner_section
        assert "**Owner:** Dat" in owner_section
        assert "DEC-0042" in owner_section
    else:
        assert "Gate status: PENDING_OWNER_SIGNOFF" in receipt
        assert "L3 status: IN_PROGRESS" in receipt
        assert "- [x]" not in receipt
        assert release_section.count("- [ ]") == 4
        assert "- [x]" not in release_section
        assert "PENDING" in owner_section
        assert "Decision:** PENDING" in owner_section
    for subphase in ("L3.1", "L3.2", "L3.3", "L3.4"):
        assert f"{subphase}_receipt.md" in receipt


def test_l3_milestone_card_and_milestones_json_match_lg3_signoff() -> None:
    card_path = ROOT / "docs" / "milestones" / "lite" / "L3.md"
    card = card_path.read_text(encoding="utf-8")
    signed = _lg3_is_owner_signed()
    assert validate_release_honesty(card, allow_signed_lg3=signed) == []
    release_section = _section(card, "release gate")
    subphase_part = card.split("## Release gate", 1)[0]
    assert len(re.findall(r"^- \[ \]", subphase_part, re.MULTILINE)) == 0
    assert len(re.findall(r"^- \[x\]", subphase_part, re.MULTILINE)) >= 16

    registry = json.loads(
        (ROOT / "docs" / "milestones" / "milestones.json").read_text(encoding="utf-8")
    )
    record = next(item for item in registry["milestones"] if item["id"] == "L3")
    assert record["gate"] == "LG3"
    assert record["subphases"] == ["L3.1", "L3.2", "L3.3", "L3.4"]
    if signed:
        assert "**Status:** PASS" in card
        assert "DEC-0042" in card
        assert len(re.findall(r"^- \[x\]", release_section, re.MULTILINE)) == 4
        assert not re.findall(r"^- \[ \]", release_section, re.MULTILINE)
        assert record["status"] == "PASS"
    else:
        assert "IN_PROGRESS" in card
        assert "PENDING_OWNER_SIGNOFF" in card
        assert len(re.findall(r"^- \[ \]", release_section, re.MULTILINE)) == 4
        assert not re.findall(r"^- \[x\]", release_section, re.MULTILINE)
        assert record["status"] == "IN_PROGRESS"


def test_subphase_receipts_exist_and_keep_honest_posture() -> None:
    for subphase in ("L3.1", "L3.2", "L3.3", "L3.4"):
        path = ROOT / "docs" / "gates" / "LG3" / f"{subphase}_receipt.md"
        assert path.is_file(), subphase
        text = path.read_text(encoding="utf-8")
        assert validate_release_honesty(text) == [], subphase
        assert "IN_PROGRESS" in text, subphase
        assert "PENDING_OWNER_SIGNOFF" in text, subphase
        assert "LG3" in text, subphase
        assert "- [x]" not in text, subphase


def test_project_status_records_wave_17_and_lg3_posture() -> None:
    status_path = ROOT / "docs" / "ops" / "PROJECT_STATUS.md"
    if not status_path.is_file():
        pytest.skip("Surface A tree omits docs/ops/PROJECT_STATUS.md")
    status = status_path.read_text(encoding="utf-8")
    assert "WAVE-17" in status
    assert "NOT_PUBLISHED" in status
    if _lg3_is_owner_signed():
        assert "DEC-0042" in status
    else:
        assert "PENDING_OWNER_SIGNOFF" in status
        assert "IN_PROGRESS" in status


@pytest.mark.parametrize("fabricated", FORBIDDEN_CLAIMS)
def test_honesty_validator_rejects_fabricated_claims_negative_controls(
    fabricated: str,
) -> None:
    errors = validate_release_honesty(f"Release artifact claims: {fabricated}")
    assert errors
