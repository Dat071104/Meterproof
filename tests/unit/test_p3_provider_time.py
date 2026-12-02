"""Provider event time must have provider provenance, independent of APP time."""

import pytest

from services.spike_app.provider_evidence import build_provider_evidence


def test_missing_provider_time_is_rejected():
    with pytest.raises(ValueError, match="created_at"):
        build_provider_evidence(
            {},
            generation_id="synthetic-g",
            logical_request_id=None,
            provider_attempt_id=None,
            occurred_at_fallback="2026-11-01T00:00:00Z",
            observed_at="2026-12-01T00:00:00Z",
        )


def test_provider_time_is_normalized_to_utc():
    result = build_provider_evidence(
        {"created_at": "2026-12-01T07:00:01+07:00"},
        generation_id="synthetic-g",
        logical_request_id=None,
        provider_attempt_id=None,
        occurred_at_fallback="ignored",
        observed_at="2026-12-01T00:00:02Z",
    )
    assert result["source_receipt"]["occurred_at"] == "2026-12-01T00:00:01Z"
