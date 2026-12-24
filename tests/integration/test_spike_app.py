from __future__ import annotations

import json
import shutil
import subprocess
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from services.spike_app.app import JsonlEvidenceLedger, SpikeApp
from services.spike_app.openrouter_client import ClientSettings, OpenRouterClient
from services.spike_app.server import create_http_server
from tests.integration.stub_openrouter import StubOpenRouterServer, StubReply

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "contracts" / "jsonschema" / "source_receipt.v1.schema.json"
CRASH_PROBE = Path(__file__).resolve().with_name("intent_crash_probe.py")


class FakeClock:
    def __init__(self) -> None:
        self.value = 0.0

    def monotonic(self) -> float:
        return self.value

    def sleep(self, seconds: float) -> None:
        self.value += seconds


def make_app(stub: StubOpenRouterServer, directory: Path) -> tuple[SpikeApp, FakeClock]:
    clock = FakeClock()
    client = OpenRouterClient(
        ClientSettings(
            api_key="sk-or-v1-" + ("a" * 64),
            preferred_models=("test/one:free", "test/two:free"),
            request_cap=150,
            min_chat_interval_seconds=4.0,
        ),
        base_url=stub.base_url,
        request_ledger=directory / "request_ledger.jsonl",
        sleep=clock.sleep,
        monotonic=clock.monotonic,
        allow_local_test_endpoint=True,
    )
    app = SpikeApp(client, JsonlEvidenceLedger(directory / "app_ledger.jsonl"), sleep=clock.sleep)
    return app, clock


def load_events(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def validate_app_receipts(events: list[dict[str, object]]) -> None:
    validator = Draft202012Validator(
        json.loads(SCHEMA.read_text(encoding="utf-8")),
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )
    for event in events:
        if "source_receipt" in event:
            validator.validate(event["source_receipt"])


def test_request_intent_is_fsynced_before_process_termination_and_dispatch() -> None:
    with TemporaryDirectory(prefix="meterproof-kill-window-") as temporary:
        directory = Path(temporary)
        with StubOpenRouterServer() as stub:
            uv_executable = shutil.which("uv")
            assert uv_executable is not None
            command = [
                uv_executable,
                "run",
                "--locked",
                "--offline",
                "python",
                str(CRASH_PROBE),
                stub.base_url,
                str(directory / "app_ledger.jsonl"),
                str(directory / "request_ledger.jsonl"),
            ]
            completed = subprocess.run(
                command,
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                check=False,
            )

            assert completed.returncode == 23
            assert stub.state.call_count("/models") == 1
            assert stub.state.call_count("/chat/completions") == 0

        events = load_events(directory / "app_ledger.jsonl")
        intents = [event for event in events if event["record_type"] == "REQUEST_INTENT"]
        assert len(intents) == 1
        assert any(event["record_type"] == "MODEL_ALLOWLIST" for event in events)
        receipt = intents[0]["source_receipt"]
        assert receipt["outcome"] == "REQUEST_INTENT"
        assert intents[0]["prompt_sha256"]
        assert "synthetic kill-window prompt" not in json.dumps(events)
        validate_app_receipts(events)


def test_success_records_header_generation_id_and_ack_only_after_explicit_call() -> None:
    with TemporaryDirectory(prefix="meterproof-success-ack-") as temporary:
        directory = Path(temporary)
        with StubOpenRouterServer() as stub:
            stub.state.queue(
                StubReply(
                    generation_id="gen-success-1",
                    body_id="chatcmpl-success-1",
                    completion="synthetic ok",
                )
            )
            app, _ = make_app(stub, directory)
            result = app.handle_request("synthetic request", max_tokens=16, timeout=1.0)
            events = load_events(directory / "app_ledger.jsonl")

            assert result.outcomes == ("APP_OBSERVED_SUCCESS",)
            assert result.provider_generation_ids == ("gen-success-1",)
            assert result.client_acknowledged is False
            chat_calls = [
                call for call in stub.state.calls if call["endpoint"] == "/chat/completions"
            ]
            assert len(chat_calls) == 1
            assert 1 <= len(chat_calls[0]["models"]) <= 3
            assert all(model.endswith(":free") for model in chat_calls[0]["models"])
            assert chat_calls[0]["max_tokens"] == 16
            assert [event["record_type"] for event in events] == [
                "MODEL_ALLOWLIST",
                "REQUEST_INTENT",
                "APP_OBSERVATION",
            ]
            observation = events[-1]
            receipt = observation["source_receipt"]
            assert receipt["logical_request_id"] == result.logical_request_id
            assert receipt["provider_attempt_id"] == result.provider_attempt_ids[0]
            assert observation["response_body_id"] == "chatcmpl-success-1"
            assert observation["provider_generation_id_source"] == "response_header:X-Generation-Id"
            assert observation["send_at"].endswith("Z")
            assert observation["response_observed_at"].endswith("Z")
            assert observation["send_at"] <= observation["response_observed_at"]
            assert observation["completion_sha256"]
            assert "synthetic request" not in json.dumps(events)
            assert "synthetic ok" not in json.dumps(events)
            validate_app_receipts(events)

            ack_at = app.acknowledge(result.logical_request_id, result.provider_attempt_ids[0])
            assert ack_at.endswith("Z")
            events = load_events(directory / "app_ledger.jsonl")
            assert [event["record_type"] for event in events].count("CLIENT_ACK") == 1


def test_discarded_success_retries_with_one_logical_id_and_two_attempt_ids() -> None:
    with TemporaryDirectory(prefix="meterproof-retry-shape-") as temporary:
        directory = Path(temporary)
        with StubOpenRouterServer() as stub:
            stub.state.queue(StubReply(generation_id="gen-retry-1", body_id="chatcmpl-retry-1"))
            stub.state.queue(StubReply(generation_id="gen-retry-2", body_id="chatcmpl-retry-2"))
            app, clock = make_app(stub, directory)
            result = app.handle_request(
                "synthetic retry request",
                max_tokens=16,
                timeout=1.0,
                retry_limit=0,
                discard_successful_responses=1,
            )

            assert result.outcomes == ("APP_OBSERVED_SUCCESS", "APP_OBSERVED_SUCCESS")
            assert len(set(result.provider_attempt_ids)) == 2
            assert len(set(result.provider_generation_ids)) == 2
            intent_and_observations = load_events(directory / "app_ledger.jsonl")
            receipts = [
                event["source_receipt"]
                for event in intent_and_observations
                if "source_receipt" in event
            ]
            assert {receipt["logical_request_id"] for receipt in receipts} == {
                result.logical_request_id
            }
            assert stub.state.call_count("/chat/completions") == 2
            assert clock.value >= 4.0
            validate_app_receipts(intent_and_observations)


def test_true_timeout_without_generation_id_is_unknown_and_not_retried() -> None:
    with TemporaryDirectory(prefix="meterproof-timeout-") as temporary:
        directory = Path(temporary)
        with StubOpenRouterServer() as stub:
            stub.state.queue(StubReply(delay_before_headers=0.2))
            app, _ = make_app(stub, directory)
            result = app.handle_request(
                "synthetic timeout request",
                max_tokens=32,
                timeout=0.05,
                retry_limit=3,
            )

            assert result.outcomes == ("UNKNOWN_PROVIDER_OUTCOME",)
            assert result.provider_generation_ids == (None,)
            assert len(result.provider_attempt_ids) == 1
            assert stub.state.call_count("/chat/completions") == 1
            events = load_events(directory / "app_ledger.jsonl")
            assert events[-1]["source_receipt"]["outcome"] == "UNKNOWN_PROVIDER_OUTCOME"
            assert events[-1]["send_at"].endswith("Z")
            assert events[-1]["response_observed_at"] is None
            assert "synthetic timeout request" not in json.dumps(events)
            validate_app_receipts(events)


def test_stream_cut_captures_generation_id_before_closing() -> None:
    with TemporaryDirectory(prefix="meterproof-stream-cut-") as temporary:
        directory = Path(temporary)
        with StubOpenRouterServer() as stub:
            stub.state.queue(
                StubReply(
                    generation_id="gen-stream-1",
                    body_id="gen-stream-1",
                    completion="partial synthetic response",
                    stream=True,
                )
            )
            app, _ = make_app(stub, directory)
            result = app.handle_request(
                "synthetic streaming request",
                max_tokens=32,
                timeout=1.0,
                stream=True,
                stop_after_generation_id=True,
            )

            assert result.outcomes == ("APP_OBSERVED_SUCCESS",)
            assert result.provider_generation_ids == ("gen-stream-1",)
            chat_calls = [
                call for call in stub.state.calls if call["endpoint"] == "/chat/completions"
            ]
            assert chat_calls[0]["stream"] is True
            events = load_events(directory / "app_ledger.jsonl")
            observation = events[-1]
            assert observation["stream_complete"] is False
            assert observation["provider_generation_id_source"] == "response_header:X-Generation-Id"
            assert observation["send_at"] <= observation["response_observed_at"]
            assert "partial synthetic response" not in json.dumps(events)
            validate_app_receipts(events)


def test_http_error_body_is_failure_and_never_written_to_ledger() -> None:
    fake_secret = "sk-or-v1-" + ("b" * 64)
    with TemporaryDirectory(prefix="meterproof-http-failure-") as temporary:
        directory = Path(temporary)
        with StubOpenRouterServer() as stub:
            stub.state.queue(StubReply(status=500, error_body=f"synthetic error {fake_secret}"))
            app, _ = make_app(stub, directory)
            result = app.handle_request(
                "synthetic failure request", max_tokens=8, timeout=1.0, retry_limit=0
            )

            assert result.outcomes == ("APP_OBSERVED_FAILURE",)
            events = load_events(directory / "app_ledger.jsonl")
            assert events[-1]["source_receipt"]["outcome"] == "APP_OBSERVED_FAILURE"
            assert events[-1]["http_status"] == 500
            serialized = json.dumps(events)
            assert fake_secret not in serialized
            assert "synthetic failure request" not in serialized
            validate_app_receipts(events)


def test_local_http_app_is_loopback_only_and_ack_is_explicit() -> None:
    with TemporaryDirectory(prefix="meterproof-local-http-") as temporary:
        directory = Path(temporary)
        with StubOpenRouterServer() as stub:
            stub.state.queue(StubReply(generation_id="gen-http-1", body_id="chatcmpl-http-1"))
            app, _ = make_app(stub, directory)
            server = create_http_server(app, port=0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                host, port = server.server_address[:2]
                request = Request(
                    f"http://{host!s}:{int(port)}/v1/requests",
                    data=json.dumps({"prompt": "synthetic HTTP request", "max_tokens": 8}).encode(
                        "utf-8"
                    ),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(request, timeout=3) as response:
                    result = json.loads(response.read().decode("utf-8"))
                assert result["client_acknowledged"] is False
                events = load_events(directory / "app_ledger.jsonl")
                assert not any(event["record_type"] == "CLIENT_ACK" for event in events)

                ack_request = Request(
                    f"http://{host!s}:{int(port)}/v1/acks",
                    data=json.dumps(
                        {
                            "logical_request_id": result["logical_request_id"],
                            "provider_attempt_id": result["provider_attempt_ids"][0],
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(ack_request, timeout=3) as response:
                    ack_result = json.loads(response.read().decode("utf-8"))
                assert ack_result["client_ack_at"].endswith("Z")
                events = load_events(directory / "app_ledger.jsonl")
                assert [event["record_type"] for event in events].count("CLIENT_ACK") == 1
                assert "synthetic HTTP request" not in json.dumps(events)
                validate_app_receipts(events)

                fake_secret = "sk-or-v1-" + ("c" * 64)
                key_upload = Request(
                    f"http://{host!s}:{int(port)}/v1/requests",
                    data=json.dumps(
                        {"prompt": "synthetic", "max_tokens": 8, "api_key": fake_secret}
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                try:
                    with urlopen(key_upload, timeout=3) as response:
                        key_upload_result = json.loads(response.read().decode("utf-8"))
                except HTTPError as error:
                    key_upload_result = json.loads(error.read().decode("utf-8"))
                assert fake_secret not in json.dumps(key_upload_result)
                assert stub.state.call_count("/chat/completions") == 1

                invalid_request = Request(
                    f"http://{host!s}:{int(port)}/v1/requests",
                    data=json.dumps({"prompt": "synthetic", "max_tokens": fake_secret}).encode(
                        "utf-8"
                    ),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                try:
                    with urlopen(invalid_request, timeout=3) as response:
                        invalid_result = json.loads(response.read().decode("utf-8"))
                except HTTPError as error:
                    invalid_result = json.loads(error.read().decode("utf-8"))
                else:
                    raise AssertionError("invalid max_tokens input was accepted")
                assert fake_secret not in json.dumps(invalid_result)
                assert fake_secret not in json.dumps(load_events(directory / "app_ledger.jsonl"))
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    with TemporaryDirectory(prefix="meterproof-bind-check-") as temporary:
        app = SpikeApp(
            OpenRouterClient(
                ClientSettings("fake", ("test/one:free",), 150, 4.0),
                request_ledger=Path(temporary) / "requests.jsonl",
            ),
            JsonlEvidenceLedger(Path(temporary) / "app.jsonl"),
        )
        try:
            create_http_server(app, host="0.0.0.0", port=0)
        except ValueError as error:
            assert "loopback" in str(error)
        else:
            raise AssertionError("non-loopback bind was accepted")
