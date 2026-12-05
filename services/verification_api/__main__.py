"""Run the read-only verification API with Uvicorn on its own port."""

from __future__ import annotations

import os

import uvicorn

from services.verification_api.app import app
from services.verification_api.metrics import maybe_start_verification_metrics_server


def main() -> None:
    host = os.getenv("METERPROOF_VERIFICATION_API_HOST", "127.0.0.1")
    port = int(os.getenv("METERPROOF_VERIFICATION_API_PORT", "8001"))
    maybe_start_verification_metrics_server(app.state.metrics)
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
