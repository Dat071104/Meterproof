"""L2.1 narrow OpenRouter and LiteLLM export adapter tests (failing-first)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from products.lite import _adapter_io, export_adapters
from products.lite.adapters import AuditError, parse_app_logs, parse_provider_records
from products.lite.cli import main
from tests.lite.support import write_json, write_text

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "lite" / "l2_adapters"
SENTINEL = "SECRET-L2-ADAPTER-SENTINEL-54321"


def _convert_cli(
    tmp_path: Path,
    fmt: str,
    target: str,
    input_path: Path | str,
    output_name: str = "converted",
) -> tuple[int, Path]:
    out = tmp_path / output_name
    code = main(
        [
            "convert",
            "--format",
            fmt,
            "--target",
            target,
            "--input",
            str(input_path),
            "--output",
            str(out),
        ]
    )
    return code, out


def test_openrouter_fixture_converts_to_provider_records_and_is_deterministic(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fixture = FIXTURES / "openrouter_generations.json"
    before = fixture.read_bytes()
    code, out1 = _convert_cli(
        tmp_path, "openrouter-generations", "provider-records", fixture, "one.json"
    )
    assert code == 0
    assert out1.is_file()
    assert fixture.read_bytes() == before
    capt = capsys.readouterr()
    assert SENTINEL not in capt.out + capt.err
    parsed, _ = parse_provider_records(str(out1))
    assert [row.provider_generation_id for row in parsed] == ["or-gen-1", "or-gen-2", "or-gen-3"]
    first, second, third = parsed
    assert first.provider == "openrouter"
    assert first.source_receipt_id == "or-gen-or-gen-1"
    assert first.outcome == "PROVIDER_CONFIRMED_BILLED"
    assert first.provider_cost_usd == "0.012000000000"
    assert first.provider_attempt_id == "att-1"
    assert first.observed_text == "2026-11-15T10:00:04Z"
    assert second.provider_cost_usd == "0.009000000000"
    assert second.provider_attempt_id == "att-2"
    assert second.observed_text == "2026-11-15T10:00:08.250000Z"
    assert third.outcome == "PROVIDER_CONFIRMED_NOT_BILLED"
    assert third.provider_cost_usd is None
    assert third.provider_attempt_id is None
    raw = json.loads(out1.read_text(encoding="utf-8"))
    assert raw["schema_version"] == "provider_records.v1"
    assert raw["records"][0]["source_receipt_id"] == "or-gen-or-gen-1"
    # deterministic bytes on repeat run
    code2, out2 = _convert_cli(
        tmp_path, "openrouter-generations", "provider-records", fixture, "two.json"
    )
    assert code2 == 0
    assert out1.read_bytes() == out2.read_bytes()
    capsys.readouterr()


def test_openrouter_direct_adapter_mapping_and_metadata(tmp_path: Path) -> None:
    records, metadata = export_adapters.convert_openrouter_generations(
        str(FIXTURES / "openrouter_generations.json")
    )
    assert len(records) == 3
    assert records[0]["provider_cost_usd"] == "0.012000000000"
    assert records[2]["outcome"] == "PROVIDER_CONFIRMED_NOT_BILLED"
    assert metadata["converted"] == 3
    assert metadata["records_read"] == 3
    assert metadata["skipped"] == 0
    assert metadata["unattributed_timeouts"] == 0
    assert metadata["duplicates_ignored"] == 0


def test_openrouter_zero_cost_and_identical_duplicates(tmp_path: Path) -> None:
    envelope = {
        "format": "openrouter_generations.v1",
        "records": [
            {
                "id": "dup-1",
                "model": "synthetic/model",
                "created_at": "2026-11-15T10:00:00Z",
                "total_cost": "0",
            },
            {
                "id": "dup-1",
                "model": "synthetic/model",
                "created_at": "2026-11-15T10:00:00Z",
                "total_cost": "0",
            },
            {
                "id": "cancel-paid",
                "model": "synthetic/model",
                "created_at": "2026-11-15T10:00:00Z",
                "total_cost": "0.004",
                "cancelled": True,
            },
        ],
    }
    path = write_json(tmp_path, "deg.json", envelope)
    records, metadata = export_adapters.convert_openrouter_generations(path)
    assert len(records) == 2
    assert metadata["records_read"] == 3
    assert metadata["converted"] == 2
    assert metadata["skipped"] == 1
    assert metadata["duplicates_ignored"] == 1
    assert records[0]["outcome"] == "PROVIDER_CONFIRMED_BILLED"
    assert records[0]["provider_cost_usd"] == "0.000000000000"
    assert records[1]["outcome"] == "PROVIDER_CONFIRMED_BILLED"
    assert records[1]["provider_cost_usd"] == "0.004000000000"


@pytest.mark.parametrize(
    ("mutation", "needle"),
    [
        ({"format": "openrouter_generations.v2"}, "format"),
        ({"extra": "x"}, "undeclared"),
        ({"records": "not-a-list"}, "records"),
    ],
)
def test_openrouter_rejects_bad_envelope_shapes(
    tmp_path: Path, mutation: dict[str, Any], needle: str
) -> None:
    base: dict[str, Any] = {
        "format": "openrouter_generations.v1",
        "records": [
            {
                "id": "g-1",
                "model": "m",
                "created_at": "2026-11-15T10:00:00Z",
                "total_cost": "0.01",
            }
        ],
    }
    base.update(mutation)
    path = write_json(tmp_path, "bad_env.json", base)
    with pytest.raises(AuditError) as exc:
        export_adapters.convert_openrouter_generations(path)
    assert needle in str(exc.value)


def test_openrouter_rejects_bare_duplicate_key_surrogate_and_bad_records(
    tmp_path: Path,
) -> None:
    bare = write_json(
        tmp_path,
        "bare.json",
        [
            {
                "id": "g-1",
                "model": "m",
                "created_at": "2026-11-15T10:00:00Z",
                "total_cost": "0.01",
            }
        ],
    )
    with pytest.raises(AuditError):
        export_adapters.convert_openrouter_generations(bare)

    dup = write_text(
        tmp_path,
        "dup.json",
        '{"format":"openrouter_generations.v1","records":[],"format":"openrouter_generations.v1"}',
    )
    with pytest.raises(AuditError, match="duplicate JSON key"):
        export_adapters.convert_openrouter_generations(dup)

    surrogate = write_text(
        tmp_path,
        "surrogate.json",
        '{"format":"openrouter_generations.v1","records":[{"id":"g-\\ud800","model":"m",'
        '"created_at":"2026-11-15T10:00:00Z","total_cost":"0.01"}]}',
    )
    with pytest.raises(AuditError) as exc:
        export_adapters.convert_openrouter_generations(surrogate)
    assert "surrogate" in str(exc.value).lower()
    assert "\ud800" not in str(exc.value)

    for bad_record in (
        {"model": "m", "created_at": "2026-11-15T10:00:00Z", "total_cost": "0.01"},
        {"id": "g-1", "created_at": "2026-11-15T10:00:00Z", "total_cost": "0.01"},
        {"id": "g-1", "model": "m", "total_cost": "0.01"},
        {"id": "g-1", "model": "m", "created_at": "2026-11-15T10:00:00Z"},
        {"id": "g-1", "model": "m", "created_at": "2026-11-15T10:00:00Z", "total_cost": "-0.01"},
        {
            "id": "g-1",
            "model": "m",
            "created_at": "2026-11-15T10:00:00Z",
            "total_cost": 0.01,
        },
        {
            "id": "g-1",
            "model": "m",
            "created_at": "2026-11-15T10:00:00Z",
            "total_cost": "1e-3",
        },
        {
            "id": "g-1",
            "model": "m",
            "created_at": "2026-11-15T10:00:00Z",
            "total_cost": "0.01",
            "status": "bogus-" + SENTINEL,
        },
        {
            "id": "g-1",
            "model": "m",
            "created_at": "2026-11-15T10:00:00.1234567Z",
            "total_cost": "0.01",
        },
        {
            "id": "g-1",
            "model": "m",
            "created_at": "2026-11-15T10:00:00Z",
            "total_cost": "0.01",
            "cancelled": "true",
        },
    ):
        path = write_json(
            tmp_path,
            f"bad-{abs(hash(json.dumps(bad_record, sort_keys=True))) % 100000}.json",
            {"format": "openrouter_generations.v1", "records": [bad_record]},
        )
        with pytest.raises(AuditError) as exc:
            export_adapters.convert_openrouter_generations(path)
        assert SENTINEL not in str(exc.value)
        assert "\n" not in str(exc.value)
        assert "internal error" not in str(exc.value).lower()


@pytest.mark.parametrize(
    "sensitive", ["prompt", "completion", "messages", "api_key", "authorization"]
)
def test_openrouter_rejects_forbidden_sensitive_fields_without_echo(
    tmp_path: Path, sensitive: str
) -> None:
    record: dict[str, Any] = {
        "id": "g-1",
        "model": "m",
        "created_at": "2026-11-15T10:00:00Z",
        "total_cost": "0.01",
        sensitive: SENTINEL,
    }
    path = write_json(
        tmp_path,
        f"sens-{sensitive}.json",
        {"format": "openrouter_generations.v1", "records": [record]},
    )
    with pytest.raises(AuditError) as exc:
        export_adapters.convert_openrouter_generations(path)
    message = str(exc.value)
    assert SENTINEL not in message
    assert sensitive not in message
    assert "\n" not in message


def test_openrouter_rejects_conflicting_duplicate_id_and_oversize_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    envelope = {
        "format": "openrouter_generations.v1",
        "records": [
            {
                "id": "g-1",
                "model": "m",
                "created_at": "2026-11-15T10:00:00Z",
                "total_cost": "0.01",
            },
            {
                "id": "g-1",
                "model": "m",
                "created_at": "2026-11-15T10:00:00Z",
                "total_cost": "0.02",
            },
        ],
    }
    with pytest.raises(AuditError, match="duplicate"):
        export_adapters.convert_openrouter_generations(
            write_json(tmp_path, "conflict.json", envelope)
        )

    big_env = {
        "format": "openrouter_generations.v1",
        "records": [
            {
                "id": "g-big",
                "model": "m",
                "created_at": "2026-11-15T10:00:00Z",
                "total_cost": "0.01",
                "upstream_id": "x" * (_adapter_io.MAX_RECORD_BYTES + 10),
            }
        ],
    }
    big = write_json(tmp_path, "big.json", big_env)
    with pytest.raises(AuditError, match="1 MiB"):
        export_adapters.convert_openrouter_generations(big)


def test_openrouter_negative_control_via_cli_sentinel_free(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    envelope = {
        "format": "openrouter_generations.v1",
        "records": [
            {
                "id": "g-1",
                "model": "m",
                "created_at": "2026-11-15T10:00:00Z",
                "total_cost": "0.01",
                "api_key": SENTINEL,
            }
        ],
    }
    path = write_json(tmp_path, "cli-bad.json", envelope)
    code, out = _convert_cli(tmp_path, "openrouter-generations", "provider-records", path)
    assert code == 4
    assert not out.exists()
    captured = capsys.readouterr()
    assert SENTINEL not in captured.err
    assert SENTINEL not in captured.out
    assert len(captured.err.strip().splitlines()) == 1
    assert all(ch.isprintable() for ch in captured.err.strip())


def test_litellm_jsonl_to_app_logs_mapping(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fixture = FIXTURES / "litellm_spend_logs.jsonl"
    code, out = _convert_cli(tmp_path, "litellm-spend-logs", "app-logs", fixture, "app.jsonl")
    assert code == 0
    captured = capsys.readouterr()
    assert SENTINEL not in captured.out + captured.err
    rows, _ = parse_app_logs(str(out))
    assert len(rows) == 3
    success, failure, timeout = rows
    assert success.source_receipt_id == "litellm-lit-req-1"
    assert success.source_event_id == "litellm-lit-req-1"
    assert success.logical_request_id == "req-lit-1"
    assert success.outcome == "APP_OBSERVED_SUCCESS"
    assert success.provider == "openrouter"
    assert success.model == "synthetic/model-a"
    assert success.provider_attempt_id == "att-lit-1"
    assert success.provider_generation_id == "gen-lit-1"
    assert success.occurred_text == "2026-11-15T10:00:00Z"
    assert failure.outcome == "APP_OBSERVED_FAILURE"
    assert failure.provider_generation_id is None
    assert timeout.outcome == "UNKNOWN_PROVIDER_OUTCOME"
    assert timeout.provider_generation_id is None
    assert timeout.provider_attempt_id == "att-lit-3"
    raw_lines = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert "provider_generation_id" not in raw_lines[2]
    assert raw_lines[2]["outcome"] == "UNKNOWN_PROVIDER_OUTCOME"


def test_litellm_csv_and_envelope_to_app_logs(tmp_path: Path) -> None:
    csv_records, csv_meta = export_adapters.convert_litellm_spend_logs(
        str(FIXTURES / "litellm_spend_logs.csv"), target="app-logs"
    )
    assert len(csv_records) == 2
    assert csv_records[0]["outcome"] == "APP_OBSERVED_SUCCESS"
    assert csv_records[0]["provider_generation_id"] == "gen-csv-1"
    assert csv_records[1]["outcome"] == "UNKNOWN_PROVIDER_OUTCOME"
    assert "provider_generation_id" not in csv_records[1]
    assert csv_meta["converted"] == 2
    assert csv_meta["unattributed_timeouts"] == 1

    env_records, env_meta = export_adapters.convert_litellm_spend_logs(
        str(FIXTURES / "litellm_spend_logs_envelope.json"), target="app-logs"
    )
    assert len(env_records) == 2
    assert env_records[0]["outcome"] == "APP_OBSERVED_SUCCESS"
    assert env_records[1]["outcome"] == "UNKNOWN_PROVIDER_OUTCOME"
    assert env_meta["converted"] == 2
    assert env_meta["unattributed_timeouts"] == 1


def test_litellm_to_provider_records_only_uses_explicit_generation_and_spend(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fixture = FIXTURES / "litellm_spend_logs.jsonl"
    code, out = _convert_cli(
        tmp_path, "litellm-spend-logs", "provider-records", fixture, "providers.json"
    )
    assert code == 0
    capt = capsys.readouterr()
    assert "unattributed_timeouts=1" in capt.out
    assert "skipped=2" in capt.out
    rows, _ = parse_provider_records(str(out))
    assert len(rows) == 1
    only = rows[0]
    assert only.provider_generation_id == "gen-lit-1"
    assert only.provider == "openrouter"
    assert only.outcome == "PROVIDER_CONFIRMED_BILLED"
    assert only.provider_cost_usd == "0.012000000000"
    assert only.provider_attempt_id == "att-lit-1"
    assert only.observed_text == "2026-11-15T10:00:01Z"
    assert only.source_receipt_id == "litellm-prov-lit-req-1"

    csv_rows, csv_meta = export_adapters.convert_litellm_spend_logs(
        str(FIXTURES / "litellm_spend_logs.csv"), target="provider-records"
    )
    assert [row["provider_generation_id"] for row in csv_rows] == ["gen-csv-1"]
    assert csv_meta["records_read"] == 2
    assert csv_meta["converted"] == 1
    assert csv_meta["skipped"] == 1
    assert csv_meta["unattributed_timeouts"] == 1


def test_litellm_optional_defaults_and_timeout_never_fabricates_provider(
    tmp_path: Path,
) -> None:
    row = {
        "format_version": "litellm_spend_logs.v1",
        "request_id": "req-min",
        "call_type": "completion",
        "startTime": "2026-11-15T10:00:00Z",
        "endTime": "2026-11-15T10:00:00Z",
        "model": "synthetic/model-a",
        "custom_llm_provider": "openrouter",
        "status": "timeout",
    }
    path = write_text(tmp_path, "min.jsonl", json.dumps(row) + "\n")
    app_records, meta = export_adapters.convert_litellm_spend_logs(str(path), target="app-logs")
    assert len(app_records) == 1
    app = app_records[0]
    assert app["logical_request_id"] == "req-min"
    assert app["provider_attempt_id"] == "litellm-attempt-req-min"
    assert app["timezone"] == "UTC"
    assert app["outcome"] == "UNKNOWN_PROVIDER_OUTCOME"
    assert "provider_generation_id" not in app
    assert meta["unattributed_timeouts"] == 1
    prov_records, prov_meta = export_adapters.convert_litellm_spend_logs(
        str(path), target="provider-records"
    )
    assert prov_records == []
    assert prov_meta["converted"] == 0
    assert prov_meta["skipped"] == 1
    assert prov_meta["unattributed_timeouts"] == 1


@pytest.mark.parametrize(
    "bad_row",
    [
        {"format_version": "litellm_spend_logs.v2"},
        {"status": "pending-" + SENTINEL},
        {"spend": "-0.01"},
        {"spend": 0.012},
        {"spend": "1e-3"},
        {"startTime": "2026-11-15T10:00:00.1234567Z"},
        {"endTime": "2026-11-15T10:00:00.0000001Z"},
        {"endTime": "2026-11-15T09:59:59Z"},
        {"timezone": "Not/AZone"},
        {"messages": SENTINEL},
        {"headers": SENTINEL},
        {"custom_extra": SENTINEL},
    ],
)
def test_litellm_rejects_invalid_rows_sentinel_free(
    tmp_path: Path, bad_row: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    row: dict[str, Any] = {
        "format_version": "litellm_spend_logs.v1",
        "request_id": "r-1",
        "call_type": "completion",
        "startTime": "2026-11-15T10:00:00Z",
        "endTime": "2026-11-15T10:00:01Z",
        "model": "m",
        "custom_llm_provider": "openrouter",
        "status": "success",
        "spend": "0.01",
    }
    row.update(bad_row)
    path = write_text(tmp_path, "bad.jsonl", json.dumps(row) + "\n")
    with pytest.raises(AuditError) as exc:
        export_adapters.convert_litellm_spend_logs(path, target="app-logs")
    message = str(exc.value)
    assert SENTINEL not in message
    assert "\n" not in message
    assert "internal error" not in message.lower()
    assert len(message) < 300


def test_litellm_rejects_nan_malformed_lines_and_bad_csv(tmp_path: Path) -> None:
    nan_line = (
        '{"format_version":"litellm_spend_logs.v1","request_id":"r","call_type":"completion",'
        '"startTime":"2026-11-15T10:00:00Z","endTime":"2026-11-15T10:00:01Z","model":"m",'
        '"custom_llm_provider":"openrouter","status":"success","spend":NaN}\n'
    )
    with pytest.raises(AuditError, match="non-finite"):
        export_adapters.convert_litellm_spend_logs(
            write_text(tmp_path, "nan.jsonl", nan_line), target="app-logs"
        )
    for bad_text in (
        "{not json}\n",
        "\n",
        "   \n",
        '{"format_version":"litellm_spend_logs.v1","request_id":"r"\n',
    ):
        path = write_text(tmp_path, f"mal-{abs(hash(bad_text)) % 99999}.jsonl", bad_text)
        with pytest.raises(AuditError):
            export_adapters.convert_litellm_spend_logs(path, target="app-logs")

    missing_header = write_text(
        tmp_path,
        "missing.csv",
        "request_id,call_type,startTime,endTime,model,custom_llm_provider,status\n"
        "r,completion,2026-11-15T10:00:00Z,2026-11-15T10:00:01Z,m,openrouter,success\n",
    )
    with pytest.raises(AuditError, match="format_version"):
        export_adapters.convert_litellm_spend_logs(missing_header, target="app-logs")

    unknown_header = write_text(
        tmp_path,
        "unknown.csv",
        "format_version,request_id,call_type,startTime,endTime,model,custom_llm_provider,"
        "status," + SENTINEL + "\n"
        "litellm_spend_logs.v1,r,completion,2026-11-15T10:00:00Z,2026-11-15T10:00:01Z,"
        "m,openrouter,success,x\n",
    )
    with pytest.raises(AuditError) as exc:
        export_adapters.convert_litellm_spend_logs(unknown_header, target="app-logs")
    assert SENTINEL not in str(exc.value)

    bad_csv = write_text(
        tmp_path,
        "badrow.csv",
        "format_version,request_id,call_type,startTime,endTime,model,custom_llm_provider,status\n"
        "litellm_spend_logs.v1,r,completion,2026-11-15T10:00:00Z,2026-11-15T10:00:01Z,m,openrouter,"
        + SENTINEL
        + "\n",
    )
    with pytest.raises(AuditError) as exc2:
        export_adapters.convert_litellm_spend_logs(bad_csv, target="app-logs")
    assert SENTINEL not in str(exc2.value)


def test_litellm_rejects_conflicting_duplicate_request_id(tmp_path: Path) -> None:
    rows = [
        {
            "format_version": "litellm_spend_logs.v1",
            "request_id": "dup-req",
            "call_type": "completion",
            "startTime": "2026-11-15T10:00:00Z",
            "endTime": "2026-11-15T10:00:01Z",
            "model": "m",
            "custom_llm_provider": "openrouter",
            "status": "success",
            "spend": "0.01",
        },
        {
            "format_version": "litellm_spend_logs.v1",
            "request_id": "dup-req",
            "call_type": "completion",
            "startTime": "2026-11-15T10:00:00Z",
            "endTime": "2026-11-15T10:00:01Z",
            "model": "m",
            "custom_llm_provider": "openrouter",
            "status": "failure",
            "spend": "0.01",
        },
    ]
    path = write_text(tmp_path, "dup.jsonl", "\n".join(json.dumps(r) for r in rows) + "\n")
    with pytest.raises(AuditError, match="duplicate"):
        export_adapters.convert_litellm_spend_logs(path, target="app-logs")


def test_convert_cli_rejects_bad_pairs_overwrite_and_bad_output_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fixture = FIXTURES / "openrouter_generations.json"
    out = tmp_path / "out.json"
    assert (
        main(
            [
                "convert",
                "--format",
                "openrouter-generations",
                "--target",
                "app-logs",
                "--input",
                str(fixture),
                "--output",
                str(out),
            ]
        )
        == 4
    )
    assert not out.exists()
    assert "unsupported" in capsys.readouterr().err

    assert (
        main(
            [
                "convert",
                "--format",
                "litellm-spend-logs",
                "--target",
                "provider-records",
                "--input",
                str(fixture),
                "--output",
                str(out),
            ]
        )
        == 4
    )
    assert not out.exists()
    capsys.readouterr()

    good_out = tmp_path / "good.json"
    code = main(
        [
            "convert",
            "--format",
            "openrouter-generations",
            "--target",
            "provider-records",
            "--input",
            str(fixture),
            "--output",
            str(good_out),
        ]
    )
    assert code == 0
    before = good_out.read_bytes()
    assert (
        main(
            [
                "convert",
                "--format",
                "openrouter-generations",
                "--target",
                "provider-records",
                "--input",
                str(fixture),
                "--output",
                str(good_out),
            ]
        )
        == 4
    )
    assert good_out.read_bytes() == before
    assert "refusing to overwrite" in capsys.readouterr().err

    assert (
        main(
            [
                "convert",
                "--format",
                "openrouter-generations",
                "--target",
                "provider-records",
                "--input",
                str(fixture),
                "--output",
                str(fixture),
            ]
        )
        == 4
    )
    assert "output path is an input file" in capsys.readouterr().err

    sentinel_out = str(tmp_path / ("bad\n" + SENTINEL + ".json"))
    assert (
        main(
            [
                "convert",
                "--format",
                "openrouter-generations",
                "--target",
                "provider-records",
                "--input",
                str(fixture),
                "--output",
                sentinel_out,
            ]
        )
        == 4
    )
    captured = capsys.readouterr()
    assert SENTINEL not in captured.err
    assert "internal error" not in captured.err.lower()


@pytest.mark.parametrize(
    "header",
    [
        (
            "format_version,request_id,call_type,startTime,endTime,model,custom_llm_provider,"
            "status,prompt"
        ),
        (
            "format_version,request_id,call_type,startTime,endTime,model,custom_llm_provider,"
            "status," + SENTINEL
        ),
    ],
)
def test_litellm_csv_header_validated_before_rows(tmp_path: Path, header: str) -> None:
    path = write_text(tmp_path, "header-only.csv", header + "\n")
    with pytest.raises(AuditError) as exc_info:
        export_adapters.convert_litellm_spend_logs(path, target="app-logs")
    message = str(exc_info.value)
    assert SENTINEL not in message
    assert "\n" not in message
    assert "internal error" not in message.lower()

    code, out = _convert_cli(tmp_path, "litellm-spend-logs", "app-logs", path, "header-out.jsonl")
    assert code == 4
    assert not out.exists()


@pytest.mark.parametrize("bad_format", [None, ""])
def test_litellm_envelope_rejects_present_blank_format_version(
    tmp_path: Path, bad_format: str | None
) -> None:
    record = {
        "format_version": bad_format,
        "request_id": "r-1",
        "call_type": "completion",
        "startTime": "2026-11-15T10:00:00Z",
        "endTime": "2026-11-15T10:00:01Z",
        "model": "m",
        "custom_llm_provider": "openrouter",
        "status": "success",
        "spend": "0.01",
    }
    path = write_json(
        tmp_path,
        "bad-envelope-format.json",
        {"format": "litellm_spend_logs.v1", "records": [record]},
    )
    with pytest.raises(AuditError) as exc_info:
        export_adapters.convert_litellm_spend_logs(path, target="app-logs")
    assert "format_version" in str(exc_info.value)


def test_litellm_json_envelope_read_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    original = _adapter_io.load_text
    calls: list[str] = []

    def counting_load_text(path: str, role: str, extensions: tuple[str, ...]) -> Any:
        calls.append(path)
        return original(path, role, extensions)

    monkeypatch.setattr(_adapter_io, "load_text", counting_load_text)
    rows, _ = export_adapters.convert_litellm_spend_logs(
        str(FIXTURES / "litellm_spend_logs_envelope.json"), target="app-logs"
    )
    assert len(rows) == 2
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("request_id", "r-1\nfake"),
        ("request_id", "r-1\x7ffake"),
        ("logical_request_id", "logical\nfake"),
        ("provider_attempt_id", "att\nfake"),
        ("provider_generation_id", "gen\nfake"),
    ],
)
def test_litellm_rejects_control_characters_in_ids(
    tmp_path: Path, field: str, bad_value: str
) -> None:
    row = {
        "format_version": "litellm_spend_logs.v1",
        "request_id": "r-1",
        "call_type": "completion",
        "startTime": "2026-11-15T10:00:00Z",
        "endTime": "2026-11-15T10:00:01Z",
        "model": "m",
        "custom_llm_provider": "openrouter",
        "status": "success",
        "spend": "0.01",
    }
    row[field] = bad_value
    path = write_text(tmp_path, "control-id.jsonl", json.dumps(row) + "\n")
    with pytest.raises(AuditError) as exc_info:
        export_adapters.convert_litellm_spend_logs(path, target="app-logs")
    message = str(exc_info.value)
    assert field in message
    assert "\n" not in message
    assert "fake" not in message


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("id", "g-1\nfake"),
        ("id", "g-1\x7ffake"),
        ("provider_attempt_id", "att\nfake"),
        ("logical_request_id", "logical\nfake"),
    ],
)
def test_openrouter_rejects_control_characters_in_ids(
    tmp_path: Path, field: str, bad_value: str
) -> None:
    record: dict[str, Any] = {
        "id": "g-1",
        "model": "m",
        "created_at": "2026-11-15T10:00:00Z",
        "total_cost": "0.01",
    }
    record[field] = bad_value
    path = write_json(
        tmp_path,
        "control-id.json",
        {"format": "openrouter_generations.v1", "records": [record]},
    )
    with pytest.raises(AuditError) as exc_info:
        export_adapters.convert_openrouter_generations(path)
    message = str(exc_info.value)
    assert field in message
    assert "\n" not in message
    assert "fake" not in message


def test_litellm_provider_target_rejects_conflicting_generation_across_requests(
    tmp_path: Path,
) -> None:
    base = {
        "format_version": "litellm_spend_logs.v1",
        "call_type": "completion",
        "startTime": "2026-11-15T10:00:00Z",
        "endTime": "2026-11-15T10:00:01Z",
        "model": "m",
        "custom_llm_provider": "openrouter",
        "status": "success",
        "spend": "0.01",
        "provider_generation_id": "gen-shared",
    }
    rows = [
        {**base, "request_id": "req-a"},
        {**base, "request_id": "req-b"},
    ]
    path = write_text(tmp_path, "shared-gen.jsonl", "\n".join(json.dumps(r) for r in rows) + "\n")
    with pytest.raises(AuditError) as exc_info:
        export_adapters.convert_litellm_spend_logs(path, target="provider-records")
    message = str(exc_info.value)
    assert "litellm_spend_logs row 2" in message
    assert "duplicate conflicting provider_generation_id" in message
    assert "\n" not in message
    code, out = _convert_cli(
        tmp_path, "litellm-spend-logs", "provider-records", path, "shared-out.json"
    )
    assert code == 4
    assert not out.exists()


@pytest.mark.parametrize("status", ["completed", "settled"])
def test_openrouter_rejects_contradictory_cancelled_status(tmp_path: Path, status: str) -> None:
    record = {
        "id": "g-1",
        "model": "m",
        "created_at": "2026-11-15T10:00:00Z",
        "total_cost": "0",
        "cancelled": True,
        "status": status,
    }
    path = write_json(
        tmp_path,
        f"contradictory-{status}.json",
        {"format": "openrouter_generations.v1", "records": [record]},
    )
    with pytest.raises(AuditError) as exc_info:
        export_adapters.convert_openrouter_generations(path)
    message = str(exc_info.value)
    assert "cancelled" in message
    assert "\n" not in message
    assert "internal error" not in message.lower()
