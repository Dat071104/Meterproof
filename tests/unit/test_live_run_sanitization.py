from __future__ import annotations

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from services.spike_app.client_support import utc_timestamp
from services.spike_app.live_run import (
    _free_candidates,
    _usage_delta_status,
    _write_sanitized_snapshot,
)
from services.spike_app.openrouter_client import ClientSettings, OpenRouterClient


def app_receipt(outcome: str, *, attempt_id: str | None = None) -> dict[str, Any]:
    receipt: dict[str, Any] = {
        "schema_version": "1",
        "source_receipt_id": "receipt-1",
        "source_event_id": "event-1",
        "origin": "SANDBOX",
        "source_kind": "APP",
        "tenant_id": "meterproof-spike-sandbox",
        "logical_request_id": "logical-1",
        "occurred_at": utc_timestamp(),
        "first_observed_at": utc_timestamp(),
        "outcome": outcome,
        "known_provider_cost_usd": None,
        "provider_amount_evidence_id": None,
        "redaction_status": "SANITIZED",
    }
    if attempt_id is not None:
        receipt["provider_attempt_id"] = attempt_id
    if outcome == "APP_OBSERVED_SUCCESS":
        receipt["provider_attempt_id"] = attempt_id or "attempt-1"
        receipt["provider_generation_id"] = "gen-1"
    return receipt


def test_sanitized_snapshot_keeps_only_allowed_fields_and_writes_manifest() -> None:
    fake_secret = "sk-or-v1-" + ("d" * 64)
    with TemporaryDirectory(prefix="meterproof-sanitized-snapshot-") as temporary:
        root = Path(temporary)
        raw_ledger = root / "raw_app_ledger.jsonl"
        output_dir = root / "snapshot"
        events = [
            {
                "record_type": "MODEL_ALLOWLIST",
                "logical_request_id": "logical-1",
                "observed_at": utc_timestamp(),
                "models": [
                    {
                        "id": "test/one:free",
                        "pricing": {"prompt": "0", "completion": "0", "request": "0"},
                        "key_label": fake_secret,
                    }
                ],
                "selected_models": ["test/one:free"],
                "raw_prompt": fake_secret,
            },
            {
                "record_type": "APP_OBSERVATION",
                "source_receipt": app_receipt("APP_OBSERVED_SUCCESS"),
                "prompt_sha256": "a" * 64,
                "completion_sha256": "b" * 64,
                "response_body_id": "chatcmpl-1",
                "provider_generation_id_source": "response_header:X-Generation-Id",
                "model": "test/one:free",
                "prompt_tokens": 4,
                "completion_tokens": 1,
                "finish_reason": "stop",
                "send_at": utc_timestamp(),
                "response_observed_at": utc_timestamp(),
                "completion_text": fake_secret,
                "authorization": fake_secret,
            },
        ]
        raw_ledger.write_text(
            "".join(json.dumps(event) + "\n" for event in events),
            encoding="utf-8",
        )

        snapshot_path = _write_sanitized_snapshot(
            raw_ledger,
            [
                {
                    "id": "test/one:free",
                    "pricing": {"prompt": "0", "completion": "0", "request": "0"},
                    "request_pricing_basis": "explicit_zero",
                }
            ],
            output_dir=output_dir,
        )
        snapshot_bytes = snapshot_path.read_bytes()
        snapshot = json.loads(snapshot_bytes.decode("utf-8"))
        manifest = (output_dir / "MANIFEST.sha256").read_text(encoding="utf-8")

    serialized = snapshot_bytes.decode("utf-8")
    assert fake_secret not in serialized
    assert "response_body_id" not in serialized
    assert "finish_reason" not in serialized
    assert "completion_text" not in serialized
    assert snapshot["origin"] == "SANDBOX"
    assert snapshot["redaction_status"] == "SANITIZED"
    assert snapshot["observations"][0]["prompt_sha256"] == "a" * 64
    assert snapshot["observations"][0]["completion_sha256"] == "b" * 64
    assert snapshot["observations"][0]["source_receipt"]["provider_generation_id"] == "gen-1"
    assert (
        snapshot["observations"][0]["provider_generation_id_source"]
        == "response_header:X-Generation-Id"
    )
    assert (
        snapshot["model_allowlist_snapshots"][0]["models"][0]["request_pricing_basis"]
        == "explicit_zero"
    )
    assert snapshot["live_free_model_candidates"][0]["request_pricing_basis"] == "explicit_zero"
    expected_hash = hashlib.sha256(snapshot_bytes).hexdigest()
    assert manifest == f"{expected_hash}  p1.1_app_observations.json\n"


def test_sanitized_snapshot_preserves_null_and_absent_request_pricing() -> None:
    with TemporaryDirectory(prefix="meterproof-request-pricing-basis-") as temporary:
        root = Path(temporary)
        raw_ledger = root / "raw_app_ledger.jsonl"
        output_dir = root / "snapshot"
        catalog = [
            {
                "id": "test/null-request:free",
                "pricing": {"prompt": "0", "completion": "0", "request": None},
            },
            {
                "id": "test/absent-request:free",
                "pricing": {"prompt": "0", "completion": "0"},
            },
        ]
        raw_ledger.write_text(
            json.dumps(
                {
                    "record_type": "MODEL_ALLOWLIST",
                    "logical_request_id": "logical-1",
                    "observed_at": utc_timestamp(),
                    "models": catalog,
                    "selected_models": [model["id"] for model in catalog],
                }
            )
            + "\n",
            encoding="utf-8",
        )

        output_path = _write_sanitized_snapshot(
            raw_ledger,
            _free_candidates(catalog),
            output_dir=output_dir,
        )
        snapshot = json.loads(output_path.read_text(encoding="utf-8"))

    for collection in (
        snapshot["model_allowlist_snapshots"][0]["models"],
        snapshot["live_free_model_candidates"],
    ):
        by_id = {model["id"]: model for model in collection}
        assert by_id["test/null-request:free"]["pricing"]["request"] is None
        assert by_id["test/null-request:free"]["request_pricing_basis"] == "null_or_absent"
        assert "request" not in by_id["test/absent-request:free"]["pricing"]
        assert by_id["test/absent-request:free"]["request_pricing_basis"] == "null_or_absent"


def test_missing_key_reading_does_not_claim_zero_usage_delta() -> None:
    client = OpenRouterClient(
        ClientSettings(
            api_key="fake",
            preferred_models=("test/one:free",),
            request_cap=150,
            min_chat_interval_seconds=4.0,
        ),
        request_ledger=Path("unused-request-ledger.jsonl"),
    )
    assert _usage_delta_status(client, None, None) == (None, {})
    assert _usage_delta_status(client, {"usage": "0"}, {"usage": "0"}) == (False, {})
