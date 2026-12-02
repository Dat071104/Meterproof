"""Explicitly opted-in, single-pass G1C evidence collection (owner-local output)."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

from services.spike_app.client_support import json_safe, utc_timestamp
from services.spike_app.openrouter_client import (
    OpenRouterClient,
    OpenRouterClientError,
    ProviderHTTPError,
)

ROOT = Path(r"D:\DATA_ENGINEER\METERPROOF\.meterproof\evidence\g1c")
PROMPT = "Reply with the word OK."


def paid_options(allow: bool, cap: str | None, count: int | None) -> PaidGuard | None:
    if not allow and cap is None and count is None:
        return None
    if not allow or cap is None or count is None:
        raise ValueError("paid mode requires all three CLI flags")
    amount = Decimal(cap)
    if not amount.is_finite() or not 0 < amount <= Decimal("0.10") or not 1 <= count <= 6:
        raise ValueError("paid limits exceed authorization")
    return PaidGuard(amount, count)


class PaidGuard:
    def __init__(self, cap: Decimal, count: int) -> None:
        self.cap = cap
        self.count = count
        self.used = 0
        self.spent = Decimal(0)
        self.reserved = Decimal(0)

    def reserve(self, estimate: Decimal) -> None:
        if not estimate.is_finite() or estimate < 0:
            raise ValueError("invalid estimate")
        if self.used >= self.count or self.spent + self.reserved + estimate > self.cap:
            raise ValueError("paid request or spend cap would be exceeded")
        self.used += 1
        self.reserved += estimate

    def settle(self, estimate: Decimal, actual: Decimal) -> None:
        if not actual.is_finite() or actual < 0:
            raise ValueError("invalid provider cost")
        self.spent += actual
        self.reserved -= estimate
        if self.spent + self.reserved > self.cap:
            raise ValueError("provider cost exceeded cap")


def estimate(model: dict[str, Any], max_tokens: int, *, prompt: str = PROMPT) -> Decimal:
    if len(prompt) > 200:
        raise ValueError("synthetic prompt exceeds 200 characters")
    if not 1 <= max_tokens <= 32:
        raise ValueError("output bound exceeds authorization")
    pricing = model["pricing"]
    prices = {key: Decimal(str(value or 0)) for key, value in pricing.items()}
    if any(not value.is_finite() or value < 0 for value in prices.values()):
        raise ValueError("invalid prices")
    if any(value != 0 for key, value in prices.items() if key not in {"prompt", "completion"}):
        raise ValueError("unsupported additional pricing")
    input_price, completion = prices["prompt"], prices["completion"]
    if model["id"].endswith(":free"):
        if input_price or completion:
            raise ValueError("free model has nonzero price")
    elif input_price <= 0 or completion <= 0:
        raise ValueError("paid model must have positive token prices")
    # Owner-approved input reserve includes the fixed synthetic chat template.
    return 512 * input_price + max_tokens * completion


def save(path: Path, value: Any) -> None:
    path.write_text(json.dumps(json_safe(value), indent=2), encoding="utf-8")


def run(guard: PaidGuard, *, free_controls: int = 2) -> None:
    if not 0 <= free_controls <= 3:
        raise ValueError("free control count exceeds plan")
    ROOT.mkdir(parents=True, exist_ok=True)
    state: dict[str, Any] = {"started_at": utc_timestamp(), "origin": "SANDBOX", "records": []}
    client = OpenRouterClient.from_env_file()
    try:
        state["before"] = client.get_key_reading()
        catalog = client.get_models()
        save(ROOT / "catalog.json", catalog)
        free = []
        paid = []
        for model in catalog:
            if str(model.get("id", "")).endswith(":free"):
                estimate(model, 32)  # Any mispriced free claim stops the run.
                free.append(model)
            else:
                try:
                    bound = estimate(model, 32)
                except (ValueError, KeyError, ArithmeticError):
                    continue
                paid.append((model, bound))
        paid.sort(
            key=lambda item: (
                Decimal(item[0]["pricing"]["prompt"]) + Decimal(item[0]["pricing"]["completion"]),
                item[0]["id"],
            )
        )
        if not paid or not free:
            raise ValueError("no eligible catalog models")
        if paid[0][1] * guard.count > Decimal("0.02"):
            raise ValueError("worst-case preflight estimate exceeds USD 0.02")
        free.sort(key=lambda model: model["id"])
        paid_index = 0
        for index in range(free_controls + guard.count):
            is_paid = index >= free_controls
            model, bound = paid[paid_index] if is_paid else (free[index % len(free)], Decimal(0))
            estimate(model, 32, prompt=PROMPT)  # Reject oversized input before dispatch.
            if is_paid:
                if bound * guard.count > Decimal("0.02"):
                    raise ValueError("fallback estimate exceeds preflight ceiling")
                guard.reserve(bound)
            attempt = uuid.uuid4().hex
            record: dict[str, Any] = {
                "attempt_id": attempt,
                "source_receipt_id": uuid.uuid4().hex,
                "model": model["id"],
                "pricing": model["pricing"],
                "estimate": bound,
                "paid": is_paid,
            }
            state["records"].append(record)
            start = time.monotonic()
            try:
                client._transport.pace_chat_dispatch()
                body, _, sent, observed = client._transport.request_json(
                    "POST",
                    "/chat/completions",
                    "g1c_paid" if is_paid else "g1c_control",
                    payload={
                        "model": model["id"],
                        "messages": [{"role": "user", "content": PROMPT}],
                        "max_tokens": 32,
                        "stream": False,
                    },
                    retry_http=False,
                )
                save(ROOT / f"{attempt}_chat.json", body)
                generation_id = body["id"]
                record.update(
                    {
                        "generation_hash": hashlib.sha256(generation_id.encode()).hexdigest()[:16],
                        "sent_at": sent,
                        "observed_at": observed,
                        "latency_seconds": time.monotonic() - start,
                    }
                )
                for lookup in range(4):
                    time.sleep(5)
                    try:
                        metadata = client.get_generation(generation_id)
                        break
                    except ProviderHTTPError as error:
                        if error.status != 404 or lookup == 3:
                            raise
                save(ROOT / f"{attempt}_generation.json", metadata)
                actual = Decimal(str(metadata["total_cost"]))
                record.update(
                    {
                        "total_cost": actual,
                        "tokens_prompt": metadata.get("tokens_prompt"),
                        "tokens_completion": metadata.get("tokens_completion"),
                    }
                )
                if is_paid:
                    guard.settle(bound, actual)
                elif actual != 0:
                    raise ValueError("free generation has nonzero provider cost")
            except ProviderHTTPError as error:
                record["http_status"] = error.status
                if error.status in {401, 402, 403} or not is_paid:
                    raise
                paid_index += 1
                if paid_index >= len(paid):
                    raise ValueError("no fallback paid model remains") from None
        state["after"] = client.get_key_reading()
        state["outcome"] = (
            "condition evidence recorded" if guard.spent > 0 else "no positive cost evidence"
        )
    except (OpenRouterClientError, ValueError, KeyError, ArithmeticError, OSError) as error:
        state["outcome"] = "STOP"
        state["error"] = client.redact_error(str(error))
    finally:
        state.update(
            {
                "spent": guard.spent,
                "reserved_unknown": guard.reserved,
                "paid_requests": guard.used,
                "request_count": client.request_count,
                "finished_at": utc_timestamp(),
            }
        )
        save(ROOT / "run.json", state)
        print(json.dumps(json_safe(state), indent=2))
    if state["outcome"] == "STOP":
        raise SystemExit(3)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-paid", action="store_true")
    parser.add_argument("--max-spend-usd")
    parser.add_argument("--max-paid-requests", type=int)
    args = parser.parse_args()
    guard = paid_options(args.allow_paid, args.max_spend_usd, args.max_paid_requests)
    if guard is None:
        parser.error("G1C requires explicit paid opt-in; existing free runner remains available")
    run(guard)


if __name__ == "__main__":
    main()
