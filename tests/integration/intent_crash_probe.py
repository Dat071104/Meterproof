"""Child-process probe that dies after request-intent fsync and before provider dispatch."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from services.spike_app.app import JsonlEvidenceLedger, SpikeApp
from services.spike_app.openrouter_client import ClientSettings, OpenRouterClient


def stop_after_intent() -> None:
    os._exit(23)


def main() -> None:
    base_url, app_ledger, request_ledger = sys.argv[1:4]
    settings = ClientSettings(
        api_key="sk-or-v1-" + ("a" * 64),
        preferred_models=("test/one:free",),
        request_cap=150,
        min_chat_interval_seconds=4.0,
    )
    client = OpenRouterClient(
        settings,
        base_url=base_url,
        request_ledger=Path(request_ledger),
        allow_local_test_endpoint=True,
    )
    app = SpikeApp(
        client,
        JsonlEvidenceLedger(Path(app_ledger)),
        after_intent=stop_after_intent,
    )
    app.handle_request("synthetic kill-window prompt", max_tokens=8, timeout=1.0)


if __name__ == "__main__":
    main()
