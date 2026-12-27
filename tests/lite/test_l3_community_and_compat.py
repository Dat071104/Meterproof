"""L3.3 community templates, support rubric, and cross-interface compatibility tests."""

from __future__ import annotations

import contextlib
import json
import socket
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]
from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from products.lite import audit_local, convert_export, playground
from products.lite.boundary import load_lite_report_schema
from products.lite.ci_gate import evaluate_gate
from products.lite.cli import main
from products.lite.report import validate_report
from tests.lite.support import app_row, policy, provider_row, write_json, write_jsonl

ROOT = Path(__file__).resolve().parents[2]
ISSUE_TEMPLATE_DIR = ROOT / ".github" / "ISSUE_TEMPLATE"
FIXTURES = ROOT / "tests" / "fixtures" / "lite" / "l2_adapters"
SCENARIOS = (
    "mp004-covered-billed",
    "mp004-timeout-unlinked",
    "mp004-pricing-mismatch",
    "mp004-partial-coverage",
)


@contextlib.contextmanager
def _blocked_sockets() -> Iterator[None]:
    original_socket = socket.socket
    original_create = socket.create_connection

    def blocked(*_: Any, **__: Any) -> Any:
        raise AssertionError("network socket use is forbidden in Lite")

    socket.socket = blocked  # type: ignore[misc,assignment]
    socket.create_connection = blocked  # type: ignore[misc,assignment]
    try:
        yield
    finally:
        socket.socket = original_socket  # type: ignore[misc,assignment]
        socket.create_connection = original_create  # type: ignore[misc,assignment]


def _materialize(tmp_path: Path, scenario_name: str) -> dict[str, str]:
    payloads = playground.SCENARIOS[scenario_name]["files"]
    assert isinstance(payloads, dict)
    case_dir = tmp_path / scenario_name / "inputs"
    case_dir.mkdir(parents=True, exist_ok=True)
    for filename, data in payloads.items():
        (case_dir / filename).write_bytes(data)
    return {
        "app_logs": str(case_dir / "app_logs.jsonl"),
        "provider_records": str(case_dir / "provider_records.json"),
        "policy": str(case_dir / "policy.json"),
        "invoice": str(case_dir / "invoice.csv"),
    }


def _cli_audit(
    inputs: dict[str, str],
    partial: tuple[str, ...],
    out_dir: Path,
    *,
    sqlite: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[int, bytes, bytes]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "report.json"
    html_path = out_dir / "report.html"
    argv = [
        "audit",
        "--app-logs",
        inputs["app_logs"],
        "--provider-records",
        inputs["provider_records"],
        "--policy",
        inputs["policy"],
        "--invoice",
        inputs["invoice"],
        "--origin",
        "SYNTHETIC",
        "--output-json",
        str(json_path),
        "--output-html",
        str(html_path),
    ]
    for item in partial:
        argv += ["--partial", item]
    with _blocked_sockets():
        if sqlite:
            with monkeypatch.context() as patch:
                patch.setitem(sys.modules, "duckdb", None)
                code = main(argv)
        else:
            code = main(argv)
    return code, json_path.read_bytes(), html_path.read_bytes()


def _sdk_audit(
    inputs: dict[str, str],
    partial: tuple[str, ...],
    *,
    store_backend: str,
) -> tuple[int, bytes, bytes]:
    with _blocked_sockets():
        result = audit_local(
            inputs["app_logs"],
            inputs["provider_records"],
            inputs["policy"],
            invoice=inputs["invoice"],
            partial=partial,
            origin="SYNTHETIC",
            store_backend=store_backend,
        )
    return result.exit_code, result.to_json_bytes(), result.to_html().encode("utf-8")


def _gate_run(
    inputs: dict[str, str],
    partial: tuple[str, ...],
    out_dir: Path,
    *,
    sqlite: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[int, bytes, dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "gate.json"
    sarif_path = out_dir / "gate.sarif.json"
    junit_path = out_dir / "gate.junit.xml"
    argv = [
        "gate",
        "--app-logs",
        inputs["app_logs"],
        "--provider-records",
        inputs["provider_records"],
        "--policy",
        inputs["policy"],
        "--invoice",
        inputs["invoice"],
        "--origin",
        "SYNTHETIC",
        "--output-json",
        str(json_path),
        "--output-sarif",
        str(sarif_path),
        "--output-junit",
        str(junit_path),
    ]
    for item in partial:
        argv += ["--partial", item]
    with _blocked_sockets():
        if sqlite:
            with monkeypatch.context() as patch:
                patch.setitem(sys.modules, "duckdb", None)
                code = main(argv)
        else:
            code = main(argv)
    gate_bytes = json_path.read_bytes()
    gate_doc = json.loads(gate_bytes.decode("utf-8"))
    assert gate_doc["schema_version"] == "meterproof.lite_gate_result.v1"
    sarif_doc = json.loads(sarif_path.read_text(encoding="utf-8"))
    assert sarif_doc["version"] == "2.1.0"
    assert sarif_doc["runs"][0]["properties"]["core_streaming_replay_executed"] is False
    assert junit_path.read_text(encoding="utf-8").startswith("<?xml")
    return code, gate_bytes, gate_doc


def test_issue_templates_parse_and_contain_zero_custody_diagnostics_and_security() -> None:
    required_markers = (
        "meterproof doctor",
        "SECURITY.md",
        "zero-custody",
        "provider API keys",
        "raw billing exports",
        "customer PII",
        "prompts",
    )
    for name in ("config.yml", "bug_report.yml", "adapter_request.yml"):
        path = ISSUE_TEMPLATE_DIR / name
        assert path.is_file(), name
        text = path.read_text(encoding="utf-8")
        loaded = yaml.safe_load(text)
        assert isinstance(loaded, dict), name
        lowered = text.lower()
        for marker in required_markers:
            assert marker.lower() in lowered, (name, marker)

    config = yaml.safe_load((ISSUE_TEMPLATE_DIR / "config.yml").read_text(encoding="utf-8"))
    assert config["blank_issues_enabled"] is False
    assert isinstance(config["contact_links"], list) and config["contact_links"]
    assert any(
        "SECURITY.md" in str(item) and "security" in str(item).lower()
        for item in config["contact_links"]
    )

    bug_report = yaml.safe_load((ISSUE_TEMPLATE_DIR / "bug_report.yml").read_text(encoding="utf-8"))
    bug_text = json.dumps(bug_report)
    assert "meterproof doctor --json" in bug_text
    assert "exit code" in bug_text.lower()
    assert "SYNTHETIC" in bug_text
    assert "checkboxes" in bug_text
    assert "raw billing exports" in bug_text.lower()
    assert "customer PII" in bug_text
    assert "provider API keys" in bug_text
    doctor_fields = [
        item for item in bug_report["body"] if isinstance(item, dict) and item.get("id") == "doctor"
    ]
    assert len(doctor_fields) == 1
    assert doctor_fields[0]["type"] == "textarea"
    assert doctor_fields[0]["attributes"]["render"] == "json"

    adapter_request = yaml.safe_load(
        (ISSUE_TEMPLATE_DIR / "adapter_request.yml").read_text(encoding="utf-8")
    )
    adapter_text = json.dumps(adapter_request)
    assert "SYNTHETIC" in adapter_text
    assert "fabricated" in adapter_text.lower()
    assert "schema-only" in adapter_text.lower()
    assert "unlinked timeout" in adapter_text.lower()
    assert "never assumed zero" in adapter_text.lower()
    assert "meterproof doctor" in adapter_text
    assert "SECURITY.md" in adapter_text


def test_pr_template_and_support_doc_cover_rubric_zero_custody_and_honest_matrix() -> None:
    pr_template = (ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md").read_text(encoding="utf-8")
    support_doc = (
        ROOT / "docs" / "lite" / "L3_3_COMMUNITY_SUPPORT_AND_COMPATIBILITY.md"
    ).read_text(encoding="utf-8")
    common_markers = (
        "support rubric",
        "zero-custody",
        "macOS",
        "NOT_RUN",
        "remote CI",
        "U0.2",
        "NOT_STARTED",
        "L1.4",
        "Provider API keys",
        "raw billing exports",
        "customer PII",
    )
    for marker in common_markers:
        assert marker in pr_template or marker.lower() in pr_template.lower(), marker
        assert marker in support_doc or marker.lower() in support_doc.lower(), marker

    for marker in (
        "offline verification",
        "import boundary",
        "check_lite_import_boundaries",
        "zero secrets",
        "PII",
        "honesty",
        "claims",
        "Apache-2.0",
        "LICENSE",
        "NOT_PUBLISHED",
    ):
        assert marker.lower() in pr_template.lower(), marker

    for marker in (
        "P0",
        "P1",
        "P2",
        "out-of-scope",
        "silent-wrong-verdict",
        "exit `4`",
        "Zero-Custody",
        "Linux Debian 12",
        "L1.4_linux_cloud_receipt.md",
        "Windows",
        "DuckDB 2.0.1",
        "SQLite",
        "openrouter_generations.v1",
        "litellm_spend_logs.v1",
        ".github/actions/meterproof-lite-gate/action.yml",
        "Git Bash",
        "external adoption",
        "0",
        "Roadmap Feedback",
        "Honest Usage Analytics Methodology",
        "zero silent telemetry",
        "opt-in",
    ):
        assert marker in support_doc, marker


@pytest.mark.parametrize("scenario_name", SCENARIOS)
def test_cross_interface_matrix_byte_parity_and_honest_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    scenario_name: str,
) -> None:
    scenario = playground.SCENARIOS[scenario_name]
    partial = tuple(scenario["partial"])
    expected_verdict = str(scenario["expected_verdict"])
    expected_exit = int(scenario["expected_exit_code"])
    assert scenario["origin"] == "SYNTHETIC"
    assert scenario["core_streaming_replay_executed"] is False

    inputs = _materialize(tmp_path, scenario_name)
    cli_duck_code, cli_duck_json, cli_duck_html = _cli_audit(
        inputs, partial, tmp_path / "cli-duckdb", sqlite=False, monkeypatch=monkeypatch
    )
    cli_sql_code, cli_sql_json, cli_sql_html = _cli_audit(
        inputs, partial, tmp_path / "cli-sqlite", sqlite=True, monkeypatch=monkeypatch
    )
    sdk_duck_code, sdk_duck_json, sdk_duck_html = _sdk_audit(
        inputs, partial, store_backend="duckdb"
    )
    sdk_sql_code, sdk_sql_json, sdk_sql_html = _sdk_audit(inputs, partial, store_backend="sqlite")

    assert cli_duck_code == cli_sql_code == sdk_duck_code == sdk_sql_code == expected_exit
    assert cli_duck_json == cli_sql_json == sdk_duck_json == sdk_sql_json
    assert cli_duck_html == cli_sql_html == sdk_duck_html == sdk_sql_html

    playground_dir = tmp_path / "playground-output"
    with _blocked_sockets():
        playground_code = main(
            [
                "playground",
                "run",
                "--scenario",
                scenario_name,
                "--output-dir",
                str(playground_dir),
            ]
        )
    playground_captured = capsys.readouterr()
    assert playground_code == 0
    assert "match=true" in playground_captured.out
    assert (playground_dir / scenario_name / "report.json").read_bytes() == cli_duck_json
    assert (playground_dir / scenario_name / "report.html").read_bytes() == cli_duck_html
    summary = json.loads((playground_dir / "playground_summary.json").read_text(encoding="utf-8"))
    assert summary["origin"] == "SYNTHETIC"
    assert summary["guarantee_tier"] == "LITE_LOCAL_EXPORT_ONLY"
    assert summary["core_streaming_replay_executed"] is False
    assert summary["scenarios"][0]["match"] is True
    assert summary["scenarios"][0]["observed_verdict"] == expected_verdict
    assert summary["scenarios"][0]["observed_exit_code"] == expected_exit

    report = json.loads(cli_duck_json.decode("utf-8"))
    validate_report(report)
    Draft202012Validator(load_lite_report_schema()).validate(report)
    assert report["guarantee_tier"] == "LITE_LOCAL_EXPORT_ONLY"
    assert report["core_streaming_replay_executed"] is False
    assert report["business_verdict"] == expected_verdict

    gate_duck_code, gate_duck_bytes, gate_duck = _gate_run(
        inputs, partial, tmp_path / "gate-duckdb", sqlite=False, monkeypatch=monkeypatch
    )
    gate_sql_code, gate_sql_bytes, _gate_sql = _gate_run(
        inputs, partial, tmp_path / "gate-sqlite", sqlite=True, monkeypatch=monkeypatch
    )
    expected_gate_exit = 0 if expected_verdict == "VERIFIED_LOCAL_SCOPE" else 1
    if expected_verdict == "VERIFIED_LOCAL_SCOPE":
        expected_label = "VERIFIED_LOCAL_SCOPE"
    elif expected_verdict in ("INCOMPLETE", "UNDETERMINED"):
        expected_label = f"NOT VERIFIED ({expected_verdict}, unknown != 0)"
    else:
        expected_label = f"NOT VERIFIED ({expected_verdict})"
    assert gate_duck_code == gate_sql_code == expected_gate_exit
    assert gate_duck_bytes == gate_sql_bytes
    assert gate_duck["label"] == expected_label
    assert gate_duck["verified"] is (expected_verdict == "VERIFIED_LOCAL_SCOPE")
    assert gate_duck["not_verified"] is (expected_verdict != "VERIFIED_LOCAL_SCOPE")
    assert gate_duck["exit_code"] == expected_gate_exit
    assert gate_duck["guarantee_tier"] == "LITE_LOCAL_EXPORT_ONLY"
    assert gate_duck["core_streaming_replay_executed"] is False
    decision = evaluate_gate(report)
    assert decision.label == expected_label
    assert decision.exit_code == expected_gate_exit
    assert decision.verified is (expected_verdict == "VERIFIED_LOCAL_SCOPE")
    capsys.readouterr()


@pytest.mark.parametrize(
    ("format_name", "target", "fixture_name"),
    [
        ("openrouter-generations", "provider-records", "openrouter_generations.json"),
        ("litellm-spend-logs", "app-logs", "litellm_spend_logs.jsonl"),
        ("litellm-spend-logs", "app-logs", "litellm_spend_logs.csv"),
        ("litellm-spend-logs", "app-logs", "litellm_spend_logs_envelope.json"),
        ("litellm-spend-logs", "provider-records", "litellm_spend_logs.jsonl"),
    ],
)
def test_convert_cli_equals_sdk_and_feeds_valid_audit_reports(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    format_name: str,
    target: str,
    fixture_name: str,
) -> None:
    fixture = FIXTURES / fixture_name
    cli_output = tmp_path / "converted-cli"
    with _blocked_sockets():
        assert (
            main(
                [
                    "convert",
                    "--format",
                    format_name,
                    "--target",
                    target,
                    "--input",
                    str(fixture),
                    "--output",
                    str(cli_output),
                ]
            )
            == 0
        )
    capsys.readouterr()
    with _blocked_sockets():
        sdk_result = convert_export(format_name, fixture, target=target)
    assert cli_output.read_bytes() == sdk_result.output_bytes
    assert sdk_result.metadata["converted"] >= 1

    extension = ".jsonl" if target == "app-logs" else ".json"
    converted_path = tmp_path / f"converted{extension}"
    converted_path.write_bytes(sdk_result.output_bytes)
    policy_path = write_json(
        tmp_path,
        "policy.json",
        policy(
            policy_version="l3-3-converted-check-v1",
            period_start="2026-11-15T00:00:00Z",
            period_end="2026-11-16T00:00:00Z",
        ),
    )
    app_path = write_jsonl(
        tmp_path,
        "app_logs.jsonl",
        [
            app_row(
                source_receipt_id="l33-app-1",
                source_event_id="l33-evt-1",
                logical_request_id="l33-req-1",
                occurred_at="2026-11-15T10:00:00Z",
                provider="openrouter",
                model="synthetic/model-a",
                provider_attempt_id="att-1",
                provider_generation_id="or-gen-1",
            )
        ],
    )
    provider_path = write_json(
        tmp_path,
        "provider_records.json",
        [
            provider_row(
                source_receipt_id="l33-prov-1",
                provider_generation_id="gen-lit-1",
                provider="openrouter",
                model="synthetic/model-a",
                observed_at="2026-11-15T10:00:05Z",
                provider_attempt_id="att-lit-1",
                provider_cost_usd="0.012",
            )
        ],
    )
    audit_json = tmp_path / "audit-report.json"
    argv = [
        "audit",
        "--app-logs",
        str(converted_path) if target == "app-logs" else app_path,
        "--provider-records",
        str(converted_path) if target == "provider-records" else provider_path,
        "--policy",
        policy_path,
        "--origin",
        "SYNTHETIC",
        "--output-json",
        str(audit_json),
    ]
    with _blocked_sockets():
        code = main(argv)
    capsys.readouterr()
    assert code in (0, 2, 3)
    report = json.loads(audit_json.read_text(encoding="utf-8"))
    validate_report(report)
    Draft202012Validator(load_lite_report_schema()).validate(report)
    assert report["guarantee_tier"] == "LITE_LOCAL_EXPORT_ONLY"
    assert report["core_streaming_replay_executed"] is False
    assert report["origin"] == "SYNTHETIC"
