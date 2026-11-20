"""Durable owner-local app receipts; no prompt or completion text is persisted."""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from services.spike_app.client_support import utc_timestamp

DEFAULT_APP_LEDGER = Path(r"D:\DATA_ENGINEER\METERPROOF\.meterproof\evidence\p1\app_ledger.jsonl")


class JsonlEvidenceLedger:
    """Append-only app ledger with an explicit fsync for request intent."""

    def __init__(self, path: Path = DEFAULT_APP_LEDGER) -> None:
        self.path = path
        self._lock = threading.Lock()

    def append(self, record: Mapping[str, Any], *, fsync: bool = False) -> None:
        encoded = (json.dumps(dict(record), sort_keys=True, separators=(",", ":")) + "\n").encode(
            "utf-8"
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            descriptor = os.open(self.path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
            try:
                view = memoryview(encoded)
                while view:
                    written = os.write(descriptor, view)
                    if written <= 0:
                        raise OSError("app ledger append made no progress")
                    view = view[written:]
                if fsync:
                    os.fsync(descriptor)
            finally:
                os.close(descriptor)

    def append_intent(self, receipt: Mapping[str, Any], prompt_sha256: str) -> None:
        observed_receipt = dict(receipt)
        observed_receipt["first_observed_at"] = utc_timestamp()
        self.append(
            {
                "record_type": "REQUEST_INTENT",
                "source_receipt": observed_receipt,
                "prompt_sha256": prompt_sha256,
            },
            fsync=True,
        )

    def append_model_allowlist(
        self,
        logical_request_id: str,
        models: list[dict[str, Any]],
        selected_models: tuple[str, ...],
        observed_at: str | None = None,
    ) -> None:
        self.append(
            {
                "record_type": "MODEL_ALLOWLIST",
                "logical_request_id": logical_request_id,
                "observed_at": observed_at or utc_timestamp(),
                "models": models,
                "selected_models": list(selected_models),
            },
            fsync=True,
        )

    def append_observation(
        self,
        receipt: Mapping[str, Any],
        *,
        prompt_sha256: str,
        completion_sha256: str | None,
        response_body_id: str | None,
        generation_id_source: str | None,
        send_at: str | None,
        response_observed_at: str | None,
        http_status: int | None,
        stream_complete: bool | None,
        discarded_for_retry: bool,
        model: str | None = None,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        finish_reason: str | None = None,
    ) -> None:
        observed_receipt = dict(receipt)
        observed_receipt["first_observed_at"] = utc_timestamp()
        self.append(
            {
                "record_type": "APP_OBSERVATION",
                "source_receipt": observed_receipt,
                "prompt_sha256": prompt_sha256,
                "completion_sha256": completion_sha256,
                "response_body_id": response_body_id,
                "provider_generation_id_source": generation_id_source,
                "send_at": send_at,
                "response_observed_at": response_observed_at,
                "http_status": http_status,
                "stream_complete": stream_complete,
                "discarded_for_retry": discarded_for_retry,
                "model": model,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "finish_reason": finish_reason,
            },
            fsync=True,
        )

    def append_client_ack(
        self, logical_request_id: str, provider_attempt_id: str, client_ack_at: str
    ) -> None:
        self.append(
            {
                "record_type": "CLIENT_ACK",
                "logical_request_id": logical_request_id,
                "provider_attempt_id": provider_attempt_id,
                "client_ack_at": client_ack_at,
            },
            fsync=True,
        )
