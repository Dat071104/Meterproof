from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from services.spike_app.client_support import ProviderHTTPError
from services.spike_app.live_lookup import (
    LOOKUP_WAIT_SECONDS,
    _read_app_snapshot,
    count_dispatches,
    is_nonzero_provider_cost,
    lookup_generation_with_retry,
    request_deltas_reconcile,
)


def test_lookup_retries_not_found_at_four_bounded_intervals() -> None:
    calls: list[str] = []
    waits: list[float] = []

    def fetch(generation_id: str) -> dict[str, object]:
        calls.append(generation_id)
        raise ProviderHTTPError(404, body_received=False)

    result = lookup_generation_with_retry(
        fetch,
        "gen-0000000000-meterproof-l5-20261121",
        sleep=waits.append,
    )

    assert result.metadata is None
    assert result.attempts == 4
    assert result.statuses == ("http_404",) * 4
    assert result.reason_code == "metadata_not_found_after_four_tries"
    assert calls == ["gen-0000000000-meterproof-l5-20261121"] * 4
    assert waits == list(LOOKUP_WAIT_SECONDS)


def test_lookup_retries_transient_status_and_keeps_the_success() -> None:
    waits: list[float] = []
    calls = 0

    def fetch(generation_id: str) -> dict[str, object]:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ProviderHTTPError(503, body_received=False)
        return {"id": generation_id, "total_cost": 0}

    result = lookup_generation_with_retry(
        fetch,
        "gen-1795242639-testGeneration01",
        sleep=waits.append,
    )

    assert result.metadata == {"id": "gen-1795242639-testGeneration01", "total_cost": 0}
    assert result.attempts == 2
    assert result.statuses == ("http_503",)
    assert result.reason_code is None
    assert waits == [5.0, 10.0]


def test_non_retryable_http_status_is_not_retried() -> None:
    calls = 0
    waits: list[float] = []

    def fetch(_: str) -> dict[str, object]:
        nonlocal calls
        calls += 1
        raise ProviderHTTPError(401, body_received=False)

    with pytest.raises(ProviderHTTPError):
        lookup_generation_with_retry(fetch, "gen-1795242639-testGeneration01", sleep=waits.append)

    assert calls == 1
    assert waits == [5.0]


def test_request_count_reconciles_only_durable_dispatch_records() -> None:
    with TemporaryDirectory(prefix="meterproof-request-ledger-") as temporary:
        ledger = Path(temporary) / "request_ledger.jsonl"
        ledger.write_text(
            "\n".join(
                json.dumps(record)
                for record in (
                    {"event": "DISPATCH", "attempt_counter": 1},
                    {"event": "HTTP_RESULT", "attempt_counter": 1},
                    {"event": "DISPATCH", "attempt_counter": 2},
                )
            )
            + "\n",
            encoding="utf-8",
        )

        assert count_dispatches(ledger) == 2


def test_malformed_request_ledger_fails_closed() -> None:
    with TemporaryDirectory(prefix="meterproof-request-ledger-bad-") as temporary:
        ledger = Path(temporary) / "request_ledger.jsonl"
        ledger.write_text('{"event":"DISPATCH"}\nnot-json\n', encoding="utf-8")

        with pytest.raises(ValueError, match="line 2"):
            count_dispatches(ledger)


def test_p1_1_l3_timeouts_remain_distinct_from_linkable_l4_stream_cuts() -> None:
    links, unknowns = _read_app_snapshot(
        case_map={
            "8290d860-d708-4e92-a222-76bb055e94c8": "L4",
            "dd89bd95-a69e-44de-9438-eef7a23ba337": "L4",
        }
    )

    l4_links = [link for link in links if link["case_id"] == "L4"]
    l3_unknowns = [item for item in unknowns if item["case_id"] == "L3"]
    assert len(l4_links) == 2
    assert all(isinstance(link["generation_id"], str) for link in l4_links)
    assert len(l3_unknowns) == 3
    assert all(item["resolution"] == "UNDETERMINED" for item in l3_unknowns)
    assert all(item["provider_generation_id"] is None for item in l3_unknowns)


@pytest.mark.parametrize(
    ("client_end", "ledger_end", "expected"),
    [(47, 47, True), (47, 46, False)],
)
def test_request_counter_delta_must_match_dispatch_ledger(
    client_end: int, ledger_end: int, expected: bool
) -> None:
    assert (
        request_deltas_reconcile(
            request_count_start=32,
            request_count_end=client_end,
            ledger_count_start=32,
            ledger_count_end=ledger_end,
        )
        is expected
    )


@pytest.mark.parametrize(
    ("cost", "expected"),
    [(None, False), ("0", False), ("0.0000", False), ("0.0001", True)],
)
def test_free_only_guard_stops_only_on_positive_exact_generation_cost(
    cost: str | None, expected: bool
) -> None:
    assert is_nonzero_provider_cost({"known_provider_cost_usd": cost}) is expected
