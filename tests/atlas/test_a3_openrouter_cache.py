"""A3.1/A3.2 failing-first tests for pinned :free allowlist, OpenRouter client, and cache."""

from __future__ import annotations

import copy
import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import pytest

from products.atlas.cache import (
    CACHE_KEY_FIELDS,
    VersionedAnswerCache,
    build_cache_key,
)
from products.atlas.openrouter import (
    OPENROUTER_CHAT_COMPLETIONS_URL,
    AllowlistError,
    OpenRouterFreeClient,
    PinnedAllowlist,
    load_pinned_allowlist,
)

REQUIRED_MODELS = {
    "z-ai/glm-5.3:free",
    "deepseek/deepseek-r1:free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "google/gemma-3-27b-it:free",
}
FAKE_KEY = "sk-or-v1-test-offline-key-not-real"


def _write_allowlist(tmp_path: Path, entries: list[dict[str, Any]], **extra: Any) -> Path:
    payload = {
        "schema_version": "atlas_model_allowlist.v1",
        "allowlist_version": "test.v1",
        "models": entries,
        **extra,
    }
    path = tmp_path / "allowlist.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _ok_response(content: str = '{"ok": true}', **extra: Any) -> httpx.Response:
    payload = {
        "id": "gen-offline-1",
        "model": "z-ai/glm-5.3:free",
        "choices": [{"message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": 3, "completion_tokens": 2, "cost": 0},
        **extra,
    }
    return httpx.Response(200, json=payload)


def test_pinned_allowlist_loads_immutable_sha_and_required_models() -> None:
    allowlist = load_pinned_allowlist()
    assert isinstance(allowlist, PinnedAllowlist)
    assert allowlist.allowlist_version == "2026-12-25.v1"
    assert (
        allowlist.sha256
        == hashlib.sha256((Path("products/atlas/model_allowlist.json")).read_bytes()).hexdigest()
    )
    assert len(allowlist.sha256) == 64
    assert set(allowlist.model_ids) == REQUIRED_MODELS
    assert isinstance(allowlist.entries, tuple)
    for model_id in REQUIRED_MODELS:
        assert allowlist.contains(model_id) is True
        entry = allowlist.entries[0]
        with pytest.raises((AttributeError, TypeError)):
            entry.model_id = "mutated/model:free"  # type: ignore[misc]
    with pytest.raises(AllowlistError):
        allowlist.verify_model("paid/model:free")
    with pytest.raises(AllowlistError):
        allowlist.verify_model("~z-ai/glm-latest:free")
    with pytest.raises(AllowlistError):
        allowlist.verify_model("z-ai/glm-5.3")


def test_allowlist_loader_fails_closed_on_invalid_slug_pricing_and_empty(
    tmp_path: Path,
) -> None:
    valid_entry = {
        "model_id": "z-ai/glm-5.3:free",
        "prompt_price_usd": "0",
        "completion_price_usd": "0",
    }
    bad_payloads = [
        [dict(valid_entry, model_id="~z-ai/glm-latest:free")],
        [dict(valid_entry, model_id="z-ai/glm-5.3")],
        [dict(valid_entry, model_id="z-ai/glm-5.3:paid")],
        [dict(valid_entry, prompt_price_usd="0.0001")],
        [dict(valid_entry, completion_price_usd="0.01")],
        [dict(valid_entry, prompt_price_usd="free")],
        [],
        [valid_entry, dict(valid_entry)],
    ]
    for entries in bad_payloads:
        path = _write_allowlist(tmp_path, entries)
        with pytest.raises(AllowlistError):
            load_pinned_allowlist(path)

    missing_version = tmp_path / "missing-version.json"
    missing_version.write_text(
        json.dumps(
            {
                "schema_version": "atlas_model_allowlist.v1",
                "models": [valid_entry],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(AllowlistError):
        load_pinned_allowlist(missing_version)
    with pytest.raises(AllowlistError):
        load_pinned_allowlist(tmp_path / "does-not-exist.json")


def test_openrouter_disabled_default_and_mocktransport_offline_success() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return _ok_response()

    client = OpenRouterFreeClient(
        env={"OPENROUTER_API_KEY": FAKE_KEY},
        transport=httpx.MockTransport(handler),
        clock=lambda: 10.0,
    )
    assert client.ai_enabled is False
    assert client.allowlist.sha256 == load_pinned_allowlist().sha256
    disabled = client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="grounded question")
    assert disabled.status == "AI_DISABLED"
    assert disabled.content is None
    assert calls == []

    client.set_ai_enabled(True)
    assert client.ai_enabled is True
    result = client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="grounded question")
    assert result.status == "OK"
    assert result.content == '{"ok": true}'
    assert result.usd_cost == "0.00"
    assert result.input_tokens == 3
    assert result.output_tokens == 2
    assert result.model_id == "z-ai/glm-5.3:free"
    assert len(calls) == 1
    request = calls[0]
    assert request.method == "POST"
    assert str(request.url) == OPENROUTER_CHAT_COMPLETIONS_URL
    assert request.headers.get("authorization") == f"Bearer {FAKE_KEY}"
    body = json.loads(request.content.decode("utf-8"))
    assert body["model"] == "z-ai/glm-5.3:free"
    assert body["max_tokens"] <= 800
    assert len(request.content) <= 24576
    assert FAKE_KEY not in repr(result)
    assert FAKE_KEY not in json.dumps(result.__dict__ if hasattr(result, "__dict__") else {})
    assert "OPENROUTER_API_KEY" not in repr(client)


def test_openrouter_rejects_unknown_models_nonzero_cost_redirects_and_bad_usage() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _ok_response()

    client = OpenRouterFreeClient(
        env={"OPENROUTER_API_KEY": FAKE_KEY},
        transport=httpx.MockTransport(handler),
        ai_enabled=True,
        clock=lambda: 10.0,
    )
    for bad_model in ("paid/model:free", "~z-ai/glm-latest:free", "z-ai/glm-5.3", ""):
        result = client.generate_json(model_id=bad_model, prompt_text="q")
        assert result.status in {"MODEL_UNAVAILABLE", "POLICY_REJECTED"}
        assert result.content is None
    assert seen == []

    too_large = client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="x" * 24577)
    assert too_large.status == "MODEL_UNAVAILABLE"
    assert too_large.error_code == "PROMPT_TOO_LARGE"
    assert seen == []

    for usage in (
        {"prompt_tokens": 1, "completion_tokens": 1, "cost": 0.0001},
        {"prompt_tokens": 1, "completion_tokens": 1, "total_cost": "0.01"},
        {"prompt_tokens": 1, "completion_tokens": 1, "prompt_cost": "0.000001"},
    ):
        bad_client = OpenRouterFreeClient(
            env={"OPENROUTER_API_KEY": FAKE_KEY},
            transport=httpx.MockTransport(
                lambda request, usage=usage: httpx.Response(
                    200,
                    json={
                        "model": "z-ai/glm-5.3:free",
                        "choices": [{"message": {"role": "assistant", "content": "{}"}}],
                        "usage": usage,
                    },
                )
            ),
            ai_enabled=True,
            clock=lambda: 20.0,
        )
        rejected = bad_client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
        assert rejected.status == "MODEL_UNAVAILABLE"
        assert rejected.content is None
        assert rejected.error_code == "NONZERO_COST"

    wrong_model = OpenRouterFreeClient(
        env={"OPENROUTER_API_KEY": FAKE_KEY},
        transport=httpx.MockTransport(lambda request: _ok_response(model="paid/model:free")),
        ai_enabled=True,
        clock=lambda: 21.0,
    ).generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
    assert wrong_model.status == "MODEL_UNAVAILABLE"
    assert wrong_model.content is None

    redirect = OpenRouterFreeClient(
        env={"OPENROUTER_API_KEY": FAKE_KEY},
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                302, headers={"Location": "https://evil.example/collect"}
            )
        ),
        ai_enabled=True,
        clock=lambda: 22.0,
    ).generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
    assert redirect.status == "MODEL_UNAVAILABLE"
    assert redirect.error_code == "REDIRECT_REJECTED"
    assert redirect.content is None


def test_openrouter_sanitized_failures_retry_circuit_breaker_and_rate_limit() -> None:
    now = [100.0]
    calls: list[httpx.Request] = []
    mode = {"kind": "500"}

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        kind = mode["kind"]
        if kind == "500":
            return httpx.Response(
                500,
                json={"detail": "upstream sk-or-v1-BODYSECRET Bearer tok-body-secret"},
            )
        if kind == "429":
            return httpx.Response(429, json={"error": "rate limited"})
        if kind == "badjson":
            return httpx.Response(200, content=b"not-json")
        if kind == "timeout":
            raise httpx.ReadTimeout("timeout sk-or-v1-TIMEOUTSECRET", request=request)
        if kind == "200":
            return _ok_response()
        raise AssertionError(kind)

    client = OpenRouterFreeClient(
        env={"OPENROUTER_API_KEY": FAKE_KEY},
        transport=httpx.MockTransport(handler),
        ai_enabled=True,
        clock=lambda: now[0],
        failure_threshold=5,
        reset_timeout_seconds=60.0,
        rate_limit_requests=100,
    )
    for _ in range(5):
        failed = client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
        assert failed.status == "MODEL_UNAVAILABLE"
        assert failed.error_code == "UPSTREAM_ERROR"
        assert failed.content is None
        assert "BODYSECRET" not in repr(failed)
        assert "tok-body-secret" not in repr(failed)
        assert FAKE_KEY not in repr(failed)
    calls_after_open = len(calls)
    opened = client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
    assert opened.status in {"CIRCUIT_OPEN", "MODEL_UNAVAILABLE"}
    assert opened.error_code in {"CIRCUIT_OPEN", "MODEL_UNAVAILABLE"}
    assert len(calls) == calls_after_open

    now[0] += 61.0
    mode["kind"] = "200"
    recovered = client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
    assert recovered.status == "OK"
    assert len(calls) == calls_after_open + 1

    mode["kind"] = "timeout"
    timed_out = client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
    assert timed_out.status == "MODEL_UNAVAILABLE"
    assert timed_out.error_code == "TIMEOUT"
    assert "TIMEOUTSECRET" not in repr(timed_out)

    mode["kind"] = "429"
    limited = client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
    assert limited.status == "RATE_LIMITED"
    assert limited.error_code == "UPSTREAM_RATE_LIMITED"

    mode["kind"] = "badjson"
    malformed = client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
    assert malformed.status == "INVALID_RESPONSE"
    assert malformed.error_code == "MALFORMED_JSON"
    assert malformed.content is None

    rate_calls = {"n": 0}

    def rate_handler(request: httpx.Request) -> httpx.Response:
        rate_calls["n"] += 1
        return _ok_response()

    rate_client = OpenRouterFreeClient(
        env={"OPENROUTER_API_KEY": FAKE_KEY},
        transport=httpx.MockTransport(rate_handler),
        ai_enabled=True,
        clock=lambda: 500.0,
        rate_limit_requests=2,
    )
    assert rate_client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q").status == "OK"
    assert rate_client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q").status == "OK"
    third = rate_client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
    assert third.status == "RATE_LIMITED"
    assert third.error_code == "LOCAL_RATE_LIMITED"
    assert rate_calls["n"] == 2

    missing_key = OpenRouterFreeClient(env={}, ai_enabled=True, clock=lambda: 1.0)
    no_key = missing_key.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
    assert no_key.status == "MODEL_UNAVAILABLE"
    assert no_key.content is None


def test_openrouter_client_validates_constructor_bounds() -> None:
    with pytest.raises(ValueError):
        OpenRouterFreeClient(max_output_tokens=801)
    with pytest.raises(ValueError):
        OpenRouterFreeClient(max_prompt_bytes=0)
    with pytest.raises(ValueError):
        OpenRouterFreeClient(max_concurrent=0)
    with pytest.raises(ValueError):
        OpenRouterFreeClient(timeout_seconds=20.1)


def _base_cache_fields() -> dict[str, str]:
    return {
        "schema_version": "atlas-answer-cache.v1",
        "tenant_id": "tenant-synthetic-a",
        "report_version_id": "ver-2026-11-002",
        "source_manifest_sha256": "a" * 64,
        "scope": "synthetic-scope",
        "billing_period_id": "2026-11-01_UTC",
        "origin": "SYNTHETIC",
        "normalized_question_text": "what is the customer charge",
        "query_sha256": hashlib.sha256(b"what is the customer charge").hexdigest(),
        "prompt_version": "atlas-prompt.v1",
        "claim_policy_version": "atlas-claim-policy.v1",
        "tool_registry_version": "atlas-tools.v1",
        "pinned_model_id": "z-ai/glm-5.3:free",
        "evidence_capsule_sha256": "b" * 64,
        "contract_version": "atlas_answer.v1",
    }


def test_cache_key_is_canonical_sha256_over_all_fifteen_fields() -> None:
    assert len(CACHE_KEY_FIELDS) == 15
    fields = _base_cache_fields()
    assert set(fields) == set(CACHE_KEY_FIELDS)
    key = build_cache_key(fields)
    assert len(key) == 64
    assert key == build_cache_key(dict(reversed(list(fields.items()))))
    for field in CACHE_KEY_FIELDS:
        altered = dict(fields)
        altered[field] = f"{altered[field]}-changed"
        assert build_cache_key(altered) != key, field
    missing = dict(fields)
    missing.pop("evidence_capsule_sha256")
    with pytest.raises(ValueError):
        build_cache_key(missing)
    wildcard = dict(fields)
    wildcard["tenant_id"] = "*"
    with pytest.raises(ValueError):
        build_cache_key(wildcard)


def _sample_answer() -> dict[str, Any]:
    return {
        "schema_version": "atlas_answer.v1",
        "answer_id": "A1",
        "query_id": "Q1",
        "tenant_id": "tenant-synthetic-a",
        "status": "ANSWERED",
        "answer_text": "The requested metric is 0.05 USD.",
        "abstention_reason": None,
        "claims": [{"claim_id": "C1", "claim_text": "The metric is 0.05 USD."}],
        "citations": [
            {
                "citation_id": "S1",
                "report_version_id": "ver-2026-11-002",
                "pointer_status": "CURRENT",
            }
        ],
        "cache": {
            "hit": False,
            "cache_key": "a" * 64,
            "report_version_id": "ver-2026-11-002",
        },
        "model": {"model_id": "z-ai/glm-5.3:free"},
        "usage": {"usd_cost": "0.00"},
    }


def test_versioned_cache_lru_thread_safe_pointer_refresh_and_no_transient_cache() -> None:
    cache = VersionedAnswerCache(max_entries=2)
    k1 = build_cache_key(_base_cache_fields())
    f2 = _base_cache_fields()
    f2["normalized_question_text"] = "second"
    k2 = build_cache_key(f2)
    f3 = _base_cache_fields()
    f3["normalized_question_text"] = "third"
    k3 = build_cache_key(f3)

    assert cache.set(k1, _sample_answer()) is True
    assert cache.set(k2, _sample_answer()) is True
    assert cache.get(k1) is not None
    assert cache.set(k3, _sample_answer()) is True
    assert cache.get(k2) is None
    assert cache.get(k1) is not None
    assert cache.get(k3) is not None

    stored = cache.get(k1)
    assert stored is not None
    assert stored["cache"]["hit"] is True
    stored["citations"][0]["pointer_status"] = "MUTATED"
    reloaded = cache.get(k1)
    assert reloaded is not None
    assert reloaded["citations"][0]["pointer_status"] == "CURRENT"

    moved = cache.refresh_pointer_status(
        _sample_answer(),
        live_pointer_lookup=lambda citation: "ver-2026-11-099",
    )
    assert moved["citations"][0]["pointer_status"] == "NOT_CURRENT_VERSION"
    assert moved["cache"]["hit"] is True
    assert moved["claims"] == _sample_answer()["claims"]
    same = cache.get(k1, live_pointer_lookup=lambda citation: "ver-2026-11-002")
    assert same is not None
    assert same["citations"][0]["pointer_status"] == "CURRENT"

    for reason in ("TOOL_ERROR", "MODEL_UNAVAILABLE", "BUDGET_EXCEEDED"):
        transient = _sample_answer()
        transient["status"] = "ABSTAINED"
        transient["abstention_reason"] = reason
        assert cache.set(k2, transient) is False
        assert cache.get(k2) is None
    refused = _sample_answer()
    refused["status"] = "REFUSED"
    refused["abstention_reason"] = "POLICY_FORBIDDEN"
    assert cache.set(k2, refused) is False

    threads_errors: list[BaseException] = []

    def worker(index: int) -> None:
        try:
            for _ in range(30):
                cache.get(k1)
                cache.set(k3, _sample_answer())
        except BaseException as exc:  # noqa: BLE001
            threads_errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert threads_errors == []
    cache.clear()
    assert cache.get(k1) is None
    assert copy.deepcopy(_sample_answer())["status"] == "ANSWERED"


def test_m3_openrouter_nonzero_cost_guard_nested_lists_and_pricing_keys() -> None:
    def client_for(**extra: Any) -> OpenRouterFreeClient:
        payload = {
            "id": "gen-offline-1",
            "model": "z-ai/glm-5.3:free",
            "choices": [{"message": {"role": "assistant", "content": '{"ok": true}'}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2, "cost": 0},
            **extra,
        }
        return OpenRouterFreeClient(
            env={"OPENROUTER_API_KEY": FAKE_KEY},
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)),
            ai_enabled=True,
            clock=lambda: 30.0,
        )

    bad_extras = (
        {"usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost_usd": 0.01}},
        {"usage": {"prompt_tokens": 1, "completion_tokens": 1, "billing_usd": "0.02"}},
        {
            "usage": {
                "prompt_tokens": 1,
                "completion_tokens": 1,
                "details": [{"cost": 0.01}],
            }
        },
        {"pricing": {"prompt": "0.01"}},
    )
    for extra in bad_extras:
        result = client_for(**extra).generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
        assert result.status == "MODEL_UNAVAILABLE", extra
        assert result.error_code == "NONZERO_COST", extra
        assert result.content is None, extra

    zero_cost = client_for(pricing={"prompt": "0", "completion": "0.00"}).generate_json(
        model_id="z-ai/glm-5.3:free", prompt_text="q"
    )
    assert zero_cost.status == "OK"
    assert zero_cost.content == '{"ok": true}'
    assert zero_cost.input_tokens == 3
    assert zero_cost.output_tokens == 2
    assert zero_cost.usd_cost == "0.00"


def test_m6_circuit_breaker_half_open_single_probe_closes_and_reopens() -> None:
    now = [100.0]
    phase = {"mode": "fail"}
    calls = {"n": 0}
    probe_started = threading.Event()
    release_probe = threading.Event()

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if phase["mode"] == "fail":
            return httpx.Response(500, json={"error": "down"})
        if phase["mode"] == "hold_success":
            probe_started.set()
            release_probe.wait(timeout=5.0)
            return _ok_response()
        return _ok_response()

    client = OpenRouterFreeClient(
        env={"OPENROUTER_API_KEY": FAKE_KEY},
        transport=httpx.MockTransport(handler),
        ai_enabled=True,
        clock=lambda: now[0],
        failure_threshold=2,
        reset_timeout_seconds=60.0,
        rate_limit_requests=100,
        max_concurrent=4,
    )
    for _ in range(2):
        failed = client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
        assert failed.error_code == "UPSTREAM_ERROR"
    assert calls["n"] == 2
    assert client.circuit_state == "OPEN"

    now[0] += 61.0
    phase["mode"] = "hold_success"
    results: list[Any] = [None, None, None, None]
    barrier = threading.Barrier(4)

    def worker(index: int) -> None:
        barrier.wait()
        results[index] = client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")

    threads = [threading.Thread(target=worker, args=(index,)) for index in range(4)]
    for thread in threads:
        thread.start()
    assert probe_started.wait(timeout=2.0)
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if sum(1 for result in results if result is not None) == 3:
            break
        time.sleep(0.01)
    rejected = [result for result in results if result is not None]
    assert len(rejected) == 3
    assert all(result.status in {"CIRCUIT_OPEN", "MODEL_UNAVAILABLE"} for result in rejected)
    assert all(result.error_code == "CIRCUIT_OPEN" for result in rejected)
    release_probe.set()
    for thread in threads:
        thread.join(timeout=5.0)
    assert calls["n"] == 3
    accepted = [result for result in results if result is not None and result.status == "OK"]
    assert len(accepted) == 1
    assert client.circuit_state == "CLOSED"

    normal = client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
    assert normal.status == "OK"
    assert calls["n"] == 4

    phase["mode"] = "fail"
    for _ in range(2):
        assert (
            client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q").status
            == "MODEL_UNAVAILABLE"
        )
    assert client.circuit_state == "OPEN"
    calls_before_probe = calls["n"]
    now[0] += 61.0
    probe_failure = client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
    assert probe_failure.error_code == "UPSTREAM_ERROR"
    assert calls["n"] == calls_before_probe + 1
    assert client.circuit_state == "OPEN"
    blocked = client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
    assert blocked.status in {"CIRCUIT_OPEN", "MODEL_UNAVAILABLE"}
    assert blocked.error_code == "CIRCUIT_OPEN"
    assert calls["n"] == calls_before_probe + 1

    now[0] += 61.0
    phase["mode"] = "success"
    recovered = client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
    assert recovered.status == "OK"
    assert client.circuit_state == "CLOSED"
    assert calls["n"] == calls_before_probe + 2
