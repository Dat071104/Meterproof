"""A4.4 failing-first load isolation, cache invalidation and observability tests."""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

import services.verification_api.app as verification_api_module
from products.atlas.analyst_graph import IncidentAnalyst
from products.atlas.auth import AuthScope
from products.atlas.cache import (
    VersionedAnswerCache,
    build_cache_key,
    normalize_question_text,
)
from products.atlas.mart import AtlasKpiMart
from products.atlas.openrouter import OpenRouterFreeClient, load_pinned_allowlist
from products.atlas.telemetry import ToolBudgetPolicy, ToolMetricsCollector
from products.atlas.tools import AtlasToolRegistry
from tests.atlas.a2_support import build_a2_store
from tests.atlas.support import (
    ORIGIN,
    PERIOD,
    SCOPE,
    SHA_A,
    TENANT_A,
    TENANT_DEMO,
    FixtureVerificationClient,
    SyntheticStore,
    build_coverage,
    build_detail,
    build_report,
)

TOKEN_A = "tok-tenant-a"
SCOPE_A = AuthScope(tenant_id=TENANT_A, bearer_token=TOKEN_A)
FAKE_KEY = "sk-or-v1-test-offline-key-not-real"
QUESTION = "What is the customer charge for the declared report scope?"
CONTEXT = {
    "report_version_id": "ver-2026-11-002",
    "metric_key": "report.customer_charge_usd",
}


def _asgi_get(app: FastAPI, path: str) -> httpx.Response:
    async def _send() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://load.test"
        ) as client:
            return await client.get(path)

    return asyncio.run(_send())


def _registry(store: Any, *, telemetry: ToolMetricsCollector | None = None) -> AtlasToolRegistry:
    return AtlasToolRegistry(
        lambda scope: FixtureVerificationClient(scope, store),
        mart=AtlasKpiMart(),
        telemetry=telemetry,
        budget_policy=ToolBudgetPolicy(
            max_calls_per_request=6,
            max_requests_per_token_per_window=1000,
            failure_threshold=5,
            clock=lambda: 10.0,
        ),
    )


def _chat_response(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "gen-load",
            "model": "z-ai/glm-5.3:free",
            "choices": [{"message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 4, "cost": 0},
        },
    )


def _deterministic_content(store: Any) -> str:
    analyst = IncidentAnalyst(
        tool_registry=_registry(store),
        allowlist=load_pinned_allowlist(),
        ai_enabled=False,
        clock=lambda: 10.0,
    )
    return json.dumps(analyst.execute(QUESTION, auth_scope=SCOPE_A, context=CONTEXT)["answer"])


def _analyst(
    store: Any,
    *,
    cache: VersionedAnswerCache | None = None,
    client: OpenRouterFreeClient | None = None,
    ai_enabled: bool = False,
    model_id: str = "z-ai/glm-5.3:free",
    registry: Any = None,
    telemetry: ToolMetricsCollector | None = None,
) -> IncidentAnalyst:
    return IncidentAnalyst(
        tool_registry=registry if registry is not None else _registry(store, telemetry=telemetry),
        allowlist=load_pinned_allowlist(),
        openrouter_client=client,
        cache=cache if cache is not None else VersionedAnswerCache(max_entries=32),
        ai_enabled=ai_enabled,
        model_id=model_id,
        telemetry=telemetry,
        clock=lambda: 10.0,
    )


def _build_core(monkeypatch: pytest.MonkeyPatch) -> tuple[FastAPI, bytes]:
    pinned_report = build_report(report_version_id="ver-pin-001", tenant_id=TENANT_DEMO)
    pinned_coverage = build_coverage(pinned_report)
    pinned_detail = build_detail(pinned_report, pinned_coverage)

    def fake_verify_public_demo_tenant(tenant_id: str, **_: Any) -> bool:
        return tenant_id == TENANT_DEMO

    def fake_get_published_report_detail(
        tenant_id: str,
        report_version_id: str,
        *,
        origin_filter: str | None = None,
        database_url: str | None = None,
    ) -> dict[str, Any] | None:
        del database_url
        if tenant_id != TENANT_DEMO or report_version_id != "ver-pin-001":
            return None
        if origin_filter is not None and pinned_report["origin"] != origin_filter:
            return None
        return copy.deepcopy(pinned_detail)

    monkeypatch.setenv("METERPROOF_PUBLIC_DEMO_TENANT", TENANT_DEMO)
    monkeypatch.delenv("METERPROOF_VERIFICATION_METRICS_STATE_FILE", raising=False)
    monkeypatch.setattr(
        verification_api_module,
        "verify_public_demo_tenant",
        fake_verify_public_demo_tenant,
    )
    monkeypatch.setattr(
        verification_api_module,
        "get_published_report_detail",
        fake_get_published_report_detail,
    )
    app = verification_api_module.create_app()
    baseline = _asgi_get(app, "/v1/reports/ver-pin-001")
    assert baseline.status_code == 200
    return app, baseline.content


def test_concurrent_atlas_burst_bounds_concurrency_and_core_stays_byte_identical(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    core_app, baseline_bytes = _build_core(monkeypatch)
    store = build_a2_store()
    valid_content = _deterministic_content(store)
    active = {"current": 0, "peak": 0, "calls": 0}
    lock = threading.Lock()

    def handler(request: httpx.Request) -> httpx.Response:
        with lock:
            active["calls"] += 1
            active["current"] += 1
            active["peak"] = max(active["peak"], active["current"])
        time.sleep(0.05)
        with lock:
            active["current"] -= 1
        return _chat_response(valid_content)

    client = OpenRouterFreeClient(
        env={"OPENROUTER_API_KEY": FAKE_KEY},
        transport=httpx.MockTransport(handler),
        ai_enabled=True,
        clock=lambda: 10.0,
        max_concurrent=2,
        rate_limit_requests=100,
    )
    telemetry = ToolMetricsCollector()
    cache = VersionedAnswerCache(max_entries=16)
    analyst = _analyst(
        store,
        cache=cache,
        client=client,
        ai_enabled=True,
        telemetry=telemetry,
    )
    core_results: list[httpx.Response] = []

    def core_reader() -> None:
        for _ in range(10):
            core_results.append(_asgi_get(core_app, "/v1/reports/ver-pin-001"))

    core_thread = threading.Thread(target=core_reader)
    core_thread.start()
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [
            pool.submit(analyst.execute, QUESTION, auth_scope=SCOPE_A, context=CONTEXT)
            for _ in range(24)
        ]
        results = [future.result() for future in futures]
    core_thread.join(timeout=10)
    assert not core_thread.is_alive()
    assert len(core_results) == 10
    assert all(response.status_code == 200 for response in core_results)
    assert all(response.content == baseline_bytes for response in core_results)
    assert active["peak"] <= 2
    assert active["peak"] >= 1
    assert active["current"] == 0
    assert 1 <= active["calls"] <= 24
    assert all(result["answer"]["status"] == "ANSWERED" for result in results)
    assert all("0.05" in result["answer"]["answer_text"] for result in results)
    assert all(result["answer"]["usage"]["usd_cost"] == "0.00" for result in results)
    assert all("0.99" not in json.dumps(result["answer"]) for result in results)
    assert len(cache) <= cache.max_entries
    post_burst = analyst.execute(QUESTION, auth_scope=SCOPE_A, context=CONTEXT)
    assert post_burst["cache_hit"] is True
    snapshot = telemetry.snapshot()
    assert snapshot["cache_hits_total"] >= 1
    assert snapshot["cache_misses_total"] >= 1
    assert snapshot["model_calls_total"] >= 1
    assert "meterproof_atlas_cache_hits_total" in telemetry.export_prometheus()
    assert "meterproof_atlas_model_calls_total" in telemetry.export_prometheus()


def test_openrouter_client_bounds_concurrency_and_rate_limit_and_circuit() -> None:
    active = {"current": 0, "peak": 0}
    lock = threading.Lock()

    def handler(request: httpx.Request) -> httpx.Response:
        with lock:
            active["current"] += 1
            active["peak"] = max(active["peak"], active["current"])
        time.sleep(0.05)
        with lock:
            active["current"] -= 1
        return _chat_response('{"ok": true}')

    client = OpenRouterFreeClient(
        env={"OPENROUTER_API_KEY": FAKE_KEY},
        transport=httpx.MockTransport(handler),
        ai_enabled=True,
        clock=lambda: 10.0,
        max_concurrent=2,
        rate_limit_requests=100,
    )
    barrier = threading.Barrier(6)

    def one() -> str:
        barrier.wait(timeout=5)
        return client.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="burst").status

    with ThreadPoolExecutor(max_workers=6) as pool:
        statuses = list(pool.map(lambda _: one(), range(6)))
    assert statuses == ["OK"] * 6
    assert active["peak"] == 2

    rate_calls = {"n": 0}

    def rate_handler(request: httpx.Request) -> httpx.Response:
        rate_calls["n"] += 1
        return _chat_response('{"ok": true}')

    limited = OpenRouterFreeClient(
        env={"OPENROUTER_API_KEY": FAKE_KEY},
        transport=httpx.MockTransport(rate_handler),
        ai_enabled=True,
        clock=lambda: 20.0,
        rate_limit_requests=2,
    )
    assert limited.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q").status == "OK"
    assert limited.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q").status == "OK"
    assert (
        limited.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q").status
        == "RATE_LIMITED"
    )
    assert rate_calls["n"] == 2

    now = [100.0]
    circuit_calls = {"n": 0}

    def fail_handler(request: httpx.Request) -> httpx.Response:
        circuit_calls["n"] += 1
        return httpx.Response(503, json={"error": "unavailable"})

    circuit = OpenRouterFreeClient(
        env={"OPENROUTER_API_KEY": FAKE_KEY},
        transport=httpx.MockTransport(fail_handler),
        ai_enabled=True,
        clock=lambda: now[0],
        failure_threshold=5,
        reset_timeout_seconds=60.0,
        rate_limit_requests=100,
    )
    for _ in range(5):
        circuit.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
    assert circuit_calls["n"] == 5
    opened = circuit.generate_json(model_id="z-ai/glm-5.3:free", prompt_text="q")
    assert opened.error_code in {"CIRCUIT_OPEN", "MODEL_UNAVAILABLE"}
    assert circuit_calls["n"] == 5
    now[0] += 61.0


def test_cache_refresh_invalidation_tenant_prompt_policy_model_bumps_and_no_error_poisoning() -> (
    None
):
    store = build_a2_store()
    cache = VersionedAnswerCache(max_entries=16)
    analyst = _analyst(store, cache=cache)
    first = analyst.execute(QUESTION, auth_scope=SCOPE_A, context=CONTEXT)
    assert first["cache_hit"] is False
    assert first["answer"]["cache"]["hit"] is False
    second = analyst.execute(QUESTION, auth_scope=SCOPE_A, context=CONTEXT)
    assert second["cache_hit"] is True
    assert second["answer"]["cache"]["hit"] is True

    store.set_pointer(
        tenant_id=TENANT_A,
        scope=SCOPE,
        billing_period_id=PERIOD,
        origin=ORIGIN,
        report_version_id="ver-2026-11-001",
        pointer_version=2,
    )
    moved = analyst.execute(QUESTION, auth_scope=SCOPE_A, context=CONTEXT)
    assert moved["cache_hit"] is True
    assert moved["answer"]["citations"][0]["pointer_status"] == "NOT_CURRENT_VERSION"
    assert moved["answer"]["claims"][0]["claim_text"] == first["answer"]["claims"][0]["claim_text"]
    assert moved["answer"]["claims"][0]["numeric_tokens"] == ["0.05"]

    model_bumped = _analyst(store, cache=cache, model_id="deepseek/deepseek-r1:free").execute(
        QUESTION, auth_scope=SCOPE_A, context=CONTEXT
    )
    assert model_bumped["cache_hit"] is False
    assert model_bumped["answer"]["model"]["model_id"] == "deepseek/deepseek-r1:free"
    model_hit = _analyst(store, cache=cache, model_id="deepseek/deepseek-r1:free").execute(
        QUESTION, auth_scope=SCOPE_A, context=CONTEXT
    )
    assert model_hit["cache_hit"] is True

    base_fields = {
        "schema_version": "atlas-answer-cache.v1",
        "tenant_id": TENANT_A,
        "report_version_id": "ver-2026-11-002",
        "source_manifest_sha256": SHA_A,
        "scope": SCOPE,
        "billing_period_id": PERIOD,
        "origin": ORIGIN,
        "normalized_question_text": normalize_question_text(QUESTION),
        "query_sha256": hashlib.sha256(normalize_question_text(QUESTION).encode()).hexdigest(),
        "prompt_version": "atlas-prompt.v1",
        "claim_policy_version": "atlas-claim-policy.v1",
        "tool_registry_version": "atlas-tools.v1",
        "pinned_model_id": "z-ai/glm-5.3:free",
        "evidence_capsule_sha256": "b" * 64,
        "contract_version": "atlas_answer.v1",
    }
    base_key = build_cache_key(base_fields)
    for field, bumped in (
        ("tenant_id", "tenant-other"),
        ("report_version_id", "ver-2026-11-099"),
        ("prompt_version", "atlas-prompt.v2"),
        ("claim_policy_version", "atlas-claim-policy.v2"),
        ("pinned_model_id", "google/gemma-3-27b-it:free"),
        ("tool_registry_version", "atlas-tools.v2"),
        ("evidence_capsule_sha256", "c" * 64),
    ):
        altered = dict(base_fields)
        altered[field] = bumped
        assert build_cache_key(altered) != base_key, field

    # Version bump produces a fresh answer.
    version_store = SyntheticStore()
    report_v1 = build_report(report_version_id="ver-bump-001")
    version_store.add_report(
        report_v1,
        build_coverage(report_v1, run_id="run-bump-001"),
        run_id="run-bump-001",
        is_current=True,
    )
    version_cache = VersionedAnswerCache(max_entries=8)
    version_analyst = _analyst(version_store, cache=version_cache)
    v1_answer = version_analyst.execute(
        QUESTION,
        auth_scope=SCOPE_A,
        context={"report_version_id": "ver-bump-001", "metric_key": "report.customer_charge_usd"},
    )
    assert v1_answer["cache_hit"] is False
    assert "0.05" in v1_answer["answer"]["answer_text"]
    report_v2 = build_report(report_version_id="ver-bump-002", charge="0.07")
    version_store.add_report(
        report_v2,
        build_coverage(report_v2, run_id="run-bump-002"),
        run_id="run-bump-002",
        is_current=True,
    )
    v2_answer = version_analyst.execute(
        QUESTION,
        auth_scope=SCOPE_A,
        context={"report_version_id": "ver-bump-002", "metric_key": "report.customer_charge_usd"},
    )
    assert v2_answer["cache_hit"] is False
    assert "0.07" in v2_answer["answer"]["answer_text"]

    # Error never poisons the cache; recovery caches a fresh valid answer.
    error_cache = VersionedAnswerCache(max_entries=8)

    class CrashingRegistry:
        allowed_tool_names = (
            "get_published_report",
            "get_metric",
            "get_evidence",
            "get_incident",
        )

        def dispatch(self, *_: Any, **__: Any) -> Any:
            raise RuntimeError("boom")

    error_result = _analyst(store, cache=error_cache, registry=CrashingRegistry()).execute(
        QUESTION, auth_scope=SCOPE_A, context=CONTEXT
    )
    assert error_result["answer"]["status"] == "ABSTAINED"
    assert error_result["answer"]["abstention_reason"] == "TOOL_ERROR"
    assert len(error_cache) == 0
    recovered = _analyst(store, cache=error_cache).execute(
        QUESTION, auth_scope=SCOPE_A, context=CONTEXT
    )
    assert recovered["answer"]["status"] == "ANSWERED"
    assert recovered["cache_hit"] is False
    assert len(error_cache) == 1

    # Model outage fallback is not cached; healthy provider later fills cache.
    outage_cache = VersionedAnswerCache(max_entries=8)
    outage_client = OpenRouterFreeClient(
        env={"OPENROUTER_API_KEY": FAKE_KEY},
        transport=httpx.MockTransport(lambda request: httpx.Response(503, json={"error": "down"})),
        ai_enabled=True,
        clock=lambda: 10.0,
    )
    outage = _analyst(store, cache=outage_cache, client=outage_client, ai_enabled=True).execute(
        QUESTION, auth_scope=SCOPE_A, context=CONTEXT
    )
    assert outage["trace"]["fallback_used"] is True
    assert len(outage_cache) == 0
    valid_content = _deterministic_content(store)
    healthy_calls = {"n": 0}

    def healthy(request: httpx.Request) -> httpx.Response:
        healthy_calls["n"] += 1
        return _chat_response(valid_content)

    healthy_client = OpenRouterFreeClient(
        env={"OPENROUTER_API_KEY": FAKE_KEY},
        transport=httpx.MockTransport(healthy),
        ai_enabled=True,
        clock=lambda: 20.0,
    )
    healthy_analyst = _analyst(store, cache=outage_cache, client=healthy_client, ai_enabled=True)
    recovered_model = healthy_analyst.execute(QUESTION, auth_scope=SCOPE_A, context=CONTEXT)
    assert recovered_model["cache_hit"] is False
    assert healthy_calls["n"] == 1
    assert len(outage_cache) == 1
    cached_model = healthy_analyst.execute(QUESTION, auth_scope=SCOPE_A, context=CONTEXT)
    assert cached_model["cache_hit"] is True
    assert healthy_calls["n"] == 1


def test_observability_exports_clean_sanitized_json_and_prometheus() -> None:
    store = build_a2_store()
    valid_answer = json.loads(_deterministic_content(store))
    leaked_answer = copy.deepcopy(valid_answer)
    leaked_answer["answer_text"] = (
        "The metric is 0.05 and sk-or-v1-LOADSENTINEL123456 Bearer tok-load-sentinel."
    )
    telemetry = ToolMetricsCollector()
    client = OpenRouterFreeClient(
        env={"OPENROUTER_API_KEY": FAKE_KEY},
        transport=httpx.MockTransport(lambda request: _chat_response(json.dumps(leaked_answer))),
        ai_enabled=True,
        clock=lambda: 10.0,
    )
    analyst = _analyst(
        store,
        client=client,
        ai_enabled=True,
        telemetry=telemetry,
    )
    result = analyst.execute(QUESTION, auth_scope=SCOPE_A, context=CONTEXT)
    telemetry.record_call(
        "get_metric",
        "TOOL_ERROR",
        1.5,
        error_reason="sk-or-v1-LOADSENTINEL123456 Bearer tok-load-sentinel",
    )
    snapshot = telemetry.snapshot()
    snapshot_json = json.dumps(snapshot, sort_keys=True)
    prometheus = telemetry.export_prometheus()
    serialized_result = json.dumps(result, sort_keys=True)
    for text in (snapshot_json, prometheus, serialized_result):
        assert "LOADSENTINEL123456" not in text
        assert "tok-load-sentinel" not in text
    assert json.loads(snapshot_json) == snapshot
    assert "meterproof_atlas_tool_calls_total" in prometheus
    assert "meterproof_atlas_cache_hits_total" in prometheus
    assert "meterproof_atlas_cache_misses_total" in prometheus
    assert "meterproof_atlas_model_calls_total" in prometheus
    assert "meterproof_atlas_model_fallbacks_total" in prometheus
    for line in prometheus.strip().splitlines():
        assert line.count('"') % 2 == 0
    assert snapshot["cache_hits_total"] >= 0
    assert snapshot["cache_misses_total"] >= 1
    assert snapshot["model_calls_total"] >= 1
    assert snapshot["model_fallbacks_total"] >= 1
    assert ORIGIN == "SYNTHETIC"
