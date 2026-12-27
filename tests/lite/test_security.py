"""Security tests: escaping, CSP, sentinels and socket blocking for Lite L1.3."""

from __future__ import annotations

import contextlib
import json
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from products.lite.cli import main
from products.lite.render_html import render_html
from tests.lite.support import (
    INVOICE_HEADER,
    app_row,
    invoice_row,
    policy,
    provider_row,
    write_csv,
    write_json,
    write_jsonl,
)

PAYLOAD = "<script>alert(1)</script> \"double\" 'single' https://evil.invalid/x =SUM(1)"
SENTINELS = (
    "SECRET-SENTINEL-APIKEY-12345",
    "PROMPT-SENTINEL-TEXT-67890",
    "PII-SENTINEL-CUSTOMER-24680",
)


@contextlib.contextmanager
def _blocked_sockets() -> Iterator[None]:
    original_socket = socket.socket
    original_create = socket.create_connection

    def blocked(*_: Any, **__: Any) -> Any:
        raise AssertionError("network socket use is forbidden in a local audit")

    socket.socket = blocked  # type: ignore[misc,assignment]
    socket.create_connection = blocked  # type: ignore[misc,assignment]
    try:
        yield
    finally:
        socket.socket = original_socket  # type: ignore[misc,assignment]
        socket.create_connection = original_create  # type: ignore[misc,assignment]


def _build_inputs(tmp_path: Path, *, payload: bool = False, sentinels: bool = False) -> list[str]:
    event_id = PAYLOAD if payload else "evt-1"
    policy_version = PAYLOAD if payload else "demo-v1"
    app = app_row(
        source_event_id=event_id,
        provider="synthetic-provider",
        model="synthetic-model",
    )
    if sentinels:
        app.update(
            {
                "prompt": SENTINELS[1],
                "secret_api_key": SENTINELS[0],
                "customer_email": SENTINELS[2],
                "raw_body": SENTINELS[1],
            }
        )
    provider = provider_row(provider_attempt_id="att-1")
    if sentinels:
        provider.update(
            {
                "prompt": SENTINELS[1],
                "secret_api_key": SENTINELS[0],
                "customer_email": SENTINELS[2],
            }
        )
    policy_obj = policy(policy_version=policy_version)
    if sentinels:
        policy_obj["description"] = " ".join(SENTINELS)
    app_path = write_jsonl(tmp_path, "app.jsonl", [app])
    provider_path = write_json(tmp_path, "provider.json", [provider])
    policy_path = write_json(tmp_path, "policy.json", policy_obj)
    invoice = invoice_row()
    if sentinels:
        invoice["customer_email"] = SENTINELS[2]
    header = INVOICE_HEADER + (["customer_email"] if sentinels else [])
    invoice_path = write_csv(tmp_path, "invoice.csv", header, [invoice])
    return [
        "audit",
        "--app-logs",
        app_path,
        "--provider-records",
        provider_path,
        "--policy",
        policy_path,
        "--invoice",
        invoice_path,
        "--origin",
        "SYNTHETIC",
    ]


def test_sentinels_absent_from_json_html_stdout_stderr_and_sockets_blocked(
    tmp_path: Path, capsys: Any
) -> None:
    argv = _build_inputs(tmp_path, sentinels=True)
    out_json = tmp_path / "report.json"
    out_html = tmp_path / "report.html"
    argv += ["--output-json", str(out_json), "--output-html", str(out_html)]
    with _blocked_sockets():
        code = main(argv)
    captured = capsys.readouterr()
    assert code == 0
    artifacts = [
        out_json.read_text(encoding="utf-8"),
        out_html.read_text(encoding="utf-8"),
        captured.out,
        captured.err,
    ]
    for sentinel in SENTINELS:
        for artifact in artifacts:
            assert sentinel not in artifact


def test_sentinel_in_invalid_value_not_echoed_in_stderr(tmp_path: Path, capsys: Any) -> None:
    argv = _build_inputs(tmp_path)
    policy_index = argv.index("--policy") + 1
    write_json(
        tmp_path,
        "policy.json",
        policy(schema_version=SENTINELS[0]),
    )
    assert argv[policy_index].endswith("policy.json")
    assert main(argv) == 4
    captured = capsys.readouterr()
    assert SENTINELS[0] not in captured.err
    assert SENTINELS[0] not in captured.out


def test_payloads_in_ids_are_escaped_in_html_and_json_stays_valid(
    tmp_path: Path, capsys: Any
) -> None:
    argv = _build_inputs(tmp_path, payload=True)
    out_json = tmp_path / "report.json"
    out_html = tmp_path / "report.html"
    argv += ["--output-json", str(out_json), "--output-html", str(out_html)]
    with _blocked_sockets():
        code = main(argv)
    capsys.readouterr()
    assert code in (0, 2, 3)
    json_text = out_json.read_text(encoding="utf-8")
    parsed = json.loads(json_text)
    assert parsed["policy_version"] == PAYLOAD
    html_text = out_html.read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in html_text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text
    assert "Content-Security-Policy" in html_text
    assert "default-src 'none'" in html_text
    assert "onerror=" not in html_text
    assert 'href="http' not in html_text
    assert 'src="http' not in html_text
    assert "javascript:" not in html_text


def test_render_html_escapes_every_dynamic_field() -> None:
    finding = {
        "finding_id": PAYLOAD,
        "category": "coverage_gap",
        "severity": "WARNING",
        "summary": PAYLOAD,
        "source_ids": [PAYLOAD],
        "suggestion": PAYLOAD,
    }
    report = {
        "schema_version": "meterproof.lite_audit_report.v1",
        "guarantee_tier": PAYLOAD,
        "core_streaming_replay_executed": False,
        "origin": PAYLOAD,
        "generator_version": PAYLOAD,
        "period": {
            "start": PAYLOAD,
            "end": PAYLOAD,
            "timezone": PAYLOAD,
            "boundary": PAYLOAD,
        },
        "policy_version": PAYLOAD,
        "coverage": {
            "app_logs_covered": False,
            "provider_records_covered": False,
            "invoice_supplied": True,
            "invoice_covered": False,
            "unlinked_timeouts_count": 1,
            "exclusions": [PAYLOAD],
        },
        "totals": {
            "currency": "USD",
            "known_provider_spend": None,
            "unattributed_provider_spend": None,
            "customer_charge": None,
            "billable_units": None,
            "invoice_amount": None,
        },
        "business_verdict": PAYLOAD,
        "findings": [finding],
        "inputs": [{"role": PAYLOAD, "sha256": PAYLOAD, "rows_accepted": 0, "rows_excluded": 0}],
        "weakened_guarantees_notice": PAYLOAD,
    }
    html_text = render_html(report).decode("utf-8")
    assert "<script>alert(1)</script>" not in html_text
    assert html_text.count("&lt;script&gt;alert(1)&lt;/script&gt;") >= 10
    assert "&quot;double&quot;" in html_text
    assert "&#x27;single&#x27;" in html_text
    assert "onerror=" not in html_text
    assert 'href="http' not in html_text
    assert 'src="http' not in html_text
    assert (
        "Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'\""
        in html_text
    )
