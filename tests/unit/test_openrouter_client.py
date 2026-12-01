from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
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


def test_only_free_ids_with_allowed_zero_price_fields_pass() -> None:
    candidates = [
        {"id": "test/free:free", "pricing": {"prompt": "0", "completion": "0", "request": "0"}},
        {
            "id": "test/null-request:free",
            "pricing": {"prompt": "0", "completion": "0", "request": None},
        },
        {"id": "test/missing-request:free", "pricing": {"prompt": "0", "completion": "0"}},
        {
            "id": "test/noncanonical-zero:free",
            "pricing": {"prompt": "0.0", "completion": "0", "request": "0"},
        },
        {
            "id": "test/extra-price:free",
            "pricing": {"prompt": "0", "completion": "0", "request": "0", "image": "0.002"},
        },
        {
            "id": "test/nonzero-request:free",
            "pricing": {"prompt": "0", "completion": "0", "request": "0.0001"},
        },
        {"id": "test/paid", "pricing": {"prompt": "0", "completion": "0", "request": "0"}},
    ]

    allowed = {item["id"] for item in candidates if OpenRouterClient._is_zero_free_model(item)}
    assert allowed == {"test/free:free", "test/null-request:free", "test/missing-request:free"}


def test_n_p1_c_null_request_is_allowed_and_snapshot_basis_is_recorded() -> None:
    model: dict[str, Any] = {
        "id": "test/null-request:free",
        "pricing": {"prompt": "0", "completion": "0", "request": None},
    }
    with TemporaryDirectory(prefix="meterproof-n-p1-c-") as temporary:
        client = OpenRouterClient(
            settings(preferred_models=(model["id"],)),
            request_ledger=Path(temporary) / "request_ledger.jsonl",
        )
        assert client.free_model_allowlist([model]) == {model["id"]}
        assert client.free_model_snapshot == [
            {
                "id": model["id"],
                "pricing": {"prompt": "0", "completion": "0", "request": None},
                "request_pricing_basis": "null_or_absent",
            }
        ]
        assert client.request_count == 0


def test_n_p1_d_nonzero_request_is_rejected_without_http() -> None:
    nonzero_model: dict[str, Any] = {
        "id": "test/nonzero-request:free",
        "pricing": {"prompt": "0", "completion": "0", "request": "0.0001"},
    }
    null_request_model: dict[str, Any] = {
        "id": "test/null-request:free",
        "pricing": {"prompt": "0", "completion": "0", "request": None},
    }
    with TemporaryDirectory(prefix="meterproof-n-p1-d-") as temporary:
        client = OpenRouterClient(
            settings(preferred_models=(null_request_model["id"], nonzero_model["id"])),
            request_ledger=Path(temporary) / "request_ledger.jsonl",
        )
        allowed = client.free_model_allowlist([nonzero_model, null_request_model])
        assert allowed == {null_request_model["id"]}
        assert nonzero_model["id"] not in allowed
        assert client.select_fallback_models(allowed) == [null_request_model["id"]]
        assert client.request_count == 0


def test_n_p1_e_null_request_without_free_suffix_is_rejected() -> None:
    non_free_model: dict[str, Any] = {
        "id": "test/not-free",
        "pricing": {"prompt": "0", "completion": "0", "request": None},
    }
    free_model: dict[str, Any] = {
        "id": "test/valid-free:free",
        "pricing": {"prompt": "0", "completion": "0", "request": None},
    }
    with TemporaryDirectory(prefix="meterproof-n-p1-e-") as temporary:
        client = OpenRouterClient(
            settings(preferred_models=(free_model["id"], non_free_model["id"])),
            request_ledger=Path(temporary) / "request_ledger.jsonl",
        )
        allowed = client.free_model_allowlist([non_free_model, free_model])
        assert allowed == {free_model["id"]}
        assert non_free_model["id"] not in allowed
        assert client.select_fallback_models(allowed) == [free_model["id"]]
        assert client.request_count == 0


def test_n_p1_f_nonzero_image_price_rejects_free_model() -> None:
    model: dict[str, Any] = {
        "id": "test/image-price:free",
        "pricing": {"prompt": "0", "completion": "0", "request": "0", "image": "0.002"},
    }
    with TemporaryDirectory(prefix="meterproof-n-p1-f-") as temporary:
        client = OpenRouterClient(
            settings(preferred_models=(model["id"],)),
            request_ledger=Path(temporary) / "request_ledger.jsonl",
        )
        assert client.free_model_allowlist([model]) == set()
        with pytest.raises(NoAllowedFreeModels):
            client.select_fallback_models()
        assert client.request_count == 0


def test_n_p1_g_absent_request_is_allowed_and_snapshot_basis_is_recorded() -> None:
    model: dict[str, Any] = {
        "id": "test/absent-request:free",
        "pricing": {"prompt": "0", "completion": "0"},
    }
    with TemporaryDirectory(prefix="meterproof-n-p1-g-") as temporary:
        client = OpenRouterClient(
            settings(preferred_models=(model["id"],)),
            request_ledger=Path(temporary) / "request_ledger.jsonl",
        )
        assert client.free_model_allowlist([model]) == {model["id"]}
        snapshot_model = client.free_model_snapshot[0]
        assert snapshot_model["pricing"] == {"prompt": "0", "completion": "0"}
        assert snapshot_model["request_pricing_basis"] == "null_or_absent"
        assert client.request_count == 0


def test_fallback_uses_sorted_allowlisted_models_when_preferences_do_not_match() -> None:
    catalog = [
        {
            "id": model_id,
            "pricing": {"prompt": "0", "completion": "0", "request": "0"},
        }
        for model_id in (
            "test/z-last:free",
            "test/a-first:free",
            "test/c-third:free",
            "test/b-second:free",
        )
    ]
    with TemporaryDirectory(prefix="meterproof-sorted-fallback-") as temporary:
        client = OpenRouterClient(
            settings(preferred_models=("test/not-listed:free",)),
            request_ledger=Path(temporary) / "request_ledger.jsonl",
        )
        allowed = client.free_model_allowlist(catalog)
        assert client.select_fallback_models(allowed) == [
            "test/a-first:free",
            "test/b-second:free",
            "test/c-third:free",
        ]


def test_n_p1_a_empty_allowlist_refuses_without_any_http_call() -> None:
    with (
        TemporaryDirectory(prefix="meterproof-empty-models-") as temporary,
        StubOpenRouterServer() as stub,
    ):
        client = OpenRouterClient(
            settings(),
            base_url=stub.base_url,
            request_ledger=Path(temporary) / "request_ledger.jsonl",
            allow_local_test_endpoint=True,
        )
        with pytest.raises(NoAllowedFreeModels):
            client.select_fallback_models(set())

        assert stub.state.calls == []


def test_unlisted_paid_preference_falls_back_only_to_allowlisted_free_models() -> None:
    with (
        TemporaryDirectory(prefix="meterproof-paid-model-") as temporary,
        StubOpenRouterServer() as stub,
    ):
        stub.state.queue(StubReply(generation_id="gen-free-fallback"))
        client = OpenRouterClient(
            settings(preferred_models=("test/paid",)),
            base_url=stub.base_url,
            request_ledger=Path(temporary) / "request_ledger.jsonl",
            allow_local_test_endpoint=True,
        )
        result = client.chat("synthetic", max_tokens=8, timeout=1.0)

        assert result.provider_generation_id == "gen-free-fallback"
        chat_calls = [call for call in stub.state.calls if call["endpoint"] == "/chat/completions"]
        assert len(chat_calls) == 1
        assert chat_calls[0]["models"] == ["test/one:free", "test/two:free"]
        assert "test/paid" not in chat_calls[0]["models"]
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
            stub.state.model_catalog = []
            unlisted_client = OpenRouterClient(
                settings(preferred_models=(secret,)),
                base_url=stub.base_url,
                request_ledger=Path(temporary) / "unlisted-errors.jsonl",
                allow_local_test_endpoint=True,
            )
            with pytest.raises(NoAllowedFreeModels) as model_error:
                unlisted_client.chat("synthetic", max_tokens=8, timeout=1.0)
            assert secret not in str(model_error.value)
