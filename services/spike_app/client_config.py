"""Owner-local client configuration; this helper is only called by the spike client."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from services.spike_app.client_support import (
    DEFAULT_ENV_FILE,
    MAX_REQUESTS,
    MIN_CHAT_INTERVAL_SECONDS,
    KeyNotReady,
    OpenRouterClientError,
)


@dataclass(frozen=True)
class ClientSettings:
    api_key: str = field(repr=False)
    preferred_models: tuple[str, ...]
    request_cap: int
    min_chat_interval_seconds: float
    max_spend_usd: Decimal = Decimal(0)
    free_only: bool = True
    configured_max_spend_usd: Decimal = field(default=Decimal(0), repr=False)
    configured_free_only: bool = field(default=True, repr=False)

    @classmethod
    def from_env_file(cls, path: Path | None = None) -> ClientSettings:
        env_path = path or Path(os.environ.get("METERPROOF_OPENROUTER_ENV_FILE", DEFAULT_ENV_FILE))
        try:
            contents = env_path.read_text(encoding="utf-8")
        except OSError as error:
            raise KeyNotReady("owner-local OpenRouter settings are unavailable") from error

        values: dict[str, str] = {}
        for raw_line in contents.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, _, value = line.partition("=")
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            values[name.strip()] = value

        api_key = values.get("OPENROUTER_API_KEY", "").strip()
        if not api_key:
            raise KeyNotReady("owner-local OpenRouter key is empty; value suppressed")

        model_value = values.get("METERPROOF_OPENROUTER_MODELS", "")
        preferred_models = tuple(model.strip() for model in model_value.split(",") if model.strip())
        try:
            request_cap = min(
                MAX_REQUESTS,
                max(0, int(values.get("METERPROOF_REQUEST_CAP", "150"))),
            )
            min_chat_interval = max(
                MIN_CHAT_INTERVAL_SECONDS,
                float(values.get("METERPROOF_MIN_SECONDS_BETWEEN_CHAT_CALLS", "4")),
            )
            configured_max_spend = Decimal(values.get("METERPROOF_MAX_SPEND_USD", "0"))
            configured_free_only = values.get("METERPROOF_FREE_ONLY", "1").strip().lower() not in {
                "0",
                "false",
                "no",
            }
        except (ValueError, ArithmeticError) as error:
            raise OpenRouterClientError(
                "invalid OpenRouter guard setting", secret=api_key
            ) from error

        return cls(
            api_key=api_key,
            preferred_models=preferred_models,
            request_cap=request_cap,
            min_chat_interval_seconds=min_chat_interval,
            max_spend_usd=Decimal(0),
            free_only=True,
            configured_max_spend_usd=configured_max_spend,
            configured_free_only=configured_free_only,
        )
