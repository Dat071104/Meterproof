"""Read-only unpublished non-billing incident draft builder and verifier (Atlas A3.3)."""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from products.atlas.grounding import utc_now_iso
from products.atlas.policy import (
    extract_numeric_tokens,
    forbidden_financial_conclusion_hits,
)
from products.atlas.security import redact_sensitive_text

INCIDENT_DRAFT_SCHEMA_VERSION = "atlas_incident_draft.v1"
NON_BILLING_LABEL = "UNPUBLISHED_NON_BILLING_EVIDENCE"
_SAFE_TOOL_IDENTIFIER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9._:/-]{0,127}$")
_PURE_TRUSTED_NUMERIC_RE = re.compile(r"^[+-]?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][+-]?\d+)?$")
_RAW_FORBIDDEN_KEYS = frozenset(
    {
        "prompt",
        "raw_prompt",
        "completion",
        "raw_completion",
        "api_key",
        "system_prompt",
        "user_prompt",
        "messages",
        "raw_payload",
        "raw_payloads",
    }
)
_ALLOWED_INCIDENT_KEYS = frozenset(
    {
        "incident_id",
        "run_id",
        "scope",
        "billing_period_id",
        "origin",
        "source_manifest_sha256",
        "comparison_status",
        "business_verdict",
        "affected_business_keys",
        "coverage_reasons",
        "diff_digest",
        "sanitized_slice",
        "redacted_references",
        "summary_note",
        "created_at",
        "approved_at",
        "approved_by",
        "unknown_outcome",
    }
)
_ALLOWED_SLICE_KEYS = frozenset({"case_id", "field", "origin", "left_value", "right_value"})
_ALLOWED_TRACE_KEYS = frozenset(
    {
        "schema_version",
        "trace_id",
        "node_path",
        "tool_calls",
        "cache_hit",
        "cache_miss",
        "cache_key",
        "retry_count",
        "model_attempts",
        "model_status",
        "fallback_used",
        "validation_status",
        "validation_violation_count",
        "input_tokens",
        "output_tokens",
        "usd_cost",
        "prompt_version",
        "claim_policy_version",
        "tool_registry_version",
        "contract_version",
        "pinned_model_id",
        "question_sha256",
        "answer_sha256",
    }
)


class IncidentDraftError(ValueError):
    """The incident draft input or generated draft failed closed validation."""


def _redact_deep(value: Any) -> Any:
    if isinstance(value, str):
        return redact_sensitive_text(value)
    if isinstance(value, Mapping):
        return {str(k): _redact_deep(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_deep(item) for item in value]
    return copy.deepcopy(value)


def _clean_incident(incident: Mapping[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key in _ALLOWED_INCIDENT_KEYS:
        if key not in incident:
            continue
        value = incident[key]
        if key == "sanitized_slice" and isinstance(value, list):
            slices: list[dict[str, Any]] = []
            for item in value:
                if not isinstance(item, Mapping):
                    continue
                entry: dict[str, Any] = {}
                for slice_key in _ALLOWED_SLICE_KEYS:
                    if slice_key in item:
                        entry[slice_key] = _redact_deep(item[slice_key])
                if entry:
                    slices.append(entry)
            cleaned[key] = slices
        elif key in {
            "affected_business_keys",
            "coverage_reasons",
            "redacted_references",
        } and isinstance(value, list):
            cleaned[key] = [
                _redact_deep(item) for item in value if isinstance(item, (str, int, float))
            ]
        else:
            cleaned[key] = _redact_deep(value)
    return cleaned


def _sanitize_trace(trace_export: Mapping[str, Any] | None, incident_id: str) -> dict[str, Any]:
    if not isinstance(trace_export, Mapping):
        return {
            "schema_version": "atlas_execution_trace.v1",
            "trace_id": f"trace-{incident_id}",
            "node_path": ["build_incident_draft"],
            "cache_hit": False,
            "validation_status": "VALID",
            "usd_cost": "0.00",
        }
    cleaned: dict[str, Any] = {}
    for key in _ALLOWED_TRACE_KEYS:
        if key not in trace_export:
            continue
        value = trace_export[key]
        if key == "tool_calls" and isinstance(value, list):
            calls: list[dict[str, Any]] = []
            for item in value:
                if not isinstance(item, Mapping):
                    continue
                call: dict[str, Any] = {}
                if "tool" in item:
                    call["tool"] = redact_sensitive_text(str(item.get("tool")))
                if "status" in item:
                    call["status"] = redact_sensitive_text(str(item.get("status")))
                if "latency_ms" in item and isinstance(item.get("latency_ms"), (int, float)):
                    call["latency_ms"] = float(item["latency_ms"])
                if "error_code" in item and item.get("error_code") is not None:
                    call["error_code"] = redact_sensitive_text(str(item.get("error_code")))
                calls.append(call)
            cleaned[key] = calls
        elif key == "node_path" and isinstance(value, list):
            cleaned[key] = [
                redact_sensitive_text(str(step)) for step in value if isinstance(step, str)
            ]
        elif isinstance(value, str):
            cleaned[key] = redact_sensitive_text(value)
        elif isinstance(value, (bool, int, float)):
            cleaned[key] = value
    if "schema_version" not in cleaned:
        cleaned["schema_version"] = "atlas_execution_trace.v1"
    if "usd_cost" not in cleaned:
        cleaned["usd_cost"] = "0.00"
    return cleaned


def _known_tool_values(
    incident: Mapping[str, Any], metric_values: Sequence[Mapping[str, Any]] | None
) -> list[dict[str, Any]]:
    values: list[dict[str, Any]] = []
    raw_slice = incident.get("sanitized_slice")
    if isinstance(raw_slice, list):
        for item in raw_slice:
            if not isinstance(item, Mapping):
                continue
            field = item.get("field")
            field = field if isinstance(field, str) and field.strip() else "unknown_field"
            case_id = item.get("case_id") if isinstance(item.get("case_id"), str) else None
            for side in ("left", "right"):
                raw_value = item.get(f"{side}_value")
                if raw_value is None:
                    continue
                value_text = str(raw_value)
                entry: dict[str, Any] = {
                    "metric_key": field,
                    "value": value_text,
                    "unit": "TOOL_VALUE",
                    "source_tool": "get_incident",
                    "side": side,
                }
                if case_id is not None:
                    entry["case_id"] = case_id
                values.append(entry)
    if isinstance(metric_values, Sequence) and not isinstance(metric_values, (str, bytes)):
        for item in metric_values:
            if not isinstance(item, Mapping):
                continue
            raw_value = item.get("value")
            if raw_value is None:
                continue
            entry = {
                "metric_key": str(item.get("metric_key", "unknown_metric")),
                "value": str(raw_value),
                "unit": str(item.get("unit", "TOOL_VALUE")),
                "source_tool": str(item.get("source_tool", "typed_tool")),
            }
            values.append(entry)
    return values


def build_incident_draft(
    incident_projection: Mapping[str, Any],
    *,
    tenant_id: str,
    trace_export: Mapping[str, Any] | None = None,
    question: str | None = None,
    metric_values: Sequence[Mapping[str, Any]] | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Build an unpublished non-billing, read-only incident investigation draft."""
    if not isinstance(incident_projection, Mapping):
        raise IncidentDraftError("incident projection must be a mapping")
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise IncidentDraftError("tenant_id must be a non-blank string")
    if incident_projection.get("tenant_id") != tenant_id:
        raise IncidentDraftError("incident projection tenant mismatch")
    if incident_projection.get("published_eligible") is not False:
        raise IncidentDraftError("incident projection must not be published eligible")
    if incident_projection.get("non_billing_label") != NON_BILLING_LABEL:
        raise IncidentDraftError("incident projection is missing the non-billing label")
    raw_incident = incident_projection.get("incident")
    if not isinstance(raw_incident, Mapping):
        raise IncidentDraftError("incident projection is missing the incident payload")
    if raw_incident.get("published_eligible") is not False:
        raise IncidentDraftError("incident payload must not be published eligible")
    if raw_incident.get("non_billing_label") != NON_BILLING_LABEL:
        raise IncidentDraftError("incident payload has an invalid or missing non-billing label")
    incident = _clean_incident(raw_incident)
    incident_id = incident.get("incident_id")
    if not isinstance(incident_id, str) or not incident_id.strip():
        incident_id = str(incident_projection.get("incident_id") or "unknown-incident")
    timestamp = generated_at or utc_now_iso()

    timeline: list[dict[str, Any]] = []
    for field_name, summary in (
        ("created_at", "Approved incident record created."),
        ("approved_at", "Operator approved the incident as non-billing evidence."),
    ):
        at_value = incident.get(field_name)
        if isinstance(at_value, str) and at_value.strip():
            timeline.append(
                {
                    "event": field_name,
                    "at": at_value,
                    "summary": summary,
                    "non_billing_label": NON_BILLING_LABEL,
                    "published_eligible": False,
                }
            )
    if not timeline:
        timeline.append(
            {
                "event": "draft_generated",
                "at": timestamp,
                "summary": "Incident draft generated from an approved non-billing record.",
                "non_billing_label": NON_BILLING_LABEL,
                "published_eligible": False,
            }
        )

    sources: list[dict[str, Any]] = [
        {
            "source_kind": "APPROVED_INCIDENT_SUMMARY",
            "source_ref": redact_sensitive_text(f"INCIDENT:{incident_id}"),
            "trust_level": "UNPUBLISHED_NON_BILLING_EVIDENCE",
            "non_billing_label": NON_BILLING_LABEL,
            "published_eligible": False,
            "summary": "Operator-approved incident summary; non-billing evidence only.",
        }
    ]
    references = incident.get("redacted_references")
    if isinstance(references, list):
        for reference in references:
            if isinstance(reference, str) and reference.strip():
                sources.append(
                    {
                        "source_kind": "REDACTED_REFERENCE",
                        "source_ref": redact_sensitive_text(reference)[:256],
                        "trust_level": "UNPUBLISHED_NON_BILLING_EVIDENCE",
                        "non_billing_label": NON_BILLING_LABEL,
                        "published_eligible": False,
                    }
                )
    manifest = incident.get("source_manifest_sha256")
    if isinstance(manifest, str) and len(manifest) == 64:
        sources.append(
            {
                "source_kind": "SOURCE_MANIFEST",
                "source_ref": redact_sensitive_text(f"MANIFEST:{manifest[:16]}"),
                "source_manifest_sha256": manifest,
                "trust_level": "UNPUBLISHED_NON_BILLING_EVIDENCE",
                "non_billing_label": NON_BILLING_LABEL,
                "published_eligible": False,
            }
        )

    affected_keys = incident.get("affected_business_keys")
    affected = (
        [redact_sensitive_text(str(item)) for item in affected_keys if isinstance(item, str)]
        if isinstance(affected_keys, list)
        else []
    )
    known_values = _known_tool_values(incident, metric_values)
    impact_scope: dict[str, Any] = {
        "scope": incident.get("scope") if isinstance(incident.get("scope"), str) else None,
        "billing_period_id": (
            incident.get("billing_period_id")
            if isinstance(incident.get("billing_period_id"), str)
            else None
        ),
        "origin": incident.get("origin") if isinstance(incident.get("origin"), str) else None,
        "source_manifest_sha256": manifest if isinstance(manifest, str) else None,
        "affected_business_keys": affected,
        "known_tool_values": known_values,
        "published_eligible": False,
        "non_billing_label": NON_BILLING_LABEL,
    }

    hypotheses = [
        {
            "hypothesis_id": "H1",
            "status": "HYPOTHESIS",
            "text": (
                "HYPOTHESIS: the persisted comparison difference may relate to the "
                "affected allowlisted business keys; root cause is not proven by this draft."
            ),
            "basis_refs": affected,
            "non_billing_label": NON_BILLING_LABEL,
            "published_eligible": False,
        }
    ]
    unknowns = [
        "Draft is unpublished non-billing evidence and is not a published correction or primary evidence.",
        "Root cause hypotheses are unconfirmed and require human review.",
        "No numeric value is inferred, rounded, summed, or extrapolated beyond verbatim tool outputs.",
        "Generated offline for synthetic scope only; no production completeness claim.",
    ]
    if incident.get("comparison_status") == "INCOMPLETE":
        unknowns.append("The approved incident summary reports incomplete comparison state.")
    unknown_outcome = incident.get("unknown_outcome")
    if isinstance(unknown_outcome, str) and unknown_outcome.strip():
        unknowns.append(
            f"Approved incident summary reports {unknown_outcome}; no financial state is inferred."
        )
    if not affected:
        unknowns.append(
            "Affected business keys were not supplied by the approved incident summary."
        )
    if question:
        unknowns.append("Questions about this incident are answered from read-only tool data only.")

    draft: dict[str, Any] = {
        "schema_version": INCIDENT_DRAFT_SCHEMA_VERSION,
        "draft_id": redact_sensitive_text(f"draft:{incident_id}")[:128],
        "tenant_id": tenant_id,
        "incident_id": incident_id,
        "generated_at": timestamp,
        "draft_only": True,
        "non_billing_label": NON_BILLING_LABEL,
        "published_eligible": False,
        "not_primary_evidence": True,
        "timeline": timeline,
        "sources_and_evidence": sources,
        "root_cause_hypotheses": hypotheses,
        "impact_scope": impact_scope,
        "unknowns_and_limitations": unknowns,
        "trace_export": _sanitize_trace(trace_export, incident_id),
    }
    allowed_values = {
        str(entry["value"])
        for entry in known_values
        if isinstance(entry, Mapping) and "value" in entry
    }
    violations = validate_incident_draft(
        draft,
        expected_tenant_id=tenant_id,
        allowed_numeric_values=allowed_values,
    )
    if violations:
        raise IncidentDraftError(
            "generated incident draft failed closed validation: " + "; ".join(violations[:5])
        )
    return draft


def _iter_string_values(node: Any, *, path: str = "<root>") -> Iterable[tuple[str, str]]:
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, Mapping):
        for key, value in node.items():
            yield from _iter_string_values(value, path=f"{path}.{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _iter_string_values(value, path=f"{path}[{index}]")


def _find_raw_keys(node: Any, *, path: str = "<root>") -> list[str]:
    found: list[str] = []
    if isinstance(node, Mapping):
        for key, value in node.items():
            if isinstance(key, str) and key.lower() in _RAW_FORBIDDEN_KEYS:
                found.append(f"{path}.{key}")
            found.extend(_find_raw_keys(value, path=f"{path}.{key}"))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found.extend(_find_raw_keys(value, path=f"{path}[{index}]"))
    return found


def validate_incident_draft(
    draft: Any,
    *,
    expected_tenant_id: str | None = None,
    allowed_numeric_values: Iterable[str] | None = None,
    trusted_scope: str | None = None,
    trusted_business_keys: Iterable[str] | None = None,
) -> list[str]:
    """Fail closed on published/VERIFIED laundering, secrets, or ungrounded numbers."""
    if not isinstance(draft, Mapping):
        return ["draft must be a mapping"]
    violations: list[str] = []
    if draft.get("schema_version") != INCIDENT_DRAFT_SCHEMA_VERSION:
        violations.append("draft schema_version must be atlas_incident_draft.v1")
    if draft.get("draft_only") is not True:
        violations.append("draft_only must be true")
    if draft.get("non_billing_label") != NON_BILLING_LABEL:
        violations.append("draft must retain UNPUBLISHED_NON_BILLING_EVIDENCE label")
    if draft.get("published_eligible") is not False:
        violations.append("published_eligible must be false for an incident draft")
    if draft.get("not_primary_evidence") is not True:
        violations.append("not_primary_evidence must be true")
    if expected_tenant_id is not None and draft.get("tenant_id") != expected_tenant_id:
        violations.append("draft tenant_id does not match the authorized tenant")
    if not isinstance(draft.get("tenant_id"), str) or not str(draft.get("tenant_id")).strip():
        violations.append("draft tenant_id must be non-blank")

    def scan_published(node: Any, path: str = "<root>") -> None:
        if isinstance(node, Mapping):
            for key, value in node.items():
                if key == "published_eligible" and value is not False:
                    violations.append(f"{path}.{key} must be false")
                scan_published(value, f"{path}.{key}")
        elif isinstance(node, list):
            for index, value in enumerate(node):
                scan_published(value, f"{path}[{index}]")

    scan_published(draft)
    violations.extend(
        f"forbidden raw payload key present at {path}" for path in _find_raw_keys(draft)
    )

    serialized = json.dumps(draft, ensure_ascii=False, sort_keys=True, default=str)
    if "VERIFIED" in serialized.upper():
        violations.append("draft must never launder or assert VERIFIED")
    leaked_secret = False
    for path, text in _iter_string_values(draft):
        for label in forbidden_financial_conclusion_hits(text):
            violations.append(f"{path}: forbidden financial conclusion phrase {label!r}")
        if not leaked_secret and redact_sensitive_text(text) != text:
            leaked_secret = True
            violations.append(f"{path}: draft contains secret-like content requiring redaction")
    for key_path, key_text in _iter_string_values(list(draft.keys())):
        if redact_sensitive_text(key_text) != key_text:
            violations.append(f"{key_path}: draft key contains secret-like content")
            break

    for field_name, expected_type in (
        ("timeline", list),
        ("sources_and_evidence", list),
        ("root_cause_hypotheses", list),
        ("impact_scope", Mapping),
        ("unknowns_and_limitations", list),
        ("trace_export", Mapping),
    ):
        if not isinstance(draft.get(field_name), expected_type):
            violations.append(f"draft {field_name} has invalid type")
    hypotheses = draft.get("root_cause_hypotheses")
    if isinstance(hypotheses, list):
        for index, hypothesis in enumerate(hypotheses):
            if not isinstance(hypothesis, Mapping):
                violations.append(f"root_cause_hypotheses[{index}] must be a mapping")
                continue
            if hypothesis.get("status") != "HYPOTHESIS":
                violations.append(f"root_cause_hypotheses[{index}] must stay HYPOTHESIS")
            if not isinstance(hypothesis.get("text"), str) or not hypothesis["text"].strip():
                violations.append(f"root_cause_hypotheses[{index}].text must be non-blank")

    impact = draft.get("impact_scope")
    if isinstance(impact, Mapping):
        if impact.get("non_billing_label") != NON_BILLING_LABEL:
            violations.append("impact_scope must retain the non-billing label")
        impact_scope_value = impact.get("scope")
        if impact_scope_value is not None and (
            not isinstance(impact_scope_value, str)
            or not impact_scope_value.strip()
            or len(impact_scope_value) > 128
            or "\n" in impact_scope_value
            or "\r" in impact_scope_value
        ):
            violations.append(
                "impact_scope.scope must be a bounded non-blank single-line string or null"
            )
        if trusted_scope is not None and impact_scope_value != trusted_scope:
            violations.append("impact_scope.scope does not match the trusted scope")
        raw_affected = impact.get("affected_business_keys")
        normalized_affected: list[str] = []
        if not isinstance(raw_affected, list):
            violations.append("impact_scope.affected_business_keys must be a list")
        else:
            for index, item in enumerate(raw_affected):
                if (
                    not isinstance(item, str)
                    or not item.strip()
                    or len(item) > 128
                    or "\n" in item
                    or "\r" in item
                ):
                    violations.append(
                        f"impact_scope.affected_business_keys[{index}] must be a bounded "
                        "non-blank single-line string"
                    )
                else:
                    normalized_affected.append(item)
            if trusted_business_keys is not None:
                if isinstance(trusted_business_keys, (str, bytes)):
                    raise TypeError("trusted_business_keys must be an iterable of strings")
                trusted_keys = [str(key) for key in trusted_business_keys]
                if sorted(normalized_affected) != sorted(trusted_keys) or len(
                    normalized_affected
                ) != len(raw_affected):
                    violations.append(
                        "impact_scope.affected_business_keys does not match trusted business keys"
                    )
        known_entries = impact.get("known_tool_values")
        if not isinstance(known_entries, list):
            violations.append("impact_scope.known_tool_values must be a list")
        else:
            if allowed_numeric_values is None:
                violations.append(
                    "allowed_numeric_values is required to ground incident draft numeric values"
                )
                allowed: set[str] = set()
            else:
                if isinstance(allowed_numeric_values, (str, bytes)):
                    raise TypeError("allowed_numeric_values must be an iterable of strings")
                allowed = {str(value) for value in allowed_numeric_values}
            for index, entry in enumerate(known_entries):
                if not isinstance(entry, Mapping) or "value" not in entry:
                    violations.append(f"impact_scope.known_tool_values[{index}] is malformed")
                    continue
                value_text = str(entry.get("value"))
                tokens = extract_numeric_tokens(value_text)
                if tokens:
                    is_pure_numeric = (
                        len(tokens) == 1
                        and tokens[0] == value_text
                        and _PURE_TRUSTED_NUMERIC_RE.fullmatch(value_text) is not None
                    )
                    is_safe_identifier = _SAFE_TOOL_IDENTIFIER_RE.fullmatch(value_text) is not None
                    if not (value_text in allowed and (is_pure_numeric or is_safe_identifier)):
                        violations.append(
                            f"impact_scope.known_tool_values[{index}] has ungrounded value {value_text!r}"
                        )
    allowed_tokens = (
        {str(value) for value in allowed_numeric_values}
        if allowed_numeric_values is not None
        else set()
    )
    narrative_strings: list[tuple[str, str]] = []
    hypotheses = draft.get("root_cause_hypotheses")
    if isinstance(hypotheses, list):
        for index, hypothesis in enumerate(hypotheses):
            if isinstance(hypothesis, Mapping) and isinstance(hypothesis.get("text"), str):
                narrative_strings.append(
                    (f"root_cause_hypotheses[{index}].text", hypothesis["text"])
                )
    unknowns = draft.get("unknowns_and_limitations")
    if isinstance(unknowns, list):
        for index, unknown in enumerate(unknowns):
            if isinstance(unknown, str):
                narrative_strings.append((f"unknowns_and_limitations[{index}]", unknown))
    timeline = draft.get("timeline")
    if isinstance(timeline, list):
        for index, event in enumerate(timeline):
            if isinstance(event, Mapping) and isinstance(event.get("summary"), str):
                narrative_strings.append((f"timeline[{index}].summary", event["summary"]))
    sources = draft.get("sources_and_evidence")
    if isinstance(sources, list):
        for index, source in enumerate(sources):
            if isinstance(source, Mapping) and isinstance(source.get("summary"), str):
                narrative_strings.append(
                    (f"sources_and_evidence[{index}].summary", source["summary"])
                )
    for path, text in narrative_strings:
        for token in extract_numeric_tokens(text):
            if token not in allowed_tokens:
                violations.append(f"{path}: ungrounded narrative numeric token {token!r}")
    return violations
