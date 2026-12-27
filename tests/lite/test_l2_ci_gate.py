"""L2.3 CI verification gate, SARIF/JUnit and GitHub Action tests (failing-first)."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import socket
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

from products.lite import AuditError, ci_gate
from products.lite.cli import main
from tests.lite.support import (
    INVOICE_HEADER,
    app_row,
    invoice_row,
    policy,
    provider_header,
    provider_row,
    write_csv,
    write_json,
    write_jsonl,
)

ROOT = Path(__file__).resolve().parents[2]
ACTION = ROOT / ".github" / "actions" / "meterproof-lite-gate" / "action.yml"
EXAMPLE_WORKFLOW = ROOT / "docs" / "lite" / "examples" / "github_workflow_lite_gate.yml"
SENTINEL = "SECRET-GATE-SENTINEL-24680"


@contextlib.contextmanager
def _blocked_sockets() -> Iterator[None]:
    original_socket = socket.socket
    original_create = socket.create_connection

    def blocked(*_: Any, **__: Any) -> Any:
        raise AssertionError("network socket use is forbidden in the Lite gate")

    socket.socket = blocked  # type: ignore[misc,assignment]
    socket.create_connection = blocked  # type: ignore[misc,assignment]
    try:
        yield
    finally:
        socket.socket = original_socket  # type: ignore[misc,assignment]
        socket.create_connection = original_create  # type: ignore[misc,assignment]


def _gate_inputs(tmp_path: Path, name: str) -> dict[str, Any]:
    case = tmp_path / name
    case.mkdir(parents=True)
    partial: tuple[str, ...] = ()
    if name == "verified":
        app = write_jsonl(case, "app.jsonl", [app_row()])
        provider = write_csv(case, "provider.csv", provider_header(), [provider_row()])
        invoice = write_csv(case, "invoice.csv", INVOICE_HEADER, [invoice_row()])
    elif name == "mismatch":
        app = write_jsonl(case, "app.jsonl", [app_row()])
        provider = write_csv(case, "provider.csv", provider_header(), [provider_row()])
        invoice = write_csv(
            case, "invoice.csv", INVOICE_HEADER, [invoice_row(invoice_amount="0.06")]
        )
    elif name == "incomplete":
        app = write_jsonl(case, "app.jsonl", [app_row()])
        provider = write_csv(case, "provider.csv", provider_header(), [provider_row()])
        invoice = write_csv(case, "invoice.csv", INVOICE_HEADER, [invoice_row()])
        partial = ("provider-records",)
    elif name == "undetermined":
        app = write_jsonl(
            case,
            "app.jsonl",
            [app_row(outcome="UNKNOWN_PROVIDER_OUTCOME", provider_attempt_id="att-timeout")],
        )
        provider = write_csv(case, "provider.csv", provider_header(), [provider_row()])
        invoice = write_csv(case, "invoice.csv", INVOICE_HEADER, [invoice_row()])
    else:
        raise AssertionError(name)
    policy_path = write_json(case, "policy.json", policy())
    return {
        "app_logs": app,
        "provider_records": provider,
        "policy": policy_path,
        "invoice": invoice,
        "partial": partial,
        "case": case,
    }


def _gate_argv(inputs: dict[str, Any], extra: list[str] | None = None) -> list[str]:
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
    ]
    for item in inputs["partial"]:
        argv += ["--partial", item]
    if extra:
        argv += extra
    return argv


def _all_outputs(case: Path) -> tuple[Path, Path, Path, Path]:
    return (
        case / "gate.json",
        case / "gate.html",
        case / "gate.sarif",
        case / "gate.xml",
    )


def _output_flags(paths: tuple[Path, Path, Path, Path]) -> list[str]:
    return [
        "--output-json",
        str(paths[0]),
        "--output-html",
        str(paths[1]),
        "--output-sarif",
        str(paths[2]),
        "--output-junit",
        str(paths[3]),
    ]


def _assert_no_verified_true(value: Any) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "verified":
                assert item is not True
            else:
                _assert_no_verified_true(item)
    elif isinstance(value, list):
        for item in value:
            _assert_no_verified_true(item)


@pytest.mark.parametrize(
    ("name", "verdict", "expected_exit", "verified", "unknown_label"),
    [
        ("verified", "VERIFIED_LOCAL_SCOPE", 0, True, False),
        ("mismatch", "MISMATCH", 1, False, False),
        ("incomplete", "INCOMPLETE", 1, False, True),
        ("undetermined", "UNDETERMINED", 1, False, True),
    ],
)
def test_gate_all_verdicts_emit_json_html_sarif_junit_and_honest_summary(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    verdict: str,
    expected_exit: int,
    verified: bool,
    unknown_label: bool,
) -> None:
    inputs = _gate_inputs(tmp_path, name)
    paths = _all_outputs(inputs["case"])
    with _blocked_sockets():
        code = main(_gate_argv(inputs, _output_flags(paths)))
    captured = capsys.readouterr()
    assert code == expected_exit
    assert f"business_verdict={verdict}" in captured.out
    assert f"gate_passed={'true' if expected_exit == 0 else 'false'}" in captured.out
    assert f"verified={'true' if verified else 'false'}" in captured.out
    if not verified:
        assert "NOT VERIFIED" in captured.out
        if unknown_label:
            assert "unknown != 0" in captured.out
    else:
        assert "NOT VERIFIED" not in captured.out

    json_text = paths[0].read_text(encoding="utf-8")
    data = json.loads(json_text)
    assert data["schema_version"] == ci_gate.GATE_JSON_SCHEMA_VERSION
    assert data["business_verdict"] == verdict
    assert data["verdict"] == verdict
    assert data["verified"] is verified
    assert data["not_verified"] is (not verified)
    assert data["passed"] is (expected_exit == 0)
    assert data["gate_passed"] is (expected_exit == 0)
    assert data["exit_code"] == expected_exit
    assert data["policy_tripped"] is (expected_exit == 1)
    assert data["fail_on"] == ["any-non-verified"]
    assert data["guarantee_tier"] == "LITE_LOCAL_EXPORT_ONLY"
    assert data["core_streaming_replay_executed"] is False
    assert data["report"]["business_verdict"] == verdict
    assert data["report"]["schema_version"] == "meterproof.lite_audit_report.v1"
    assert data["coverage"] == data["report"]["coverage"]
    assert data["totals"] == data["report"]["totals"]
    assert data["findings"] == data["report"]["findings"]
    if verified:
        assert data["label"] == "VERIFIED_LOCAL_SCOPE"
    else:
        assert data["label"].startswith(f"NOT VERIFIED ({verdict}")
        if unknown_label:
            assert "unknown != 0" in data["label"]
        assert '"verified": true' not in json_text

    html_text = paths[1].read_text(encoding="utf-8")
    assert "Content-Security-Policy" in html_text
    assert verdict in html_text
    assert str(inputs["case"]) not in html_text

    sarif = json.loads(paths[2].read_text(encoding="utf-8"))
    assert sarif["version"] == "2.1.0"
    assert sarif["$schema"].endswith("sarif-2.1.0.json")
    run = sarif["runs"][0]
    driver = run["tool"]["driver"]
    assert driver["name"]
    assert driver["version"]
    rules = driver["rules"]
    rule_ids = {rule["id"] for rule in rules}
    results = run["results"]
    assert len(results) == len(data["findings"]) + 1
    for result in results:
        assert result["ruleId"] in rule_ids
        assert result["level"] in {"error", "warning", "note"}
        assert result["message"]["text"]
        assert result["ruleId"] in {item["ruleId"] for item in results}
    verdict_results = [item for item in results if item["ruleId"].startswith("MP-VERDICT-")]
    assert len(verdict_results) == 1
    vr = verdict_results[0]
    assert verdict in vr["ruleId"]
    assert vr["properties"]["business_verdict"] == verdict
    assert vr["properties"]["verified"] is verified
    assert vr["properties"]["not_verified"] is (not verified)
    assert vr["properties"]["gate_passed"] is (expected_exit == 0)
    if verified:
        assert vr["level"] == "note"
    else:
        assert "NOT VERIFIED" in vr["message"]["text"]
        if unknown_label:
            assert "unknown != 0" in vr["message"]["text"]
    sarif_text = paths[2].read_text(encoding="utf-8")
    if not verified:
        _assert_no_verified_true(sarif)
        assert '"verified": true' not in sarif_text

    xml_bytes = paths[3].read_bytes()
    root = ET.fromstring(xml_bytes)
    assert root.tag == "testsuites"
    suites = list(root.findall("testsuite"))
    assert len(suites) == 1
    suite = suites[0]
    assert suite.attrib["name"] == "meterproof-lite-gate"
    assert int(suite.attrib["failures"]) == (0 if expected_exit == 0 else 1)
    assert int(suite.attrib["errors"]) == 0
    cases = suite.findall("testcase")
    assert len(cases) == len(data["findings"]) + 1
    verdict_cases = [tc for tc in cases if tc.attrib.get("classname") == "meterproof.lite.verdict"]
    assert len(verdict_cases) == 1
    vc = verdict_cases[0]
    assert verdict in vc.attrib["name"]
    if verified:
        assert "VERIFIED_LOCAL_SCOPE" in vc.attrib["name"]
        assert vc.find("failure") is None
    else:
        assert "NOT VERIFIED" in vc.attrib["name"]
        if unknown_label:
            assert "unknown != 0" in vc.attrib["name"]
        if expected_exit == 1:
            failure = vc.find("failure")
            assert failure is not None
            assert "NOT VERIFIED" in failure.attrib["message"]
    props = {
        prop.attrib["name"]: prop.attrib["value"] for prop in suite.findall("./properties/property")
    }
    assert props["business_verdict"] == verdict
    assert props["verified"] == ("true" if verified else "false")
    assert props["not_verified"] == ("false" if verified else "true")
    assert props["gate_passed"] == ("true" if expected_exit == 0 else "false")
    xml_text = xml_bytes.decode("utf-8")
    if not verified:
        assert 'name="verified" value="true"' not in xml_text
    artifacts = [
        json_text,
        html_text,
        paths[2].read_text(encoding="utf-8"),
        xml_text,
        captured.out,
        captured.err,
    ]
    for artifact in artifacts:
        assert SENTINEL not in artifact
        assert str(inputs["case"]) not in artifact


@pytest.mark.parametrize(
    ("name", "fail_on_values", "expected_exit", "label_verdict"),
    [
        ("incomplete", ["mismatch"], 0, "INCOMPLETE"),
        ("undetermined", ["mismatch", "incomplete"], 0, "UNDETERMINED"),
        ("mismatch", ["incomplete"], 0, "MISMATCH"),
        ("incomplete", ["incomplete"], 1, "INCOMPLETE"),
        ("undetermined", ["undetermined"], 1, "UNDETERMINED"),
        ("incomplete", ["mismatch", "undetermined"], 0, "INCOMPLETE"),
        ("incomplete", ["mismatch,incomplete"], 1, "INCOMPLETE"),
    ],
)
def test_gate_fail_on_policy_allows_but_never_claims_verified(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    fail_on_values: list[str],
    expected_exit: int,
    label_verdict: str,
) -> None:
    inputs = _gate_inputs(tmp_path, name)
    paths = _all_outputs(inputs["case"])
    extra: list[str] = []
    for value in fail_on_values:
        extra += ["--fail-on", value]
    extra += _output_flags(paths)
    code = main(_gate_argv(inputs, extra))
    captured = capsys.readouterr()
    assert code == expected_exit
    data = json.loads(paths[0].read_text(encoding="utf-8"))
    assert data["verified"] is False
    assert data["not_verified"] is True
    assert data["passed"] is (expected_exit == 0)
    assert data["policy_tripped"] is (expected_exit == 1)
    assert data["label"].startswith(f"NOT VERIFIED ({label_verdict}")
    if label_verdict in ("INCOMPLETE", "UNDETERMINED"):
        assert "unknown != 0" in data["label"]
        assert "unknown != 0" in captured.out
    assert "NOT VERIFIED" in captured.out
    assert data["fail_on"] == [
        item for value in fail_on_values for item in value.split(",") if item
    ]
    sarif = json.loads(paths[2].read_text(encoding="utf-8"))
    _assert_no_verified_true(sarif)
    verdict_result = next(
        result
        for result in sarif["runs"][0]["results"]
        if result["ruleId"].startswith("MP-VERDICT-")
    )
    assert verdict_result["properties"]["verified"] is False
    assert verdict_result["properties"]["not_verified"] is True
    assert verdict_result["properties"]["gate_passed"] is (expected_exit == 0)
    assert "NOT VERIFIED" in verdict_result["message"]["text"]
    xml_text = paths[3].read_text(encoding="utf-8")
    root = ET.fromstring(xml_text.encode("utf-8"))
    suite = root.find("testsuite")
    assert suite is not None
    assert int(suite.attrib["failures"]) == (0 if expected_exit == 0 else 1)
    assert "NOT VERIFIED" in xml_text
    assert 'name="verified" value="true"' not in xml_text
    for artifact in (
        paths[0].read_text(encoding="utf-8"),
        paths[1].read_text(encoding="utf-8"),
        paths[2].read_text(encoding="utf-8"),
        xml_text,
        captured.out,
        captured.err,
    ):
        assert '"verified": true' not in artifact
        assert SENTINEL not in artifact


def test_gate_invalid_config_bad_inputs_and_output_errors_exit_four(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    inputs = _gate_inputs(tmp_path, "verified")
    out = inputs["case"] / "gate.json"
    assert (
        main(
            _gate_argv(
                inputs,
                ["--fail-on", SENTINEL, "--output-json", str(out)],
            )
        )
        == 4
    )
    captured = capsys.readouterr()
    assert SENTINEL not in captured.err
    assert SENTINEL not in captured.out
    assert not out.exists()
    assert len(captured.err.strip().splitlines()) == 1

    bad_policy = write_json(
        inputs["case"],
        "bad_policy.json",
        policy(policy_version="bad"),
    )
    assert (
        main(
            [
                "gate",
                "--app-logs",
                inputs["app_logs"],
                "--provider-records",
                inputs["provider_records"],
                "--policy",
                str(tmp_path / f"{SENTINEL}-missing.json"),
                "--output-json",
                str(out),
            ]
        )
        == 4
    )
    captured = capsys.readouterr()
    assert SENTINEL not in captured.err
    assert SENTINEL not in captured.out
    assert not out.exists()
    assert len(captured.err.strip().splitlines()) == 1
    assert bad_policy

    app_bad = write_jsonl(inputs["case"], "bad_app.jsonl", [app_row(schema_version="wrong")])
    assert (
        main(
            [
                "gate",
                "--app-logs",
                app_bad,
                "--provider-records",
                inputs["provider_records"],
                "--policy",
                inputs["policy"],
                "--output-json",
                str(out),
            ]
        )
        == 4
    )
    captured = capsys.readouterr()
    assert "wrong" not in captured.err
    assert not out.exists()

    existing = inputs["case"] / "existing.json"
    existing.write_text("old", encoding="utf-8")
    assert (
        main(
            _gate_argv(
                inputs,
                [
                    "--output-json",
                    str(existing),
                    "--output-sarif",
                    str(inputs["case"] / "new.sarif"),
                ],
            )
        )
        == 4
    )
    captured = capsys.readouterr()
    assert existing.read_text(encoding="utf-8") == "old"
    assert not (inputs["case"] / "new.sarif").exists()
    assert "refusing to overwrite" in captured.err

    assert (
        main(
            _gate_argv(
                inputs,
                [
                    "--output-json",
                    inputs["app_logs"],
                    "--output-junit",
                    str(inputs["case"] / "j.xml"),
                ],
            )
        )
        == 4
    )
    captured = capsys.readouterr()
    assert "output path is an input file" in captured.err
    assert not (inputs["case"] / "j.xml").exists()

    assert main(_gate_argv(inputs, ["--output-json", ""])) == 4
    captured = capsys.readouterr()
    assert "output-json" in captured.err
    assert captured.out == ""

    bad_out = str(inputs["case"] / ("bad\n" + SENTINEL + ".json"))
    assert main(_gate_argv(inputs, ["--output-sarif", bad_out])) == 4
    captured = capsys.readouterr()
    assert SENTINEL not in captured.err
    assert "internal error" not in captured.err.lower()


def test_gate_sentinel_sweep_and_zero_sockets(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    case = tmp_path / "sentinel"
    case.mkdir()
    app = app_row(outcome="UNKNOWN_PROVIDER_OUTCOME", provider_attempt_id="att-timeout")
    app.update(
        {
            "prompt": SENTINEL,
            "completion": SENTINEL,
            "messages": [SENTINEL],
            "api_key": SENTINEL,
        }
    )
    prov = provider_row()
    prov.update(
        {
            "prompt": SENTINEL,
            "api_key": SENTINEL,
            "authorization": SENTINEL,
            "raw_body": SENTINEL,
        }
    )
    inv = invoice_row()
    inv["customer_email"] = SENTINEL
    policy_obj = policy(description="synthetic description " + SENTINEL)
    app_path = write_jsonl(case, "app.jsonl", [app])
    prov_path = write_json(case, "provider.json", [prov])
    pol_path = write_json(case, "policy.json", policy_obj)
    inv_path = write_csv(
        case,
        "invoice.csv",
        INVOICE_HEADER + ["customer_email"],
        [inv],
    )
    out_json = case / "out.json"
    out_html = case / "out.html"
    out_sarif = case / "out.sarif"
    out_junit = case / "out.xml"
    argv = [
        "gate",
        "--app-logs",
        app_path,
        "--provider-records",
        prov_path,
        "--policy",
        pol_path,
        "--invoice",
        inv_path,
        "--origin",
        "SYNTHETIC",
        "--fail-on",
        "mismatch",
        "--output-json",
        str(out_json),
        "--output-html",
        str(out_html),
        "--output-sarif",
        str(out_sarif),
        "--output-junit",
        str(out_junit),
    ]
    with _blocked_sockets():
        code = main(argv)
    captured = capsys.readouterr()
    assert code == 0
    artifacts = [
        out_json.read_text(encoding="utf-8"),
        out_html.read_text(encoding="utf-8"),
        out_sarif.read_text(encoding="utf-8"),
        out_junit.read_text(encoding="utf-8"),
        captured.out,
        captured.err,
    ]
    for artifact in artifacts:
        assert SENTINEL not in artifact
        assert str(case) not in artifact
        assert "raw_body" not in artifact
    assert "NOT VERIFIED (UNDETERMINED" in captured.out


def test_gate_outputs_are_deterministic(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    inputs = _gate_inputs(tmp_path, "undetermined")
    paths1 = tuple(inputs["case"] / f"first-{i}" for i in range(4))
    paths2 = tuple(inputs["case"] / f"second-{i}" for i in range(4))
    assert main(_gate_argv(inputs, _output_flags(paths1))) == 1
    capsys.readouterr()
    assert main(_gate_argv(inputs, _output_flags(paths2))) == 1
    capsys.readouterr()
    for a, b in zip(paths1, paths2, strict=True):
        assert Path(a).read_bytes() == Path(b).read_bytes()


def test_action_yml_structure_required_fields_no_exfiltration() -> None:
    assert ACTION.is_file()
    raw = ACTION.read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    assert isinstance(data, dict)
    assert data.get("name")
    assert data.get("description")
    inputs = data["inputs"]
    required_inputs = {
        "app-logs",
        "provider-records",
        "policy",
        "invoice",
        "partial",
        "origin",
        "fail-on",
        "output-dir",
        "emit-sarif",
        "emit-junit",
        "python-version",
    }
    assert required_inputs <= set(inputs)
    assert inputs["origin"]["default"] == "USER_LOCAL_EXPORT"
    assert inputs["fail-on"]["default"] == "any-non-verified"
    assert inputs["emit-sarif"]["default"] == "true"
    assert inputs["emit-junit"]["default"] == "true"
    assert inputs["python-version"]["default"] == "3.13"
    outputs = data["outputs"]
    assert {
        "verdict",
        "exit-code",
        "passed",
        "report-json",
        "sarif-path",
        "junit-path",
    } <= set(outputs)
    runs = data["runs"]
    assert runs["using"] == "composite"
    steps = runs["steps"]
    assert isinstance(steps, list) and steps
    gate_steps = [step for step in steps if "meterproof gate" in step.get("run", "")]
    assert len(gate_steps) == 1
    assert gate_steps[0].get("id") == "gate"
    assert gate_steps[0].get("shell")
    lowered = raw.lower()
    for forbidden in (
        "curl",
        "wget",
        "netcat",
        "scp ",
        "rsync",
        "upload-artifact",
        "gh ",
        "gsutil",
        "aws ",
    ):
        assert forbidden not in lowered
    assert "meterproof gate" in raw


def test_workflow_example_and_docs_exist_with_not_run_honesty() -> None:
    assert EXAMPLE_WORKFLOW.is_file()
    data = yaml.safe_load(EXAMPLE_WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    jobs = data["jobs"]
    assert isinstance(jobs, dict) and jobs
    first_job = next(iter(jobs.values()))
    steps = first_job["steps"]
    uses_text = "\n".join(str(step.get("uses", "")) for step in steps)
    assert "meterproof-lite-gate" in uses_text
    docs = ROOT / "docs" / "lite" / "L2_3_CI_VERIFICATION_GATE.md"
    assert docs.is_file()
    text = docs.read_text(encoding="utf-8")
    assert "NOT_RUN" in text
    assert "any-non-verified" in text
    assert "unknown != 0" in text


@pytest.mark.parametrize(
    "values",
    [
        ["mismatch,"],
        ["mismatch, , undetermined"],
        ["mismatch", ""],
        [","],
    ],
)
def test_parse_fail_on_rejects_empty_comma_tokens(values: list[str]) -> None:
    with pytest.raises(AuditError, match="fail-on: unsupported policy"):
        ci_gate.parse_fail_on(values)


def _find_bash() -> str | None:
    git = shutil.which("git")
    if git:
        git_root = Path(git).resolve().parent.parent
        for candidate in (
            git_root / "bin" / "bash.exe",
            git_root / "usr" / "bin" / "bash.exe",
        ):
            if candidate.is_file():
                return str(candidate)
    return shutil.which("bash")


def _action_gate_script() -> str:
    data = yaml.safe_load(ACTION.read_text(encoding="utf-8"))
    for step in data["runs"]["steps"]:
        if step.get("id") == "gate":
            return str(step["run"])
    raise AssertionError("gate step not found")


def _run_action_step(
    tmp_path: Path,
    inputs: dict[str, Any],
    *,
    output_dir: str,
    github_output: Path,
    partial: str = "",
    emit_sarif: str = "true",
    emit_junit: str = "true",
    runner_temp: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    bash = _find_bash()
    if bash is None:
        pytest.skip("bash is not available on PATH or via Git Bash")
    script_path = tmp_path / "action_step.sh"
    script_path.write_bytes(_action_gate_script().replace("\r\n", "\n").encode("utf-8"))
    launcher = tmp_path / "meterproof_launcher.py"
    launcher.write_text(
        "import sys\nfrom products.lite.cli import main\nraise SystemExit(main(sys.argv[1:]))\n",
        encoding="utf-8",
    )
    bash_env = tmp_path / "action_bash_env.sh"
    python_path = Path(sys.executable).as_posix()
    bash_env.write_bytes(
        f'meterproof() {{\n  "{python_path}" -B "{launcher.as_posix()}" "$@"\n}}\n'.encode()
    )
    env = os.environ.copy()
    existing_pythonpath = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        str(ROOT) if not existing_pythonpath else str(ROOT) + os.pathsep + existing_pythonpath
    )
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["BASH_ENV"] = bash_env.as_posix()
    env["GITHUB_OUTPUT"] = github_output.as_posix()
    env["RUNNER_TEMP"] = (runner_temp or tmp_path).as_posix()
    env["MP_APP_LOGS"] = Path(inputs["app_logs"]).as_posix()
    env["MP_PROVIDER_RECORDS"] = Path(inputs["provider_records"]).as_posix()
    env["MP_POLICY"] = Path(inputs["policy"]).as_posix()
    env["MP_INVOICE"] = Path(inputs["invoice"]).as_posix()
    env["MP_PARTIAL"] = partial
    env["MP_ORIGIN"] = "SYNTHETIC"
    env["MP_FAIL_ON"] = "any-non-verified"
    env["MP_OUTPUT_DIR"] = Path(output_dir).as_posix()
    env["MP_EMIT_SARIF"] = emit_sarif
    env["MP_EMIT_JUNIT"] = emit_junit
    return subprocess.run(
        [bash, script_path.as_posix()],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def _parse_github_output(path: Path) -> tuple[dict[str, str], str]:
    text = path.read_text(encoding="utf-8")
    parsed: dict[str, str] = {}
    for line in text.splitlines():
        if not line:
            continue
        key, separator, value = line.partition("=")
        assert separator == "=", line
        assert key not in parsed, line
        parsed[key] = value
    return parsed, text


def test_action_script_trims_partial_whitespace_and_emits_artifacts(tmp_path: Path) -> None:
    inputs = _gate_inputs(tmp_path, "verified")
    output_dir = tmp_path / "action-out"
    github_output = tmp_path / "github_output.txt"
    github_output.write_text("", encoding="utf-8")
    result = _run_action_step(
        tmp_path,
        inputs,
        output_dir=str(output_dir),
        github_output=github_output,
        partial="app-logs, provider-records",
    )
    assert result.returncode == 1, result.stderr
    outputs, _ = _parse_github_output(github_output)
    assert outputs["verdict"] == "INCOMPLETE"
    assert outputs["exit-code"] == "1"
    assert outputs["passed"] == "false"
    json_path = output_dir / "meterproof-lite-gate.json"
    sarif_path = output_dir / "meterproof-lite-gate.sarif"
    junit_path = output_dir / "meterproof-lite-gate.junit.xml"
    assert Path(outputs["report-json"]).resolve() == json_path.resolve()
    assert Path(outputs["sarif-path"]).resolve() == sarif_path.resolve()
    assert Path(outputs["junit-path"]).resolve() == junit_path.resolve()
    assert json_path.is_file()
    assert sarif_path.is_file()
    assert junit_path.is_file()
    assert "invalid choice" not in result.stderr


def test_action_script_bad_input_emits_empty_artifact_outputs(tmp_path: Path) -> None:
    inputs = _gate_inputs(tmp_path, "verified")
    bad_inputs = {**inputs, "policy": str(tmp_path / "missing-policy.json")}
    output_dir = tmp_path / "action-bad"
    github_output = tmp_path / "github_output.txt"
    github_output.write_text("", encoding="utf-8")
    result = _run_action_step(
        tmp_path,
        bad_inputs,
        output_dir=str(output_dir),
        github_output=github_output,
    )
    assert result.returncode == 4
    outputs, _ = _parse_github_output(github_output)
    assert outputs == {
        "verdict": "",
        "exit-code": "4",
        "passed": "false",
        "report-json": "",
        "sarif-path": "",
        "junit-path": "",
    }
    assert not (output_dir / "meterproof-lite-gate.json").exists()


def test_action_script_rerun_refuses_overwrite_without_clobbering_artifacts(
    tmp_path: Path,
) -> None:
    inputs = _gate_inputs(tmp_path, "verified")
    output_dir = tmp_path / "action-rerun"
    github_output = tmp_path / "github_output.txt"
    github_output.write_text("", encoding="utf-8")
    first = _run_action_step(
        tmp_path,
        inputs,
        output_dir=str(output_dir),
        github_output=github_output,
    )
    assert first.returncode == 0, first.stderr
    artifacts = [
        output_dir / "meterproof-lite-gate.json",
        output_dir / "meterproof-lite-gate.sarif",
        output_dir / "meterproof-lite-gate.junit.xml",
    ]
    before = [path.read_bytes() for path in artifacts]
    summary = output_dir / "meterproof-lite-gate.summary.txt"
    summary.write_bytes(b"PRIOR_SUMMARY")
    github_output.write_text("", encoding="utf-8")
    second = _run_action_step(
        tmp_path,
        inputs,
        output_dir=str(output_dir),
        github_output=github_output,
    )
    assert second.returncode == 4
    assert [path.read_bytes() for path in artifacts] == before
    assert summary.read_bytes() == b"PRIOR_SUMMARY"
    outputs, _ = _parse_github_output(github_output)
    assert outputs == {
        "verdict": "",
        "exit-code": "4",
        "passed": "false",
        "report-json": "",
        "sarif-path": "",
        "junit-path": "",
    }


@pytest.mark.parametrize("which", ["sarif", "junit"])
def test_action_script_rejects_invalid_boolean_emit_inputs(tmp_path: Path, which: str) -> None:
    inputs = _gate_inputs(tmp_path, "verified")
    output_dir = tmp_path / "action-invalid-flag"
    github_output = tmp_path / "github_output.txt"
    github_output.write_text("", encoding="utf-8")
    result = _run_action_step(
        tmp_path,
        inputs,
        output_dir=str(output_dir),
        github_output=github_output,
        emit_sarif="yes" if which == "sarif" else "true",
        emit_junit="yes" if which == "junit" else "true",
    )
    assert result.returncode == 4
    outputs, _ = _parse_github_output(github_output)
    assert outputs == {
        "verdict": "",
        "exit-code": "4",
        "passed": "false",
        "report-json": "",
        "sarif-path": "",
        "junit-path": "",
    }
    assert not (output_dir / "meterproof-lite-gate.json").exists()


def test_action_script_rejects_newline_output_dir_without_output_injection(
    tmp_path: Path,
) -> None:
    inputs = _gate_inputs(tmp_path, "verified")
    github_output = tmp_path / "github_output.txt"
    github_output.write_text("initial=ok\n", encoding="utf-8")
    bad_output_dir = str(tmp_path / "action-newline") + "\nEVIL_KEY=INJECTED"
    result = _run_action_step(
        tmp_path,
        inputs,
        output_dir=bad_output_dir,
        github_output=github_output,
    )
    assert result.returncode == 4
    assert github_output.read_text(encoding="utf-8") == "initial=ok\n"
    assert "EVIL_KEY" not in github_output.read_text(encoding="utf-8")
    assert "internal error" not in result.stderr.lower()
    assert not any(path.name.startswith("action-newline") for path in tmp_path.iterdir())
