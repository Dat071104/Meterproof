"""Safe GET /key metadata capture and zero-usage comparison."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from services.spike_app.client_support import (
    OpenRouterClientError,
    ProviderResponseError,
    json_safe,
)
from services.spike_app.http_transport import OpenRouterHTTPTransport


class KeyUsageReader:
    def __init__(self, transport: OpenRouterHTTPTransport) -> None:
        self._transport = transport

    def read(self) -> dict[str, Any]:
        body, _, _, _ = self._transport.request_json("GET", "/key", "key_usage")
        data = body.get("data")
        if not isinstance(data, dict):
            raise ProviderResponseError("OpenRouter key metadata was malformed")

        fields = (
            "usage",
            "usage_daily",
            "usage_weekly",
            "usage_monthly",
            "byok_usage",
            "byok_usage_daily",
            "byok_usage_weekly",
            "byok_usage_monthly",
            "limit",
            "limit_remaining",
            "limit_reset",
            "is_free_tier",
            "rate_limit",
            "free_model_daily_requests",
        )
        reading = {name: json_safe(data[name]) for name in fields if name in data}
        daily = data.get("free_model_daily_requests")
        if isinstance(daily, dict) and "limit" in daily:
            try:
                self._transport.set_daily_request_limit(Decimal(str(daily["limit"])))
            except (ArithmeticError, ValueError):
                raise ProviderResponseError(
                    "OpenRouter daily request limit was malformed"
                ) from None
        return reading

    @staticmethod
    def usage_delta(
        before: Mapping[str, Any], after: Mapping[str, Any]
    ) -> dict[str, tuple[Any, Any]]:
        usage_fields = (
            "usage",
            "usage_daily",
            "usage_weekly",
            "usage_monthly",
            "byok_usage",
            "byok_usage_daily",
            "byok_usage_weekly",
            "byok_usage_monthly",
        )
        return {
            field: (before.get(field), after.get(field))
            for field in usage_fields
            if before.get(field) != after.get(field)
        }

    def assert_no_usage_delta(self, before: Mapping[str, Any], after: Mapping[str, Any]) -> None:
        delta = self.usage_delta(before, after)
        if delta:
            fields = ", ".join(sorted(delta))
            raise OpenRouterClientError(
                f"OpenRouter key usage changed during the live session ({fields})"
            )
