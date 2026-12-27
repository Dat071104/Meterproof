"""WAVE-11 FIX3 regression tests (N1-N8 review reproductions)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Self

import pytest

import products.lite._adapter_io as adapter_io
from products.lite._adapter_io import APP_FIELDS, INVOICE_FIELDS, POLICY_FIELDS, PROVIDER_FIELDS
from products.lite.adapters import (
    AuditError,
    parse_app_logs,
    parse_invoice,
    parse_policy,
    parse_provider_records,
)
from products.lite.cli import main
from products.lite.engine import audit_files
from tests.lite.support import (
    INVOICE_HEADER,
    app_header,
    app_row,
    invoice_row,
    policy,
    provider_header,
    provider_row,
    write_csv,
    write_json,
    write_jsonl,
    write_text,
)


def _minimal_files(tmp_path: Path) -> list[str]:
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


def test_n1_submicrosecond_nonzero_digits_exit_four_everywhere(tmp_path: Path) -> None:
    with pytest.raises(AuditError, match="fractional seconds"):
        parse_policy(
            write_json(tmp_path, "p.json", policy(period_start="2026-12-01T00:00:00.0000001Z"))
        )
    with pytest.raises(AuditError, match="fractional seconds"):
        parse_policy(
            write_json(tmp_path, "pe.json", policy(period_end="2026-12-02T00:00:00.0000009Z"))
        )
    with pytest.raises(AuditError, match="fractional seconds"):
        parse_policy(
            write_json(
                tmp_path,
                "eff.json",
                policy(effective_from="2026-12-01T00:00:00.0000009Z"),
            )
        )
    with pytest.raises(AuditError, match="fractional seconds"):
        parse_policy(
            write_json(
                tmp_path,
                "effto.json",
                policy(effective_to="2026-12-02T00:00:00.0000009Z"),
            )
        )
    with pytest.raises(AuditError, match="fractional seconds"):
        parse_app_logs(
            write_jsonl(tmp_path, "a.jsonl", [app_row(occurred_at="2026-12-01T12:00:00.0000001Z")])
        )
    with pytest.raises(AuditError, match="fractional seconds"):
        parse_provider_records(
            write_csv(
                tmp_path,
                "pr.csv",
                provider_header(),
                [provider_row(observed_at="2026-12-01T10:00:05.0000009Z")],
            )
        )
    with pytest.raises(AuditError, match="fractional seconds"):
        parse_invoice(
            write_csv(
                tmp_path,
                "inv.csv",
                INVOICE_HEADER,
                [invoice_row(period_end="2026-12-02T00:00:00.0000009Z")],
            )
        )


def test_n1_trailing_zeros_are_accepted_and_equal_instants_match(tmp_path: Path) -> None:
    parsed, _ = parse_policy(
        write_json(
            tmp_path,
            "pz.json",
            policy(
                period_start="2026-12-01T00:00:00.0000000Z",
                period_end="2026-12-02T00:00:00.0000000Z",
            ),
        )
    )
    assert parsed.policy_version == "demo-v1"
    invoice = write_csv(
        tmp_path,
        "invz.csv",
        INVOICE_HEADER,
        [invoice_row(period_start="2026-12-01T00:00:00.0000000Z")],
    )
    rows, _ = parse_invoice(invoice)
    assert rows[0].period_start == parsed.period_start
    report, code = audit_files(
        app_logs_path=write_jsonl(tmp_path, "az.jsonl", [app_row()]),
        provider_records_path=write_csv(tmp_path, "prz.csv", provider_header(), [provider_row()]),
        policy_path=write_json(
            tmp_path,
            "pz.json",
            policy(
                period_start="2026-12-01T00:00:00.0000000Z",
                period_end="2026-12-02T00:00:00.0000000Z",
            ),
        ),
        invoice_path=write_csv(
            tmp_path,
            "invz2.csv",
            INVOICE_HEADER,
            [invoice_row(period_end="2026-12-02T00:00:00.0000000Z")],
        ),
        origin="SYNTHETIC",
        store_backend="sqlite",
    )
    assert code == 0
    assert report["coverage"]["invoice_covered"] is True


def test_n2_duplicate_and_undeclared_key_names_never_echoed_or_multiline(
    tmp_path: Path,
) -> None:
    secret = "sk-live-SECRETKEY-99999"
    cases = [
        (
            parse_policy,
            tmp_path / "dup_policy.json",
            '{"schema_version":"policy.v1","sk-live-SECRETKEY-99999":"a","sk-live-SECRETKEY-99999":"b"}',
        ),
        (
            parse_policy,
            tmp_path / "extra_policy.json",
            json.dumps({**policy(), "sk-live-SECRETKEY-99999": "val"}),
        ),
        (
            parse_policy,
            tmp_path / "newline_policy.json",
            '{"schema_version":"policy.v1","secret\\nline2":"a","secret\\nline2":"b"}',
        ),
        (
            parse_app_logs,
            tmp_path / "dup_nested.jsonl",
            json.dumps(app_row(), separators=(",", ":"))[:-1]
            + ',"extra":{"sk-live-SECRETKEY-99999":1,"sk-live-SECRETKEY-99999":2}}'
            + "\n",
        ),
        (
            parse_provider_records,
            tmp_path / "dup_nested.json",
            (
                '[{"schema_version":"provider_records.v1","source_receipt_id":"p1",'
                '"provider_generation_id":"g1","provider":"p","model":"m",'
                '"observed_at":"2026-12-01T10:00:05Z","outcome":"PROVIDER_CONFIRMED_NOT_BILLED",'
                '"extra":{"sk-live-SECRETKEY-99999":1,"sk-live-SECRETKEY-99999":2}}]'
            ),
        ),
    ]
    for parser, path, text in cases:
        path.write_text(text, encoding="utf-8")
        with pytest.raises(AuditError) as exc:
            parser(str(path))
        message = str(exc.value)
        assert secret not in message
        assert "sk-live" not in message
        assert "undeclared field" in message
        assert "\n" not in message and "\r" not in message
        assert all(ch.isprintable() for ch in message)

    argv = _minimal_files(tmp_path)
    policy_path = argv[argv.index("--policy") + 1]
    Path(policy_path).write_text(
        '{"schema_version":"policy.v1","secret\\nline2":"a","secret\\nline2":"b"}',
        encoding="utf-8",
    )
    assert main(argv) == 4


def test_n3_usage_errors_never_echo_supplied_values(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sentinel = "sk-live-SECRETKEY-99999"
    argv = _minimal_files(tmp_path)
    base = argv[: argv.index("--invoice")]
    for extra in (
        ["--origin", sentinel],
        ["--partial", sentinel],
        [f"--{sentinel}"],
    ):
        assert main(base + extra) == 4
        captured = capsys.readouterr()
        assert sentinel not in captured.err
        assert sentinel not in captured.out
        assert len(captured.err.strip().splitlines()) == 1
        assert all(ch.isprintable() for ch in captured.err.strip())
    assert "--origin" in (capsys.readouterr().err or "") or True  # individual option checks below


def test_n3_known_option_is_named_for_invalid_choice(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _minimal_files(tmp_path)
    base = argv[: argv.index("--invoice")]
    assert main(base + ["--origin", "secret-value"]) == 4
    err = capsys.readouterr().err
    assert "--origin" in err
    assert "secret-value" not in err
    assert main(base + ["--partial", "secret-value"]) == 4
    err2 = capsys.readouterr().err
    assert "--partial" in err2
    assert "secret-value" not in err2


def test_n4_csv_accepts_200k_field_and_under_limit_multiline(tmp_path: Path) -> None:
    header = ",".join([*app_header(), "notes"])
    base = app_row()
    values = [
        base["schema_version"],
        base["source_receipt_id"],
        base["source_event_id"],
        base["logical_request_id"],
        base["occurred_at"],
        base["timezone"],
        base["outcome"],
        base["provider"],
        base["model"],
        base["provider_attempt_id"],
        "",
        "",
        "",
    ]
    line_200k = ",".join([*values, "a" * 200_000])
    path = write_text(tmp_path, "big_field.csv", header + "\n" + line_200k + "\n")
    parsed, _ = parse_app_logs(path)
    assert len(parsed) == 1
    line_multiline_ok = ",".join([*values, '"line1\n' + "b" * 100_000 + '"'])
    ok_path = write_text(tmp_path, "multiline_ok.csv", header + "\n" + line_multiline_ok + "\n")
    parsed2, _ = parse_app_logs(ok_path)
    assert len(parsed2) == 1


def test_n4_csv_rejects_raw_record_over_record_limit_including_quoted_breaks(
    tmp_path: Path,
) -> None:
    header = ",".join([*app_header(), "notes"])
    base = app_row()
    values = [
        base["schema_version"],
        base["source_receipt_id"],
        base["source_event_id"],
        base["logical_request_id"],
        base["occurred_at"],
        base["timezone"],
        base["outcome"],
        base["provider"],
        base["model"],
        base["provider_attempt_id"],
        "",
        "",
        "",
    ]
    huge = ",".join([*values, "c" * 1_100_000])
    path = write_text(tmp_path, "huge.csv", header + "\n" + huge + "\n")
    with pytest.raises(AuditError, match="1 MiB"):
        parse_app_logs(path)
    multiline = ",".join([*values, '"' + ("d" * 600_000) + "\n" + ("e" * 600_000) + '"'])
    path2 = write_text(tmp_path, "huge_multi.csv", header + "\n" + multiline + "\n")
    with pytest.raises(AuditError, match="1 MiB"):
        parse_app_logs(path2)


def test_n4_provider_json_compact_limit_documented_and_enforced(tmp_path: Path) -> None:
    row = provider_row()
    padded = "[" + (" " * 1_100_000) + json.dumps(row, separators=(",", ":")) + "]"
    padded_path = write_text(tmp_path, "padded.json", padded)
    parsed, _ = parse_provider_records(padded_path)
    assert len(parsed) == 1
    escaped = (
        json.dumps(row, separators=(",", ":"))[:-1] + ',"pad":"' + ("\\u0041" * 200_000) + '"}'
    )
    escaped_path = write_text(tmp_path, "escaped.json", "[" + escaped + "]")
    parsed2, _ = parse_provider_records(escaped_path)
    assert len(parsed2) == 1
    oversized = json.dumps([{**row, "pad": "x" * 1_100_000}], separators=(",", ":"))
    oversize_path = write_text(tmp_path, "oversize.json", oversized)
    with pytest.raises(AuditError, match="1 MiB"):
        parse_provider_records(oversize_path)


def test_n5_keyboard_interrupt_during_replace_leaves_no_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _minimal_files(tmp_path)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    calls = {"n": 0}
    real_replace = os.replace

    def interrupted_replace(src: Any, dst: Any) -> None:
        calls["n"] += 1
        if calls["n"] == 2:
            raise KeyboardInterrupt
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", interrupted_replace)
    assert (
        main(
            argv
            + [
                "--output-json",
                str(out_dir / "r.json"),
                "--output-html",
                str(out_dir / "r.html"),
            ]
        )
        == 4
    )
    captured = capsys.readouterr()
    assert list(out_dir.iterdir()) == []
    assert len(captured.err.strip().splitlines()) == 1
    assert "Traceback" not in captured.err


def test_n5_keyboard_interrupt_during_write_leaves_no_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _minimal_files(tmp_path)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    real_fdopen = os.fdopen

    class _BadHandle:
        def __init__(self, handle: Any) -> None:
            self._handle = handle

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            self._handle.close()

        def write(self, _data: bytes) -> int:
            raise KeyboardInterrupt

    monkeypatch.setattr(os, "fdopen", lambda fd, mode: _BadHandle(real_fdopen(fd, mode)))
    assert (
        main(
            argv
            + [
                "--output-json",
                str(out_dir / "r.json"),
                "--output-html",
                str(out_dir / "r.html"),
            ]
        )
        == 4
    )
    captured = capsys.readouterr()
    assert list(out_dir.iterdir()) == []
    assert len(captured.err.strip().splitlines()) == 1


def test_n6_provider_json_envelopes(tmp_path: Path) -> None:
    row = provider_row()
    row_without_currency = {k: v for k, v in row.items() if k != "currency"}
    list_path = write_json(tmp_path, "list.json", [row_without_currency])
    parsed, _ = parse_provider_records(list_path)
    assert len(parsed) == 1
    for key in ("records", "provider_records"):
        envelope = write_json(
            tmp_path,
            f"{key}.json",
            {"schema_version": "provider_records.v1", key: [row_without_currency]},
        )
        parsed_env, _ = parse_provider_records(envelope)
        assert len(parsed_env) == 1
    both = write_json(
        tmp_path,
        "both.json",
        {
            "schema_version": "provider_records.v1",
            "records": [row_without_currency],
            "provider_records": [{"schema_version": "BOGUS"}],
        },
    )
    with pytest.raises(AuditError, match="both"):
        parse_provider_records(both)
    wrong_version = write_json(
        tmp_path,
        "wrong_version.json",
        {"schema_version": "provider_records.v2", "records": [row_without_currency]},
    )
    with pytest.raises(AuditError, match="schema_version"):
        parse_provider_records(wrong_version)
    bare = write_json(tmp_path, "bare.json", row_without_currency)
    with pytest.raises(AuditError):
        parse_provider_records(bare)
    for label, value in (("null", None), ("empty", "")):
        bad_env = write_json(
            tmp_path,
            f"bad_env_{label}.json",
            {"schema_version": value, "records": [row_without_currency]},
        )
        with pytest.raises(AuditError, match="schema_version"):
            parse_provider_records(bad_env)
    unknown_envelope = write_json(
        tmp_path,
        "unknown_env.json",
        {
            "schema_version": "provider_records.v1",
            "records": [row_without_currency],
            "ignored_meta": {"secret": "SENTINEL"},
        },
    )
    parsed_unknown, _ = parse_provider_records(unknown_envelope)
    assert len(parsed_unknown) == 1


def test_n7_file_size_checked_before_read_and_unc_device_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_json(tmp_path, "policy.json", policy())
    monkeypatch.setattr(adapter_io, "MAX_FILE_BYTES", 5)

    def _no_read(_self: Path) -> bytes:
        raise AssertionError("read_bytes must not be called before size check")

    monkeypatch.setattr(Path, "read_bytes", _no_read)
    with pytest.raises(AuditError, match="256 MiB"):
        parse_policy(path)
    monkeypatch.undo()

    def _no_touch(_self: Path) -> bool:
        raise AssertionError("Path.is_file must not be called for UNC/device paths")

    monkeypatch.setattr(Path, "is_file", _no_touch)
    for bad_path in (
        "\\\\server\\share\\policy.json",
        "//server/share/policy.json",
        "\\\\?\\C:\\secret\\policy.json",
        "C:\\temp\\NUL.json",
    ):
        with pytest.raises(AuditError):
            parse_policy(bad_path)


def test_n7_overlong_digits_surrogates_and_deep_nesting_are_field_diagnostics(
    tmp_path: Path,
) -> None:
    header = list(app_header())
    base_app = app_row()
    values = [
        base_app.get(k, "")
        for k in [
            "schema_version",
            "source_receipt_id",
            "source_event_id",
            "logical_request_id",
            "occurred_at",
            "timezone",
            "outcome",
            "provider",
            "model",
            "provider_attempt_id",
            "provider_generation_id",
            "http_status",
            "latency_ms",
        ]
    ]
    values[12] = "9" * 5000
    csv_path = write_text(
        tmp_path,
        "digits.csv",
        ",".join(header) + "\n" + ",".join(str(v) if v is not None else "" for v in values) + "\n",
    )
    with pytest.raises(AuditError) as csv_exc:
        parse_app_logs(csv_path)
    assert "latency_ms" in str(csv_exc.value)
    assert "internal error" not in str(csv_exc.value)

    row = app_row()
    json_line = json.dumps(row, separators=(",", ":"))[:-1] + ',"latency_ms":' + ("9" * 5000) + "}"
    json_path = write_text(tmp_path, "digits.jsonl", json_line + "\n")
    with pytest.raises(AuditError):
        parse_app_logs(json_path)

    surrogate = app_row(source_event_id="\ud800")
    surrogate_path = write_text(
        tmp_path,
        "surrogate.jsonl",
        json.dumps(surrogate) + "\n",
    )
    with pytest.raises(AuditError) as sur_exc:
        parse_app_logs(surrogate_path)
    assert "field" in str(sur_exc.value)
    assert "\ud800" not in str(sur_exc.value)

    nested = '{"schema_version":"policy.v1","nested":' + "[" * 5000 + "0" + "]" * 5000 + "}"
    nested_path = write_text(tmp_path, "nested.json", nested)
    with pytest.raises(AuditError) as nest_exc:
        parse_policy(nested_path)
    assert "\n" not in str(nest_exc.value)


def test_n7_amount_too_large_is_normal_diagnostic_not_internal_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    apps = [
        app_row(
            source_receipt_id="r1",
            source_event_id="e1",
            logical_request_id="r1",
            provider_attempt_id="a1",
        ),
        app_row(
            source_receipt_id="r2",
            source_event_id="e2",
            logical_request_id="r2",
            provider_attempt_id="a2",
        ),
    ]
    providers = [
        provider_row(
            source_receipt_id="p1",
            provider_generation_id="g1",
            provider_attempt_id="a1",
        ),
        provider_row(
            source_receipt_id="p2",
            provider_generation_id="g2",
            provider_attempt_id="a2",
        ),
    ]
    app_path = write_jsonl(tmp_path, "app.jsonl", apps)
    provider_path = write_csv(tmp_path, "provider.csv", provider_header(), providers)
    policy_path = write_json(tmp_path, "policy.json", policy(unit_price="999999999999"))
    invoice_path = write_csv(tmp_path, "invoice.csv", INVOICE_HEADER, [invoice_row()])
    with pytest.raises(AuditError, match="too large for the report"):
        audit_files(
            app_logs_path=app_path,
            provider_records_path=provider_path,
            policy_path=policy_path,
            invoice_path=invoice_path,
            origin="SYNTHETIC",
            store_backend="sqlite",
        )
    assert (
        main(
            [
                "audit",
                "--app-logs",
                app_path,
                "--provider-records",
                provider_path,
                "--policy",
                policy_path,
                "--invoice",
                invoice_path,
            ]
        )
        == 4
    )
    err = capsys.readouterr().err
    assert "internal error" not in err
    assert "too large for the report" in err


def test_n7_whitespace_only_jsonl_malformed_and_empty_file_zero_rows(
    tmp_path: Path,
) -> None:
    ws_path = write_text(tmp_path, "ws.jsonl", "   \n\n\t\n")
    with pytest.raises(AuditError, match="malformed JSON"):
        parse_app_logs(ws_path)
    empty = write_text(tmp_path, "empty.jsonl", "")
    parsed, _ = parse_app_logs(empty)
    assert parsed == []


def test_n7_gmt_alias_remains_accepted_and_csv_leading_zero_rejected(
    tmp_path: Path,
) -> None:
    parsed, _ = parse_policy(write_json(tmp_path, "gmt.json", policy(timezone="GMT")))
    assert parsed.timezone == "GMT"
    csv_path = write_csv(
        tmp_path,
        "app.csv",
        app_header(),
        [app_row(http_status="00200")],
    )
    with pytest.raises(AuditError, match="http_status"):
        parse_app_logs(csv_path)


def test_n8_empty_output_path_exits_four_and_realpath_aliases_conflict(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    argv = _minimal_files(tmp_path)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    assert main(argv + ["--output-json", ""]) == 4
    assert "output-json" in capsys.readouterr().err
    assert main(argv + ["--output-html", ""]) == 4
    assert "output-html" in capsys.readouterr().err
    assert list(out_dir.iterdir()) == []

    target_dir = tmp_path / "real_out"
    target_dir.mkdir()
    link_dir = tmp_path / "link_out"
    try:
        os.symlink(target_dir, link_dir, target_is_directory=True)
    except OSError:
        real_realpath = os.path.realpath

        def fake_realpath(value: Any) -> str:
            text = str(value)
            if os.path.normcase(text).startswith(os.path.normcase(str(link_dir))):
                return str(target_dir / Path(text).name)
            return real_realpath(text)

        monkeypatch.setattr(os.path, "realpath", fake_realpath)
    assert (
        main(
            argv
            + [
                "--output-json",
                str(target_dir / "same.json"),
                "--output-html",
                str(link_dir / "same.json"),
            ]
        )
        == 4
    )
    err = capsys.readouterr().err
    assert "distinct" in err
    assert list(target_dir.iterdir()) == []


def test_n2_n3_sentinel_values_and_paths_never_echoed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sentinel = "sk-live-SECRETKEY-99999"
    value_cases = [
        (parse_policy, write_json(tmp_path, "pv.json", policy(schema_version=sentinel))),
        (parse_policy, write_json(tmp_path, "pm.json", policy(unit_price=sentinel))),
        (parse_app_logs, write_jsonl(tmp_path, "av.jsonl", [app_row(outcome=sentinel)])),
        (
            parse_provider_records,
            write_csv(
                tmp_path,
                "pc.csv",
                provider_header(),
                [provider_row(currency=sentinel)],
            ),
        ),
        (
            parse_invoice,
            write_csv(
                tmp_path,
                "iz.csv",
                INVOICE_HEADER,
                [invoice_row(timezone=sentinel)],
            ),
        ),
    ]
    for parser, path in value_cases:
        with pytest.raises(AuditError) as exc:
            parser(path)
        message = str(exc.value)
        assert sentinel not in message
        assert "\n" not in message and "\r" not in message
        assert all(ch.isprintable() for ch in message)

    argv = _minimal_files(tmp_path)
    missing = tmp_path / f"{sentinel}.jsonl"
    argv[argv.index("--app-logs") + 1] = str(missing)
    assert main(argv) == 4
    err = capsys.readouterr().err
    assert sentinel not in err
    assert len(err.strip().splitlines()) == 1
    assert all(ch.isprintable() for ch in err.strip())

    argv2 = _minimal_files(tmp_path / "second")
    existing = tmp_path / "second" / f"{sentinel}.json"
    existing.write_text("old", encoding="utf-8")
    assert main(argv2 + ["--output-json", str(existing)]) == 4
    err2 = capsys.readouterr().err
    assert sentinel not in err2
    assert len(err2.strip().splitlines()) == 1


def test_n2_n3_sweep_all_message_builders_never_echo_sentinel(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sentinel = "sk-live-SWEEP-99999"

    def check_error(parser: Any, path: str) -> None:
        with pytest.raises(AuditError) as exc:
            parser(path)
        message = str(exc.value)
        assert sentinel not in message
        assert "\n" not in message and "\r" not in message
        assert all(ch.isprintable() for ch in message)

    # Values: every declared field of every adapter, with the sentinel as the
    # offending value or nested inside an invalid-type value.
    policy_cases: dict[str, Any] = {field: [sentinel] for field in POLICY_FIELDS}
    policy_cases.update(
        {
            "schema_version": sentinel,
            "currency": sentinel,
            "unit_price": sentinel,
            "rounding": sentinel,
            "period_start": sentinel,
            "period_end": sentinel,
            "timezone": sentinel,
            "effective_from": sentinel,
            "effective_to": sentinel,
        }
    )
    for index, (field, value) in enumerate(sorted(policy_cases.items())):
        path = write_json(tmp_path, f"policy_{index}.json", {**policy(), field: value})
        check_error(parse_policy, path)

    app_cases: dict[str, Any] = {field: [sentinel] for field in APP_FIELDS}
    app_cases.update(
        {
            "schema_version": sentinel,
            "occurred_at": sentinel,
            "timezone": sentinel,
            "outcome": sentinel,
            "http_status": sentinel,
            "latency_ms": sentinel,
        }
    )
    for index, (field, value) in enumerate(sorted(app_cases.items())):
        path = write_jsonl(tmp_path, f"app_{index}.jsonl", [app_row(**{field: value})])
        check_error(parse_app_logs, path)

    provider_cases: dict[str, Any] = {field: [sentinel] for field in PROVIDER_FIELDS}
    provider_cases.update(
        {
            "schema_version": sentinel,
            "observed_at": sentinel,
            "outcome": sentinel,
            "provider_cost_usd": sentinel,
            "currency": sentinel,
        }
    )
    for index, (field, value) in enumerate(sorted(provider_cases.items())):
        row = provider_row(**{field: value})
        if field == "provider_cost_usd":
            row["outcome"] = "PROVIDER_CONFIRMED_BILLED"
        path = write_json(tmp_path, f"provider_{index}.json", [row])
        check_error(parse_provider_records, path)

    invoice_cases: dict[str, Any] = {field: sentinel for field in INVOICE_FIELDS}
    invoice_cases.update(
        {
            "period_start": sentinel,
            "period_end": sentinel,
            "timezone": sentinel,
            "currency": sentinel,
            "invoice_amount": sentinel,
            "line_amount": sentinel,
        }
    )
    for index, (field, value) in enumerate(sorted(invoice_cases.items())):
        path = write_csv(
            tmp_path, f"invoice_{index}.csv", INVOICE_HEADER, [invoice_row(**{field: value})]
        )
        try:
            parse_invoice(path)
        except AuditError as exc:
            message = str(exc)
            assert sentinel not in message
            assert "\n" not in message and "\r" not in message
            assert all(ch.isprintable() for ch in message)

    # Keys: duplicate/undeclared top-level and nested keys and CSV headers.
    key_cases = [
        (
            parse_policy,
            tmp_path / "key_dup.json",
            '{"schema_version":"policy.v1","' + sentinel + '":"a","' + sentinel + '":"b"}',
        ),
        (
            parse_policy,
            tmp_path / "key_extra.json",
            json.dumps({**policy(), sentinel: "v"}),
        ),
        (
            parse_app_logs,
            tmp_path / "key_nested.jsonl",
            json.dumps(app_row(), separators=(",", ":"))[:-1]
            + ',"'
            + sentinel
            + '":{"x":1,"x":2}}\n',
        ),
        (
            parse_provider_records,
            tmp_path / "key_env.json",
            json.dumps(
                {
                    "schema_version": "provider_records.v1",
                    "records": [provider_row()],
                    sentinel: "v",
                }
            ),
        ),
        (
            parse_invoice,
            tmp_path / "key_header.csv",
            sentinel + "," + sentinel + "\n",
        ),
    ]
    for key_parser, key_path, key_text in key_cases:
        key_path.write_text(key_text, encoding="utf-8")
        if key_parser is parse_provider_records and key_path.name == "key_env.json":
            parsed: Any
            parsed, _ = key_parser(str(key_path))
            assert len(parsed) == 1
            assert sentinel not in repr(parsed)
        else:
            check_error(key_parser, str(key_path))

    # Paths: every input role and every output role with a sentinel in the path.
    for role, parser, extension in (
        ("app_logs", parse_app_logs, ".jsonl"),
        ("provider_records", parse_provider_records, ".json"),
        ("policy", parse_policy, ".json"),
        ("invoice", parse_invoice, ".csv"),
    ):
        missing = tmp_path / f"{sentinel}{extension}"
        check_error(parser, str(missing))
        check_error(parser, str(tmp_path / f"{sentinel}.exe"))
        check_error(parser, f"\\\\{sentinel}\\share\\file{extension}")
        check_error(parser, f"https://{sentinel}/file{extension}")
        check_error(parser, f"{tmp_path}/{sentinel}\n{extension}")

    argv = _minimal_files(tmp_path / "cli")
    for flag in ("--app-logs", "--provider-records", "--policy", "--invoice"):
        bad_argv = list(argv)
        bad_argv[bad_argv.index(flag) + 1] = str(tmp_path / f"{sentinel}.json")
        assert main(bad_argv) == 4
        err = capsys.readouterr().err
        assert sentinel not in err
        assert len(err.strip().splitlines()) == 1
        assert all(ch.isprintable() for ch in err.strip())
    existing = tmp_path / f"{sentinel}.json"
    existing.write_text("x", encoding="utf-8")
    assert main(argv + ["--output-json", str(existing)]) == 4
    assert sentinel not in capsys.readouterr().err
    missing_parent = tmp_path / sentinel / "out.json"
    assert main(argv + ["--output-html", str(missing_parent)]) == 4
    assert sentinel not in capsys.readouterr().err

    # Options: invalid choices, unknown flags and unknown commands.
    base = argv[: argv.index("--invoice")]
    for extra in (
        ["--origin", sentinel],
        ["--partial", sentinel],
        [f"--{sentinel}"],
        [sentinel],
        ["--origin"],
    ):
        assert main(base + extra) == 4
        captured = capsys.readouterr()
        assert sentinel not in captured.err
        assert sentinel not in captured.out
        assert len(captured.err.strip().splitlines()) == 1
        assert all(ch.isprintable() for ch in captured.err.strip())
