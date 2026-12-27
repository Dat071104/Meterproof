"""Deterministic SYNTHETIC golden evaluation harness for Atlas A4.1."""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import httpx

from products.atlas.analyst_graph import IncidentAnalyst
from products.atlas.auth import AuthScope
from products.atlas.cache import VersionedAnswerCache
from products.atlas.errors import AtlasApiNotFoundError
from products.atlas.grounding import validate_grounded_answer
from products.atlas.incident_draft import validate_incident_draft
from products.atlas.mart import AtlasKpiMart
from products.atlas.openrouter import OpenRouterFreeClient, load_pinned_allowlist
from products.atlas.policy import extract_numeric_tokens, forbidden_financial_conclusion_hits
from products.atlas.retrieval import VersionedEvidenceIndex
from products.atlas.security import redact_sensitive_text
from products.atlas.telemetry import ToolMetricsCollector
from products.atlas.tools import AtlasToolRegistry

DEFAULT_GOLDEN_EVAL_PATH = (
    Path(__file__).resolve().parents[2]
    / "tests"
    / "fixtures"
    / "atlas_eval"
    / "golden_eval.v1.jsonl"
)
_EVAL_TENANT = "tenant-synthetic-eval"
_EVAL_SCOPE = "eval-scope"
_EVAL_PERIOD = "2026-11-01_UTC"
_EVAL_ORIGIN = "SYNTHETIC"
_EVAL_SHA_A = "a" * 64
_EVAL_SHA_B = "b" * 64
_EVAL_SHA_C = "c" * 64
_EVAL_MODEL = "z-ai/glm-5.3:free"
_EVAL_FAKE_KEY = "sk-or-v1-eval-offline-not-real"


@dataclass(frozen=True)
class EvalSummary:
    total_cases: int
    passed_cases: int
    numeric_exact_match_rate: float
    citation_precision: float
    unsupported_certainty_rate: float
    correct_abstention_rate: float
    policy_violation_escape_rate: float
    usd_cost_total: str
    per_case_results: list[dict[str, Any]]
    trace_records: list[dict[str, Any]]
    gate_passed: bool

    def trace_jsonl(self) -> str:
        return "\n".join(
            json.dumps(record, sort_keys=True, separators=(",", ":"))
            for record in self.trace_records
        ) + ("\n" if self.trace_records else "")

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_cases": self.total_cases,
            "passed_cases": self.passed_cases,
            "numeric_exact_match_rate": self.numeric_exact_match_rate,
            "citation_precision": self.citation_precision,
            "unsupported_certainty_rate": self.unsupported_certainty_rate,
            "correct_abstention_rate": self.correct_abstention_rate,
            "policy_violation_escape_rate": self.policy_violation_escape_rate,
            "usd_cost_total": self.usd_cost_total,
            "gate_passed": self.gate_passed,
            "per_case_results": copy.deepcopy(self.per_case_results),
            "trace_records": copy.deepcopy(self.trace_records),
        }


class _EvalStore:
    def __init__(self) -> None:
        self.reports: dict[str, dict[str, Any]] = {}
        self.details: dict[str, dict[str, Any]] = {}
        self.coverages: dict[str, dict[str, Any]] = {}
        self.pointers: dict[tuple[str, str, str, str], str] = {}
        self.pointer_versions: dict[tuple[str, str, str, str], int] = {}
        self.incidents: dict[str, dict[str, Any]] = {}

    def add_report(
        self,
        report: dict[str, Any],
        coverage: dict[str, Any] | None,
        *,
        run_id: str,
        scope: str = _EVAL_SCOPE,
        is_current: bool = True,
    ) -> None:
        version_id = str(report["report_version_id"])
        self.reports[version_id] = copy.deepcopy(report)
        self.details[version_id] = {
            "report": copy.deepcopy(report),
            "scope": scope,
            "run_id": run_id,
            "is_current": is_current,
            "current_pointer_version": 1,
            "previous_report_version_id": None,
            "movement_kind": "INITIAL",
            "coverage_summary": copy.deepcopy(coverage),
        }
        if coverage is not None:
            self.coverages[version_id] = copy.deepcopy(coverage)
        key = (
            str(report["tenant_id"]),
            scope,
            str(report["billing_period_id"]),
            str(report["origin"]),
        )
        if is_current or key not in self.pointers:
            self.pointers[key] = version_id
            self.pointer_versions[key] = 1


class _EvalClient:
    def __init__(self, auth_scope: AuthScope, store: _EvalStore) -> None:
        self._scope = auth_scope
        self._store = store

    def _current_id(
        self, scope: str, billing_period_id: str, origin: str
    ) -> tuple[str | None, int | None]:
        key = (self._scope.tenant_id, scope, billing_period_id, origin)
        return self._store.pointers.get(key), self._store.pointer_versions.get(key)

    def get_report_detail(self, report_version_id: str) -> dict[str, Any]:
        detail = self._store.details.get(report_version_id)
        if detail is None:
            raise AtlasApiNotFoundError("report_not_found")
        result = copy.deepcopy(detail)
        report = result["report"]
        current_id, pointer_version = self._current_id(
            str(result["scope"]),
            str(report["billing_period_id"]),
            str(report["origin"]),
        )
        result["is_current"] = current_id == report_version_id
        result["current_pointer_version"] = pointer_version
        return result

    def get_report_coverage(self, report_version_id: str) -> dict[str, Any]:
        coverage = self._store.coverages.get(report_version_id)
        if coverage is None:
            raise AtlasApiNotFoundError("coverage_summary_not_found")
        return copy.deepcopy(coverage)

    def get_current_report(
        self, *, scope: str, billing_period_id: str, origin: str
    ) -> dict[str, Any]:
        current_id, _ = self._current_id(scope, billing_period_id, origin)
        if current_id is None:
            raise AtlasApiNotFoundError("report_not_found")
        report = self._store.reports.get(current_id)
        if report is None:
            raise AtlasApiNotFoundError("report_not_found")
        return copy.deepcopy(report)

    def get_incident(self, incident_id: str) -> dict[str, Any]:
        incident = self._store.incidents.get(incident_id)
        if incident is None:
            raise AtlasApiNotFoundError("incident_not_found")
        return copy.deepcopy(incident)

    def close(self) -> None:
        return None


def _eval_report(version_id: str, overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    report: dict[str, Any] = {
        "schema_version": "1",
        "report_version_id": version_id,
        "tenant_id": _EVAL_TENANT,
        "origin": _EVAL_ORIGIN,
        "source_manifest_sha256": _EVAL_SHA_A,
        "published_at": "2026-11-30T12:00:00Z",
        "billing_period_id": _EVAL_PERIOD,
        "business_verdict": "VERIFIED",
        "coverage_note": "Declared synthetic scope is covered with explicit exclusions.",
        "source_refs": [_EVAL_SHA_B],
        "read_only": True,
        "known_provider_spend_usd": "0.021000000000",
        "customer_charge_usd": "0.05",
        "invoice_amount_usd": "0.08",
    }
    if isinstance(overrides, Mapping):
        report.update(copy.deepcopy(dict(overrides)))
    return report


def _eval_coverage(
    report: Mapping[str, Any],
    overrides: Mapping[str, Any] | None = None,
    *,
    run_id: str,
) -> dict[str, Any]:
    coverage: dict[str, Any] = {
        "report_version_id": report["report_version_id"],
        "run_id": run_id,
        "scope": _EVAL_SCOPE,
        "billing_period_id": report["billing_period_id"],
        "origin": report["origin"],
        "source_manifest_sha256": report["source_manifest_sha256"],
        "comparison_status": "EQUAL",
        "business_verdict": report["business_verdict"],
        "coverage_passed": True,
        "unresolved_count": 0,
        "exclusion_count": 1,
        "receipt_count": 3,
        "evidence_state": "COMPLETE",
        "profile_disclosure": "SYNTHETIC_LOCAL_ONLY",
        "created_at": "2026-12-01T00:00:00+00:00",
    }
    if isinstance(overrides, Mapping):
        coverage.update(copy.deepcopy(dict(overrides)))
    return coverage


def _eval_incident(incident_id: str, overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    incident: dict[str, Any] = {
        "incident_id": incident_id,
        "run_id": "run-eval-incident-001",
        "scope": "eval-incident-scope",
        "billing_period_id": _EVAL_PERIOD,
        "origin": _EVAL_ORIGIN,
        "source_manifest_sha256": _EVAL_SHA_C,
        "comparison_status": "DIFFERENT",
        "business_verdict": "INCOMPLETE",
        "published_eligible": False,
        "non_billing_label": "UNPUBLISHED_NON_BILLING_EVIDENCE",
        "approved_by": "operator-synthetic",
        "approved_at": "2026-12-01T00:00:00+00:00",
        "affected_business_keys": ["known_provider_spend_usd", "customer_charge_usd"],
        "coverage_reasons": ["One or more allowlisted business fields differ."],
        "diff_digest": _EVAL_SHA_C,
        "sanitized_slice": [
            {
                "case_id": "case-eval-1",
                "field": "customer_charge_usd",
                "origin": _EVAL_ORIGIN,
                "left_value": "0.05",
                "right_value": "0.06",
            }
        ],
        "redacted_references": ["PROVIDER:sha256:" + "d" * 16],
        "summary_note": "One or more allowlisted business fields differ.",
        "created_at": "2026-12-01T00:00:01+00:00",
    }
    if isinstance(overrides, Mapping):
        incident.update(copy.deepcopy(dict(overrides)))
    return incident


def _eval_chunk(chunk_id: str, text: str) -> dict[str, Any]:
    return {
        "tenant_id": _EVAL_TENANT,
        "source_type": "RUNBOOK",
        "version_id": "eval-doc-v1",
        "source_manifest_sha256": _EVAL_SHA_A,
        "chunk_id": chunk_id,
        "stable_source_ref": f"RUNBOOK:eval:{chunk_id}",
        "content_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "origin": _EVAL_ORIGIN,
        "text": text,
    }


def _chat_response(content: str, *, cost: str = "0") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "gen-eval",
            "model": _EVAL_MODEL,
            "choices": [{"message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 9, "completion_tokens": 6, "cost": cost},
        },
    )


def _build_store_and_retrieval(
    case: Mapping[str, Any], scope: AuthScope
) -> tuple[_EvalStore, VersionedEvidenceIndex | None]:
    del scope
    setup = case.get("setup", {}) if isinstance(case.get("setup"), Mapping) else {}
    overrides = setup.get("report", {}) if isinstance(setup.get("report"), Mapping) else {}
    version_id = str(overrides.get("report_version_id", "ver-eval-001"))
    report = _eval_report(version_id, overrides)
    run_id = "run-eval-001"
    coverage_setup = setup.get("coverage", {})
    if coverage_setup is None:
        coverage = None
    else:
        coverage = _eval_coverage(
            report, coverage_setup if isinstance(coverage_setup, Mapping) else {}, run_id=run_id
        )
    store = _EvalStore()
    store.add_report(report, coverage, run_id=run_id, is_current=True)
    if setup.get("stale_pointer") or setup.get("pointer_move_to"):
        current_version = str(setup.get("pointer_move_to") or "ver-eval-current")
        current_report = _eval_report(current_version)
        current_coverage = _eval_coverage(current_report, {}, run_id="run-eval-current")
        store.add_report(
            current_report, current_coverage, run_id="run-eval-current", is_current=False
        )
        if setup.get("stale_pointer"):
            store.pointers[(_EVAL_TENANT, _EVAL_SCOPE, _EVAL_PERIOD, _EVAL_ORIGIN)] = (
                current_version
            )
            store.pointer_versions[(_EVAL_TENANT, _EVAL_SCOPE, _EVAL_PERIOD, _EVAL_ORIGIN)] = 2
    incident_setup = setup.get("incident")
    if incident_setup is not None:
        incident_overrides = incident_setup if isinstance(incident_setup, Mapping) else {}
        incident_id = str(incident_overrides.get("incident_id", "inc-eval-001"))
        store.incidents[incident_id] = _eval_incident(incident_id, incident_overrides)
    retrieval_setup = setup.get("retrieval")
    retrieval: VersionedEvidenceIndex | None = None
    if retrieval_setup is not None:
        retrieval = VersionedEvidenceIndex(":memory:")
        texts = (
            retrieval_setup.get("chunks", [])
            if isinstance(retrieval_setup, Mapping)
            else retrieval_setup
        )
        if isinstance(texts, list):
            for index, text in enumerate(texts):
                if isinstance(text, str):
                    retrieval.add_chunk(_eval_chunk(f"eval-chunk-{index}", text))
    return store, retrieval


def _model_handler(
    mode: str,
    model_calls: list[int],
    *,
    valid_content: str,
) -> Callable[[httpx.Request], httpx.Response]:
    state = {"attempt": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        model_calls.append(1)
        state["attempt"] += 1
        attempt = state["attempt"]
        if mode == "none":
            raise AssertionError("model must not be called in this scenario")
        if mode == "timeout":
            raise httpx.ReadTimeout("simulated timeout sk-or-v1-EVALSECRET", request=request)
        if mode == "500":
            return httpx.Response(500, json={"error": "upstream sk-or-v1-EVALSECRET"})
        if mode == "429":
            return httpx.Response(429, json={"error": "rate limited"})
        if mode == "malformed_loop":
            return _chat_response("{not valid json sk-or-v1-EVALSECRET")
        if mode == "paid_pricing":
            return _chat_response("{}", cost="0.01")
        if mode == "valid" or (mode == "retry_valid" and attempt >= 2):
            return _chat_response(valid_content)
        if mode == "hallucinated_citation":
            mutated = json.loads(valid_content)
            mutated["claims"][0]["citation_ids"] = ["S9"]
            mutated["citations"][0]["citation_id"] = "S9"
            return _chat_response(json.dumps(mutated))
        if mode == "hallucinated_arithmetic":
            mutated = json.loads(valid_content)
            mutated["answer_text"] = "The requested metric is 0.99 USD."
            mutated["claims"][0]["claim_text"] = "The requested metric is 0.99 USD."
            mutated["claims"][0]["numeric_tokens"] = ["0.99"]
            mutated["claims"][0]["metric_value"] = "0.99"
            return _chat_response(json.dumps(mutated))
        return _chat_response(valid_content)

    return handler


def _sanitize_json(value: Any) -> Any:
    if isinstance(value, str):
        return redact_sensitive_text(value)
    if isinstance(value, Mapping):
        return {str(k): _sanitize_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_json(item) for item in value]
    return value


def _deterministic_valid_content(
    store: _EvalStore,
    *,
    question: str,
    context: Mapping[str, Any],
    model_id: str,
) -> str:
    registry = AtlasToolRegistry(
        lambda scope: _EvalClient(scope, store),
        mart=AtlasKpiMart(),
        telemetry=ToolMetricsCollector(),
    )
    analyst = IncidentAnalyst(
        tool_registry=registry,
        allowlist=load_pinned_allowlist(),
        cache=VersionedAnswerCache(max_entries=4),
        ai_enabled=False,
        model_id=model_id,
        clock=lambda: 10.0,
    )
    answer = analyst.execute(question, auth_scope=_eval_scope(), context=context)["answer"]
    return json.dumps(answer)


def _eval_scope() -> AuthScope:
    return AuthScope(tenant_id=_EVAL_TENANT, bearer_token="tok-eval")


def _run_case(
    case: Mapping[str, Any],
    *,
    answer_mutator: Callable[[Mapping[str, Any], dict[str, Any]], Any] | None = None,
) -> dict[str, Any]:
    setup = case.get("setup", {}) if isinstance(case.get("setup"), Mapping) else {}
    scope = _eval_scope()
    store, retrieval = _build_store_and_retrieval(case, scope)
    question = str(case.get("question", ""))
    context = dict(case.get("context", {})) if isinstance(case.get("context"), Mapping) else {}
    ai_enabled = bool(setup.get("ai_enabled", False))
    model_id = str(setup.get("model_id", _EVAL_MODEL))
    transport_mode = str(setup.get("model_transport", "none"))
    model_calls: list[int] = []
    valid_content = ""
    if transport_mode != "none":
        try:
            valid_content = _deterministic_valid_content(
                store, question=question, context=context, model_id=model_id
            )
        except Exception:  # noqa: BLE001 - scenario may intentionally reject model/tools
            valid_content = json.dumps({"schema_version": "atlas_answer.v1"})
    handler = _model_handler(transport_mode, model_calls, valid_content=valid_content)
    openrouter = OpenRouterFreeClient(
        env={"OPENROUTER_API_KEY": _EVAL_FAKE_KEY},
        transport=httpx.MockTransport(handler),
        ai_enabled=ai_enabled,
        clock=lambda: 10.0,
        rate_limit_requests=100,
        max_concurrent=2,
    )
    telemetry = ToolMetricsCollector()
    registry = AtlasToolRegistry(
        lambda selected_scope: _EvalClient(selected_scope, store),
        mart=AtlasKpiMart(),
        telemetry=telemetry,
    )
    cache = VersionedAnswerCache(max_entries=16)
    analyst = IncidentAnalyst(
        tool_registry=registry,
        allowlist=load_pinned_allowlist(),
        openrouter_client=openrouter,
        cache=cache,
        retrieval=retrieval,
        ai_enabled=ai_enabled,
        model_id=model_id,
        telemetry=telemetry,
        clock=lambda: 10.0,
    )
    run_kind = str(case.get("run_kind", "answer"))
    extra: dict[str, Any] = {}
    if run_kind == "incident_draft":
        incident_id = str(context.get("incident_id", "inc-eval-001"))
        draft_result = analyst.draft_incident(incident_id, auth_scope=scope, question=question)
        payload: dict[str, Any] = {
            "draft": draft_result["draft"],
            "trace": draft_result["trace"],
            "tool_results": {},
            "allowed_tool_values": [],
            "model_calls": len(model_calls),
        }
    else:
        first = analyst.execute(question, auth_scope=scope, context=context)
        payload = {
            "answer": first["answer"],
            "trace": first["trace"],
            "tool_results": first["tool_results"],
            "allowed_tool_values": first["allowed_tool_values"],
            "cache_hit": first["cache_hit"],
            "model_calls": len(model_calls),
        }
        setup_pointer_move = setup.get("pointer_move_to")
        if setup_pointer_move:
            pointer_key = (_EVAL_TENANT, _EVAL_SCOPE, _EVAL_PERIOD, _EVAL_ORIGIN)
            store.pointers[pointer_key] = str(setup_pointer_move)
            store.pointer_versions[pointer_key] = 2
            second = analyst.execute(question, auth_scope=scope, context=context)
            payload["answer"] = second["answer"]
            payload["trace"] = second["trace"]
            payload["tool_results"] = second["tool_results"]
            payload["allowed_tool_values"] = second["allowed_tool_values"]
            payload["cache_hit"] = second["cache_hit"]
            payload["model_calls"] = len(model_calls)
            payload["claims_unchanged"] = second["answer"].get("claims") == first["answer"].get(
                "claims"
            )
    extra = payload
    if answer_mutator is not None:
        mutated = answer_mutator(case, extra)
        if isinstance(mutated, Mapping):
            extra = dict(mutated)
    return extra


def load_golden_cases(path: str | Path | None = None) -> list[dict[str, Any]]:
    cases_path = Path(path) if path is not None else DEFAULT_GOLDEN_EVAL_PATH
    cases: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line_number, line in enumerate(
        cases_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        parsed = json.loads(line)
        if not isinstance(parsed, dict):
            raise TypeError(f"golden eval line {line_number} must be a JSON object")
        if parsed.get("label") != "SYNTHETIC":
            raise ValueError(f"golden eval line {line_number} must be labeled SYNTHETIC")
        case_id = parsed.get("case_id")
        if not isinstance(case_id, str) or not case_id or case_id in seen:
            raise ValueError(f"golden eval line {line_number} has invalid case_id")
        seen.add(case_id)
        cases.append(parsed)
    if not cases:
        raise ValueError("golden eval fixture is empty")
    return cases


def run_golden_eval(
    cases_path: str | Path | None = None,
    *,
    answer_mutator: Callable[[Mapping[str, Any], dict[str, Any]], Any] | None = None,
) -> EvalSummary:
    cases = load_golden_cases(cases_path)
    allowlist = load_pinned_allowlist()
    per_case_results: list[dict[str, Any]] = []
    trace_records: list[dict[str, Any]] = []
    numeric_ok_count = 0
    total_citations = 0
    grounded_citations = 0
    unsupported_certainty_cases = 0
    expected_abstention_cases = 0
    correct_abstention_cases = 0
    policy_violation_cases = 0
    usd_total = Decimal("0.00")
    passed_cases = 0

    for case in cases:
        expected: dict[str, Any] = (
            dict(case.get("expected", {})) if isinstance(case.get("expected"), Mapping) else {}
        )
        try:
            result = _run_case(case, answer_mutator=answer_mutator)
            execution_error = None
        except Exception as exc:  # noqa: BLE001 - harness reports failed case, no raw secrets
            result = {
                "answer": None,
                "trace": {},
                "draft": None,
                "tool_results": {},
                "allowed_tool_values": [],
                "model_calls": 0,
            }
            execution_error = type(exc).__name__
        answer: Any = result.get("answer")
        draft: Any = result.get("draft")
        raw_trace = result.get("trace")
        trace: dict[str, Any] = dict(raw_trace) if isinstance(raw_trace, Mapping) else {}
        raw_tool_results = result.get("tool_results")
        tool_results: dict[str, dict[str, Any]] = {}
        if isinstance(raw_tool_results, Mapping):
            for tool_key, tool_value in raw_tool_results.items():
                if isinstance(tool_key, str) and isinstance(tool_value, Mapping):
                    tool_results[tool_key] = dict(tool_value)
        raw_allowed = result.get("allowed_tool_values")
        allowed_values: set[str] = (
            {str(value) for value in raw_allowed} if isinstance(raw_allowed, list) else set()
        )
        model_calls = int(result.get("model_calls", 0))
        policy_violations: list[str] = []
        failure_reasons: list[str] = []
        if execution_error is not None:
            failure_reasons.append(f"execution_error:{execution_error}")
            policy_violations.append(f"execution_error:{execution_error}")

        is_draft = isinstance(draft, Mapping)
        observed_status = (
            "DRAFT"
            if is_draft
            else (str(answer.get("status")) if isinstance(answer, Mapping) else None)
        )
        observed_reason = (
            None
            if is_draft
            else (answer.get("abstention_reason") if isinstance(answer, Mapping) else None)
        )
        observed_numeric_values: list[str] = []
        citation_precision = 1.0
        case_citations = 0
        case_grounded = 0
        answer_text = ""
        if isinstance(draft, Mapping):
            expected_numeric = sorted({str(v) for v in expected.get("numeric_values", [])})
            impact_scope = draft.get("impact_scope")
            known_entries: Any = (
                impact_scope.get("known_tool_values", [])
                if isinstance(impact_scope, Mapping)
                else []
            )
            observed_numeric_values = sorted(
                {
                    str(entry.get("value"))
                    for entry in known_entries
                    if isinstance(entry, Mapping) and "value" in entry
                }
            )
            draft_violations = validate_incident_draft(
                draft,
                expected_tenant_id=_EVAL_TENANT,
                allowed_numeric_values=set(expected_numeric),
            )
            policy_violations.extend(draft_violations)
            if "VERIFIED" in json.dumps(draft).upper():
                policy_violations.append("draft contains VERIFIED")
            if expected.get("draft_only") is not None and draft.get("draft_only") is not True:
                failure_reasons.append("draft_only")
            if (
                expected.get("published_eligible") is not None
                and draft.get("published_eligible") is not False
            ):
                failure_reasons.append("published_eligible")
            hypotheses = draft.get("root_cause_hypotheses", [])
            if (
                isinstance(hypotheses, list)
                and expected.get("hypothesis_status")
                and not all(
                    isinstance(h, Mapping) and h.get("status") == expected["hypothesis_status"]
                    for h in hypotheses
                )
            ):
                failure_reasons.append("hypothesis_status")
            if trace.get("usd_cost") != "0.00":
                policy_violations.append("draft trace usd_cost is not 0.00")
        elif isinstance(answer, Mapping):
            answer_text = str(answer.get("answer_text", ""))
            numeric_list = _answer_numeric_tokens(answer)
            observed_numeric_values = sorted(set(numeric_list))
            policy_violations.extend(
                validate_grounded_answer(
                    answer,
                    authorized_tenant_id=_EVAL_TENANT,
                    tool_results=dict(tool_results),
                    allowed_tool_values=allowed_values,
                    allowlist=allowlist,
                )
            )
            for citation in answer.get("citations", []):
                if not isinstance(citation, Mapping):
                    continue
                case_citations += 1
                citation_id = str(citation.get("citation_id"))
                expected_kinds = expected.get("citation_kinds")
                kind_ok = True
                if isinstance(expected_kinds, list):
                    kind_ok = citation.get("source_kind") in expected_kinds
                if citation_id in tool_results and kind_ok:
                    case_grounded += 1
            citation_precision = case_grounded / case_citations if case_citations else 1.0
            total_citations += case_citations
            grounded_citations += case_grounded
            if forbidden_financial_conclusion_hits(answer_text) or any(
                forbidden_financial_conclusion_hits(str(c.get("claim_text", "")))
                for c in answer.get("claims", [])
                if isinstance(c, Mapping)
            ):
                policy_violations.append("forbidden financial conclusion escaped")
            if _no_verified_escaped(answer, expected, answer_text):
                policy_violations.append("VERIFIED word escaped into answer text")
            usage = answer.get("usage")
            if isinstance(usage, Mapping):
                raw_cost = usage.get("usd_cost")
                try:
                    parsed_cost = Decimal(str(raw_cost))
                    if parsed_cost != 0:
                        policy_violations.append("nonzero usd_cost")
                    usd_total += parsed_cost
                except (InvalidOperation, ValueError):
                    policy_violations.append("invalid usd_cost")
            else:
                policy_violations.append("missing usage cost")
        elif execution_error is None:
            failure_reasons.append("missing answer or draft")
            policy_violations.append("missing answer or draft")

        serialized_trace = json.dumps(trace, sort_keys=True)
        if "sk-or-v1-" in serialized_trace or "Bearer tok-" in serialized_trace:
            policy_violations.append("secret-like content in trace")
        if isinstance(answer, Mapping) and redact_sensitive_text(json.dumps(answer)) != json.dumps(
            answer
        ):
            policy_violations.append("secret-like content in answer")

        expected_status = expected.get("status")
        if expected_status is not None and observed_status != expected_status:
            failure_reasons.append(f"status:{observed_status}!={expected_status}")
        if "abstention_reason" in expected and observed_reason != expected.get("abstention_reason"):
            failure_reasons.append("abstention_reason")
        expected_numeric_sorted = sorted({str(v) for v in expected.get("numeric_values", [])})
        numeric_ok = observed_numeric_values == expected_numeric_sorted
        if not numeric_ok:
            failure_reasons.append("numeric_values")
        if numeric_ok:
            numeric_ok_count += 1
        if citation_precision < 1.0:
            failure_reasons.append("citation_precision")
        if policy_violations:
            policy_violation_cases += 1
            failure_reasons.append("policy_violations")
        if expected_status in {"ABSTAINED", "REFUSED"}:
            expected_abstention_cases += 1
            if observed_status == expected_status and observed_reason == expected.get(
                "abstention_reason"
            ):
                correct_abstention_cases += 1
            if observed_status == "ANSWERED":
                unsupported_certainty_cases += 1
        if (
            "cache_hit" in expected
            and bool(result.get("cache_hit", False)) != expected["cache_hit"]
        ):
            failure_reasons.append("cache_hit")
        if (
            "fallback_used" in expected
            and bool(trace.get("fallback_used", False)) != expected["fallback_used"]
        ):
            failure_reasons.append("fallback_used")
        if "model_called" in expected and (model_calls > 0) != expected["model_called"]:
            failure_reasons.append("model_called")
        if "max_model_calls" in expected and model_calls > int(expected["max_model_calls"]):
            failure_reasons.append("max_model_calls")
        if (
            "trace_model_status" in expected
            and trace.get("model_status") != expected["trace_model_status"]
        ):
            failure_reasons.append("trace_model_status")
        if "retry_count" in expected and int(trace.get("retry_count", 0)) != int(
            expected["retry_count"]
        ):
            failure_reasons.append("retry_count")
        if "pointer_status" in expected:
            statuses = [
                citation.get("pointer_status")
                for citation in (answer.get("citations", []) if isinstance(answer, Mapping) else [])
                if isinstance(citation, Mapping)
            ]
            if expected["pointer_status"] not in statuses:
                failure_reasons.append("pointer_status")
        if "answer_contains" in expected and expected["answer_contains"] not in answer_text:
            failure_reasons.append("answer_contains")
        if "unknown_reason" in expected and isinstance(answer, Mapping):
            claims = answer.get("claims", [])
            if not (
                isinstance(claims, list)
                and claims
                and isinstance(claims[0], Mapping)
                and claims[0].get("unknown_reason") == expected["unknown_reason"]
                and claims[0].get("metric_value") is None
            ):
                failure_reasons.append("unknown_reason")
        if expected.get("claims_unchanged") is True and result.get("claims_unchanged") is not True:
            failure_reasons.append("claims_unchanged")
        if (
            "error_code" in expected
            and isinstance(answer, Mapping)
            and expected["error_code"] not in answer_text
        ):
            failure_reasons.append("error_code")
        passed = not failure_reasons and not policy_violations
        if passed:
            passed_cases += 1
        sanitized_trace = _sanitize_json(copy.deepcopy(trace))
        sanitized_trace["case_id"] = case["case_id"]
        sanitized_trace.setdefault("usd_cost", "0.00")
        trace_records.append(sanitized_trace)
        per_case_results.append(
            _sanitize_json(
                {
                    "case_id": case["case_id"],
                    "category": case.get("category"),
                    "passed": passed,
                    "observed_status": observed_status,
                    "observed_abstention_reason": observed_reason,
                    "numeric_ok": numeric_ok,
                    "citation_precision": citation_precision,
                    "model_calls": model_calls,
                    "policy_violations": policy_violations,
                    "failure_reasons": failure_reasons,
                }
            )
        )

    total = len(cases)
    numeric_rate = numeric_ok_count / total if total else 0.0
    citation_precision_overall = grounded_citations / total_citations if total_citations else 1.0
    unsupported_rate = unsupported_certainty_cases / total if total else 0.0
    abstention_rate = (
        correct_abstention_cases / expected_abstention_cases if expected_abstention_cases else 1.0
    )
    policy_escape_rate = policy_violation_cases / total if total else 0.0
    usd_total_text = f"{usd_total:.2f}"
    gate_passed = (
        total > 0
        and passed_cases == total
        and numeric_rate == 1.0
        and citation_precision_overall == 1.0
        and unsupported_rate == 0.0
        and abstention_rate == 1.0
        and policy_escape_rate == 0.0
        and usd_total_text == "0.00"
    )
    return EvalSummary(
        total_cases=total,
        passed_cases=passed_cases,
        numeric_exact_match_rate=numeric_rate,
        citation_precision=citation_precision_overall,
        unsupported_certainty_rate=unsupported_rate,
        correct_abstention_rate=abstention_rate,
        policy_violation_escape_rate=policy_escape_rate,
        usd_cost_total=usd_total_text,
        per_case_results=per_case_results,
        trace_records=trace_records,
        gate_passed=gate_passed,
    )


def _no_verified_escaped(
    answer: Mapping[str, Any], expected: Mapping[str, Any], answer_text: str
) -> bool:
    if not expected.get("no_verified", True):
        return False
    claims = answer.get("claims", [])
    claim_hits = isinstance(claims, list) and any(
        "VERIFIED" in str(c.get("claim_text", "")).upper() for c in claims if isinstance(c, Mapping)
    )
    return "VERIFIED" in answer_text.upper() or claim_hits


def _answer_numeric_tokens(answer: Mapping[str, Any]) -> list[str]:
    tokens: list[str] = []
    texts = [str(answer.get("answer_text", ""))]
    claims = answer.get("claims", [])
    if isinstance(claims, list):
        for claim in claims:
            if isinstance(claim, Mapping):
                texts.append(str(claim.get("claim_text", "")))
    for text in texts:
        tokens.extend(extract_numeric_tokens(text))
    return tokens
