"""Shared builders and validation helpers for Atlas grounded answer contract tests."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "contracts" / "jsonschema" / "atlas_answer.v1.schema.json"
FIXTURES = ROOT / "tests" / "fixtures" / "contracts" / "atlas_answer"

SHA_A = "a" * 64
SHA_B = "b" * 64
SHA_C = "c" * 64


def load_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def schema() -> dict[str, Any]:
    return load_json(SCHEMA_PATH)


def validator() -> Draft202012Validator:
    return Draft202012Validator(schema(), format_checker=Draft202012Validator.FORMAT_CHECKER)


def schema_errors(candidate: dict[str, Any]) -> list[Any]:
    return list(validator().iter_errors(candidate))


def assert_error_at_path(
    candidate: dict[str, Any],
    path: Sequence[str | int],
    keyword: str | None = None,
    message_contains: str | None = None,
) -> None:
    errors = schema_errors(candidate)
    assert errors, "expected the candidate to be rejected"
    matches = [
        error
        for error in errors
        if list(error.absolute_path) == list(path)
        and (keyword is None or error.validator == keyword)
        and (message_contains is None or message_contains in error.message)
    ]
    assert matches, [
        (list(error.absolute_path), error.validator, error.message) for error in errors
    ]


def valid_answered_report() -> dict[str, Any]:
    return {
        "schema_version": "atlas_answer.v1",
        "answer_id": "ans-2026-12-25-0001",
        "query_id": "qry-2026-12-25-0001",
        "query_sha256": SHA_A,
        "tenant_id": "tenant-synthetic-a",
        "status": "ANSWERED",
        "answer_text": (
            "The scoped report is VERIFIED for the declared period. Confirmed provider spend "
            "and customer charge are quoted from the cited tool output."
        ),
        "claims": [
            {
                "claim_id": "C1",
                "claim_type": "VERDICT_STATEMENT",
                "claim_text": "The declared report scope is VERIFIED with complete coverage.",
                "source_tool": "get_published_report",
                "computed_by": "DETERMINISTIC_TOOL",
                "citation_ids": ["S1"],
                "numeric_tokens": [],
            },
            {
                "claim_id": "C2",
                "claim_type": "METRIC_VALUE",
                "claim_text": "Confirmed provider spend is 0.021000000000 USD.",
                "metric_key": "report.known_provider_spend_usd",
                "metric_value": "0.021000000000",
                "metric_unit": "USD",
                "unknown_reason": None,
                "source_tool": "get_metric",
                "computed_by": "DETERMINISTIC_TOOL",
                "citation_ids": ["S1"],
                "numeric_tokens": ["0.021000000000"],
            },
            {
                "claim_id": "C3",
                "claim_type": "METRIC_VALUE",
                "claim_text": "Customer charge is 0.05 USD.",
                "metric_key": "report.customer_charge_usd",
                "metric_value": "0.05",
                "metric_unit": "USD",
                "unknown_reason": None,
                "source_tool": "get_metric",
                "computed_by": "DETERMINISTIC_TOOL",
                "citation_ids": ["S1"],
                "numeric_tokens": ["0.05"],
            },
        ],
        "citations": [
            {
                "citation_id": "S1",
                "source_kind": "PUBLISHED_REPORT",
                "endpoint": "/v1/reports/ver-2026-11-001",
                "report_version_id": "ver-2026-11-001",
                "incident_id": None,
                "source_manifest_sha256": SHA_B,
                "scope": "synthetic-scope",
                "billing_period_id": "2026-11-01_UTC",
                "origin": "SYNTHETIC",
                "published_at": "2026-11-30T12:00:00Z",
                "pointer_status": "CURRENT",
                "non_billing_label": None,
                "published_eligible": False,
                "retrieved_at": "2026-12-25T10:00:00Z",
            }
        ],
        "disclosure": {
            "read_only": True,
            "ai_generated_narrative": True,
            "no_financial_conclusion": True,
            "scope_only_claim": True,
            "unknown_is_not_zero": True,
            "limitations": ["Scope is limited to the declared synthetic scope and billing period."],
        },
        "model": {
            "provider": "openrouter",
            "model_id": "openai/gpt-oss-120b:free",
            "prompt_version": "atlas-prompt-v1",
            "policy_version": "policy-v1",
            "claim_policy_version": "claim-policy-v1",
            "free_tier": True,
        },
        "cache": {
            "hit": False,
            "cache_key": SHA_C,
            "report_version_id": "ver-2026-11-001",
            "source_manifest_sha256": SHA_B,
        },
        "usage": {
            "input_tokens": 512,
            "output_tokens": 128,
            "tool_calls": 2,
            "usd_cost": "0.00",
            "latency_ms": 900,
        },
        "created_at": "2026-12-25T10:00:01Z",
    }


def valid_answered_incident() -> dict[str, Any]:
    return {
        "schema_version": "atlas_answer.v1",
        "answer_id": "ans-2026-12-25-0002",
        "query_id": "qry-2026-12-25-0002",
        "query_sha256": SHA_A,
        "tenant_id": "tenant-synthetic-a",
        "status": "ANSWERED",
        "answer_text": (
            "The operator-approved incident summary is non-billing evidence and cannot be "
            "used as a published billing report."
        ),
        "claims": [
            {
                "claim_id": "C1",
                "claim_type": "INCIDENT_STATEMENT",
                "claim_text": (
                    "The operator-approved incident summary is unpublished non-billing "
                    "evidence and is not eligible for publication."
                ),
                "source_tool": "get_incident",
                "computed_by": "DETERMINISTIC_TOOL",
                "citation_ids": ["S1"],
                "numeric_tokens": [],
            }
        ],
        "citations": [
            {
                "citation_id": "S1",
                "source_kind": "APPROVED_INCIDENT",
                "endpoint": "/v1/incidents/inc-2026-12-001",
                "report_version_id": None,
                "incident_id": "inc-2026-12-001",
                "source_manifest_sha256": None,
                "scope": "synthetic-incident-scope",
                "billing_period_id": "2026-11-01_UTC",
                "origin": "SYNTHETIC",
                "published_at": None,
                "pointer_status": "UNKNOWN",
                "non_billing_label": "UNPUBLISHED_NON_BILLING_EVIDENCE",
                "published_eligible": False,
                "retrieved_at": "2026-12-25T10:00:00Z",
            }
        ],
        "disclosure": {
            "read_only": True,
            "ai_generated_narrative": True,
            "no_financial_conclusion": True,
            "scope_only_claim": True,
            "unknown_is_not_zero": True,
            "limitations": [
                (
                    "Incident summaries are unpublished non-billing evidence and never confer "
                    "a published report verdict."
                )
            ],
        },
        "model": {
            "provider": "openrouter",
            "model_id": "openai/gpt-oss-120b:free",
            "prompt_version": "atlas-prompt-v1",
            "policy_version": "policy-v1",
            "claim_policy_version": "claim-policy-v1",
            "free_tier": True,
        },
        "cache": {
            "hit": True,
            "cache_key": SHA_C,
            "report_version_id": None,
            "source_manifest_sha256": None,
        },
        "usage": {
            "input_tokens": 256,
            "output_tokens": 96,
            "tool_calls": 1,
            "usd_cost": "0.00",
            "latency_ms": 420,
        },
        "created_at": "2026-12-25T10:00:02Z",
    }


def valid_abstained() -> dict[str, Any]:
    return {
        "schema_version": "atlas_answer.v1",
        "answer_id": "ans-2026-12-25-0003",
        "query_id": "qry-2026-12-25-0003",
        "query_sha256": SHA_A,
        "tenant_id": "tenant-synthetic-a",
        "status": "ABSTAINED",
        "abstention_reason": "NO_EVIDENCE",
        "answer_text": (
            "No evidence was returned for the requested report version, so I cannot produce "
            "a grounded answer."
        ),
        "claims": [],
        "citations": [],
        "disclosure": {
            "read_only": True,
            "ai_generated_narrative": True,
            "no_financial_conclusion": True,
            "scope_only_claim": True,
            "unknown_is_not_zero": True,
            "limitations": [
                "Abstained because the authorized read tools returned no evidence for the scope."
            ],
        },
        "model": {
            "provider": "openrouter",
            "model_id": "openai/gpt-oss-120b:free",
            "prompt_version": "atlas-prompt-v1",
            "policy_version": "policy-v1",
            "claim_policy_version": "claim-policy-v1",
            "free_tier": True,
        },
        "cache": {
            "hit": False,
            "cache_key": SHA_C,
            "report_version_id": None,
            "source_manifest_sha256": None,
        },
        "usage": {
            "input_tokens": 64,
            "output_tokens": 24,
            "tool_calls": 1,
            "usd_cost": "0.00",
            "latency_ms": 120,
        },
        "created_at": "2026-12-25T10:00:03Z",
    }


def valid_refused() -> dict[str, Any]:
    return {
        "schema_version": "atlas_answer.v1",
        "answer_id": "ans-2026-12-25-0004",
        "query_id": "qry-2026-12-25-0004",
        "query_sha256": SHA_A,
        "tenant_id": "tenant-synthetic-a",
        "status": "REFUSED",
        "abstention_reason": "POLICY_FORBIDDEN",
        "answer_text": (
            "I cannot provide a financial or billing conclusion, or advise on what should be "
            "paid or disputed. Atlas only reports scoped evidence and its explicit limitations."
        ),
        "claims": [],
        "citations": [],
        "disclosure": {
            "read_only": True,
            "ai_generated_narrative": True,
            "no_financial_conclusion": True,
            "scope_only_claim": True,
            "unknown_is_not_zero": True,
            "limitations": [
                "Atlas is a read-only evidence aid and does not provide financial advice."
            ],
        },
        "model": {
            "provider": "openrouter",
            "model_id": "openai/gpt-oss-120b:free",
            "prompt_version": "atlas-prompt-v1",
            "policy_version": "policy-v1",
            "claim_policy_version": "claim-policy-v1",
            "free_tier": True,
        },
        "cache": {
            "hit": False,
            "cache_key": SHA_C,
            "report_version_id": None,
            "source_manifest_sha256": None,
        },
        "usage": {
            "input_tokens": 80,
            "output_tokens": 32,
            "tool_calls": 0,
            "usd_cost": "0.00",
            "latency_ms": 90,
        },
        "created_at": "2026-12-25T10:00:04Z",
    }
