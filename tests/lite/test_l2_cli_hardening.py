"""WAVE-14 Phase 0 CLI hardening tests (WAVE-11 FIX3 minor notes #1 and #3)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from products.lite import _adapter_io, _local_output
from products.lite._adapter_io import AuditError, _validate_local_path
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

SENTINEL = "SECRET-PHASE0-SENTINEL-98765"


def _minimal_audit(tmp_path: Path) -> list[str]:
    app = write_jsonl(tmp_path, "app.jsonl", [app_row()])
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


@pytest.mark.parametrize(
    "bad_output",
    [
        "\\\\SECRET-PHASE0-UNC\\share\\" + SENTINEL + ".json",
        "//SECRET-PHASE0-UNC/share/" + SENTINEL + ".json",
        "\\\\?\\C:\\SECRET-PHASE0-UNC\\" + SENTINEL + ".json",
        SENTINEL + "\nsecret.json",
        "bad\tsecret-" + SENTINEL + ".json",
    ],
)
def test_output_paths_reject_unc_device_and_control_before_touching(
    tmp_path: Path,
    bad_output: str,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    argv = _minimal_audit(tmp_path)

    def _no_touch_unc(self: Path) -> bool:
        text = str(self)
        if "SECRET-PHASE0-UNC" in text:
            raise AssertionError("UNC/device path must not be touched before validation")
        return False

    monkeypatch.setattr(Path, "is_dir", _no_touch_unc)
    assert main(argv + ["--output-json", bad_output]) == 4
    captured = capsys.readouterr()
    lines = captured.err.strip().splitlines()
    assert len(lines) == 1
    assert all(ch.isprintable() for ch in lines[0])
    assert "internal error" not in lines[0].lower()
    assert SENTINEL not in captured.err
    assert SENTINEL not in captured.out
    # No output artifact created in the repository test folder.
    assert list(tmp_path.iterdir()) == [
        tmp_path / "app.jsonl",
        tmp_path / "provider.csv",
        tmp_path / "policy.json",
        tmp_path / "invoice.csv",
    ] or sorted(p.name for p in tmp_path.iterdir()) == [
        "app.jsonl",
        "invoice.csv",
        "policy.json",
        "provider.csv",
    ]


@pytest.mark.parametrize(
    "bad_output",
    [
        "NUL.json",
        "CON.json",
        "COM1.csv",
        "LPT9.log",
        "\\\\" + SENTINEL + "\\share\\out.json",
        SENTINEL + "\nsecret.json",
    ],
)
def test_output_paths_reject_device_names_and_control_chars_directly(
    tmp_path: Path,
    bad_output: str,
) -> None:
    candidate = bad_output
    if bad_output in {"NUL.json", "CON.json", "COM1.csv", "LPT9.log"}:
        candidate = str(tmp_path / bad_output)
    with pytest.raises(AuditError) as exc_info:
        _validate_local_path(candidate, "output-json")
    message = str(exc_info.value)
    assert "\n" not in message
    assert SENTINEL not in message
    assert "internal error" not in message.lower()


def test_output_paths_reject_device_names_and_control_chars_via_cli(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    argv = _minimal_audit(tmp_path)
    for flag in ("--output-json", "--output-html"):
        for bad_output in (
            str(tmp_path / "NUL.json"),
            str(tmp_path / "CON.json"),
            str(tmp_path / ("bad\n" + SENTINEL + ".json")),
        ):
            assert main(argv + [flag, bad_output]) == 4
            captured = capsys.readouterr()
            err = captured.err.strip()
            assert len(err.splitlines()) == 1
            assert all(ch.isprintable() for ch in err)
            assert "internal error" not in err.lower()
            assert SENTINEL not in err
            assert SENTINEL not in captured.out


def test_unknown_subcommand_uses_clean_wording_without_leaking(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main([SENTINEL]) == 4
    captured = capsys.readouterr()
    err = captured.err.strip()
    assert err == "meterproof: error: unknown command: invalid choice"
    assert "argument argument" not in err
    assert SENTINEL not in captured.err
    assert SENTINEL not in captured.out
    assert len(err.splitlines()) == 1
    assert all(ch.isprintable() for ch in err)


def test_valid_output_paths_remain_supported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _minimal_audit(tmp_path)
    out_json = tmp_path / "out.json"
    out_html = tmp_path / "out.html"
    assert main(argv + ["--output-json", str(out_json), "--output-html", str(out_html)]) == 0
    assert out_json.is_file()
    assert out_html.is_file()
    capsys.readouterr()


def test_validate_local_path_accepts_normal_relative_and_absolute_paths(tmp_path: Path) -> None:
    _adapter_io._validate_local_path(str(tmp_path / "ok.json"), "output-json")
    _adapter_io._validate_local_path("relative/ok.json", "app_logs")
    _adapter_io._validate_local_path("./foo.json", "output-json")
    _adapter_io._validate_local_path("../foo.json", "output-json")
    _adapter_io._validate_local_path("C:\\dir\\foo.json", "output-json")
    _adapter_io._validate_local_path("foo/bar.json", "output-json")


def test_write_outputs_preserves_preexisting_target_when_replace_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    victim = tmp_path / "victim.json"
    victim.write_bytes(b"ORIGINAL_VICTIM")

    def _fail_replace(_src: object, _dst: object) -> None:
        raise PermissionError("race")

    monkeypatch.setattr(os.path, "lexists", lambda _path: False)
    monkeypatch.setattr(os, "replace", _fail_replace)
    with pytest.raises(AuditError) as exc_info:
        _local_output.write_outputs([("output", str(victim), b"NEW_BYTES")])
    message = str(exc_info.value)
    assert message == "output: failed to write output file"
    assert "\n" not in message
    assert "race" not in message
    assert victim.exists()
    assert victim.read_bytes() == b"ORIGINAL_VICTIM"
    assert list(tmp_path.glob(".meterproof-lite-*.tmp")) == []


@pytest.mark.parametrize(
    ("bad_name", "expected_error"),
    [
        ("CON .json", "device paths are not supported"),
        ("NUL .txt", "device paths are not supported"),
        ("CON .dir", "device paths are not supported"),
        ("trail.json.", "trailing dots and spaces are not supported"),
        ("ads.json:hidden", "alternate data streams and invalid drive paths are not supported"),
        ("C:relative.json", "alternate data streams and invalid drive paths are not supported"),
    ],
)
def test_validate_local_path_rejects_windows_bypass_variants(
    tmp_path: Path, bad_name: str, expected_error: str
) -> None:
    candidate = bad_name if bad_name == "C:relative.json" else str(tmp_path / bad_name)
    with pytest.raises(AuditError) as exc_info:
        _validate_local_path(candidate, "output-json")
    message = str(exc_info.value)
    assert expected_error in message
    assert "\n" not in message
    assert "internal error" not in message.lower()


@pytest.mark.parametrize("command", ["audit", "convert", "gate"])
@pytest.mark.parametrize(
    ("bad_name", "expected_error"),
    [
        ("CON .json", "device paths are not supported"),
        ("NUL .txt", "device paths are not supported"),
        ("CON .dir", "device paths are not supported"),
        ("trail.json.", "trailing dots and spaces are not supported"),
        ("ads.json:hidden", "alternate data streams and invalid drive paths are not supported"),
        ("C:relative.json", "alternate data streams and invalid drive paths are not supported"),
    ],
)
def test_cli_rejects_windows_path_bypass_variants_without_stray_files(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    bad_name: str,
    expected_error: str,
) -> None:
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    audit_argv = _minimal_audit(inputs)
    bad_arg = bad_name if bad_name == "C:relative.json" else str(work / bad_name)
    if command == "audit":
        argv = audit_argv + ["--output-json", bad_arg]
    elif command == "gate":
        argv = ["gate", *audit_argv[1:], "--output-json", bad_arg]
    else:
        fixture = write_json(
            inputs,
            "openrouter.json",
            {
                "format": "openrouter_generations.v1",
                "records": [
                    {
                        "id": "g-1",
                        "model": "m",
                        "created_at": "2026-11-15T10:00:00Z",
                        "total_cost": "0.01",
                    }
                ],
            },
        )
        argv = [
            "convert",
            "--format",
            "openrouter-generations",
            "--target",
            "provider-records",
            "--input",
            fixture,
            "--output",
            bad_arg,
        ]
    before_inputs = sorted(path.name for path in inputs.iterdir())
    monkeypatch.chdir(work)
    assert main(argv) == 4
    captured = capsys.readouterr()
    err = captured.err.strip()
    assert len(err.splitlines()) == 1
    assert all(ch.isprintable() for ch in err)
    assert "internal error" not in err.lower()
    assert expected_error in err
    assert captured.out == ""
    assert list(work.iterdir()) == []
    assert sorted(path.name for path in inputs.iterdir()) == before_inputs


def test_playground_unknown_subcommand_uses_clean_wording(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["playground", SENTINEL]) == 4
    captured = capsys.readouterr()
    err = captured.err.strip()
    assert err == "meterproof: error: unknown command: invalid choice"
    assert "argument argument" not in err
    assert SENTINEL not in captured.err
    assert SENTINEL not in captured.out
    assert len(err.splitlines()) == 1
    assert all(ch.isprintable() for ch in err)
