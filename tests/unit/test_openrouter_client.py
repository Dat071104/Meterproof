from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import URLError

import pytest

from services.spike_app.openrouter_client import (
    ClientSettings,
    KeyNotReady,
    NoAllowedFreeModels,
    OpenRouterClient,
    OpenRouterClientError,
    ProviderHTTPError,
    ProviderResponseError,
    ProviderTransportError,
    RequestCapExceeded,
)
from tests.integration.stub_openrouter import StubOpenRouterServer, StubReply


def fake_key() -> str:
    return "sk-or-v1-" + ("a" * 64)


def settings(
    *,
    preferred_models: tuple[str, ...] = ("test/one:free", "test/two:free"),
    request_cap: int = 150,
) -> ClientSettings:
    return ClientSettings(
        api_key=fake_key(),
        preferred_models=preferred_models,
        request_cap=request_cap,
        min_chat_interval_seconds=4.0,
    )


def test_env_loader_ignores_comments_and_cannot_loosen_guards() -> None:
    with TemporaryDirectory(prefix="meterproof-env-test-") as temporary:
        env_file = Path(temporary) / "fake.env"
        env_file.write_text(
            "# ignored\n"
            f"OPENROUTER_API_KEY={fake_key()}\n"
            "METERPROOF_OPENROUTER_MODELS=test/one:free,test/two:free,test/paid\n"
            "METERPROOF_FREE_ONLY=0\n"
            "METERPROOF_MAX_SPEND_USD=1\n"
            "METERPROOF_REQUEST_CAP=200\n"
            "METERPROOF_MIN_SECONDS_BETWEEN_CHAT_CALLS=1\n",
            encoding="utf-8",
        )
        loaded = ClientSettings.from_env_file(env_file)

    assert loaded.preferred_models == ("test/one:free", "test/two:free", "test/paid")
    assert loaded.request_cap == 150
    assert loaded.min_chat_interval_seconds == 4.0
    assert loaded.max_spend_usd.as_tuple().digits == (0,)
    assert loaded.free_only is True
    assert loaded.configured_max_spend_usd == 1
    assert loaded.configured_free_only is False
    assert fake_key() not in repr(loaded)


def test_empty_env_key_fails_without_echoing_any_value() -> None:
    with TemporaryDirectory(prefix="meterproof-empty-key-") as temporary:
        env_file = Path(temporary) / "fake.env"
        env_file.write_text("OPENROUTER_API_KEY=\n", encoding="utf-8")
        with pytest.raises(KeyNotReady) as error:
            ClientSettings.from_env_file(env_file)

    assert "value suppressed" in str(error.value)
    assert "sk-or-v1-" not in str(error.value)


def test_only_free_ids_with_three_exact_zero_prices_pass() -> None:
    candidates = [
        {"id": "test/free:free", "pricing": {"prompt": "0", "completion": "0", "request": "0"}},
        {"id": "test/missing-request:free", "pricing": {"prompt": "0", "completion": "0"}},
        {
            "id": "test/noncanonical-zero:free",
            "pricing": {"prompt": "0.0", "completion": "0", "request": "0"},
        },
        {"id": "test/paid", "pricing": {"prompt": "0", "completion": "0", "request": "0"}},
    ]

    allowed = {item["id"] for item in candidates if OpenRouterClient._is_zero_free_model(item)}
    assert allowed == {"test/free:free"}


def test_n_p1_a_empty_model_list_refuses_without_any_http_call() -> None:
    with (
        TemporaryDirectory(prefix="meterproof-empty-models-") as temporary,
        StubOpenRouterServer() as stub,
    ):
        client = OpenRouterClient(
            settings(preferred_models=()),
            base_url=stub.base_url,
            request_ledger=Path(temporary) / "request_ledger.jsonl",
            allow_local_test_endpoint=True,
        )
        with pytest.raises(NoAllowedFreeModels):
            client.chat("synthetic", max_tokens=8, timeout=1.0)

        assert stub.state.calls == []


def test_unlisted_or_paid_preference_never_dispatches_chat() -> None:
    with (
        TemporaryDirectory(prefix="meterproof-paid-model-") as temporary,
        StubOpenRouterServer() as stub,
    ):
        client = OpenRouterClient(
            settings(preferred_models=("test/paid",)),
            base_url=stub.base_url,
            request_ledger=Path(temporary) / "request_ledger.jsonl",
            allow_local_test_endpoint=True,
        )
        with pytest.raises(NoAllowedFreeModels):
            client.chat("synthetic", max_tokens=8, timeout=1.0)

        assert stub.state.call_count("/chat/completions") == 0
        assert stub.state.call_count("/models") == 1


def test_prepared_fallback_snapshot_is_single_use() -> None:
    with (
        TemporaryDirectory(prefix="meterproof-prepared-chat-") as temporary,
        StubOpenRouterServer() as stub,
    ):
        stub.state.queue(StubReply(generation_id="gen-prepared-1"))
        client = OpenRouterClient(
            settings(),
            base_url=stub.base_url,
            request_ledger=Path(temporary) / "request_ledger.jsonl",
            allow_local_test_endpoint=True,
        )
        prepared = client.prepare_chat()
        result = client.chat("synthetic", max_tokens=8, timeout=1.0, prepared_chat=prepared)
        assert result.provider_generation_id == "gen-prepared-1"

        with pytest.raises(NoAllowedFreeModels, match="already used"):
            client.chat("synthetic", max_tokens=8, timeout=1.0, prepared_chat=prepared)

        assert stub.state.call_count("/chat/completions") == 1


def test_key_reading_keeps_only_safe_fields_and_reduces_daily_cap() -> None:
    with (
        TemporaryDirectory(prefix="meterproof-key-reading-") as temporary,
        StubOpenRouterServer() as stub,
    ):
        stub.state.key_data["free_model_daily_requests"] = {
            "limit": 10,
            "remaining": 10,
            "used": 0,
        }
        client = OpenRouterClient(
            settings(),
            base_url=stub.base_url,
            request_ledger=Path(temporary) / "request_ledger.jsonl",
            allow_local_test_endpoint=True,
        )
        reading = client.get_key_reading()

    assert reading["usage"] == "0.0"
    assert reading["is_free_tier"] is True
    assert reading["free_model_daily_requests"] == {"limit": 10, "remaining": 10, "used": 0}
    assert "label" not in reading
    assert client.request_cap == 8
    assert "sk-or-v1-" not in json.dumps(reading)


def test_generation_metadata_numbers_are_decimal_and_ids_are_validated() -> None:
    with (
        TemporaryDirectory(prefix="meterproof-generation-metadata-") as temporary,
        StubOpenRouterServer() as stub,
    ):
        stub.state.generations["gen-test-1"] = {
            "id": "gen-test-1",
            "total_cost": 0.0000000000000001,
            "usage": 0.0000000000000001,
        }
        client = OpenRouterClient(
            settings(),
            base_url=stub.base_url,
            request_ledger=Path(temporary) / "request_ledger.jsonl",
            allow_local_test_endpoint=True,
        )
        metadata = client.get_generation("gen-test-1")
        assert isinstance(metadata["total_cost"], Decimal)
        assert metadata["total_cost"] == Decimal("0.0000000000000001")
        before = len(stub.state.calls)
        with pytest.raises(OpenRouterClientError):
            client.get_generation("not-a-generation-id")
        assert len(stub.state.calls) == before


def test_request_cap_blocks_dispatch_before_http() -> None:
    with TemporaryDirectory(prefix="meterproof-cap-") as temporary, StubOpenRouterServer() as stub:
        client = OpenRouterClient(
            settings(request_cap=0),
            base_url=stub.base_url,
            request_ledger=Path(temporary) / "request_ledger.jsonl",
            allow_local_test_endpoint=True,
        )
        with pytest.raises(RequestCapExceeded):
            client.get_models()
        assert stub.state.calls == []


def test_usage_delta_is_a_hard_error() -> None:
    client = OpenRouterClient(settings(), request_ledger=Path("unused-request-ledger.jsonl"))
    client.assert_no_usage_delta({"usage": "0"}, {"usage": "0"})
    with pytest.raises(OpenRouterClientError, match="usage changed"):
        client.assert_no_usage_delta({"usage": "0"}, {"usage": "0.000001"})


def test_n_p1_b_redacts_key_shaped_values_from_http_and_transport_errors() -> None:
    secret = fake_key()
    with TemporaryDirectory(prefix="meterproof-redaction-") as temporary:
        env_file = Path(temporary) / "invalid-settings.env"
        env_file.write_text(
            f"OPENROUTER_API_KEY={secret}\nMETERPROOF_REQUEST_CAP={secret}\n",
            encoding="utf-8",
        )
        with pytest.raises(OpenRouterClientError) as config_error:
            ClientSettings.from_env_file(env_file)
        assert secret not in str(config_error.value)

        with StubOpenRouterServer() as stub:
            stub.state.queue(StubReply(status=400, error_body=f"upstream echoed {secret}"))
            client = OpenRouterClient(
                settings(),
                base_url=stub.base_url,
                request_ledger=Path(temporary) / "http-errors.jsonl",
                allow_local_test_endpoint=True,
            )
            client.free_model_allowlist(stub.state.model_catalog)
            with pytest.raises(ProviderHTTPError) as http_error:
                client.chat("synthetic", max_tokens=8, timeout=1.0)
            assert secret not in str(http_error.value)
            assert http_error.value.body_received is True
            ledger = (Path(temporary) / "http-errors.jsonl").read_text(encoding="utf-8")
            assert secret not in ledger

        def failing_opener(_request, *, timeout):
            del timeout
            raise URLError(f"transport failed with {secret}")

        client = OpenRouterClient(
            settings(),
            request_ledger=Path(temporary) / "transport-errors.jsonl",
            opener=failing_opener,
        )
        with pytest.raises(ProviderTransportError) as transport_error:
            client.get_models()
        assert secret not in str(transport_error.value)
        ledger = (Path(temporary) / "transport-errors.jsonl").read_text(encoding="utf-8")
        assert secret not in ledger

        with StubOpenRouterServer() as stub:
            stub.state.queue(StubReply(raw_body=f'{{"error":"{secret}"'.encode()))
            client = OpenRouterClient(
                settings(),
                base_url=stub.base_url,
                request_ledger=Path(temporary) / "json-errors.jsonl",
                allow_local_test_endpoint=True,
            )
            client.free_model_allowlist(stub.state.model_catalog)
            with pytest.raises(ProviderResponseError) as json_error:
                client.chat("synthetic", max_tokens=8, timeout=1.0)
            assert secret not in str(json_error.value)
            ledger = (Path(temporary) / "json-errors.jsonl").read_text(encoding="utf-8")
            assert secret not in ledger

        capped_client = OpenRouterClient(
            settings(request_cap=0),
            request_ledger=Path(temporary) / "cap-errors.jsonl",
        )
        with pytest.raises(RequestCapExceeded) as cap_error:
            capped_client.get_models()
        assert secret not in str(cap_error.value)

        with StubOpenRouterServer() as stub:
            unlisted_client = OpenRouterClient(
                settings(preferred_models=(secret,)),
                base_url=stub.base_url,
                request_ledger=Path(temporary) / "unlisted-errors.jsonl",
                allow_local_test_endpoint=True,
            )
            with pytest.raises(NoAllowedFreeModels) as model_error:
                unlisted_client.chat("synthetic", max_tokens=8, timeout=1.0)
            assert secret not in str(model_error.value)
