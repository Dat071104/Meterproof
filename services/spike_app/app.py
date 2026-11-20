"""Local app instrumentation for the METERPROOF owner-only provider spike."""

from __future__ import annotations

import hashlib
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from services.spike_app.evidence_ledger import JsonlEvidenceLedger
from services.spike_app.openrouter_client import (
    OpenRouterClient,
    ProviderHTTPError,
    ProviderResponseError,
    ProviderTransportError,
    utc_timestamp,
)

DEFAULT_TENANT_ID = "meterproof-spike-sandbox"
RETRYABLE_STATUSES = {429, 500, 502, 503, 504}
MAX_RETRIES = 3


@dataclass(frozen=True)
class AppResult:
    logical_request_id: str
    provider_attempt_ids: tuple[str, ...]
    outcomes: tuple[str, ...]
    provider_generation_ids: tuple[str | None, ...]
    status: int
    completion_text: str = field(repr=False)
    client_acknowledged: bool = False


class SpikeApp:
    """Creates app-owned identities and receipts around one or more provider dispatches."""

    def __init__(
        self,
        client: OpenRouterClient,
        ledger: JsonlEvidenceLedger | None = None,
        *,
        tenant_id: str = DEFAULT_TENANT_ID,
        after_intent: Callable[[], None] | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self.client = client
        self.ledger = ledger or JsonlEvidenceLedger()
        self.tenant_id = tenant_id
        self.after_intent = after_intent
        self._sleep = sleep or time.sleep
        self._successful_attempts: set[tuple[str, str]] = set()
        self._attempt_lock = threading.Lock()

    @staticmethod
    def _sha256(value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    def _receipt(
        self,
        *,
        logical_request_id: str,
        provider_attempt_id: str,
        outcome: str,
        occurred_at: str,
        provider_generation_id: str | None = None,
    ) -> dict[str, Any]:
        return {
            "schema_version": "1",
            "source_receipt_id": str(uuid.uuid4()),
            "source_event_id": str(uuid.uuid4()),
            "origin": "SANDBOX",
            "source_kind": "APP",
            "tenant_id": self.tenant_id,
            "logical_request_id": logical_request_id,
            "provider_attempt_id": provider_attempt_id,
            "provider_generation_id": provider_generation_id,
            "occurred_at": occurred_at,
            "first_observed_at": utc_timestamp(),
            "outcome": outcome,
            "known_provider_cost_usd": None,
            "provider_amount_evidence_id": None,
            "redaction_status": "SANITIZED",
        }

    def handle_request(
        self,
        prompt: str,
        *,
        max_tokens: int = 32,
        timeout: float = 15.0,
        stream: bool = False,
        stop_after_generation_id: bool = False,
        retry_limit: int = MAX_RETRIES,
        discard_successful_responses: int = 0,
    ) -> AppResult:
        if not isinstance(prompt, str) or not prompt:
            raise ValueError("prompt must be a non-empty string")
        logical_request_id = str(uuid.uuid4())
        prompt_sha256 = self._sha256(prompt)
        retry_limit = min(MAX_RETRIES, max(0, retry_limit))
        discard_remaining = max(0, discard_successful_responses)
        transient_retries = 0
        attempts: list[str] = []
        outcomes: list[str] = []
        generation_ids: list[str | None] = []

        for _ in range(retry_limit + 1 + discard_remaining):
            prepared_chat = self.client.prepare_chat()
            self.ledger.append_model_allowlist(
                logical_request_id,
                [
                    {
                        "id": model_id,
                        "pricing": {
                            "prompt": prompt_price,
                            "completion": completion_price,
                            "request": request_price,
                        },
                    }
                    for model_id, prompt_price, completion_price, request_price in prepared_chat.model_snapshot
                ],
                prepared_chat.models,
                prepared_chat.observed_at,
            )
            provider_attempt_id = str(uuid.uuid4())
            attempts.append(provider_attempt_id)
            intent = self._receipt(
                logical_request_id=logical_request_id,
                provider_attempt_id=provider_attempt_id,
                outcome="REQUEST_INTENT",
                occurred_at=utc_timestamp(),
            )
            self.ledger.append_intent(intent, prompt_sha256)
            if self.after_intent is not None:
                self.after_intent()

            try:
                response = self.client.chat(
                    prompt,
                    max_tokens=max_tokens,
                    timeout=timeout,
                    stream=stream,
                    stop_after_generation_id=stop_after_generation_id,
                    prepared_chat=prepared_chat,
                )
            except ProviderHTTPError as error:
                outcome = (
                    "APP_OBSERVED_FAILURE" if error.body_received else "UNKNOWN_PROVIDER_OUTCOME"
                )
                receipt = self._receipt(
                    logical_request_id=logical_request_id,
                    provider_attempt_id=provider_attempt_id,
                    outcome=outcome,
                    occurred_at=utc_timestamp(),
                    provider_generation_id=error.provider_generation_id,
                )
                self.ledger.append_observation(
                    receipt,
                    prompt_sha256=prompt_sha256,
                    completion_sha256=None,
                    response_body_id=None,
                    generation_id_source=error.generation_id_source,
                    send_at=error.sent_at,
                    response_observed_at=error.response_observed_at,
                    http_status=error.status,
                    stream_complete=None,
                    discarded_for_retry=False,
                )
                outcomes.append(outcome)
                generation_ids.append(error.provider_generation_id)
                if error.status in RETRYABLE_STATUSES and transient_retries < retry_limit:
                    self._sleep(4.0 * (2**transient_retries))
                    transient_retries += 1
                    continue
                return AppResult(
                    logical_request_id,
                    tuple(attempts),
                    tuple(outcomes),
                    tuple(generation_ids),
                    error.status,
                    "",
                )
            except (ProviderTransportError, ProviderResponseError) as error:
                generation_id = getattr(error, "provider_generation_id", None)
                source = getattr(error, "generation_id_source", None)
                receipt = self._receipt(
                    logical_request_id=logical_request_id,
                    provider_attempt_id=provider_attempt_id,
                    outcome="UNKNOWN_PROVIDER_OUTCOME",
                    occurred_at=utc_timestamp(),
                    provider_generation_id=generation_id,
                )
                self.ledger.append_observation(
                    receipt,
                    prompt_sha256=prompt_sha256,
                    completion_sha256=None,
                    response_body_id=getattr(error, "response_body_id", None),
                    generation_id_source=source,
                    send_at=error.sent_at,
                    response_observed_at=error.response_observed_at,
                    http_status=error.http_status,
                    stream_complete=False if stream else None,
                    discarded_for_retry=False,
                )
                outcomes.append("UNKNOWN_PROVIDER_OUTCOME")
                generation_ids.append(generation_id)
                return AppResult(
                    logical_request_id,
                    tuple(attempts),
                    tuple(outcomes),
                    tuple(generation_ids),
                    0,
                    "",
                )

            if not response.body_received:
                receipt = self._receipt(
                    logical_request_id=logical_request_id,
                    provider_attempt_id=provider_attempt_id,
                    outcome="UNKNOWN_PROVIDER_OUTCOME",
                    occurred_at=utc_timestamp(),
                    provider_generation_id=response.provider_generation_id,
                )
                self.ledger.append_observation(
                    receipt,
                    prompt_sha256=prompt_sha256,
                    completion_sha256=None,
                    response_body_id=response.response_body_id,
                    generation_id_source=response.generation_id_source,
                    send_at=response.sent_at,
                    response_observed_at=response.response_observed_at,
                    http_status=response.status,
                    stream_complete=False if stream else None,
                    discarded_for_retry=False,
                )
                outcomes.append("UNKNOWN_PROVIDER_OUTCOME")
                generation_ids.append(response.provider_generation_id)
                return AppResult(
                    logical_request_id,
                    tuple(attempts),
                    tuple(outcomes),
                    tuple(generation_ids),
                    response.status,
                    "",
                )

            completion_sha256 = self._sha256(response.completion_text)
            discard = discard_remaining > 0
            receipt = self._receipt(
                logical_request_id=logical_request_id,
                provider_attempt_id=provider_attempt_id,
                outcome="APP_OBSERVED_SUCCESS",
                occurred_at=utc_timestamp(),
                provider_generation_id=response.provider_generation_id,
            )
            self.ledger.append_observation(
                receipt,
                prompt_sha256=prompt_sha256,
                completion_sha256=completion_sha256,
                response_body_id=response.response_body_id,
                generation_id_source=response.generation_id_source,
                send_at=response.sent_at,
                response_observed_at=response.response_observed_at,
                http_status=response.status,
                stream_complete=response.complete if stream else None,
                discarded_for_retry=discard,
                model=response.model,
                prompt_tokens=response.prompt_tokens,
                completion_tokens=response.completion_tokens,
                finish_reason=response.finish_reason,
            )
            outcomes.append("APP_OBSERVED_SUCCESS")
            generation_ids.append(response.provider_generation_id)
            with self._attempt_lock:
                self._successful_attempts.add((logical_request_id, provider_attempt_id))
            if discard:
                discard_remaining -= 1
                continue
            return AppResult(
                logical_request_id,
                tuple(attempts),
                tuple(outcomes),
                tuple(generation_ids),
                response.status,
                response.completion_text,
            )

        raise RuntimeError("request ended without a provider outcome")

    def acknowledge(self, logical_request_id: str, provider_attempt_id: str) -> str:
        pair = (logical_request_id, provider_attempt_id)
        with self._attempt_lock:
            if pair not in self._successful_attempts:
                raise ValueError("client acknowledgement requires an observed successful attempt")
        ack_at = utc_timestamp()
        self.ledger.append_client_ack(logical_request_id, provider_attempt_id, ack_at)
        return ack_at
