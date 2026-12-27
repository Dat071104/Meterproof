"""Runtime deterministic claim/grounding policy checks for Atlas answers (A2.1).

Closes WAVE-12_FIX1_REVIEW.md residual items r1 (mixed-verdict multi-report
answer_text), r2 (signed/currency/scientific numeric token capture), and r5
(conservative unknown state-word false positive awareness).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

_POLICY_INVISIBLE_CHARS = frozenset(
    {"\u00ad", "\ufeff"}
    | {chr(code) for code in range(0x200B, 0x2010)}
    | {chr(code) for code in range(0x202A, 0x202F)}
    | {chr(code) for code in range(0x2060, 0x2070)}
)
_POLICY_SPACE_NORMALIZED_CONTROLS = (
    frozenset(chr(code) for code in range(0x20))
    | frozenset(chr(code) for code in range(0x7F, 0xA0))
    | frozenset({"\u2028", "\u2029"})
)
_OVER_SEPARATOR = r"[\s\-_.\u2010-\u2014\u2212]*"


def strip_policy_invisible_chars(text: str) -> str:
    """Normalize C0/C1/line separators to spaces and strip invisible Cf controls.

    All C0/C1 controls and Unicode NEL/line/paragraph separators become a
    single space so adjacent words are never glued together. Invisible
    formatting/bidi/zero-width/soft-hyphen characters (Cf) are deleted so
    obfuscated tokens still collapse for deterministic policy matching.
    """
    normalized = "".join(
        " " if char in _POLICY_SPACE_NORMALIZED_CONTROLS else char for char in str(text)
    )
    return "".join(char for char in normalized if char not in _POLICY_INVISIBLE_CHARS)


def _strip_controls_and_invisible_compact(text: str) -> str:
    """Compact view used only as a secondary word-internal obfuscation scan."""
    return "".join(
        char
        for char in str(text)
        if char not in _POLICY_SPACE_NORMALIZED_CONTROLS and char not in _POLICY_INVISIBLE_CHARS
    )


FINANCIAL_CONCLUSION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("refund", re.compile(r"\brefund(?:s|ed|ing)?\b", re.IGNORECASE)),
    (
        "overcharged",
        re.compile(rf"\bover{_OVER_SEPARATOR}charg(?:e|ed|es|ing)?\b", re.IGNORECASE),
    ),
    ("overbilled", re.compile(rf"\bover{_OVER_SEPARATOR}bill(?:ed|ing|s)?\b", re.IGNORECASE)),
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
_NUMERIC_GLUED_SUFFIX = r"[A-Za-z%$\u20ac\u00a3\u00a5\u20b9]+"
_NUMERIC_CORE = (
    rf"\d+(?:,\d{{3}})*(?:\.\d+)?(?:[eE][+-]?\d+)?"
    rf"(?:{_NUMERIC_GLUED_SUFFIX})?"
    rf"(?![A-Za-z0-9_%$\u20ac\u00a3\u00a5\u20b9])"
)
_NUMERIC_AFFIX = r"(?:[+\-\u2212\u2013\u2014]\s*)?(?:[$\u20ac\u00a3\u00a5\u20b9]\s*)?(?:[+\-\u2212\u2013\u2014]\s*)?"
_NUMERIC_TOKEN = re.compile(
    rf"(?<![A-Za-z0-9_])(?:\(\s*)?{_NUMERIC_AFFIX}{_NUMERIC_CORE}(?:\s*\))?"
)
_UNIT_CURRENCY_CODE_RE = re.compile(r"\b(USD|EUR|GBP|JPY|INR)\b", re.IGNORECASE)
_UNIT_ENUM_CODE_RE = re.compile(r"\b(COUNT|RATIO|ENUM)\b")
_UNIT_CODE_WORDS = frozenset({"USD", "EUR", "GBP", "JPY", "INR", "COUNT", "RATIO", "ENUM"})
_SCALE_WORDS = frozenset({"thousand", "million", "billion", "trillion", "percent", "pct", "bps"})
_SINGLE_MULTIPLIER_WORDS = frozenset({"k", "m", "b", "t", "g", "x"})
_CURRENCY_SYMBOLS = frozenset({"$", "\u20ac", "\u00a3", "\u00a5", "\u20b9", "%"})
_AFTER_NUMERIC_WORD_RE = re.compile(r"\s+([A-Za-z%$\u20ac\u00a3\u00a5\u20b9]+)")
_BEFORE_NUMERIC_WORD_RE = re.compile(
    r"(?:^|[^A-Za-z0-9_])([A-Za-z%$\u20ac\u00a3\u00a5\u20b9]+)\s+$"
)
_UNKNOWN_COST_DENIAL_RE = re.compile(r"\b(?:no|zero|0)\s+unknown\s+costs?\b", re.IGNORECASE)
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
# r5: conservative awareness - benign negated "zero/no unknown" phrasing is not
# treated as a non-verified state claim, while explicit state names still are.
_NEGATED_UNKNOWN = re.compile(r"\b(?:zero|0|no)\s+unknown\b", re.IGNORECASE)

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
    citation_ids = [
        citation.get("citation_id") for citation in citations if isinstance(citation, dict)
    ]
    seen: set[str] = set()
    for citation_id in citation_ids:
        if citation_id in seen:
            violations.append(f"duplicate citation_id: {citation_id}")
        if isinstance(citation_id, str):
            seen.add(citation_id)
    for claim in answer.get("claims", []):
        if not isinstance(claim, dict):
            continue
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
    claim_text = _NEGATED_UNKNOWN.sub("", str(claim.get("claim_text", "")))
    return bool(_STATE_WORD.search(claim_text))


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
        # r1: mixed-verdict multi-report answer_text must not present VERIFIED when any
        # top-level citation carries a non-VERIFIED verdict or non-report source kind.
        for citation in answer.get("citations", []):
            if not isinstance(citation, dict):
                continue
            citation_id = citation.get("citation_id", "<unknown>")
            source_kind = citation.get("source_kind")
            if source_kind != "PUBLISHED_REPORT":
                violations.append(
                    "answer_text: VERIFIED requires every citation source_kind == "
                    f"'PUBLISHED_REPORT', got {source_kind!r} for citation {citation_id}"
                )
            if tool_results is not None:
                result = tool_results.get(citation_id)
                verdict = result.get("business_verdict") if isinstance(result, dict) else None
                if verdict != "VERIFIED":
                    violations.append(
                        "answer_text: VERIFIED requires trusted tool business_verdict == "
                        f"'VERIFIED' for citation {citation_id}, got {verdict!r}"
                    )
        if tool_results is not None:
            for claim in claims:
                claim_id = claim.get("claim_id", "<unknown>")
                for citation_id in claim.get("citation_ids", []):
                    result = tool_results.get(citation_id)
                    verdict = result.get("business_verdict") if isinstance(result, dict) else None
                    if verdict != "VERIFIED":
                        violations.append(
                            f"claim {claim_id}: answer_text VERIFIED mixed-verdict check "
                            f"requires business_verdict == 'VERIFIED' for citation "
                            f"{citation_id}, got {verdict!r}"
                        )
    return violations


def forbidden_financial_conclusion_hits(text: str) -> list[str]:
    """Return labels of forbidden financial-conclusion phrases found in text."""
    scan = strip_policy_invisible_chars(text)
    hits = [label for label, pattern in FINANCIAL_CONCLUSION_PATTERNS if pattern.search(scan)]
    if hits:
        return hits
    compact = _strip_controls_and_invisible_compact(text)
    return [label for label, pattern in FINANCIAL_CONCLUSION_PATTERNS if pattern.search(compact)]


def unknown_cost_phrase_violations(answer: dict[str, Any]) -> list[str]:
    """Reject LLM text that denies unknown costs while unknown metrics are not projected."""
    violations: list[str] = []
    texts: list[tuple[str, str]] = [("answer_text", str(answer.get("answer_text", "")))]
    for index, claim in enumerate(answer.get("claims", [])):
        if isinstance(claim, Mapping):
            texts.append((f"claims[{index}].claim_text", str(claim.get("claim_text", ""))))
    for location, text in texts:
        if _UNKNOWN_COST_DENIAL_RE.search(strip_policy_invisible_chars(text)):
            violations.append(
                f"{location}: must not deny unknown costs while unknown metrics are "
                "NOT_PROJECTED_IN_V1"
            )
    return violations


def _resolve_trusted_units(
    trusted_units: Iterable[str] | None,
    tool_results: Mapping[str, Mapping[str, Any]] | None = None,
) -> set[str]:
    if trusted_units is not None:
        resolved = {
            str(unit).strip().upper()
            for unit in trusted_units
            if isinstance(unit, str) and unit.strip()
        }
        return resolved
    if isinstance(tool_results, Mapping):
        derived = {
            str(result.get("metric_unit")).strip().upper()
            for result in tool_results.values()
            if isinstance(result, Mapping)
            and isinstance(result.get("metric_unit"), str)
            and result.get("metric_unit", "").strip()
        }
        if derived:
            return derived
    return {"USD"}


def unit_token_violations(
    text: str,
    *,
    location: str,
    trusted_units: Iterable[str],
) -> list[str]:
    """Reject conflicting currency/unit tokens and unapproved scales near numbers."""
    allowed = {str(unit).strip().upper() for unit in trusted_units}
    scan = strip_policy_invisible_chars(text)
    violations: list[str] = []
    seen: set[tuple[int, str]] = set()
    for pattern in (_UNIT_CURRENCY_CODE_RE, _UNIT_ENUM_CODE_RE):
        for match in pattern.finditer(scan):
            raw = match.group(1)
            normalized = raw.upper()
            key = (match.start(), normalized)
            if key in seen:
                continue
            seen.add(key)
            if normalized not in allowed:
                violations.append(f"{location}: conflicting currency/unit token {raw!r}")
    for match in _NUMERIC_TOKEN.finditer(scan):
        number_token = match.group(0)
        candidates: list[str] = []
        after = scan[match.end() :]
        after_match = _AFTER_NUMERIC_WORD_RE.match(after)
        if after_match is not None:
            candidates.append(after_match.group(1))
        before = scan[: match.start()]
        before_match = _BEFORE_NUMERIC_WORD_RE.search(before)
        if before_match is not None:
            candidates.append(before_match.group(1))
        for word in candidates:
            lowered = word.lower()
            normalized = word.upper()
            if (
                word in _CURRENCY_SYMBOLS
                or lowered in _SCALE_WORDS
                or lowered in _SINGLE_MULTIPLIER_WORDS
            ):
                violations.append(
                    f"{location}: unauthorized numeric multiplier {word!r} adjacent "
                    f"to {number_token!r}"
                )
            elif normalized in _UNIT_CODE_WORDS and normalized not in allowed:
                violations.append(
                    f"{location}: conflicting currency/unit token {word!r} adjacent "
                    f"to {number_token!r}"
                )
    return violations


def financial_conclusion_violations(answer: dict[str, Any]) -> list[str]:
    """Reject forbidden refund/overcharge/tax/legal/liability conclusions in answer text."""
    violations: list[str] = []
    texts: list[tuple[str, str]] = [("answer_text", str(answer.get("answer_text", "")))]
    for index, claim in enumerate(answer.get("claims", [])):
        if isinstance(claim, dict):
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
        if not isinstance(citation, dict):
            continue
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
    trusted_units: Iterable[str] | None = None,
) -> list[str]:
    """Every numeric token must be declared, present in text, and traceable to tool output."""
    violations: list[str] = []
    global_units = _resolve_trusted_units(trusted_units, tool_results)
    answer_text = str(answer.get("answer_text", ""))
    for token in extract_numeric_tokens(answer_text):
        if token not in allowed_tool_values:
            violations.append(f"answer_text: untraceable numeric token {token!r}")
    violations.extend(
        unit_token_violations(answer_text, location="answer_text", trusted_units=global_units)
    )
    for claim in answer.get("claims", []):
        if not isinstance(claim, dict):
            continue
        claim_id = claim.get("claim_id", "<unknown>")
        claim_text = str(claim.get("claim_text", ""))
        declared = [str(token) for token in claim.get("numeric_tokens", [])]
        extracted = extract_numeric_tokens(claim_text)
        cited_citation_ids = [str(citation_id) for citation_id in claim.get("citation_ids", [])]
        per_claim_allowed: set[str] | None = None
        claim_units = global_units
        if tool_results is not None:
            per_claim_allowed = set()
            cited_units: set[str] = set()
            for citation_id in cited_citation_ids:
                result = tool_results.get(citation_id)
                if not isinstance(result, dict):
                    continue
                values = result.get("numeric_values", [])
                if isinstance(values, (list, tuple, set)):
                    per_claim_allowed.update(str(value) for value in values)
                unit = result.get("metric_unit")
                if isinstance(unit, str) and unit.strip():
                    cited_units.add(unit.strip().upper())
            if cited_units:
                claim_units = cited_units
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
        violations.extend(
            unit_token_violations(
                claim_text,
                location=f"claim {claim_id}: claim_text",
                trusted_units=claim_units,
            )
        )
        for token in declared:
            if token not in extracted:
                violations.append(
                    f"claim {claim_id}: declared numeric token {token!r} not in claim_text"
                )
            if token not in allowed_tool_values:
                violations.append(f"claim {claim_id}: untraceable declared token {token!r}")
    return violations


def validate_atlas_answer_policy(
    answer: dict[str, Any],
    *,
    authorized_tenant_id: str,
    tool_results: dict[str, dict[str, Any]],
    allowed_tool_values: set[str],
    trusted_units: Iterable[str] | None = None,
) -> list[str]:
    """Aggregate all deterministic post-schema runtime policy checks."""
    return [
        *strict_identifier_violations(answer),
        *citation_resolution_violations(answer),
        *verdict_laundering_violations(answer, tool_results=tool_results),
        *financial_conclusion_violations(answer),
        *unknown_cost_phrase_violations(answer),
        *cross_tenant_violations(
            answer,
            authorized_tenant_id=authorized_tenant_id,
            tool_results=tool_results,
        ),
        *numeric_token_violations(
            answer,
            allowed_tool_values=allowed_tool_values,
            tool_results=tool_results,
            trusted_units=trusted_units,
        ),
    ]
