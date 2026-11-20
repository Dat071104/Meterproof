"""Loopback-only HTTP shell around the owner-local spike app."""

from __future__ import annotations

import ipaddress
import json
import os
from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from services.spike_app.app import SpikeApp
from services.spike_app.openrouter_client import OpenRouterClient, OpenRouterClientError


def create_http_server(
    app: SpikeApp, *, host: str = "127.0.0.1", port: int = 8787
) -> ThreadingHTTPServer:
    if not ipaddress.ip_address(host).is_loopback:
        raise ValueError("spike app may bind only to a loopback address")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, _format: str, *_args: Any) -> None:
            return

        def _respond(self, status: int, body: Mapping[str, Any]) -> None:
            encoded = json.dumps(dict(body), separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def _read_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 32_768:
                raise ValueError("request body size is invalid")
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(data, dict):
                raise TypeError("request body must be an object")
            return data

        def do_POST(self) -> None:
            try:
                body = self._read_body()
                if self.path == "/v1/requests":
                    allowed_fields = {"prompt", "max_tokens", "timeout", "stream"}
                    if set(body) - allowed_fields:
                        raise ValueError("request contains unsupported fields")
                    prompt = body.get("prompt")
                    if not isinstance(prompt, str):
                        raise ValueError("request prompt must be a string")
                    max_tokens = body.get("max_tokens", 32)
                    timeout = body.get("timeout", 15.0)
                    stream = body.get("stream", False)
                    if not isinstance(max_tokens, int) or isinstance(max_tokens, bool):
                        raise ValueError("max_tokens must be an integer")
                    if not 1 <= max_tokens <= 2000:
                        raise ValueError("max_tokens is outside the spike bounds")
                    if (
                        not isinstance(timeout, (int, float))
                        or isinstance(timeout, bool)
                        or not 0 < timeout <= 60
                    ):
                        raise ValueError("timeout must be between 0 and 60 seconds")
                    if not isinstance(stream, bool):
                        raise ValueError("stream must be a boolean")
                    result = app.handle_request(
                        prompt,
                        max_tokens=max_tokens,
                        timeout=float(timeout),
                        stream=stream,
                    )
                    self._respond(
                        result.status if result.status >= 400 else 200,
                        {
                            "logical_request_id": result.logical_request_id,
                            "provider_attempt_ids": list(result.provider_attempt_ids),
                            "outcomes": list(result.outcomes),
                            "provider_generation_ids": list(result.provider_generation_ids),
                            "completion": result.completion_text,
                            "client_acknowledged": result.client_acknowledged,
                        },
                    )
                    return
                if self.path == "/v1/acks":
                    if set(body) != {"logical_request_id", "provider_attempt_id"}:
                        raise ValueError("ack request fields are invalid")
                    ack_at = app.acknowledge(
                        str(body.get("logical_request_id", "")),
                        str(body.get("provider_attempt_id", "")),
                    )
                    self._respond(200, {"client_ack_at": ack_at})
                    return
                self._respond(404, {"error": "not found"})
            except (ValueError, TypeError, json.JSONDecodeError) as error:
                self._respond(
                    400,
                    {"error": app.client.redact_error(str(error))},
                )
            except OpenRouterClientError as error:
                self._respond(
                    502,
                    {"error": app.client.redact_error(str(error))},
                )

    class QuietThreadingHTTPServer(ThreadingHTTPServer):
        def handle_error(self, _request: Any, _client_address: Any) -> None:
            return

    return QuietThreadingHTTPServer((host, port), Handler)


def serve() -> None:
    client = OpenRouterClient.from_env_file()
    app = SpikeApp(client)
    port = int(os.environ.get("METERPROOF_SPIKE_PORT", "8787"))
    server = create_http_server(app, port=port)
    server.serve_forever()


if __name__ == "__main__":
    serve()
