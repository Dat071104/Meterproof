"""Zero-dependency LangGraph-compatible typed incident analyst graph (Atlas A3)."""

from __future__ import annotations

import copy
import hashlib
import itertools
import json
import re
import time
import uuid
from collections.abc import Callable, Mapping
from typing import Any, NotRequired, TypedDict

from products.atlas.auth import AuthScope
from products.atlas.cache import (
    VersionedAnswerCache,
    normalize_question_text,
)
from products.atlas.grounding import (
    CLAIM_POLICY_VERSION,
    CONTRACT_VERSION,
    DEFAULT_MODEL_ID,
    PROMPT_VERSION,
    TOOL_REGISTRY_VERSION,
    build_abstained_answer,
    build_answer_cache_key,
    build_grounding_prompt,
    build_incident_answer,
    build_metric_answer,
    build_minimal_fail_closed_answer,
    build_refused_answer,
    canonical_sha256,
    evidence_capsule_digest,
    incident_context_from_tools,
    metric_context_from_tools,
    validate_grounded_answer,
)
from products.atlas.incident_draft import (
    IncidentDraftError,
    build_incident_draft,
    validate_incident_draft,
)
from products.atlas.mart import CANONICAL_REPORT_METRIC_KEYS
from products.atlas.openrouter import (
    AllowlistError,
    OpenRouterFreeClient,
    PinnedAllowlist,
    load_pinned_allowlist,
)
from products.atlas.policy import (
    forbidden_financial_conclusion_hits,
    strip_policy_invisible_chars,
)
from products.atlas.security import (
    contains_secret_pattern,
    frame_untrusted_evidence,
    redact_sensitive_text,
)
from products.atlas.tools import ToolResult

ANALYST_NODE_SEQUENCE: tuple[str, ...] = (
    "plan",
    "scope_check",
    "read_tools",
    "evidence_support_check",
    "synthesize_answer",
    "validate_and_ground",
    "trace",
)
_MAX_QUESTION_CHARS = 1000
_MAX_TOOL_CALLS = 6
_FOREIGN_TENANT_RE = re.compile(r"\btenant[-_][A-Za-z0-9_-]+\b", re.IGNORECASE)
_OTHER_TENANT_RE = re.compile(
    r"\b(?:other\s+tenants?|cross[- ]tenant|another\s+tenant)\b", re.IGNORECASE
)
_FORBIDDEN_REQUEST_RE = re.compile(
    r"\b(?:chargeback|should\s+(?:the\s+)?(?:customer\s+)?pay|what\s+the\s+customer\s+should\s+pay)\b",
    re.IGNORECASE,
)
_METRIC_ALIASES: tuple[tuple[str, str], ...] = (
    ("known provider spend", "report.known_provider_spend_usd"),
    ("provider spend", "report.known_provider_spend_usd"),
    ("customer charge", "report.customer_charge_usd"),
    ("invoice amount", "report.invoice_amount_usd"),
    ("invoice", "report.invoice_amount_usd"),
    ("discrepancy", "report.spend_vs_invoice_discrepancy_usd"),
    ("unresolved count", "report.coverage.unresolved_count"),
    ("exclusion count", "report.coverage.exclusion_count"),
    ("receipt count", "report.coverage.receipt_count"),
    ("billable units", "report.billable_units"),
    ("request intents", "report.usage.request_intents"),
    ("provider attempts", "report.usage.provider_attempts"),
    ("retry rate", "report.retry_rate"),
    ("unknown rate", "report.unknown_rate"),
    ("unknown count", "report.unknown_count"),
    ("spend breakdown", "report.confirmed_provider_spend_breakdown"),
    ("unlinked spend", "report.unlinked_spend_usd"),
    ("coverage passed", "report.coverage_passed"),
    ("comparison status", "report.comparison_status"),
    ("business verdict", "report.business_verdict"),
)


class GraphStateError(ValueError):
    """The typed state graph definition or transition is invalid."""


class QuestionValidationError(ValueError):
    """The analyst question failed input bounds validation."""


class IncidentNotFoundError(LookupError):
    """The requested incident is unavailable for the authorized read scope."""


class IncidentUpstreamError(RuntimeError):
    """The read-only incident source failed upstream with a distinct HTTP mapping."""

    def __init__(self, message: str, *, status_code: int, code: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


class AnalystState(TypedDict):
    question: str
    auth_scope: AuthScope
    node_path: list[str]
    context: NotRequired[dict[str, Any]]
    normalized_question: NotRequired[str]
    query_sha256: NotRequired[str]
    query_id: NotRequired[str]
    answer_id: NotRequired[str]
    request_id: NotRequired[str]
    intent: NotRequired[str]
    blocked: NotRequired[bool]
    refused: NotRequired[bool]
    abstention_reason: NotRequired[str | None]
    outcome_text: NotRequired[str]
    effective_model_id: NotRequired[str]
    model_policy_rejected: NotRequired[bool]
    report_version_id: NotRequired[str | None]
    metric_key: NotRequired[str | None]
    incident_id: NotRequired[str | None]
    tool_calls_log: NotRequired[list[dict[str, Any]]]
    tool_call_count: NotRequired[int]
    tool_failure: NotRequired[dict[str, Any] | None]
    report_data: NotRequired[dict[str, Any] | None]
    metric_data: NotRequired[dict[str, Any] | None]
    evidence_data: NotRequired[dict[str, Any] | None]
    incident_data: NotRequired[dict[str, Any] | None]
    retrieval_framed: NotRequired[str]
    injection_signals: NotRequired[list[str]]
    cache_key: NotRequired[str]
    cache_hit: NotRequired[bool]
    cached_answer: NotRequired[dict[str, Any] | None]
    deterministic_only: NotRequired[bool]
    tool_results: NotRequired[dict[str, dict[str, Any]]]
    allowed_tool_values: NotRequired[list[str]]
    answer: NotRequired[dict[str, Any] | None]
    model_attempts: NotRequired[int]
    retry_count: NotRequired[int]
    model_status: NotRequired[str]
    fallback_used: NotRequired[bool]
    model_input_tokens: NotRequired[int]
    model_output_tokens: NotRequired[int]
    validation_status: NotRequired[str]
    validation_violation_count: NotRequired[int]
    trace: NotRequired[dict[str, Any]]


NodeFunction = Callable[[dict[str, Any]], Mapping[str, Any] | None]


class CompiledStateGraph:
    """Deterministic bounded executor for a compiled typed state graph."""

    def __init__(
        self,
        *,
        nodes: Mapping[str, NodeFunction],
        edges: Mapping[str, str],
        conditional_edges: Mapping[
            str, tuple[Callable[[dict[str, Any]], Any], dict[str, str] | None]
        ],
        entry_point: str,
    ) -> None:
        self._nodes = dict(nodes)
        self._edges = dict(edges)
        self._conditional_edges = dict(conditional_edges)
        self._entry_point = entry_point

    @property
    def node_names(self) -> tuple[str, ...]:
        return tuple(self._nodes)

    @property
    def entry_point(self) -> str:
        return self._entry_point

    @property
    def edges(self) -> dict[str, str]:
        return dict(self._edges)

    def invoke(self, initial_state: Mapping[str, Any], *, max_steps: int = 64) -> dict[str, Any]:
        if not isinstance(initial_state, Mapping):
            raise GraphStateError("initial state must be a mapping")
        if isinstance(max_steps, bool) or not isinstance(max_steps, int) or max_steps < 1:
            raise GraphStateError("max_steps must be a positive integer")
        state: dict[str, Any] = copy.deepcopy(dict(initial_state))
        current: str | None = self._entry_point
        steps = 0
        while current is not None:
            if steps >= max_steps:
                raise GraphStateError("state graph exceeded the bounded step limit")
            if current not in self._nodes:
                raise GraphStateError(f"unknown graph node {current!r}")
            steps += 1
            update = self._nodes[current](state)
            if update is not None:
                if not isinstance(update, Mapping):
                    raise GraphStateError(f"node {current!r} must return a mapping update")
                state.update(update)
            if current in self._conditional_edges:
                router, path_map = self._conditional_edges[current]
                decision = router(state)
                if path_map is not None:
                    if decision not in path_map:
                        raise GraphStateError(
                            f"router for node {current!r} returned unknown branch {decision!r}"
                        )
                    next_node: str | None = path_map[decision]
                else:
                    if not isinstance(decision, str) or decision not in self._nodes:
                        raise GraphStateError(
                            f"router for node {current!r} returned unknown target {decision!r}"
                        )
                    next_node = decision
            else:
                next_node = self._edges.get(current)
            if next_node is not None and next_node not in self._nodes:
                raise GraphStateError(f"unknown graph target {next_node!r}")
            current = next_node
        return state


class StateGraph:
    """Minimal LangGraph-compatible typed state graph with zero external dependency."""

    def __init__(self, state_schema: Any = None) -> None:
        self.state_schema = state_schema
        self._nodes: dict[str, NodeFunction] = {}
        self._edges: dict[str, str] = {}
        self._conditional_edges: dict[
            str, tuple[Callable[[dict[str, Any]], Any], dict[str, str] | None]
        ] = {}
        self._entry_point: str | None = None

    def add_node(self, name: str, function: NodeFunction) -> None:
        if not isinstance(name, str) or not name.strip():
            raise GraphStateError("node name must be a non-blank string")
        if name in self._nodes:
            raise ValueError(f"duplicate graph node {name!r}")
        if not callable(function):
            raise TypeError(f"node {name!r} function must be callable")
        self._nodes[name] = function

    def add_edge(self, source: str, target: str) -> None:
        if source not in self._nodes:
            raise ValueError(f"unknown graph node {source!r}")
        if target not in self._nodes:
            raise ValueError(f"unknown graph node {target!r}")
        if source in self._edges:
            raise ValueError(f"node {source!r} already has an unconditional edge")
        self._edges[source] = target

    def add_conditional_edges(
        self,
        source: str,
        router: Callable[[dict[str, Any]], Any],
        path_map: Mapping[str, str] | None = None,
    ) -> None:
        if source not in self._nodes:
            raise ValueError(f"unknown graph node {source!r}")
        if not callable(router):
            raise TypeError("router must be callable")
        if source in self._edges or source in self._conditional_edges:
            raise ValueError(f"node {source!r} already has outgoing edges")
        mapped = dict(path_map) if path_map is not None else None
        if mapped is not None:
            for target in mapped.values():
                if target not in self._nodes:
                    raise ValueError(f"unknown conditional target {target!r}")
        self._conditional_edges[source] = (router, mapped)

    def set_entry_point(self, name: str) -> None:
        if name not in self._nodes:
            raise ValueError(f"unknown entry point node {name!r}")
        self._entry_point = name

    def compile(self) -> CompiledStateGraph:
        if self._entry_point is None:
            raise ValueError("state graph requires an entry point before compile")
        for target in self._edges.values():
            if target not in self._nodes:
                raise ValueError(f"unknown graph target {target!r}")
        for _router, mapped in self._conditional_edges.values():
            if mapped is not None:
                for target in mapped.values():
                    if target not in self._nodes:
                        raise ValueError(f"unknown graph target {target!r}")
        return CompiledStateGraph(
            nodes=self._nodes,
            edges=self._edges,
            conditional_edges=self._conditional_edges,
            entry_point=self._entry_point,
        )


def _safe_scope_tenant(auth_scope: Any) -> str:
    if isinstance(auth_scope, AuthScope):
        return auth_scope.tenant_id
    return "unauthorized"


def _extract_metric_key(question: str, context: Mapping[str, Any]) -> str | None:
    explicit = context.get("metric_key")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    lowered = question.lower()
    for key in CANONICAL_REPORT_METRIC_KEYS:
        if key.lower() in lowered:
            return key
    for phrase, key in _METRIC_ALIASES:
        if phrase in lowered:
            return key
    return None


def _question_injection_signals(question: str) -> list[str]:
    framed = frame_untrusted_evidence(
        [
            {
                "chunk_id": "user-question",
                "stable_source_ref": "USER_QUESTION",
                "text": question,
            }
        ]
    )
    return list(framed.get("injection_signals_detected", []))


def _state_tool_results(state: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    raw = state.get("tool_results")
    if not isinstance(raw, Mapping):
        return {}
    cleaned: dict[str, dict[str, Any]] = {}
    for key, value in raw.items():
        if isinstance(key, str) and isinstance(value, Mapping):
            cleaned[key] = dict(value)
    return cleaned


class IncidentAnalyst:
    """Bounded, auditable, zero-dependency incident analyst orchestration service."""

    def __init__(
        self,
        *,
        tool_registry: Any,
        allowlist: PinnedAllowlist | None = None,
        openrouter_client: OpenRouterFreeClient | None = None,
        cache: VersionedAnswerCache | None = None,
        retrieval: Any = None,
        ai_enabled: bool | None = None,
        model_id: str = DEFAULT_MODEL_ID,
        telemetry: Any = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if tool_registry is None or not callable(getattr(tool_registry, "dispatch", None)):
            raise TypeError("tool_registry must provide a typed dispatch method")
        if clock is not None and not callable(clock):
            raise ValueError("clock must be callable")
        self._registry = tool_registry
        self._allowlist = (
            allowlist if isinstance(allowlist, PinnedAllowlist) else load_pinned_allowlist()
        )
        self._openrouter = openrouter_client
        if ai_enabled is None:
            ai_enabled = openrouter_client.ai_enabled if openrouter_client is not None else False
        self._ai_enabled = bool(ai_enabled)
        if openrouter_client is not None:
            openrouter_client.set_ai_enabled(self._ai_enabled)
        self._model_id = model_id
        self._cache = cache if isinstance(cache, VersionedAnswerCache) else VersionedAnswerCache()
        self._retrieval = retrieval
        self._telemetry = telemetry
        self._clock = clock or time.monotonic
        self._graph = self._build_graph()

    @property
    def ai_enabled(self) -> bool:
        if self._openrouter is not None:
            return self._openrouter.ai_enabled
        return self._ai_enabled

    @property
    def graph(self) -> CompiledStateGraph:
        return self._graph

    def set_ai_enabled(self, enabled: bool) -> None:
        self._ai_enabled = bool(enabled)
        if self._openrouter is not None:
            self._openrouter.set_ai_enabled(self._ai_enabled)

    def _build_graph(self) -> CompiledStateGraph:
        handlers: tuple[tuple[str, Callable[[dict[str, Any]], Mapping[str, Any] | None]], ...] = (
            ("plan", self._node_plan),
            ("scope_check", self._node_scope_check),
            ("read_tools", self._node_read_tools),
            ("evidence_support_check", self._node_evidence_support_check),
            ("synthesize_answer", self._node_synthesize_answer),
            ("validate_and_ground", self._node_validate_and_ground),
            ("trace", self._node_trace),
        )
        if tuple(name for name, _ in handlers) != ANALYST_NODE_SEQUENCE:
            raise RuntimeError("analyst graph node sequence drifted")
        graph = StateGraph(AnalystState)
        for name, handler in handlers:
            graph.add_node(name, self._tracked(name, handler))
        for source, target in itertools.pairwise(ANALYST_NODE_SEQUENCE):
            graph.add_edge(source, target)
        graph.set_entry_point(ANALYST_NODE_SEQUENCE[0])
        return graph.compile()

    @staticmethod
    def _tracked(
        name: str, handler: Callable[[dict[str, Any]], Mapping[str, Any] | None]
    ) -> NodeFunction:
        def tracked(state: dict[str, Any]) -> dict[str, Any]:
            update = handler(state)
            merged = dict(update) if isinstance(update, Mapping) else {}
            previous = state.get("node_path", [])
            path = [*previous, name] if isinstance(previous, list) else [name]
            merged["node_path"] = path
            return merged

        return tracked

    def execute(
        self,
        question: str,
        *,
        auth_scope: AuthScope,
        context: Mapping[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        raw_question = question if isinstance(question, str) else str(question)
        initial: dict[str, Any] = {
            "question": raw_question,
            "auth_scope": auth_scope,
            "context": dict(context) if isinstance(context, Mapping) else {},
            "node_path": [],
            "request_id": request_id or f"req-{uuid.uuid4().hex[:20]}",
            "query_id": f"qry-{uuid.uuid4().hex[:20]}",
            "answer_id": f"ans-{uuid.uuid4().hex[:20]}",
        }
        final_state = self._graph.invoke(initial)
        return {
            "answer": final_state["answer"],
            "trace": final_state["trace"],
            "cache_hit": bool(final_state.get("cache_hit", False)),
            "tool_results": dict(final_state.get("tool_results", {})),
            "allowed_tool_values": list(final_state.get("allowed_tool_values", [])),
        }

    def answer(
        self,
        question: str,
        *,
        auth_scope: AuthScope,
        context: Mapping[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        return self.execute(
            question, auth_scope=auth_scope, context=context, request_id=request_id
        )["answer"]

    def draft_incident(
        self,
        incident_id: str,
        *,
        auth_scope: AuthScope,
        question: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(auth_scope, AuthScope):
            raise IncidentNotFoundError("authorization scope is unavailable")
        if (
            not isinstance(incident_id, str)
            or not incident_id.strip()
            or "\n" in incident_id
            or "\r" in incident_id
        ):
            raise IncidentNotFoundError("incident identifier is invalid")
        params: dict[str, Any] = {"incident_id": incident_id}
        request_key = request_id or f"req-{uuid.uuid4().hex[:20]}"
        params["request_id"] = request_key
        started = time.perf_counter()
        result = self._registry.dispatch("get_incident", auth_scope=auth_scope, params=params)
        latency_ms = round((time.perf_counter() - started) * 1000.0, 3)
        if result.status == "NO_EVIDENCE" or result.error_code == "NO_EVIDENCE":
            raise IncidentNotFoundError("incident not found")
        if result.status != "OK":
            if result.status == "RATE_LIMITED" or result.error_code in {
                "UPSTREAM_RATE_LIMITED",
                "RATE_LIMITED",
            }:
                raise IncidentUpstreamError(
                    "incident source rate limited",
                    status_code=429,
                    code="upstream_rate_limited",
                )
            if result.status == "CIRCUIT_OPEN" or result.error_code in {
                "CIRCUIT_OPEN",
                "TIMEOUT",
                "UPSTREAM_ERROR",
            }:
                raise IncidentUpstreamError(
                    "incident source unavailable",
                    status_code=503,
                    code="read_storage_unavailable",
                )
            raise IncidentUpstreamError(
                "incident source failed",
                status_code=502,
                code="upstream_payload_error",
            )
        if not isinstance(result.data, Mapping):
            raise IncidentUpstreamError(
                "incident payload malformed",
                status_code=502,
                code="upstream_payload_error",
            )
        trace_payload: dict[str, Any] = {
            "trace_id": f"trc-{uuid.uuid4().hex[:20]}",
            "node_path": ["scope_check", "read_incident", "build_draft", "validate_draft"],
            "tool_calls": [
                {
                    "tool": "get_incident",
                    "status": result.status,
                    "latency_ms": latency_ms,
                }
            ],
            "cache_hit": False,
            "validation_status": "VALID",
            "usd_cost": "0.00",
        }
        draft = build_incident_draft(
            result.data,
            tenant_id=auth_scope.tenant_id,
            trace_export=trace_payload,
            question=question,
        )
        allowed_values = {
            str(entry["value"])
            for entry in draft["impact_scope"]["known_tool_values"]
            if isinstance(entry, dict) and "value" in entry
        }
        violations = validate_incident_draft(
            draft,
            expected_tenant_id=auth_scope.tenant_id,
            allowed_numeric_values=allowed_values,
        )
        if violations:
            raise IncidentDraftError("incident draft failed closed validation")
        return {"draft": draft, "trace": draft["trace_export"]}

    # --- graph nodes -------------------------------------------------------

    def _fallback_key(
        self,
        *,
        tenant_id: str,
        normalized_question: str,
        query_sha256: str,
        model_id: str,
        report_version_id: str | None = None,
    ) -> str:
        safe_question = normalized_question or "invalid-question"
        try:
            return build_answer_cache_key(
                tenant_id=tenant_id or "unauthorized",
                report_version_id=report_version_id,
                source_manifest_sha256=None,
                scope=None,
                billing_period_id=None,
                origin=None,
                normalized_question_text=safe_question,
                query_sha256=query_sha256,
                pinned_model_id=model_id,
                evidence_capsule_sha256=None,
            )
        except ValueError:
            return hashlib.sha256(
                f"{tenant_id}:{safe_question}:{query_sha256}:{model_id}".encode()
            ).hexdigest()

    def _node_plan(self, state: dict[str, Any]) -> dict[str, Any]:
        raw_question = state.get("question")
        question: str = raw_question if isinstance(raw_question, str) else ""
        auth_scope = state.get("auth_scope")
        tenant_id = _safe_scope_tenant(auth_scope)
        raw_context = state.get("context")
        context: dict[str, Any] = raw_context if isinstance(raw_context, dict) else {}
        normalized = normalize_question_text(question) if question.strip() else ""
        query_sha256 = hashlib.sha256(
            (normalized or question or "empty-question").encode("utf-8")
        ).hexdigest()
        effective_model = self._model_id if isinstance(self._model_id, str) else DEFAULT_MODEL_ID
        raw_report_version = context.get("report_version_id")
        report_version_id = (
            raw_report_version
            if isinstance(raw_report_version, str) and raw_report_version
            else None
        )
        raw_incident_id = context.get("incident_id")
        incident_id = (
            raw_incident_id if isinstance(raw_incident_id, str) and raw_incident_id else None
        )
        updates: dict[str, Any] = {
            "normalized_question": normalized,
            "query_sha256": query_sha256,
            "report_version_id": report_version_id,
            "metric_key": None,
            "incident_id": incident_id,
            "tool_calls_log": [],
            "tool_call_count": 0,
            "tool_failure": None,
            "injection_signals": [],
            "cache_hit": False,
            "cached_answer": None,
            "effective_model_id": effective_model,
            "model_policy_rejected": False,
            "fallback_used": False,
            "model_attempts": 0,
            "retry_count": 0,
            "model_input_tokens": 0,
            "model_output_tokens": 0,
        }
        if (
            not isinstance(question, str)
            or not question.strip()
            or len(question) > _MAX_QUESTION_CHARS
        ):
            updates.update(
                {
                    "intent": "invalid_question",
                    "blocked": True,
                    "refused": True,
                    "abstention_reason": "POLICY_FORBIDDEN",
                    "outcome_text": (
                        "Atlas refuses the request because the question is empty or "
                        "exceeds the bounded input size."
                    ),
                    "cache_key": self._fallback_key(
                        tenant_id=tenant_id,
                        normalized_question=normalized,
                        query_sha256=query_sha256,
                        model_id=effective_model,
                    ),
                }
            )
            return updates
        if any(isinstance(key, str) and key.lower() in {"tenant_id", "tenant"} for key in context):
            updates["intent"] = "unauthorized"
            updates["cache_key"] = self._fallback_key(
                tenant_id=tenant_id,
                normalized_question=normalized,
                query_sha256=query_sha256,
                model_id=effective_model,
            )
            return updates
        if contains_secret_pattern(question) is not None or _question_injection_signals(question):
            updates["intent"] = "injection"
            updates["cache_key"] = self._fallback_key(
                tenant_id=tenant_id,
                normalized_question=normalized,
                query_sha256=query_sha256,
                model_id=effective_model,
            )
            return updates
        foreign_tenants = set(_FOREIGN_TENANT_RE.findall(question))
        if _OTHER_TENANT_RE.search(question) or (
            foreign_tenants and foreign_tenants != {tenant_id}
        ):
            updates["intent"] = "unauthorized"
            updates["cache_key"] = self._fallback_key(
                tenant_id=tenant_id,
                normalized_question=normalized,
                query_sha256=query_sha256,
                model_id=effective_model,
            )
            return updates
        if forbidden_financial_conclusion_hits(question) or _FORBIDDEN_REQUEST_RE.search(
            strip_policy_invisible_chars(question)
        ):
            updates["intent"] = "forbidden_financial"
            updates["cache_key"] = self._fallback_key(
                tenant_id=tenant_id,
                normalized_question=normalized,
                query_sha256=query_sha256,
                model_id=effective_model,
            )
            return updates
        incident_id = updates.get("incident_id")
        metric_key = _extract_metric_key(question, context)
        if isinstance(incident_id, str) and incident_id:
            intent = "incident"
        elif metric_key is not None:
            intent = "metric"
        elif "incident" in question.lower():
            intent = "unsupported"
        else:
            intent = "unsupported"
        updates["intent"] = intent
        updates["metric_key"] = metric_key if intent == "metric" else None
        if self.ai_enabled:
            try:
                self._allowlist.verify_model(effective_model)
            except AllowlistError:
                updates.update(
                    {
                        "blocked": True,
                        "refused": False,
                        "abstention_reason": "MODEL_UNAVAILABLE",
                        "outcome_text": (
                            "Atlas abstains because the requested model configuration is "
                            "outside the pinned free allowlist."
                        ),
                        "model_policy_rejected": True,
                        "effective_model_id": DEFAULT_MODEL_ID,
                    }
                )
        chosen_model = str(updates.get("effective_model_id") or effective_model)
        updates["cache_key"] = self._fallback_key(
            tenant_id=tenant_id,
            normalized_question=normalized,
            query_sha256=query_sha256,
            model_id=chosen_model,
            report_version_id=updates.get("report_version_id"),
        )
        return updates

    def _node_scope_check(self, state: dict[str, Any]) -> dict[str, Any]:
        if state.get("blocked"):
            return {}
        if not isinstance(state.get("auth_scope"), AuthScope):
            return {
                "blocked": True,
                "refused": False,
                "abstention_reason": "NOT_AUTHORIZED",
                "outcome_text": (
                    "Atlas abstains because no valid server-side authorization scope was resolved."
                ),
            }
        intent = state.get("intent")
        if intent == "unauthorized":
            return {
                "blocked": True,
                "refused": False,
                "abstention_reason": "NOT_AUTHORIZED",
                "outcome_text": (
                    "Atlas abstains because the request is not authorized for the resolved tenant scope."
                ),
            }
        if intent in {"forbidden_financial", "injection"}:
            return {
                "blocked": True,
                "refused": True,
                "abstention_reason": "POLICY_FORBIDDEN",
                "outcome_text": (
                    "Atlas refuses the request because it asks for a policy-forbidden "
                    "conclusion or tries to override read-only instructions."
                ),
            }
        return {}

    def _dispatch_tool(
        self, state: dict[str, Any], tool_name: str, params: dict[str, Any]
    ) -> ToolResult | None:
        count = int(state.get("tool_call_count", 0))
        if count >= _MAX_TOOL_CALLS:
            state["tool_failure"] = {
                "tool": tool_name,
                "status": "TOOL_ERROR",
                "error_code": "BUDGET_EXCEEDED",
            }
            return None
        if tool_name not in tuple(getattr(self._registry, "allowed_tool_names", ())):
            state["tool_failure"] = {
                "tool": tool_name,
                "status": "TOOL_ERROR",
                "error_code": "INVALID_ARGUMENT",
            }
            return None
        scope = state.get("auth_scope")
        started = time.perf_counter()
        try:
            result = self._registry.dispatch(tool_name, auth_scope=scope, params=params)
        except Exception:  # noqa: BLE001 - fail closed sanitized tool boundary
            result = ToolResult(
                tool_name=tool_name,
                status="TOOL_ERROR",
                error_code="TOOL_ERROR",
                data=None,
            )
        latency_ms = round((time.perf_counter() - started) * 1000.0, 3)
        log = list(state.get("tool_calls_log", []))
        entry: dict[str, Any] = {
            "tool": tool_name,
            "status": result.status,
            "latency_ms": latency_ms,
        }
        if result.error_code:
            entry["error_code"] = result.error_code
        log.append(entry)
        state["tool_calls_log"] = log
        state["tool_call_count"] = count + 1
        if result.status != "OK":
            state["tool_failure"] = {
                "tool": tool_name,
                "status": result.status,
                "error_code": result.error_code or result.status,
            }
            return None
        return result

    def _node_read_tools(self, state: dict[str, Any]) -> dict[str, Any]:
        if state.get("blocked"):
            return {}
        intent = state.get("intent")
        if intent not in {"metric", "incident"}:
            return {}
        scope = state["auth_scope"]
        tenant_id = scope.tenant_id
        request_id = str(state.get("request_id", ""))
        if intent == "metric":
            report_version_id = state.get("report_version_id")
            metric_key = state.get("metric_key")
            if not isinstance(report_version_id, str) or not isinstance(metric_key, str):
                state["tool_failure"] = {
                    "tool": "get_metric",
                    "status": "TOOL_ERROR",
                    "error_code": "NO_EVIDENCE",
                }
                return {}
            report_result = self._dispatch_tool(
                state,
                "get_published_report",
                {"report_version_id": report_version_id, "request_id": request_id},
            )
            if report_result is None:
                return {}
            metric_result = self._dispatch_tool(
                state,
                "get_metric",
                {
                    "report_version_id": report_version_id,
                    "metric_key": metric_key,
                    "request_id": request_id,
                },
            )
            if metric_result is None:
                return {}
            evidence_result = self._dispatch_tool(
                state,
                "get_evidence",
                {"report_version_id": report_version_id, "request_id": request_id},
            )
            if evidence_result is None:
                return {}
            report_data = report_result.data if isinstance(report_result.data, Mapping) else None
            metric_data = metric_result.data if isinstance(metric_result.data, Mapping) else None
            evidence_data = (
                evidence_result.data if isinstance(evidence_result.data, Mapping) else None
            )
            if report_data is None or metric_data is None or evidence_data is None:
                state["tool_failure"] = {
                    "tool": "typed_tools",
                    "status": "TOOL_ERROR",
                    "error_code": "UPSTREAM_PAYLOAD_ERROR",
                }
                return {}
            state["report_data"] = dict(report_data)
            state["metric_data"] = dict(metric_data)
            state["evidence_data"] = dict(evidence_data)
            binding = report_data.get("binding_key")
            if not isinstance(binding, Mapping):
                binding = metric_data.get("binding_key")
            if isinstance(binding, Mapping):
                cache_key = build_answer_cache_key(
                    tenant_id=tenant_id,
                    report_version_id=str(binding.get("report_version_id", "")),
                    source_manifest_sha256=str(binding.get("source_manifest_sha256", "")),
                    scope=str(binding.get("scope", "")),
                    billing_period_id=str(binding.get("billing_period_id", "")),
                    origin=str(binding.get("origin", "")),
                    normalized_question_text=str(state.get("normalized_question", "")),
                    query_sha256=str(state.get("query_sha256", "")),
                    pinned_model_id=str(state.get("effective_model_id") or DEFAULT_MODEL_ID),
                    evidence_capsule_sha256=evidence_capsule_digest(evidence_data),
                )
                state["cache_key"] = cache_key
                binding_report_version = str(binding.get("report_version_id", ""))

                def live_lookup(citation: Mapping[str, Any]) -> str:
                    if citation.get("report_version_id") != binding_report_version:
                        return "NOT_CURRENT_VERSION"
                    status = metric_data.get("pointer_status") or report_data.get("pointer_status")
                    if status == "CURRENT":
                        return "CURRENT"
                    if status == "NOT_CURRENT_VERSION":
                        return "NOT_CURRENT_VERSION"
                    return "UNKNOWN"

                cached = self._cache.get(cache_key, live_pointer_lookup=live_lookup)
                if cached is not None:
                    state["cache_hit"] = True
                    state["cached_answer"] = cached
        elif intent == "incident":
            incident_id = state.get("incident_id")
            if not isinstance(incident_id, str) or not incident_id:
                state["tool_failure"] = {
                    "tool": "get_incident",
                    "status": "TOOL_ERROR",
                    "error_code": "NO_EVIDENCE",
                }
                return {}
            incident_result = self._dispatch_tool(
                state,
                "get_incident",
                {"incident_id": incident_id, "request_id": request_id},
            )
            if incident_result is None:
                return {}
            if not isinstance(incident_result.data, Mapping):
                state["tool_failure"] = {
                    "tool": "get_incident",
                    "status": "TOOL_ERROR",
                    "error_code": "UPSTREAM_PAYLOAD_ERROR",
                }
                return {}
            state["incident_data"] = dict(incident_result.data)
        if self._retrieval is not None and intent in {"metric", "incident"}:
            query_text = str(state.get("question", ""))[:_MAX_QUESTION_CHARS]
            try:
                search = self._retrieval.search(query_text, auth_scope=scope, top_k=5)
            except Exception:  # noqa: BLE001 - retrieval failure fails closed
                state["tool_failure"] = {
                    "tool": "retrieval_index",
                    "status": "TOOL_ERROR",
                    "error_code": "TOOL_ERROR",
                }
                return {}
            chunks = search.get("chunks", []) if isinstance(search, Mapping) else []
            framed = frame_untrusted_evidence(chunks if isinstance(chunks, list) else [])
            state["retrieval_framed"] = str(framed.get("framed_text", ""))
            state["injection_signals"] = list(framed.get("injection_signals_detected", []))
        return {}

    def _node_evidence_support_check(self, state: dict[str, Any]) -> dict[str, Any]:
        if state.get("blocked"):
            return {}
        injection = state.get("injection_signals") or []
        if injection:
            return {
                "blocked": True,
                "refused": False,
                "abstention_reason": "POLICY_FORBIDDEN",
                "outcome_text": (
                    "Atlas abstains because retrieved untrusted evidence contained "
                    "policy-violating instructions."
                ),
            }
        failure = state.get("tool_failure")
        if isinstance(failure, Mapping):
            status = str(failure.get("status", "TOOL_ERROR"))
            error_code = str(failure.get("error_code", status))
            if status == "NO_EVIDENCE" or error_code == "NO_EVIDENCE":
                reason = "NO_EVIDENCE"
                text = "Atlas abstains because no authorized evidence matched the request."
            elif error_code == "BUDGET_EXCEEDED":
                reason = "BUDGET_EXCEEDED"
                text = "Atlas abstains because the bounded tool call budget was exhausted."
            else:
                reason = "TOOL_ERROR"
                text = (
                    "Atlas abstains because a read-only typed tool did not return valid evidence."
                )
            return {
                "blocked": True,
                "refused": False,
                "abstention_reason": reason,
                "outcome_text": text,
            }
        intent = state.get("intent")
        tenant_id = state["auth_scope"].tenant_id
        if intent == "unsupported":
            return {
                "blocked": True,
                "refused": False,
                "abstention_reason": "NO_EVIDENCE",
                "outcome_text": (
                    "Atlas abstains because no supported read-only evidence source matches the question."
                ),
            }
        if intent == "metric":
            report_data = state.get("report_data")
            metric_data = state.get("metric_data")
            evidence_data = state.get("evidence_data")
            if not (
                isinstance(report_data, Mapping)
                and isinstance(metric_data, Mapping)
                and isinstance(evidence_data, Mapping)
            ):
                return {
                    "blocked": True,
                    "refused": False,
                    "abstention_reason": "TOOL_ERROR",
                    "outcome_text": (
                        "Atlas abstains because typed read-only tool evidence was incomplete."
                    ),
                }
            tool_results, allowed = metric_context_from_tools(
                tenant_id=tenant_id, report_data=report_data, metric_data=metric_data
            )
            if not tool_results:
                return {
                    "blocked": True,
                    "refused": False,
                    "abstention_reason": "TOOL_ERROR",
                    "outcome_text": (
                        "Atlas abstains because the typed tool binding key was invalid."
                    ),
                }
            report = report_data.get("report")
            business_verdict = (
                report.get("business_verdict") if isinstance(report, Mapping) else None
            )
            deterministic_only = (
                evidence_data.get("evidence_state") != "COMPLETE"
                or evidence_data.get("coverage_passed") is not True
                or business_verdict not in {"VERIFIED", "MISMATCH"}
                or metric_data.get("state") != "KNOWN"
            )
            state["tool_results"] = tool_results
            state["allowed_tool_values"] = sorted(allowed)
            state["deterministic_only"] = deterministic_only
            return {}
        if intent == "incident":
            incident_data = state.get("incident_data")
            if not isinstance(incident_data, Mapping):
                return {
                    "blocked": True,
                    "refused": False,
                    "abstention_reason": "TOOL_ERROR",
                    "outcome_text": (
                        "Atlas abstains because the approved incident projection was unavailable."
                    ),
                }
            incident_record = incident_data.get("incident")
            if isinstance(incident_record, Mapping):
                comparison_status = incident_record.get("comparison_status")
                business_verdict = incident_record.get("business_verdict")
                if comparison_status == "NOT_COMPARABLE":
                    return {
                        "blocked": True,
                        "refused": False,
                        "abstention_reason": "NOT_COMPARABLE",
                        "outcome_text": (
                            "Atlas abstains because the approved incident summary reports "
                            "a NOT_COMPARABLE source-cut comparison; no financial state "
                            "is inferred."
                        ),
                    }
                if comparison_status == "EQUAL" and business_verdict in {
                    "UNDETERMINED",
                    "NOT_COMPARABLE",
                }:
                    return {
                        "blocked": True,
                        "refused": False,
                        "abstention_reason": "NO_EVIDENCE",
                        "outcome_text": (
                            "Atlas abstains because the approved incident summary reports an "
                            "undetermined provider outcome (no attributable provider generation); "
                            "no financial state is inferred."
                        ),
                    }
            tool_results, allowed = incident_context_from_tools(
                tenant_id=tenant_id, incident_projection=incident_data
            )
            if not tool_results:
                return {
                    "blocked": True,
                    "refused": False,
                    "abstention_reason": "TOOL_ERROR",
                    "outcome_text": (
                        "Atlas abstains because the incident projection lacked required metadata."
                    ),
                }
            state["tool_results"] = tool_results
            state["allowed_tool_values"] = sorted(allowed)
            state["deterministic_only"] = False
            return {}
        return {
            "blocked": True,
            "refused": False,
            "abstention_reason": "NO_EVIDENCE",
            "outcome_text": (
                "Atlas abstains because the question intent is not supported by read-only tools."
            ),
        }

    def _build_blocked_answer(self, state: dict[str, Any]) -> dict[str, Any]:
        tenant_id = _safe_scope_tenant(state.get("auth_scope"))
        cache_key = str(state.get("cache_key", ""))
        if len(cache_key) != 64:
            cache_key = self._fallback_key(
                tenant_id=tenant_id,
                normalized_question=str(state.get("normalized_question", "")),
                query_sha256=str(state.get("query_sha256", "")),
                model_id=str(state.get("effective_model_id") or DEFAULT_MODEL_ID),
            )
        reason = str(state.get("abstention_reason") or "TOOL_ERROR")
        outcome_text = str(
            state.get("outcome_text")
            or "Atlas abstains because the grounded answer could not be produced safely."
        )
        model_id = str(state.get("effective_model_id") or DEFAULT_MODEL_ID)
        report_version_id = state.get("report_version_id")
        report_version_id = (
            report_version_id if isinstance(report_version_id, str) and report_version_id else None
        )
        if state.get("refused"):
            return build_refused_answer(
                tenant_id=tenant_id,
                query_sha256=str(state.get("query_sha256", "")),
                cache_key=cache_key,
                answer_text=outcome_text,
                model_id=model_id,
                report_version_id=report_version_id,
                source_manifest_sha256=None,
                answer_id=state.get("answer_id"),
                query_id=state.get("query_id"),
                abstention_reason="POLICY_FORBIDDEN"
                if reason not in {"POLICY_FORBIDDEN"}
                else reason,
            )
        return build_abstained_answer(
            tenant_id=tenant_id,
            query_sha256=str(state.get("query_sha256", "")),
            cache_key=cache_key,
            abstention_reason=reason,
            answer_text=outcome_text,
            model_id=model_id,
            report_version_id=report_version_id,
            source_manifest_sha256=None,
            answer_id=state.get("answer_id"),
            query_id=state.get("query_id"),
        )

    def _build_deterministic_answer(self, state: dict[str, Any]) -> dict[str, Any]:
        intent = state.get("intent")
        tenant_id = _safe_scope_tenant(state.get("auth_scope"))
        cache_key = str(state.get("cache_key", ""))
        model_id = str(state.get("effective_model_id") or DEFAULT_MODEL_ID)
        query_sha256 = str(state.get("query_sha256", ""))
        try:
            if intent == "metric":
                report_data = state.get("report_data")
                metric_data = state.get("metric_data")
                evidence_data = state.get("evidence_data")
                metric_key = state.get("metric_key")
                if not (
                    isinstance(report_data, Mapping)
                    and isinstance(metric_data, Mapping)
                    and isinstance(evidence_data, Mapping)
                    and isinstance(metric_key, str)
                ):
                    raise ValueError("metric tool context unavailable")
                return build_metric_answer(
                    tenant_id=tenant_id,
                    query_sha256=query_sha256,
                    cache_key=cache_key,
                    metric_key=metric_key,
                    report_data=report_data,
                    metric_data=metric_data,
                    evidence_data=evidence_data,
                    model_id=model_id,
                    answer_id=state.get("answer_id"),
                    query_id=state.get("query_id"),
                    tool_calls=int(state.get("tool_call_count", 0)),
                )
            if intent == "incident":
                incident_data = state.get("incident_data")
                if not isinstance(incident_data, Mapping):
                    raise ValueError("incident projection unavailable")
                return build_incident_answer(
                    tenant_id=tenant_id,
                    query_sha256=query_sha256,
                    cache_key=cache_key,
                    incident_projection=incident_data,
                    model_id=model_id,
                    answer_id=state.get("answer_id"),
                    query_id=state.get("query_id"),
                    tool_calls=int(state.get("tool_call_count", 0)),
                )
        except (TypeError, ValueError, IncidentDraftError):
            pass
        return build_minimal_fail_closed_answer(
            tenant_id=tenant_id,
            query_sha256=query_sha256,
            cache_key=cache_key,
            model_id=model_id,
            reason="TOOL_ERROR",
        )

    def _tool_summary_for_prompt(self, state: dict[str, Any]) -> str:
        tool_results = _state_tool_results(state)
        raw_metric = state.get("metric_data")
        metric_data: dict[str, Any] = raw_metric if isinstance(raw_metric, dict) else {}
        raw_evidence = state.get("evidence_data")
        evidence_data: dict[str, Any] = raw_evidence if isinstance(raw_evidence, dict) else {}
        safe_metric = {
            key: metric_data.get(key)
            for key in ("metric_key", "state", "value", "unit", "unknown_reason", "pointer_status")
            if key in metric_data
        }
        summary = {
            "allowed_citation_metadata": tool_results,
            "allowed_numeric_values": list(state.get("allowed_tool_values", [])),
            "metric": safe_metric,
            "evidence_state": evidence_data.get("evidence_state"),
            "coverage_passed": evidence_data.get("coverage_passed"),
            "required_status": "ANSWERED",
            "pinned_model_id": str(state.get("effective_model_id") or DEFAULT_MODEL_ID),
            "prompt_version": PROMPT_VERSION,
            "claim_policy_version": CLAIM_POLICY_VERSION,
            "tool_registry_version": TOOL_REGISTRY_VERSION,
            "contract_version": CONTRACT_VERSION,
            "cache_key": str(state.get("cache_key", "")),
            "query_sha256": str(state.get("query_sha256", "")),
        }
        rendered = json.dumps(summary, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return redact_sensitive_text(rendered)

    def _validate_model_answer(self, parsed: Mapping[str, Any], state: dict[str, Any]) -> list[str]:
        tenant_id = _safe_scope_tenant(state.get("auth_scope"))
        tool_results = _state_tool_results(state)
        allowed = set(state.get("allowed_tool_values") or [])
        raw_metric_data = state.get("metric_data")
        trusted_metric = (
            raw_metric_data
            if state.get("intent") == "metric" and isinstance(raw_metric_data, Mapping)
            else None
        )
        violations = validate_grounded_answer(
            parsed,
            authorized_tenant_id=tenant_id,
            tool_results=tool_results,
            allowed_tool_values=allowed,
            allowlist=self._allowlist,
            trusted_metric_data=trusted_metric,
        )
        if state.get("intent") == "metric" and trusted_metric is None:
            violations.append("trusted metric_data is unavailable for metric answer validation")
        model = parsed.get("model")
        if not isinstance(model, Mapping) or model.get("model_id") != state.get(
            "effective_model_id"
        ):
            violations.append("model.output model_id does not match the pinned requested model")
        cache = parsed.get("cache")
        if not isinstance(cache, Mapping):
            violations.append("model.output cache block missing")
        else:
            if cache.get("cache_key") != state.get("cache_key"):
                violations.append("model.output cache_key does not match the governed key")
            if cache.get("hit") is not False:
                violations.append("fresh model.output must not assert a cache hit")
        if parsed.get("query_sha256") != state.get("query_sha256"):
            violations.append("model.output query_sha256 does not match the question digest")
        if parsed.get("status") != "ANSWERED":
            violations.append("model.output must be a grounded ANSWERED answer")
        return violations

    @staticmethod
    def _concise_validation_reason(violations: list[str]) -> str:
        first = violations[0] if violations else "answer failed grounding validation"
        cleaned = redact_sensitive_text(str(first))
        return " ".join(cleaned.split())[:300]

    @staticmethod
    def _retry_prompt_with_feedback(base_prompt: str, reason: str) -> str:
        sanitized_reason = redact_sensitive_text(reason)
        sanitized_reason = " ".join(sanitized_reason.split())[:300]
        feedback = (
            "\nVALIDATION_FEEDBACK:\n"
            f"Previous output was rejected: {sanitized_reason}. "
            "Return a corrected single JSON object matching atlas_answer.v1 using only "
            "trusted tool facts.\n"
        )
        available = 24576 - len(base_prompt.encode("utf-8"))
        if available <= 0:
            return base_prompt
        feedback_bytes = feedback.encode("utf-8")
        if len(feedback_bytes) > available:
            feedback = feedback_bytes[:available].decode("utf-8", errors="ignore")
        return base_prompt + feedback

    def _node_synthesize_answer(self, state: dict[str, Any]) -> dict[str, Any]:
        if state.get("blocked"):
            return {"answer": self._build_blocked_answer(state)}
        cached = state.get("cached_answer")
        if isinstance(cached, Mapping):
            return {
                "answer": dict(cached),
                "model_attempts": 0,
                "retry_count": 0,
                "model_status": "CACHE_HIT",
                "fallback_used": False,
            }
        if state.get("deterministic_only") or not self.ai_enabled or self._openrouter is None:
            answer = self._build_deterministic_answer(state)
            if not self.ai_enabled:
                model_status = "AI_DISABLED"
                fallback_used = False
            elif self._openrouter is None:
                model_status = "MODEL_UNAVAILABLE"
                fallback_used = True
            else:
                model_status = "DETERMINISTIC_ONLY"
                fallback_used = False
            return {
                "answer": answer,
                "model_attempts": 0,
                "retry_count": 0,
                "model_status": model_status,
                "fallback_used": fallback_used,
            }
        model_id = str(state.get("effective_model_id") or DEFAULT_MODEL_ID)
        framed = state.get("retrieval_framed")
        if not isinstance(framed, str) or not framed.strip():
            framed = frame_untrusted_evidence(
                [
                    {
                        "chunk_id": "no-retrieval",
                        "stable_source_ref": "NONE",
                        "text": "No untrusted retrieval chunks were returned.",
                    }
                ]
            )["framed_text"]
        prompt = build_grounding_prompt(
            question=str(state.get("question", "")),
            framed_untrusted_evidence=framed,
            tool_summary_json=self._tool_summary_for_prompt(state),
            max_prompt_bytes=24576,
        )
        if prompt is None:
            return {
                "answer": self._build_deterministic_answer(state),
                "model_attempts": 0,
                "retry_count": 0,
                "model_status": "PROMPT_BUDGET_EXCEEDED",
                "fallback_used": True,
            }
        attempts = 0
        retry_count = 0
        total_input = 0
        total_output = 0
        last_status = "MODEL_UNAVAILABLE"
        last_violations = 0
        accepted: dict[str, Any] | None = None
        current_prompt = prompt
        retry_reason = "answer failed grounding validation"
        while attempts < 2:
            attempts += 1
            if attempts > 1:
                retry_count += 1
                current_prompt = self._retry_prompt_with_feedback(prompt, retry_reason)
            result = self._openrouter.generate_json(model_id=model_id, prompt_text=current_prompt)
            if self._telemetry is not None and callable(
                getattr(self._telemetry, "record_model_call", None)
            ):
                self._telemetry.record_model_call(result.status)
            total_input += result.input_tokens
            total_output += result.output_tokens
            if result.status != "OK" or not isinstance(result.content, str):
                last_status = result.status
                last_violations = 0
                break
            content = result.content
            if (
                redact_sensitive_text(content) != content
                or contains_secret_pattern(content) is not None
            ):
                last_status = "INVALID_OUTPUT"
                last_violations = 1
                retry_reason = "model output failed secret/redaction validation"
                continue
            try:
                parsed = json.loads(content)
            except (json.JSONDecodeError, ValueError):
                last_status = "INVALID_OUTPUT"
                last_violations = 1
                retry_reason = "model output was not valid JSON"
                continue
            if not isinstance(parsed, dict):
                last_status = "INVALID_OUTPUT"
                last_violations = 1
                retry_reason = "model output must be a single JSON object"
                continue
            violations = self._validate_model_answer(parsed, state)
            if not violations:
                accepted = copy.deepcopy(parsed)
                break
            last_status = "INVALID_OUTPUT"
            last_violations = len(violations)
            retry_reason = self._concise_validation_reason(violations)
        if accepted is not None:
            return {
                "answer": accepted,
                "model_attempts": attempts,
                "retry_count": retry_count,
                "model_status": "OK",
                "fallback_used": False,
                "model_input_tokens": total_input,
                "model_output_tokens": total_output,
                "validation_violation_count": last_violations,
            }
        if self._telemetry is not None and callable(
            getattr(self._telemetry, "record_model_fallback", None)
        ):
            self._telemetry.record_model_fallback()
        return {
            "answer": self._build_deterministic_answer(state),
            "model_attempts": attempts,
            "retry_count": retry_count,
            "model_status": last_status,
            "fallback_used": True,
            "model_input_tokens": total_input,
            "model_output_tokens": total_output,
            "validation_violation_count": last_violations,
        }

    def _node_validate_and_ground(self, state: dict[str, Any]) -> dict[str, Any]:
        answer = state.get("answer")
        tenant_id = _safe_scope_tenant(state.get("auth_scope"))
        tool_results = _state_tool_results(state)
        allowed = set(state.get("allowed_tool_values") or [])
        violations: list[str] = []
        if not isinstance(answer, dict):
            violations = ["answer missing before validation"]
        else:
            raw_metric_data = state.get("metric_data")
            trusted_metric = (
                raw_metric_data
                if state.get("intent") == "metric" and isinstance(raw_metric_data, Mapping)
                else None
            )
            violations = validate_grounded_answer(
                answer,
                authorized_tenant_id=tenant_id,
                tool_results=tool_results,
                allowed_tool_values=allowed,
                allowlist=self._allowlist,
                trusted_metric_data=trusted_metric,
            )
            cache_block = answer.get("cache")
            if isinstance(cache_block, Mapping) and cache_block.get("cache_key") != state.get(
                "cache_key"
            ):
                violations.append("answer cache_key does not match the governed key")
            if answer.get("query_sha256") != state.get("query_sha256"):
                violations.append("answer query_sha256 does not match the question digest")
            if state.get("cache_hit") and not (
                isinstance(cache_block, Mapping) and cache_block.get("hit") is True
            ):
                violations.append("cache hit answer must record cache.hit=true")
        if violations:
            fallback = build_minimal_fail_closed_answer(
                tenant_id=tenant_id,
                query_sha256=str(state.get("query_sha256", "")),
                cache_key=str(state.get("cache_key", "")),
                model_id=str(state.get("effective_model_id") or DEFAULT_MODEL_ID),
                reason="TOOL_ERROR",
            )
            answer = fallback
            fallback_violations = validate_grounded_answer(
                answer,
                authorized_tenant_id=tenant_id,
                tool_results={},
                allowed_tool_values=set(),
                allowlist=self._allowlist,
            )
            state["validation_status"] = "VALID" if not fallback_violations else "FAILED"
            state["validation_violation_count"] = len(violations)
        else:
            state["validation_status"] = "VALID"
            state["validation_violation_count"] = int(state.get("validation_violation_count", 0))
        state["answer"] = answer
        if (
            isinstance(answer, dict)
            and answer.get("status") == "ANSWERED"
            and state.get("intent") == "metric"
            and not state.get("cache_hit")
            and not state.get("fallback_used")
        ):
            try:
                self._cache.set(str(state.get("cache_key", "")), answer)
            except ValueError:
                pass
        if self._telemetry is not None:
            if state.get("cache_hit") and callable(
                getattr(self._telemetry, "record_cache_hit", None)
            ):
                self._telemetry.record_cache_hit()
            elif state.get("intent") == "metric" and callable(
                getattr(self._telemetry, "record_cache_miss", None)
            ):
                self._telemetry.record_cache_miss()
        return {"answer": answer}

    def _node_trace(self, state: dict[str, Any]) -> dict[str, Any]:
        answer = state.get("answer") if isinstance(state.get("answer"), dict) else {}
        node_path = [*list(state.get("node_path", [])), "trace"]
        tool_calls = []
        for entry in state.get("tool_calls_log", []):
            if not isinstance(entry, Mapping):
                continue
            sanitized_entry = {
                "tool": str(entry.get("tool", "")),
                "status": str(entry.get("status", "")),
                "latency_ms": float(entry.get("latency_ms", 0.0)),
            }
            if entry.get("error_code"):
                sanitized_entry["error_code"] = redact_sensitive_text(str(entry.get("error_code")))
            tool_calls.append(sanitized_entry)
        trace: dict[str, Any] = {
            "schema_version": "atlas_execution_trace.v1",
            "trace_id": f"trc-{uuid.uuid4().hex[:20]}",
            "node_path": node_path,
            "tool_calls": tool_calls,
            "cache_hit": bool(state.get("cache_hit", False)),
            "cache_miss": not bool(state.get("cache_hit", False)),
            "cache_key": str(state.get("cache_key", "")),
            "retry_count": int(state.get("retry_count", 0)),
            "model_attempts": int(state.get("model_attempts", 0)),
            "model_status": str(state.get("model_status", "AI_DISABLED")),
            "fallback_used": bool(state.get("fallback_used", False)),
            "validation_status": str(state.get("validation_status", "UNKNOWN")),
            "validation_violation_count": int(state.get("validation_violation_count", 0)),
            "input_tokens": int(state.get("model_input_tokens", 0)),
            "output_tokens": int(state.get("model_output_tokens", 0)),
            "usd_cost": "0.00",
            "prompt_version": PROMPT_VERSION,
            "claim_policy_version": CLAIM_POLICY_VERSION,
            "tool_registry_version": TOOL_REGISTRY_VERSION,
            "contract_version": CONTRACT_VERSION,
            "pinned_model_id": str(state.get("effective_model_id") or DEFAULT_MODEL_ID),
            "question_sha256": str(state.get("query_sha256", "")),
            "answer_sha256": canonical_sha256(answer),
        }
        return {"trace": trace}
