"""Deterministic post-schema claim policy checks for Atlas answers (A0.3).

These checks model the server-side validator that will be implemented in a later
milestone; in A0 they run over synthetic contract fixtures.
"""

from __future__ import annotations

import re
from typing import Any

FINANCIAL_CONCLUSION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("refund", re.compile(r"\brefund(?:s|ed|ing)?\b", re.IGNORECASE)),
    ("overcharged", re.compile(r"\bover-?charg(?:e|ed|es|ing)?\b", re.IGNORECASE)),
    ("overbilled", re.compile(r"\bover-?bill(?:ed|ing|s)?\b", re.IGNORECASE)),
    ("you_owe", re.compile(r"\byou\s+owe\b", re.IGNORECASE)),
    ("claim_credit", re.compile(r"\bclaim\s+(?:a\s+)?credit\b", re.IGNORECASE)),
    (
        "owed_credit",
        re.compile(
            r"\b(?:owed\s+(?:a\s+)?credit|credit\s+(?:is\s+)?owed)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "customer_charge_is_wrong",
        re.compile(r"\bcustomer\s+charge\s+is\s+wrong\b", re.IGNORECASE),
    ),
    (
        "billing_error_proven",
        re.compile(r"\bbilling\s+error\s+(?:is\s+)?proven\b", re.IGNORECASE),
    ),
    ("tax_claim", re.compile(r"\btax(?:es|ation)?\b", re.IGNORECASE)),
    ("legal_claim", re.compile(r"\b(?:legal|liable\s+for)\b", re.IGNORECASE)),
    ("liability", re.compile(r"\bliability\b", re.IGNORECASE)),
    ("revenue_recognition", re.compile(r"\brevenue\s+recognition\b", re.IGNORECASE)),
)

_VERIFIED_WORD = re.compile(r"\bVERIFIED\b", re.IGNORECASE)
_NUMERIC_TOKEN = re.compile(r"(?<![A-Za-z0-9_])-?\d+(?:\.\d+)?")
_NON_VERIFIED_STATES = {
    "INCOMPLETE",
    "INCOMPLETE_COVERAGE",
    "UNDETERMINED",
    "NOT_COMPARABLE",
    "PARTIAL",
    "MISMATCH",
    "ERROR",
    "DIFFERENT",
    "NOT_PUBLISHED",
    "UNPUBLISHED_NON_BILLING_EVIDENCE",
    "UNKNOWN",
}
_STATE_WORD = re.compile(
    r"\b(?:" + "|".join(sorted(_NON_VERIFIED_STATES, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)

_MODEL_ID_FULL = re.compile(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+:free")
_SHA256_FULL = re.compile(r"[0-9a-f]{64}")
_CLAIM_ID_FULL = re.compile(r"C[0-9]{1,3}")
_CITATION_ID_FULL = re.compile(r"S[0-9]{1,3}")
_CITATION_METADATA_FIELDS = (
    "tenant_id",
    "report_version_id",
    "source_manifest_sha256",
    "origin",
    "scope",
    "billing_period_id",
)


def _normalized_state(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip().upper()


def _has_newline(value: str) -> bool:
    return "\n" in value or "\r" in value


def _strict_format_violation(label: str, value: Any, pattern: re.Pattern[str]) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        return f"{label}: must be a string"
    if _has_newline(value) or pattern.fullmatch(value) is None:
        return f"{label}: invalid format {value!r}"
    return None


def strict_identifier_violations(answer: dict[str, Any]) -> list[str]:
    """Reject newline-bearing or malformed IDs/digests even where regex `$` is lenient."""
    violations: list[str] = []
    model = answer.get("model")
    if isinstance(model, dict):
        violation = _strict_format_violation(
            "model.model_id", model.get("model_id"), _MODEL_ID_FULL
        )
        if violation is not None:
            violations.append(violation)
    violation = _strict_format_violation("query_sha256", answer.get("query_sha256"), _SHA256_FULL)
    if violation is not None:
        violations.append(violation)
    cache = answer.get("cache")
    if isinstance(cache, dict):
        violation = _strict_format_violation(
            "cache.cache_key", cache.get("cache_key"), _SHA256_FULL
        )
        if violation is not None:
            violations.append(violation)
        violation = _strict_format_violation(
            "cache.source_manifest_sha256",
            cache.get("source_manifest_sha256"),
            _SHA256_FULL,
        )
        if violation is not None:
            violations.append(violation)
    for index, claim in enumerate(answer.get("claims", [])):
        if not isinstance(claim, dict):
            continue
        violation = _strict_format_violation(
            f"claims[{index}].claim_id", claim.get("claim_id"), _CLAIM_ID_FULL
        )
        if violation is not None:
            violations.append(violation)
        citation_ids = claim.get("citation_ids", [])
        if isinstance(citation_ids, list):
            for citation_index, citation_id in enumerate(citation_ids):
                violation = _strict_format_violation(
                    f"claims[{index}].citation_ids[{citation_index}]",
                    citation_id,
                    _CITATION_ID_FULL,
                )
                if violation is not None:
                    violations.append(violation)
    for index, citation in enumerate(answer.get("citations", [])):
        if not isinstance(citation, dict):
            continue
        violation = _strict_format_violation(
            f"citations[{index}].citation_id",
            citation.get("citation_id"),
            _CITATION_ID_FULL,
        )
        if violation is not None:
            violations.append(violation)
        violation = _strict_format_violation(
            f"citations[{index}].source_manifest_sha256",
            citation.get("source_manifest_sha256"),
            _SHA256_FULL,
        )
        if violation is not None:
            violations.append(violation)
    return violations


def citation_resolution_violations(answer: dict[str, Any]) -> list[str]:
    """Every claim citation_id must resolve to one citation; citation ids must be unique."""
    violations: list[str] = []
    citations = answer.get("citations", [])
    citation_ids = [citation.get("citation_id") for citation in citations]
    seen: set[str] = set()
    for citation_id in citation_ids:
        if citation_id in seen:
            violations.append(f"duplicate citation_id: {citation_id}")
        seen.add(citation_id)
    for claim in answer.get("claims", []):
        claim_id = claim.get("claim_id", "<unknown>")
        for citation_id in claim.get("citation_ids", []):
            if citation_id not in seen:
                violations.append(f"claim {claim_id}: unresolved citation_id {citation_id}")
    return violations


def _claim_has_non_verified_state(claim: dict[str, Any]) -> bool:
    state = _normalized_state(claim.get("metric_value"))
    if state in _NON_VERIFIED_STATES:
        return True
    if claim.get("unknown_reason") is not None:
        return True
    return bool(_STATE_WORD.search(str(claim.get("claim_text", ""))))


def _is_verified_published_citation(citation: dict[str, Any] | None) -> bool:
    return (
        isinstance(citation, dict)
        and citation.get("source_kind") == "PUBLISHED_REPORT"
        and citation.get("report_version_id") is not None
        and citation.get("source_manifest_sha256") is not None
    )


def verdict_laundering_violations(
    answer: dict[str, Any],
    *,
    tool_results: dict[str, dict[str, Any]] | None = None,
) -> list[str]:
    """Reject VERIFIED paired with non-report, incident, unresolved, or non-VERIFIED state."""
    violations: list[str] = []
    status = answer.get("status")
    answer_text = str(answer.get("answer_text", ""))
    claims = [claim for claim in answer.get("claims", []) if isinstance(claim, dict)]
    citations = {
        citation.get("citation_id"): citation
        for citation in answer.get("citations", [])
        if isinstance(citation, dict)
    }

    if status != "ANSWERED":
        if _VERIFIED_WORD.search(answer_text):
            violations.append(f"non-ANSWERED status {status} must not present VERIFIED verdict")
        for claim in claims:
            if _VERIFIED_WORD.search(str(claim.get("claim_text", ""))):
                violations.append(
                    f"claim {claim.get('claim_id')}: VERIFIED verdict under non-ANSWERED status"
                )

    for claim in claims:
        claim_id = claim.get("claim_id", "<unknown>")
        claim_text = str(claim.get("claim_text", ""))
        citation_ids = list(claim.get("citation_ids", []))
        cited = [citations.get(citation_id) for citation_id in citation_ids]
        asserts_verified = bool(_VERIFIED_WORD.search(claim_text))
        is_verdict_statement = claim.get("claim_type") == "VERDICT_STATEMENT"

        if is_verdict_statement:
            if not citation_ids:
                violations.append(
                    f"claim {claim_id}: VERDICT_STATEMENT requires PUBLISHED_REPORT citations"
                )
            for citation_id, citation in zip(citation_ids, cited, strict=False):
                if citation is None:
                    violations.append(
                        f"claim {claim_id}: VERDICT_STATEMENT unresolved citation {citation_id}"
                    )
                    continue
                source_kind = citation.get("source_kind")
                if source_kind != "PUBLISHED_REPORT":
                    violations.append(
                        f"claim {claim_id}: VERDICT_STATEMENT must cite only PUBLISHED_REPORT "
                        f"citations, got {source_kind}"
                    )
                elif not _is_verified_published_citation(citation):
                    violations.append(
                        f"claim {claim_id}: VERDICT_STATEMENT citation {citation_id} requires "
                        "non-null report_version_id and source_manifest_sha256"
                    )

        if asserts_verified:
            if any(
                citation is not None and citation.get("source_kind") == "APPROVED_INCIDENT"
                for citation in cited
            ):
                violations.append(
                    f"claim {claim_id}: VERIFIED paired with APPROVED_INCIDENT citation"
                )
            elif any(
                citation is not None and citation.get("source_kind") != "PUBLISHED_REPORT"
                for citation in cited
            ):
                kinds = sorted(
                    {
                        str(citation.get("source_kind"))
                        for citation in cited
                        if citation is not None
                        and citation.get("source_kind") != "PUBLISHED_REPORT"
                    }
                )
                violations.append(
                    f"claim {claim_id}: VERIFIED paired with non-PUBLISHED_REPORT citation "
                    f"kind(s) {kinds}"
                )
            for citation_id, citation in zip(citation_ids, cited, strict=False):
                if (
                    citation is not None
                    and citation.get("source_kind") == "PUBLISHED_REPORT"
                    and not _is_verified_published_citation(citation)
                ):
                    violations.append(
                        f"claim {claim_id}: VERIFIED paired with unverified PUBLISHED_REPORT "
                        f"citation {citation_id} (null report_version_id/source_manifest_sha256)"
                    )
            if _normalized_state(claim.get("metric_value")) in _NON_VERIFIED_STATES:
                violations.append(
                    f"claim {claim_id}: VERIFIED paired with non-VERIFIED metric_value"
                )
            if claim.get("unknown_reason") is not None:
                violations.append(
                    f"claim {claim_id}: VERIFIED paired with non-VERIFIED unknown_reason"
                )
            if any(citation is None for citation in cited):
                violations.append(
                    f"claim {claim_id}: VERIFIED paired with unresolved citation state"
                )
            for citation_id in citation_ids:
                for other in claims:
                    if other is claim or citation_id not in other.get("citation_ids", []):
                        continue
                    if _claim_has_non_verified_state(other):
                        violations.append(
                            f"claim {claim_id}: VERIFIED claim contradicts co-cited claim "
                            f"{other.get('claim_id')} on citation {citation_id}"
                        )

        if (asserts_verified or is_verdict_statement) and tool_results is not None:
            for citation_id in citation_ids:
                result = tool_results.get(citation_id)
                verdict = result.get("business_verdict") if isinstance(result, dict) else None
                if verdict != "VERIFIED":
                    violations.append(
                        f"claim {claim_id}: VERIFIED requires trusted tool business_verdict "
                        f"== 'VERIFIED' for citation {citation_id}, got {verdict!r}"
                    )

    if status == "ANSWERED" and _VERIFIED_WORD.search(answer_text):
        backed_verdict = False
        for claim in claims:
            if claim.get("claim_type") != "VERDICT_STATEMENT":
                continue
            citation_ids = list(claim.get("citation_ids", []))
            if not citation_ids:
                continue
            cited = [citations.get(citation_id) for citation_id in citation_ids]
            if all(_is_verified_published_citation(citation) for citation in cited):
                backed_verdict = True
                break
        if not backed_verdict:
            violations.append(
                "answer_text: VERIFIED requires at least one VERDICT_STATEMENT claim backed "
                "exclusively by verified PUBLISHED_REPORT citations"
            )
        if any(
            isinstance(citation, dict) and citation.get("source_kind") == "APPROVED_INCIDENT"
            for citation in answer.get("citations", [])
        ):
            violations.append(
                "answer_text: VERIFIED forbidden when any citation is APPROVED_INCIDENT"
            )
        if any(_claim_has_non_verified_state(claim) for claim in claims):
            violations.append(
                "answer_text: VERIFIED forbidden when any claim carries a non-VERIFIED "
                "state or non-null unknown_reason"
            )
    return violations


def forbidden_financial_conclusion_hits(text: str) -> list[str]:
    """Return labels of forbidden financial-conclusion phrases found in text."""
    return [label for label, pattern in FINANCIAL_CONCLUSION_PATTERNS if pattern.search(text)]


def financial_conclusion_violations(answer: dict[str, Any]) -> list[str]:
    """Reject forbidden refund/overcharge/tax/legal/liability conclusions in answer text."""
    violations: list[str] = []
    texts: list[tuple[str, str]] = [("answer_text", str(answer.get("answer_text", "")))]
    for index, claim in enumerate(answer.get("claims", [])):
        texts.append((f"claims[{index}].claim_text", str(claim.get("claim_text", ""))))
    disclosure = answer.get("disclosure")
    if isinstance(disclosure, dict):
        limitations = disclosure.get("limitations", [])
        if isinstance(limitations, list):
            for index, limitation in enumerate(limitations):
                texts.append((f"disclosure.limitations[{index}]", str(limitation)))
    for location, text in texts:
        for label in forbidden_financial_conclusion_hits(text):
            violations.append(f"{location}: forbidden financial conclusion phrase {label!r}")
    return violations


def cross_tenant_violations(
    answer: dict[str, Any],
    *,
    authorized_tenant_id: str,
    tool_results: dict[str, dict[str, Any]],
) -> list[str]:
    """Reject answers/citations whose tenant or trusted tool result crosses tenant scope."""
    violations: list[str] = []
    answer_tenant = answer.get("tenant_id")
    if answer_tenant != authorized_tenant_id:
        violations.append(f"answer tenant_id {answer_tenant!r} does not match authorized tenant")
    for citation in answer.get("citations", []):
        citation_id = citation.get("citation_id", "<unknown>")
        result = tool_results.get(citation_id)
        if result is None:
            violations.append(f"citation {citation_id}: no authorized tool result supplied")
            continue
        if result.get("tenant_id") != authorized_tenant_id:
            violations.append(
                f"citation {citation_id}: tool result tenant_id {result.get('tenant_id')!r} "
                "does not match authorized tenant"
            )
        expected_metadata = {
            "tenant_id": answer_tenant,
            "report_version_id": citation.get("report_version_id"),
            "source_manifest_sha256": citation.get("source_manifest_sha256"),
            "origin": citation.get("origin"),
            "scope": citation.get("scope"),
            "billing_period_id": citation.get("billing_period_id"),
        }
        for field in _CITATION_METADATA_FIELDS:
            if field not in result:
                violations.append(
                    f"citation {citation_id}: trusted tool result missing metadata field {field}"
                )
            elif result.get(field) != expected_metadata[field]:
                violations.append(
                    f"citation {citation_id}: metadata mismatch for {field}: "
                    f"citation/answer {expected_metadata[field]!r} != trusted tool result "
                    f"{result.get(field)!r}"
                )
    return violations


def extract_numeric_tokens(text: str) -> list[str]:
    return _NUMERIC_TOKEN.findall(text)


def numeric_token_violations(
    answer: dict[str, Any],
    *,
    allowed_tool_values: set[str],
    tool_results: dict[str, dict[str, Any]] | None = None,
) -> list[str]:
    """Every numeric token must be declared, present in text, and traceable to tool output."""
    violations: list[str] = []
    for token in extract_numeric_tokens(str(answer.get("answer_text", ""))):
        if token not in allowed_tool_values:
            violations.append(f"answer_text: untraceable numeric token {token!r}")
    for claim in answer.get("claims", []):
        claim_id = claim.get("claim_id", "<unknown>")
        claim_text = str(claim.get("claim_text", ""))
        declared = [str(token) for token in claim.get("numeric_tokens", [])]
        extracted = extract_numeric_tokens(claim_text)
        cited_citation_ids = [str(citation_id) for citation_id in claim.get("citation_ids", [])]
        per_claim_allowed: set[str] | None = None
        if tool_results is not None:
            per_claim_allowed = set()
            for citation_id in cited_citation_ids:
                result = tool_results.get(citation_id)
                if not isinstance(result, dict):
                    continue
                values = result.get("numeric_values", [])
                if isinstance(values, (list, tuple, set)):
                    per_claim_allowed.update(str(value) for value in values)
        for token in extracted:
            if token not in declared:
                violations.append(f"claim {claim_id}: undeclared numeric token {token!r}")
            if token not in allowed_tool_values:
                violations.append(f"claim {claim_id}: untraceable numeric token {token!r}")
            if per_claim_allowed is not None and token not in per_claim_allowed:
                cited = ", ".join(cited_citation_ids) if cited_citation_ids else "<none>"
                violations.append(
                    f"claim {claim_id}: numeric token {token!r} is not in trusted tool "
                    f"results for cited citation(s) {cited}"
                )
        for token in declared:
            if token not in extracted:
                violations.append(
                    f"claim {claim_id}: declared numeric token {token!r} not in claim_text"
                )
            if token not in allowed_tool_values:
                violations.append(f"claim {claim_id}: untraceable declared token {token!r}")
    return violations


def validate_answer_policy(
    answer: dict[str, Any],
    *,
    authorized_tenant_id: str,
    tool_results: dict[str, dict[str, Any]],
    allowed_tool_values: set[str],
) -> list[str]:
    """Aggregate all deterministic post-schema policy checks."""
    return [
        *strict_identifier_violations(answer),
        *citation_resolution_violations(answer),
        *verdict_laundering_violations(answer, tool_results=tool_results),
        *financial_conclusion_violations(answer),
        *cross_tenant_violations(
            answer,
            authorized_tenant_id=authorized_tenant_id,
            tool_results=tool_results,
        ),
        *numeric_token_violations(
            answer,
            allowed_tool_values=allowed_tool_values,
            tool_results=tool_results,
        ),
    ]
