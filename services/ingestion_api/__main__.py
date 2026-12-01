"""Run the private API on loopback for local development and tests."""

from __future__ import annotations

import os

import uvicorn


def main() -> None:
    uvicorn.run(
        "services.ingestion_api.app:app",
        host="127.0.0.1",
        port=int(os.getenv("METERPROOF_API_PORT", "8765")),
        access_log=False,
    )


if __name__ == "__main__":
    main()
