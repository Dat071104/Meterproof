"""Local OpenRouter-shaped HTTP stub; it stores prompt hashes, never prompt text."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from queue import Queue
from typing import Any, Self
from urllib.parse import parse_qs, urlsplit


@dataclass(frozen=True)
class StubReply:
    status: int = 200
    generation_id: str | None = None
    body_id: str | None = None
    model: str = "test/one:free"
    completion: str = "ok"
    delay_before_headers: float = 0.0
    stream: bool = False
    error_body: str = "synthetic upstream failure"
    raw_body: bytes | None = None


@dataclass
class StubState:
    replies: Queue[StubReply] = field(default_factory=Queue)
    calls: list[dict[str, Any]] = field(default_factory=list)
    generations: dict[str, dict[str, Any]] = field(default_factory=dict)
    key_data: dict[str, Any] = field(
        default_factory=lambda: {
            "label": "sk-or-v1-abc...789",
            "usage": 0.0,
            "usage_daily": 0.0,
            "usage_weekly": 0.0,
            "usage_monthly": 0.0,
            "limit": 1.0,
            "limit_remaining": 1.0,
            "limit_reset": "monthly",
            "is_free_tier": True,
            "rate_limit": {"requests": 100, "interval": "1h"},
            "free_model_daily_requests": {"limit": 100, "remaining": 100, "used": 0},
        }
    )
    model_catalog: list[dict[str, Any]] = field(
        default_factory=lambda: [
            {
                "id": "test/one:free",
                "pricing": {"prompt": "0", "completion": "0", "request": "0"},
            },
            {
                "id": "test/two:free",
                "pricing": {"prompt": "0", "completion": "0", "request": "0"},
            },
            {
                "id": "test/paid",
                "pricing": {"prompt": "0.01", "completion": "0.01", "request": "0"},
            },
        ]
    )
    lock: threading.Lock = field(default_factory=threading.Lock)

    def queue(self, reply: StubReply) -> None:
        self.replies.put(reply)

    def record_call(self, call: dict[str, Any]) -> None:
        with self.lock:
            self.calls.append(call)

    def call_count(self, endpoint: str) -> int:
        with self.lock:
            return sum(call["endpoint"] == endpoint for call in self.calls)


class StubOpenRouterServer:
    def __init__(self, state: StubState | None = None) -> None:
        self.state = state or StubState()
        state_ref = self.state

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, _format: str, *_args: Any) -> None:
                return

            def _send_json(
                self, status: int, body: dict[str, Any], headers: dict[str, str] | None = None
            ) -> None:
                encoded = json.dumps(body, separators=(",", ":")).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                for name, value in (headers or {}).items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(encoded)

            def do_GET(self) -> None:
                parsed = urlsplit(self.path)
                endpoint = parsed.path.removeprefix("/api/v1")
                state_ref.record_call({"method": "GET", "endpoint": endpoint})
                if parsed.path == "/api/v1/models":
                    self._send_json(200, {"data": state_ref.model_catalog})
                    return
                if parsed.path == "/api/v1/key":
                    self._send_json(200, {"data": state_ref.key_data})
                    return
                if parsed.path == "/api/v1/generation":
                    generation_id = parse_qs(parsed.query).get("id", [""])[0]
                    metadata = state_ref.generations.get(generation_id)
                    if metadata is None:
                        self._send_json(
                            404, {"error": {"code": 404, "message": "Resource not found"}}
                        )
                    else:
                        self._send_json(200, {"data": metadata})
                    return
                self._send_json(404, {"error": {"code": 404, "message": "Resource not found"}})

            def do_POST(self) -> None:
                parsed = urlsplit(self.path)
                endpoint = parsed.path.removeprefix("/api/v1")
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                try:
                    payload = json.loads(raw)
                except json.JSONDecodeError:
                    payload = {}
                if parsed.path != "/api/v1/chat/completions" or not isinstance(payload, dict):
                    self._send_json(404, {"error": {"code": 404, "message": "Resource not found"}})
                    return

                messages = payload.get("messages", [])
                prompt = ""
                if isinstance(messages, list) and messages and isinstance(messages[0], dict):
                    candidate = messages[0].get("content")
                    prompt = candidate if isinstance(candidate, str) else ""
                state_ref.record_call(
                    {
                        "method": "POST",
                        "endpoint": endpoint,
                        "models": payload.get("models"),
                        "max_tokens": payload.get("max_tokens"),
                        "stream": payload.get("stream"),
                        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
                    }
                )
                reply = state_ref.replies.get() if not state_ref.replies.empty() else StubReply()
                if reply.delay_before_headers:
                    time.sleep(reply.delay_before_headers)
                generation_id = reply.generation_id or f"gen-stub-{state_ref.call_count(endpoint)}"
                body_id = reply.body_id or f"chatcmpl-stub-{state_ref.call_count(endpoint)}"
                response_headers = {"X-Generation-Id": generation_id}

                if reply.status >= 400:
                    self._send_json(
                        reply.status, {"error": {"code": reply.status, "message": reply.error_body}}
                    )
                    return
                if reply.raw_body is not None:
                    self.send_response(reply.status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(reply.raw_body)))
                    self.send_header("X-Generation-Id", generation_id)
                    self.end_headers()
                    self.wfile.write(reply.raw_body)
                    return
                if reply.stream or payload.get("stream") is True:
                    chunk = {
                        "id": generation_id,
                        "model": reply.model,
                        "object": "chat.completion.chunk",
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"content": reply.completion},
                                "finish_reason": None,
                            }
                        ],
                    }
                    encoded = ("data: " + json.dumps(chunk, separators=(",", ":")) + "\n\n").encode(
                        "utf-8"
                    )
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("X-Generation-Id", generation_id)
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(encoded)
                    self.wfile.flush()
                    return

                self._send_json(
                    200,
                    {
                        "id": body_id,
                        "model": reply.model,
                        "object": "chat.completion",
                        "choices": [
                            {
                                "index": 0,
                                "message": {"role": "assistant", "content": reply.completion},
                                "finish_reason": "stop",
                            }
                        ],
                        "usage": {"prompt_tokens": 4, "completion_tokens": 1, "total_tokens": 5},
                    },
                    headers=response_headers,
                )

        class QuietThreadingHTTPServer(ThreadingHTTPServer):
            def handle_error(self, _request: Any, _client_address: Any) -> None:
                return

        self.server = QuietThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host!s}:{int(port)}/api/v1"

    def __enter__(self) -> Self:
        self.thread.start()
        return self

    def __exit__(self, *_args: object) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
