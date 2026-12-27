"""CLI parsing, exit-code and output-file tests for Lite L1.1-L1.3."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from products.lite import engine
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


def _minimal(tmp_path: Path, **app_overrides: Any) -> list[str]:
    app = write_jsonl(tmp_path, "app.jsonl", [app_row(**app_overrides)])
    provider = write_csv(tmp_path, "provider.csv", provider_header(), [provider_row()])
    policy_path = write_json(tmp_path, "policy.json", policy())
    invoice = write_csv(tmp_path, "invoice.csv", INVOICE_HEADER, [invoice_row()])
    return [
        "audit",
        "--app-logs",
        app,
        "--provider-records",
        provider,
        "--policy",
        policy_path,
        "--invoice",
        invoice,
    ]


def test_help_exits_zero_and_states_limits(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--help"]) == 0
    out = capsys.readouterr().out
    assert "256 MiB" in out
    assert "1,000,000 rows" in out
    assert "1 MiB per record" in out
    assert main(["audit", "--help"]) == 0
    out2 = capsys.readouterr().out
    assert "256 MiB" in out2
    assert "--partial" in out2


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["bogus"],
        ["audit"],
        ["audit", "--app-logs", "a.jsonl"],
        [
            "audit",
            "--app-logs",
            "a.jsonl",
            "--provider-records",
            "p.csv",
            "--policy",
            "x.json",
            "--origin",
            "BAD",
        ],
        [
            "audit",
            "--app-logs",
            "a.jsonl",
            "--provider-records",
            "p.csv",
            "--policy",
            "x.json",
            "--partial",
            "bogus",
        ],
    ],
)
def test_usage_errors_exit_four(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(argv) == 4
    captured = capsys.readouterr()
    assert "meterproof: error:" in captured.err


def test_partial_invoice_without_invoice_exits_four(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _minimal(tmp_path)
    argv = argv[: argv.index("--invoice")]
    argv += ["--partial", "invoice"]
    assert main(argv) == 4
    assert "--partial invoice requires --invoice" in capsys.readouterr().err


def test_cli_exit_codes_for_verified_mismatch_and_undetermined(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _minimal(tmp_path)
    assert main(argv) == 0
    summary = capsys.readouterr().out
    assert "business_verdict=VERIFIED_LOCAL_SCOPE" in summary
    assert "exit=0" in summary

    mismatch_dir = tmp_path / "mismatch"
    mismatch_dir.mkdir()
    argv = _minimal(mismatch_dir)
    invoice_index = argv.index("--invoice") + 1
    write_csv(
        mismatch_dir,
        "invoice.csv",
        INVOICE_HEADER,
        [invoice_row(invoice_amount="0.06")],
    )
    assert argv[invoice_index].endswith("invoice.csv")
    assert main(argv) == 2
    assert "business_verdict=MISMATCH" in capsys.readouterr().out

    timeout_dir = tmp_path / "timeout"
    timeout_dir.mkdir()
    app = write_jsonl(
        timeout_dir,
        "app.jsonl",
        [app_row(outcome="UNKNOWN_PROVIDER_OUTCOME", provider_attempt_id="att-timeout")],
    )
    provider = write_csv(
        timeout_dir,
        "provider.csv",
        provider_header(),
        [provider_row(provider_attempt_id="att-other")],
    )
    policy_path = write_json(timeout_dir, "policy.json", policy())
    invoice = write_csv(timeout_dir, "invoice.csv", INVOICE_HEADER, [invoice_row()])
    argv = [
        "audit",
        "--app-logs",
        app,
        "--provider-records",
        provider,
        "--policy",
        policy_path,
        "--invoice",
        invoice,
    ]
    assert main(argv) == 3
    assert "business_verdict=UNDETERMINED" in capsys.readouterr().out


def test_cli_contract_error_exit_four_without_echoing_values(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _minimal(tmp_path, schema_version="SECRET-SENTINEL-VALUE")
    assert main(argv) == 4
    captured = capsys.readouterr()
    assert "unsupported schema_version" in captured.err
    assert "SECRET-SENTINEL-VALUE" not in captured.err
    assert "SECRET-SENTINEL-VALUE" not in captured.out


def test_unexpected_internal_error_is_one_line_without_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _minimal(tmp_path)

    def boom(*_: Any, **__: Any) -> Any:
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(engine, "audit_files", boom)
    assert main(argv) == 4
    captured = capsys.readouterr()
    assert captured.err.strip() == "meterproof: internal error"
    assert "Traceback" not in captured.err
    assert "secret internal detail" not in captured.err


def test_output_files_written_and_refuse_overwrite_and_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _minimal(tmp_path)
    out_json = tmp_path / "out" / "report.json"
    out_html = tmp_path / "out" / "report.html"
    out_json.parent.mkdir()
    argv += ["--output-json", str(out_json), "--output-html", str(out_html)]
    assert main(argv) == 0
    assert capsys.readouterr().out == ""
    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert data["business_verdict"] == "VERIFIED_LOCAL_SCOPE"
    html = out_html.read_text(encoding="utf-8")
    assert "Content-Security-Policy" in html
    assert "VERIFIED_LOCAL_SCOPE" in html
    # Existing output is refused and unchanged.
    before = out_json.read_bytes()
    assert main(argv) == 4
    assert out_json.read_bytes() == before
    assert "refusing to overwrite" in capsys.readouterr().err
    # Writing onto an input is refused.
    argv2 = _minimal(tmp_path / "case2")
    app_path = argv2[argv2.index("--app-logs") + 1]
    assert main(argv2 + ["--output-json", app_path]) == 4
    assert "output path is an input file" in capsys.readouterr().err


def test_failed_run_leaves_no_report_or_temp_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _minimal(tmp_path, outcome="BOGUS")
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    assert (
        main(
            argv
            + ["--output-json", str(out_dir / "r.json"), "--output-html", str(out_dir / "r.html")]
        )
        == 4
    )
    assert list(out_dir.iterdir()) == []
    capsys.readouterr()


def test_output_path_error_leaves_no_temp_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _minimal(tmp_path)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    existing = out_dir / "r.html"
    existing.write_text("old", encoding="utf-8")
    assert (
        main(argv + ["--output-json", str(out_dir / "r.json"), "--output-html", str(existing)]) == 4
    )
    assert sorted(p.name for p in out_dir.iterdir()) == ["r.html"]
    assert existing.read_text(encoding="utf-8") == "old"
    capsys.readouterr()


def test_cli_output_deterministic_and_html_escaped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = '<script>alert(1)</script> "quoted" =SUM(1) https://evil.invalid/x'
    argv = _minimal(tmp_path)
    policy_path = argv[argv.index("--policy") + 1]
    write_json(tmp_path, "policy.json", policy(policy_version=payload))
    assert argv[argv.index("--policy") + 1] == policy_path
    out1 = tmp_path / "a.json"
    out2 = tmp_path / "b.json"
    html = tmp_path / "a.html"
    assert main(argv + ["--output-json", str(out1), "--output-html", str(html)]) == 0
    assert main(argv + ["--output-json", str(out2)]) == 0
    assert out1.read_bytes() == out2.read_bytes()
    html_text = html.read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in html_text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text
    assert 'href="http' not in html_text
    assert 'src="http' not in html_text
    capsys.readouterr()
