"""Exercise session orchestration with a fake client; never read a key or call a provider."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from services.spike_app import live_run
from services.spike_app.client_support import NoAllowedFreeModels, RequestCapExceeded


def _session(
    monkeypatch: pytest.MonkeyPatch,
    readings: list[Any],
    *,
    dispatch_error: Exception | None = None,
) -> tuple[int, dict[str, Any], MagicMock]:
    client = MagicMock()
    client.get_key_reading.side_effect = readings
    client.get_models.side_effect = dispatch_error or NoAllowedFreeModels("offline")
    client.request_count = 0
    client.request_cap = 150
    client.free_model_candidates = []
    client.usage_delta.side_effect = lambda before, after: (
        {"usage": (before["usage"], after["usage"])} if before != after else {}
    )
    summaries: list[dict[str, Any]] = []
    monkeypatch.setattr(live_run.OpenRouterClient, "from_env_file", lambda: client)
    monkeypatch.setattr(
        live_run, "_write_sanitized_snapshot", lambda *args: live_run.ROOT / "not-written.json"
    )
    monkeypatch.setattr(live_run, "_write_raw_summary", lambda path, item: summaries.append(item))
    result = live_run.run_live_session()
    return result, summaries[0], client


@pytest.mark.parametrize("reading", [{"usage": None}, {}])
def test_missing_pre_usage_stops_before_catalog_or_inference(
    monkeypatch: pytest.MonkeyPatch, reading: dict[str, Any]
) -> None:
    result, summary, client = _session(monkeypatch, [reading, {"usage": "0"}])
    assert result == 4
    assert summary["status"] == "STOP_PROVIDER_GUARD"
    assert summary["usage_delta"] is None
    client.get_models.assert_not_called()


@pytest.mark.parametrize("reading", [{"usage": None}, {}])
def test_missing_post_usage_stops_without_claiming_zero(
    monkeypatch: pytest.MonkeyPatch, reading: dict[str, Any]
) -> None:
    result, summary, _ = _session(monkeypatch, [{"usage": "0"}, reading])
    assert result == 4
    assert summary["status"] == "STOP_KEY_USAGE_UNAVAILABLE"
    assert summary["usage_delta"] is None


@pytest.mark.parametrize(
    "after", [RequestCapExceeded("post read cap"), {"usage": "1"}, {"usage": None}]
)
def test_first_stop_and_reason_survive_finally(monkeypatch: pytest.MonkeyPatch, after: Any) -> None:
    result, summary, _ = _session(
        monkeypatch, [{"usage": "0"}, after], dispatch_error=RequestCapExceeded("dispatch cap")
    )
    assert result == 4
    assert summary["status"] == "STOP_REQUEST_CAP"
    assert summary["stop_reason"] == "The configured or live request cap blocked a dispatch."


@pytest.mark.parametrize("reading", [{"usage": None}, {}])
def test_missing_usage_delta_is_unknown(reading: dict[str, Any]) -> None:
    assert live_run._usage_delta_status(MagicMock(), reading, reading) == (None, {})
