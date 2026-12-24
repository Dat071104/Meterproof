"""F01 sanitization unit tests and canary controls for approved incident projections."""

from __future__ import annotations

import asyncio
import hashlib
import json
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from services.verification_api import app as app_module
from services.verification_api.app import create_app
from services.verification_api.storage import _format_incident
from tools.meterproof.p6_read_model import (
    _sanitize_slice_rows,
    record_sanitized_incident_projection,
)


def _make_approved_row(**overrides: Any) -> dict[str, Any]:
    now = datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC)
    row: dict[str, Any] = {
        "incident_id": "inc-1",
        "run_id": "run-1",
        "scope": "MP004-BILLED",
        "billing_period_id": "2026-11-01_UTC",
        "origin": "SYNTHETIC",
        "source_manifest_sha256": "a" * 64,
        "comparison_status": "DIFFERENT",
        "business_verdict": "UNDETERMINED",
        "published_eligible": False,
        "non_billing_label": "UNPUBLISHED_NON_BILLING_EVIDENCE",
        "approved_by": "operator-local",
        "approved_at": now,
        "affected_business_keys": ["MP004-BILLED.customer_charge_usd"],
        "coverage_reasons": ["SQL vs Flink mismatch on customer_charge_usd"],
        "diff_digest": "b" * 64,
        "sanitized_slice": [
            {
                "case_id": "MP004-BILLED",
                "field": "customer_charge_usd",
                "origin": "SYNTHETIC",
                "left_value": "0.10",
                "right_value": "0.05",
            }
        ],
        "redacted_references": ["APP:sha256:abcdef012345"],
        "summary_note": "Sanitized diagnostic mismatch summary",
        "created_at": now,
    }
    row.update(overrides)
    return row


@pytest.mark.parametrize(
    ("label", "row_diffs"),
    [
        (
            "nested_prompt_raw_payload",
            {
                "sql_flink": [
                    {
                        "case_id": "CASE-1",
                        "field": "raw_payload",
                        "origin": "SYNTHETIC",
                        "left": {"present": True, "value": {"prompt": "PROMPT_CANARY_08A"}},
                        "right": {"present": True, "value": "ok"},
                    }
                ]
            },
        ),
        (
            "unix_path_in_diff",
            {
                "sql_flink": [
                    {
                        "case_id": "CASE-1",
                        "field": "source_path",
                        "origin": "SYNTHETIC",
                        "left": {"present": True, "value": "/srv/private/RIGHT_PATH_CANARY"},
                        "right": {"present": True, "value": "/opt/app/clean"},
                    }
                ]
            },
        ),
        (
            "windows_path_in_diff",
            {
                "sql_flink": [
                    {
                        "case_id": "CASE-1",
                        "field": "customer_charge_usd",
                        "origin": "SYNTHETIC",
                        "left": {"present": True, "value": r"C:\secrets\key.txt"},
                        "right": {"present": True, "value": "0.05"},
                    }
                ]
            },
        ),
        (
            "token_in_allowlisted_field",
            {
                "sql_flink": [
                    {
                        "case_id": "CASE-1",
                        "field": "customer_charge_usd",
                        "origin": "SYNTHETIC",
                        "left": {"present": True, "value": "sk-or-v1-TOKEN_CANARY_08A"},
                        "right": {"present": True, "value": "0.05"},
                    }
                ]
            },
        ),
        (
            "nested_array_in_money_field",
            {
                "sql_flink": [
                    {
                        "case_id": "CASE-1",
                        "field": "customer_charge_usd",
                        "origin": "SYNTHETIC",
                        "left": {"present": True, "value": ["nested", "NESTED_CANARY_08A"]},
                        "right": {"present": True, "value": "0.05"},
                    }
                ]
            },
        ),
    ],
)
def test_slice_sanitizer_rejects_unallowlisted_fields_and_canaries(
    label: str, row_diffs: dict[str, list[dict[str, Any]]]
) -> None:
    with pytest.raises(ValueError):
        _sanitize_slice_rows(row_diffs, expected_origin="SYNTHETIC")


@pytest.mark.parametrize(
    ("field_name", "canary_kwargs"),
    [
        ("prompt", {"summary_note": "PROMPT_CANARY_08A leaked"}),
        ("unix_path", {"coverage_reasons": ["/srv/private/RIGHT_PATH_CANARY"]}),
        ("windows_path", {"coverage_reasons": [r"D:\secrets\openrouter.env"]}),
        ("token", {"summary_note": "Bearer tok-canary-08a-secret"}),
        ("cred_url", {"summary_note": "https://user:pass@internal.local/db"}),
        ("nested_key", {"affected_business_keys": ["MP004.raw_payload"]}),
        ("raw_ref", {"redacted_references": ["/srv/private/raw-ref"]}),
    ],
)
def test_projection_writer_rejects_canaries_even_when_approved(
    field_name: str, canary_kwargs: dict[str, Any]
) -> None:
    kwargs: dict[str, Any] = {
        "tenant_id": "t-san",
        "incident_id": f"inc-{field_name}",
        "run_id": "run-san",
        "scope": "MP004-BILLED",
        "billing_period_id": "2026-11-01_UTC",
        "origin": "SYNTHETIC",
        "source_manifest_sha256": "a" * 64,
        "comparison_status": "DIFFERENT",
        "business_verdict": "UNDETERMINED",
        "affected_business_keys": ["MP004-BILLED.customer_charge_usd"],
        "coverage_reasons": ["COMPARISON_MISMATCH"],
        "diff_digest": "b" * 64,
        "summary_note": "EVIDENCE_UNDETERMINED",
        "approved_for_explorer": True,
        "approved_by": "operator-local",
    }
    kwargs.update(canary_kwargs)
    with pytest.raises(ValueError):
        record_sanitized_incident_projection("postgresql://unused", **kwargs)


@pytest.mark.parametrize(
    ("label", "metadata"),
    [
        ("valid_baseline", {}),
        ("unix_root", {"coverage_reasons": ["/ROOT_PATH_CANARY_08A"]}),
        ("windows_forward", {"coverage_reasons": ["C:/WIN_ROOT_CANARY_08A"]}),
        ("windows_backslash", {"coverage_reasons": [r"C:\WIN_ROOT_CANARY_08A"]}),
        ("unc", {"coverage_reasons": [r"\\host\share\UNC_CANARY_08A"]}),
        ("file_uri", {"coverage_reasons": ["file:///ROOT_PATH_CANARY_08A"]}),
        (
            "free_text_prompt",
            {"summary_note": "Translate CONFIDENTIAL_SENTENCE_08A into French"},
        ),
    ],
)
def test_approved_projection_rejects_unstructured_metadata_canaries(
    label: str, metadata: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    kwargs: dict[str, Any] = {
        "tenant_id": "t-san",
        "incident_id": f"inc-r01-{label}",
        "run_id": "run-r01",
        "scope": "MP004-BILLED",
        "billing_period_id": "2026-11-01_UTC",
        "origin": "SYNTHETIC",
        "source_manifest_sha256": "a" * 64,
        "comparison_status": "DIFFERENT",
        "business_verdict": "UNDETERMINED",
        "affected_business_keys": ["MP004-BILLED.customer_charge_usd"],
        "coverage_reasons": ["COMPARISON_MISMATCH"],
        "diff_digest": "b" * 64,
        "summary_note": "EVIDENCE_UNDETERMINED",
        "approved_for_explorer": True,
        "approved_by": "operator-local",
    }
    kwargs.update(metadata)
    calls: list[tuple[Any, ...]] = []
    persistence = SimpleNamespace(
        transaction=nullcontext,
        execute=lambda *args: calls.append(args),
    )
    monkeypatch.setattr(
        "tools.meterproof.p6_read_model.psycopg.connect",
        lambda *_args, **_kwargs: nullcontext(persistence),
    )
    if label == "valid_baseline":
        record_sanitized_incident_projection("postgresql://unused", **kwargs)
        assert len(calls) == 1
        assert "INSERT INTO meterproof_read_model.incident_summaries" in calls[0][0]
    else:
        with pytest.raises(ValueError):
            record_sanitized_incident_projection("postgresql://unused", **kwargs)
        assert calls == [], "unsafe metadata reached database persistence"


def test_read_model_strips_canaries_from_approved_json_and_html(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    canaries = [
        "PROMPT_CANARY_08A",
        "Translate CONFIDENTIAL_SENTENCE_08A into French",
        "/ROOT_PATH_CANARY_08A",
        "C:/WIN_ROOT_CANARY_08A",
        r"C:\WIN_ROOT_CANARY_08A",
        r"\\host\share\UNC_CANARY_08A",
        "file:///ROOT_PATH_CANARY_08A",
        "/srv/private/RIGHT_PATH_CANARY",
        r"C:\private\WIN_PATH_CANARY",
        "sk-or-v1-SECRET_TOKEN_CANARY",
        "NESTED_PAYLOAD_CANARY",
        "https://admin:hunter2@db.internal/secret",
    ]
    dirty_row = _make_approved_row(
        affected_business_keys=[
            "MP004-BILLED.customer_charge_usd",
            "MP004.raw_payload",
            "/srv/private/RIGHT_PATH_CANARY",
        ],
        coverage_reasons=[
            "Translate CONFIDENTIAL_SENTENCE_08A into French",
            "/ROOT_PATH_CANARY_08A",
            "C:/WIN_ROOT_CANARY_08A",
            r"C:\WIN_ROOT_CANARY_08A",
            r"\\host\share\UNC_CANARY_08A",
            "file:///ROOT_PATH_CANARY_08A",
            "SQL vs Flink mismatch on customer_charge_usd",
            "Prompt dump: PROMPT_CANARY_08A",
            "/srv/private/RIGHT_PATH_CANARY",
            r"C:\private\WIN_PATH_CANARY",
            "https://admin:hunter2@db.internal/secret",
        ],
        redacted_references=[
            "APP:sha256:abcdef012345",
            "sk-or-v1-SECRET_TOKEN_CANARY",
        ],
        sanitized_slice=[
            {
                "case_id": "MP004-BILLED",
                "field": "customer_charge_usd",
                "origin": "SYNTHETIC",
                "left_value": "0.10",
                "right_value": "0.05",
            },
            {
                "case_id": "CASE-BAD",
                "field": "raw_payload",
                "origin": "SYNTHETIC",
                "left_value": "{'prompt': 'PROMPT_CANARY_08A', 'nested': 'NESTED_PAYLOAD_CANARY'}",
                "right_value": "/srv/private/RIGHT_PATH_CANARY",
            },
        ],
        summary_note="Leak sk-or-v1-SECRET_TOKEN_CANARY PROMPT_CANARY_08A",
    )
    sanitized = _format_incident(dirty_row)

    token = "san-read-token"
    reg = tmp_path / "verify-clients.json"
    reg.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
                        "tenant_id": "t-san",
                        "scope": "read",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("METERPROOF_VERIFICATION_API_CLIENTS_FILE", str(reg))
    monkeypatch.setattr(app_module, "list_approved_incidents", lambda *_a, **_kw: [sanitized])
    monkeypatch.setattr(app_module, "get_approved_incident", lambda *_a, **_kw: sanitized)

    app = create_app()

    async def _fetch() -> tuple[httpx.Response, httpx.Response, httpx.Response, httpx.Response]:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://verify.test"
        ) as cli:
            hdrs = {"Authorization": f"Bearer {token}"}
            return (
                await cli.get("/v1/incidents", headers=hdrs),
                await cli.get("/v1/incidents/inc-1", headers=hdrs),
                await cli.get("/ui/incidents", headers=hdrs),
                await cli.get("/ui/incidents/inc-1", headers=hdrs),
            )

    r_list, r_detail, r_ui_list, r_ui_detail = asyncio.run(_fetch())
    for resp in (r_list, r_detail, r_ui_list, r_ui_detail):
        assert resp.status_code == 200
        for canary in canaries:
            assert canary not in resp.text, f"canary {canary} leaked in {resp.url}"
    assert len(r_detail.json()["sanitized_slice"]) == 1
    assert r_detail.json()["sanitized_slice"][0]["field"] == "customer_charge_usd"
    assert r_detail.json()["affected_business_keys"] == ["MP004-BILLED.customer_charge_usd"]
    assert r_detail.json()["redacted_references"] == ["APP:sha256:abcdef012345"]


def test_slice_sanitizer_accepts_allowlisted_business_fields_and_id_arrays() -> None:
    rows = _sanitize_slice_rows(
        {
            "sql_flink": [
                {
                    "case_id": "MP004-BILLED",
                    "field": "billable_units",
                    "origin": "SYNTHETIC",
                    "left": {"present": True, "value": 2},
                    "right": {"present": True, "value": 1},
                },
                {
                    "case_id": "MP004-BILLED",
                    "field": "provider_generation_ids_counted",
                    "origin": "SYNTHETIC",
                    "left": {"present": True, "value": ["gen-1", "gen-2"]},
                    "right": {"present": True, "value": ["gen-1"]},
                },
                {
                    "case_id": "CASE-MISS",
                    "field": "candidate",
                    "origin": "SYNTHETIC",
                    "left": {"present": True},
                    "right": {"present": False},
                },
            ]
        },
        expected_origin="SYNTHETIC",
    )
    assert rows == [
        {
            "case_id": "MP004-BILLED",
            "field": "billable_units",
            "origin": "SYNTHETIC",
            "left_value": "2",
            "right_value": "1",
        },
        {
            "case_id": "MP004-BILLED",
            "field": "provider_generation_ids_counted",
            "origin": "SYNTHETIC",
            "left_value": "gen-1, gen-2",
            "right_value": "gen-1",
        },
        {
            "case_id": "CASE-MISS",
            "field": "candidate",
            "origin": "SYNTHETIC",
            "left_value": "present",
            "right_value": "missing",
        },
    ]
