"""Free-only OpenRouter API client for the owner-local evidence spike."""

from __future__ import annotations

import re
import threading
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from services.spike_app.client_config import ClientSettings
from services.spike_app.client_support import (
    API_ROOT,
    DEFAULT_REQUEST_LEDGER,
    MAX_FALLBACK_MODELS,
    ChatResult,
    KeyNotReady,
    NoAllowedFreeModels,
    OpenRouterClientError,
    ProviderHTTPError,
    ProviderResponseError,
    ProviderTransportError,
    RequestCapExceeded,
    chat_result_from_body,
    redact_text,
    utc_timestamp,
)
from services.spike_app.http_transport import OpenRouterHTTPTransport
from services.spike_app.key_usage import KeyUsageReader
from services.spike_app.streaming import read_chat_stream

__all__ = [
    "ChatResult",
    "ClientSettings",
    "KeyNotReady",
    "NoAllowedFreeModels",
    "OpenRouterClient",
    "OpenRouterClientError",
    "PreparedChat",
    "ProviderHTTPError",
    "ProviderResponseError",
    "ProviderTransportError",
    "RequestCapExceeded",
    "redact_text",
    "utc_timestamp",
]


@dataclass(frozen=True)
class PreparedChat:
    models: tuple[str, ...]
    model_snapshot: tuple[tuple[str, Any, Any, Any], ...]
    pricing_guard_snapshot: tuple[tuple[str, tuple[tuple[str, Any], ...], str], ...]
    observed_at: str
    prepared_id: str
    client_token: str = field(repr=False)


class OpenRouterClient:
    """Loads the owner-local key and guards every authorized provider call."""

    @classmethod
    def from_env_file(cls, path: Path | None = None) -> OpenRouterClient:
        return cls(ClientSettings.from_env_file(path))

    def __init__(
        self,
        settings: ClientSettings,
        *,
        base_url: str = API_ROOT,
        request_ledger: Path = Path(DEFAULT_REQUEST_LEDGER),
        opener: Callable[..., Any] | None = None,
        sleep: Callable[[float], None] | None = None,
        monotonic: Callable[[], float] | None = None,
        allow_local_test_endpoint: bool = False,
    ) -> None:
        transport_arguments: dict[str, Any] = {
            "api_key": settings.api_key,
            "request_cap": settings.request_cap,
            "min_chat_interval_seconds": settings.min_chat_interval_seconds,
            "base_url": base_url,
            "request_ledger": request_ledger,
            "allow_local_test_endpoint": allow_local_test_endpoint,
        }
        if opener is not None:
            transport_arguments["opener"] = opener
        if sleep is not None:
            transport_arguments["sleep"] = sleep
        if monotonic is not None:
            transport_arguments["monotonic"] = monotonic
        self._settings = settings
        self._client_token = uuid.uuid4().hex
        self._prepared_lock = threading.Lock()
        self._prepared_ids: set[str] = set()
        self._transport = OpenRouterHTTPTransport(**transport_arguments)
        self._key_usage = KeyUsageReader(self._transport)
        self._free_models: set[str] | None = None
        self._free_model_snapshot: list[dict[str, Any]] = []
        self._free_model_candidates: list[dict[str, Any]] = []

    def get_models(self) -> list[dict[str, Any]]:
        body, _, _, _ = self._transport.request_json("GET", "/models", "model_catalog")
        data = body.get("data")
        if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
            raise ProviderResponseError("OpenRouter model catalog was malformed")
        return data

    @staticmethod
    def request_pricing_basis(pricing: Mapping[str, Any]) -> str:
        request_price = pricing.get("request")
        if request_price == "0":
            return "explicit_zero"
        if request_price is None:
            return "null_or_absent"
        raise ValueError("request pricing has no allowed zero-cost basis")

    @staticmethod
    def _is_zero_free_model(model: Mapping[str, Any]) -> bool:
        model_id = model.get("id")
        pricing = model.get("pricing")
        if (
            not isinstance(model_id, str)
            or not model_id.endswith(":free")
            or not isinstance(pricing, dict)
            or pricing.get("prompt") != "0"
            or pricing.get("completion") != "0"
        ):
            return False
        try:
            OpenRouterClient.request_pricing_basis(pricing)
        except ValueError:
            return False
        return all(
            value == "0" or value is None
            for field_name, value in pricing.items()
            if field_name not in {"prompt", "completion", "request"}
        )

    def free_model_allowlist(self, catalog: list[dict[str, Any]] | None = None) -> set[str]:
        models = catalog if catalog is not None else self.get_models()
        free_candidates = [
            model
            for model in models
            if isinstance(model.get("id"), str) and model["id"].endswith(":free")
        ]
        accepted = [model for model in models if self._is_zero_free_model(model)]
        self._free_models = {str(model["id"]) for model in accepted}
        self._free_model_candidates = []
        for model in free_candidates:
            pricing = model.get("pricing")
            pricing = pricing if isinstance(pricing, dict) else {}
            candidate = {"id": str(model["id"]), "pricing": dict(pricing)}
            try:
                candidate["request_pricing_basis"] = self.request_pricing_basis(pricing)
            except ValueError:
                pass
            self._free_model_candidates.append(candidate)
        self._free_model_snapshot = [
            {
                "id": str(model["id"]),
                "pricing": dict(model["pricing"]),
                "request_pricing_basis": self.request_pricing_basis(model["pricing"]),
            }
            for model in accepted
        ]
        return set(self._free_models)

    @property
    def free_model_snapshot(self) -> list[dict[str, Any]]:
        return [
            {
                "id": model["id"],
                "pricing": dict(model["pricing"]),
                "request_pricing_basis": model["request_pricing_basis"],
            }
            for model in self._free_model_snapshot
        ]

    @property
    def free_model_candidates(self) -> list[dict[str, Any]]:
        return [
            {
                **model,
                "pricing": dict(model["pricing"]),
            }
            for model in self._free_model_candidates
        ]

    def select_fallback_models(self, allowed_models: set[str] | None = None) -> list[str]:
        allowed = (
            allowed_models
            if allowed_models is not None
            else (
                self._free_models if self._free_models is not None else self.free_model_allowlist()
            )
        )
        selected: list[str] = []
        for model_id in self._settings.preferred_models:
            if model_id in allowed and model_id not in selected:
                selected.append(model_id)
            if len(selected) == MAX_FALLBACK_MODELS:
                break
        if not selected:
            selected = sorted(allowed)[:MAX_FALLBACK_MODELS]
        if not selected:
            raise NoAllowedFreeModels("no model passed the live free-only allowlist")
        return selected

    def prepare_chat(self) -> PreparedChat:
        """Refresh catalog pricing before the app records its next dispatch intent."""
        catalog = self.get_models()
        allowed = self.free_model_allowlist(catalog)
        models = tuple(self.select_fallback_models(allowed))
        accepted = [model for model in catalog if self._is_zero_free_model(model)]
        model_snapshot = tuple(
            (
                str(model["id"]),
                model["pricing"]["prompt"],
                model["pricing"]["completion"],
                model["pricing"].get("request"),
            )
            for model in accepted
        )
        pricing_guard_snapshot = tuple(
            (
                str(model["id"]),
                tuple(model["pricing"].items()),
                self.request_pricing_basis(model["pricing"]),
            )
            for model in accepted
        )
        self._transport.ensure_request_capacity(1)
        prepared_id = uuid.uuid4().hex
        with self._prepared_lock:
            self._prepared_ids.add(prepared_id)
        return PreparedChat(
            models,
            model_snapshot,
            pricing_guard_snapshot,
            utc_timestamp(),
            prepared_id,
            self._client_token,
        )

    def get_key_reading(self) -> dict[str, Any]:
        return self._key_usage.read()

    def redact_error(self, message: str) -> str:
        """Redact errors without exposing the credential to app code."""
        return redact_text(message, self._settings.api_key)

    def assert_no_usage_delta(self, before: Mapping[str, Any], after: Mapping[str, Any]) -> None:
        self._key_usage.assert_no_usage_delta(before, after)

    @staticmethod
    def usage_delta(
        before: Mapping[str, Any], after: Mapping[str, Any]
    ) -> dict[str, tuple[Any, Any]]:
        return KeyUsageReader.usage_delta(before, after)

    def chat(
        self,
        prompt: str,
        *,
        max_tokens: int,
        timeout: float,
        stream: bool = False,
        stop_after_generation_id: bool = False,
        prepared_chat: PreparedChat | None = None,
    ) -> ChatResult:
        if not isinstance(prompt, str) or not prompt:
            raise OpenRouterClientError("chat prompt must be a non-empty string")
        if max_tokens < 1:
            raise OpenRouterClientError("max_tokens must be positive")
        prepared = prepared_chat or self.prepare_chat()
        with self._prepared_lock:
            if (
                prepared.client_token != self._client_token
                or prepared.prepared_id not in self._prepared_ids
            ):
                raise NoAllowedFreeModels("chat preparation was invalid, stale or already used")
            self._prepared_ids.remove(prepared.prepared_id)
        allowed: set[str] = set()
        for model_id, pricing_fields, recorded_basis in prepared.pricing_guard_snapshot:
            pricing = dict(pricing_fields)
            try:
                current_basis = self.request_pricing_basis(pricing)
            except ValueError:
                continue
            if recorded_basis == current_basis and self._is_zero_free_model(
                {"id": model_id, "pricing": pricing}
            ):
                allowed.add(model_id)
        models = list(prepared.models)
        if (
            not models
            or len(models) > MAX_FALLBACK_MODELS
            or models != self.select_fallback_models(allowed)
        ):
            raise NoAllowedFreeModels("chat fallback list was empty or outside the live allowlist")
        payload = {
            "models": models,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "stream": stream,
        }
        self._transport.pace_chat_dispatch()
        if stream:
            return self._stream_chat(payload, timeout, stop_after_generation_id)

        body, headers, sent_at, response_observed_at = self._transport.request_json(
            "POST",
            "/chat/completions",
            "chat_completion",
            payload=payload,
            timeout=timeout,
            retry_http=False,
        )
        return chat_result_from_body(
            body,
            headers,
            streamed=False,
            complete=True,
            body_received=True,
            sent_at=sent_at,
            response_observed_at=response_observed_at,
        )

    def _stream_chat(
        self, payload: Mapping[str, Any], timeout: float, stop_after_generation_id: bool
    ) -> ChatResult:
        call_id = uuid.uuid4().hex
        response, _, sent_at = self._transport.open_once(
            "POST",
            "/chat/completions",
            "chat_stream",
            payload=payload,
            timeout=timeout,
            call_id=call_id,
            retry_attempt=1,
        )
        parsed = read_chat_stream(
            response,
            response.headers,
            sent_at,
            stop_after_generation_id=stop_after_generation_id,
            secret=self._settings.api_key,
        )
        return chat_result_from_body(
            parsed.body,
            parsed.headers,
            streamed=True,
            complete=parsed.complete,
            body_received=parsed.body_received,
            sent_at=sent_at,
            response_observed_at=parsed.response_observed_at,
            partial_text=parsed.partial_text,
        )

    def get_generation(self, generation_id: str) -> dict[str, Any]:
        if not re.fullmatch(r"gen-[0-9A-Za-z-]+", generation_id):
            raise OpenRouterClientError("generation ID did not match the documented format")
        body, _, _, _ = self._transport.request_json(
            "GET",
            "/generation",
            "generation_metadata",
            query={"id": generation_id},
            retry_http=False,
        )
        data = body.get("data")
        if not isinstance(data, dict):
            raise ProviderResponseError("OpenRouter generation metadata was malformed")
        return data

    @property
    def request_count(self) -> int:
        return self._transport.request_count

    @property
    def request_cap(self) -> int:
        return self._transport.request_cap
