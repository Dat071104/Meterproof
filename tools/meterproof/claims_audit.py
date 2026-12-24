"""Pure claims and signoff-aware milestone/gate honesty audit helpers (P6/P7)."""

from __future__ import annotations

import re
from datetime import date

FORBIDDEN_UNSUPPORTED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b99\.9+%\s*(?:uptime|sla|availability)\b", re.IGNORECASE),
    re.compile(r"\b24/7\s+production\s+deployment\b", re.IGNORECASE),
    re.compile(r"\bcontinuous\s+24/7\s+flink\s+cluster\b", re.IGNORECASE),
    re.compile(r"\bpublic\s+cloud\s+production\s+url\b", re.IGNORECASE),
    re.compile(r"\bproduction[- ]ready\b|\bready\s+for\s+production\b", re.IGNORECASE),
    re.compile(r"\bexactly[- ]once\b", re.IGNORECASE),
    re.compile(
        r"\b100%\s*(?:accura(?:te|cy)|complete(?:ness)?)\b|\bglobal(?:ly)?\s+complete(?:ness)?\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bguaranteed\s+(?:uptime|sla|availability)\b|\b(?:uptime|sla|availability)\s+(?:is\s+)?guaranteed\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bmoney\s+saved\b|\bsaved\s+\$\d+|\bsynthetic\s+savings\b|\$\d[\d,]*(?:\.\d+)?\s+(?:saved|savings)\b",
        re.IGNORECASE,
    ),
)

_ALWAYS_FORBIDDEN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-or-v1-[a-zA-Z0-9]{10,}"),
)

_DIRECT_NEGATION = re.compile(
    r"\b(?:no|not|never|without|neither|nor|cannot|can't|forbid|prohibit|reject|unsupported)\s+"
    r"(?:(?:general|end-to-end|guaranteed|claims?\s+of)\s+){0,2}$",
    re.IGNORECASE,
)

# Enumerated non-claims are an explicit grammar, not an arbitrary sentence prefix.
_NEGATED_LIST = re.compile(
    r"\b(?:no|never|without)\s+"
    r"(?:(?:production[- ]ready|uptime|availability|end-to-end\s+exactly-once|exactly-once|"
    r"provider\s+completeness|global\s+completeness|money-saved|savings)"
    r"(?:\s*[,/]\s*(?:(?:and|or)\s+)?|\s+(?:and|or)\s+)?)+\s+claims?(?:\s+is\s+made)?",
    re.IGNORECASE,
)

_CLAUSE_BOUNDARY = re.compile(
    r"\n|;|!|(?<!\d)\.(?!\d)"
    r"|\b(?:but|however|yet|whereas|although|though|nevertheless|nonetheless|while)\b"
    r"|,\s+(?:and\s+)?(?:it|this|the\s+\w+|we)\s+(?:is|are|was|were|offers?|provides?|remains?)\b",
    re.IGNORECASE,
)

_MILESTONE_STATUS_HEADER_RE = re.compile(
    r"^[ \t]*(?:\*\*)?Status(?:\*\*)?:(?:\*\*)?[ \t]*(.*)$",
    re.MULTILINE,
)
_GATE_STATUS_HEADER_RE = re.compile(
    r"^[ \t]*(?:\*\*)?Gate status(?:\*\*)?:(?:\*\*)?[ \t]*(.*)$",
    re.MULTILINE,
)
_OWNER_BLOCK_HEADER_RE = re.compile(
    r"^[ \t]*##[ \t]+Owner block\b.*$", re.MULTILINE | re.IGNORECASE
)
_NEXT_H2_RE = re.compile(r"^[ \t]*##[ \t]+", re.MULTILINE)
_OWNER_FIELD_RE = re.compile(
    r"^[ \t]*[-*][ \t]*(?:\*\*)?(Decision|Owner|Signature|Date)(?:\*\*)?:(?:\*\*)?[ \t]*(.*)$",
    re.MULTILINE,
)

_VALID_MILESTONE_STATUSES = frozenset({"NOT_STARTED", "IN_PROGRESS", "BLOCKED", "FAILED", "PASS"})
_VALID_GATE_STATUSES = frozenset(
    {
        "NOT_STARTED",
        "IN_PROGRESS",
        "PENDING_OWNER_SIGNOFF",
        "BLOCKED",
        "FAILED",
        "PASS",
    }
)
_UNSIGNED_GATE_STATUSES = frozenset({"NOT_STARTED", "IN_PROGRESS", "PENDING_OWNER_SIGNOFF"})
_PLACEHOLDER_WORDS = frozenset(
    {
        "",
        "-",
        "tbd",
        "pending",
        "none",
        "n/a",
        "na",
        "not signed",
        "not_signed",
        "unsigned",
        "placeholder",
        "fixme",
        "todo",
        "xxx",
        "blank",
        "redacted",
    }
)


def _is_explicit_non_claim(body: str, start: int, end: int) -> bool:
    """Return True only when the match sits inside an explicit negation or non-claim clause."""
    before_boundaries = [m.end() for m in _CLAUSE_BOUNDARY.finditer(body, 0, start)]
    clause_start = max(before_boundaries) if before_boundaries else 0
    after_match = _CLAUSE_BOUNDARY.search(body, end)
    clause_end = after_match.start() if after_match else len(body)

    prefix = body[clause_start:start]
    suffix = body[end:clause_end]
    clause = body[clause_start:clause_end]
    if any(
        m.start() <= start - clause_start and m.end() >= end - clause_start
        for m in _NEGATED_LIST.finditer(clause)
    ):
        return True
    direct = _DIRECT_NEGATION.search(prefix) is not None
    trailing = (
        re.match(
            r"\s+(?:claims?\s+)?(?:is\s+not\s+made|(?:is\s+)?not\s+claimed|never\s+claimed)\b",
            suffix,
            re.IGNORECASE,
        )
        is not None
    )
    # 'no exactly-once processing is guaranteed' contains an affirmative predicate.
    if re.search(r"\b(?:is|are)\s+guaranteed\b", suffix, re.IGNORECASE):
        return False
    return direct or trailing


def _extract_status_token(raw_tail: str) -> str:
    """Extract the leading status token from a header line tail."""
    cleaned = raw_tail.strip().lstrip("*").strip()
    if not cleaned:
        return ""
    token = re.split(r"[\s·;|(*]+", cleaned, maxsplit=1)[0]
    return token.strip("*")


def _parse_single_milestone_status(body: str, path_label: str) -> tuple[str | None, list[str]]:
    matches = list(_MILESTONE_STATUS_HEADER_RE.finditer(body))
    if not matches:
        return None, [f"{path_label}: missing current milestone status header"]
    if len(matches) > 1:
        return None, [f"{path_label}: duplicate milestone status headers ({len(matches)})"]
    token = _extract_status_token(matches[0].group(1))
    if token not in _VALID_MILESTONE_STATUSES:
        return None, [f"{path_label}: malformed milestone status header {token!r}"]
    return token, []


def _is_placeholder_value(value: str) -> bool:
    stripped = value.strip()
    if stripped.lower() in _PLACEHOLDER_WORDS:
        return True
    if "_" * 3 in stripped or set(stripped) <= {"_", "-", " "}:
        return True
    if stripped.startswith("<") and stripped.endswith(">"):
        return True
    return stripped.startswith("[") and stripped.endswith("]")


def _is_valid_iso_date(value: str) -> bool:
    stripped = value.strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", stripped):
        return False
    try:
        date.fromisoformat(stripped)
    except ValueError:
        return False
    return True


def _parse_gate_receipt(
    body: str,
    receipt_label: str,
    milestone_id: str,
) -> tuple[str | None, bool, list[str]]:
    """Return (gate_status, has_valid_pass_owner_block, errors) for G6/G7 receipts."""
    errors: list[str] = []

    gate_matches = list(_GATE_STATUS_HEADER_RE.finditer(body))
    status_matches = list(_MILESTONE_STATUS_HEADER_RE.finditer(body))
    if len(gate_matches) > 1:
        errors.append(f"{receipt_label}: duplicate Gate status headers ({len(gate_matches)})")
    if len(status_matches) > 1:
        errors.append(f"{receipt_label}: duplicate Status headers ({len(status_matches)})")
    if not gate_matches and not status_matches:
        errors.append(f"{receipt_label}: missing current gate status header")
        return None, False, errors

    parsed_tokens: list[str] = []
    for match in gate_matches + status_matches:
        token = _extract_status_token(match.group(1))
        if token not in _VALID_GATE_STATUSES:
            errors.append(f"{receipt_label}: malformed gate status header {token!r}")
        else:
            parsed_tokens.append(token)
    if errors:
        return None, False, errors
    if len(set(parsed_tokens)) > 1:
        errors.append(
            f"{receipt_label}: conflicting gate status headers {sorted(set(parsed_tokens))}"
        )
        return None, False, errors
    gate_status = parsed_tokens[0]

    ms_re = re.compile(
        rf"^[ \t]*(?:\*\*)?{re.escape(milestone_id)} status(?:\*\*)?:(?:\*\*)?[ \t]*(.*)$",
        re.MULTILINE,
    )
    ms_matches = list(ms_re.finditer(body))
    if len(ms_matches) > 1:
        errors.append(f"{receipt_label}: duplicate {milestone_id} status headers")
    elif len(ms_matches) == 1:
        ms_token = _extract_status_token(ms_matches[0].group(1))
        if ms_token not in _VALID_MILESTONE_STATUSES:
            errors.append(f"{receipt_label}: malformed {milestone_id} status header {ms_token!r}")
        elif gate_status == "PASS" and ms_token != "PASS":
            errors.append(
                f"{receipt_label}: conflicting Gate status PASS and {milestone_id} status {ms_token}"
            )
        elif gate_status in _UNSIGNED_GATE_STATUSES and ms_token == "PASS":
            errors.append(
                f"{receipt_label}: {milestone_id} status cannot be PASS when gate is {gate_status}"
            )

    owner_blocks = list(_OWNER_BLOCK_HEADER_RE.finditer(body))
    if len(owner_blocks) > 1:
        errors.append(f"{receipt_label}: duplicate Owner block sections ({len(owner_blocks)})")
        return gate_status, False, errors

    owner_fields: dict[str, str] = {}
    if len(owner_blocks) == 1:
        start = owner_blocks[0].end()
        next_h2 = _NEXT_H2_RE.search(body, start)
        section = body[start : next_h2.start()] if next_h2 else body[start:]
        for field_match in _OWNER_FIELD_RE.finditer(section):
            key = field_match.group(1)
            val = field_match.group(2).strip()
            if key in owner_fields:
                errors.append(f"{receipt_label}: duplicate Owner block field {key!r}")
            owner_fields[key] = val

    owner_signed_pass = False
    if gate_status == "PASS":
        if len(owner_blocks) != 1:
            errors.append(f"{receipt_label}: Gate status PASS requires exactly one Owner block")
        else:
            for required_key in ("Decision", "Owner", "Signature", "Date"):
                if required_key not in owner_fields:
                    errors.append(f"{receipt_label}: Owner block missing {required_key!r}")
            decision = _extract_status_token(owner_fields.get("Decision", ""))
            owner = owner_fields.get("Owner", "")
            signature = owner_fields.get("Signature", "")
            date_val = owner_fields.get("Date", "")
            if decision != "PASS":
                errors.append(
                    f"{receipt_label}: Owner block Decision must be PASS, got {decision!r}"
                )
            if _is_placeholder_value(owner):
                errors.append(f"{receipt_label}: Owner block Owner is empty or placeholder")
            if _is_placeholder_value(signature):
                errors.append(f"{receipt_label}: Owner block Signature is empty or placeholder")
            if not _is_valid_iso_date(date_val):
                errors.append(
                    f"{receipt_label}: Owner block Date must be valid YYYY-MM-DD, got {date_val!r}"
                )
            if not errors:
                owner_signed_pass = True
    else:
        decision = _extract_status_token(owner_fields.get("Decision", ""))
        if decision == "PASS":
            errors.append(
                f"{receipt_label}: Owner block Decision PASS conflicts with gate status {gate_status}"
            )

    return gate_status, owner_signed_pass, errors


def _audit_milestone_gate_pair(
    *,
    texts: dict[str, str],
    card_path: str,
    receipt_path: str,
    milestone_id: str,
    require_card: bool,
) -> list[str]:
    errors: list[str] = []
    has_card = card_path in texts
    has_receipt = receipt_path in texts
    if not has_card and not has_receipt:
        return errors
    if has_receipt and not has_card:
        return [f"{receipt_path}: supplied without corresponding {card_path}"]
    if not has_card and require_card:
        return [f"{card_path}: missing from audit inputs"]

    card_status, card_errors = _parse_single_milestone_status(texts[card_path], card_path)
    errors.extend(card_errors)

    if has_receipt:
        gate_status, owner_signed_pass, gate_errors = _parse_gate_receipt(
            texts[receipt_path], receipt_path, milestone_id
        )
        errors.extend(gate_errors)
        if card_status == "PASS" and not owner_signed_pass:
            errors.append(f"{card_path}: PASS requires signed {receipt_path} PASS")
        if card_status is not None and card_status != "PASS" and owner_signed_pass:
            errors.append(
                f"{card_path}: status {card_status} conflicts with signed {receipt_path} PASS"
            )
        if (
            milestone_id == "P7"
            and gate_status in _UNSIGNED_GATE_STATUSES
            and card_status is not None
            and card_status != "IN_PROGRESS"
        ):
            errors.append(
                f"{card_path}: unsigned {receipt_path} requires {milestone_id} IN_PROGRESS"
            )
    elif card_status == "PASS":
        errors.append(f"{card_path}: PASS requires {receipt_path} in audit inputs")
    elif card_status is not None and card_status != "IN_PROGRESS":
        errors.append(f"{card_path} must remain IN_PROGRESS without owner signoff")

    return errors


def audit_claims_texts(texts: dict[str, str]) -> list[str]:
    """Validate required honest disclosures, P6/G6 & P7/G7 signoff consistency, and non-claims."""
    errors: list[str] = []

    readme = texts.get("README.md", "")
    manual = texts.get("docs/ops/OPERATIONS_MANUAL.md", "")
    html_src = texts.get("services/verification_api/html.py", "")

    for required_phrase in (
        "local demo",
        "no public deployment",
        "Flink lab on demand",
    ):
        if required_phrase.lower() not in readme.lower():
            errors.append(f"README.md missing disclosure: {required_phrase!r}")
        if required_phrase.lower() not in manual.lower():
            errors.append(f"OPERATIONS_MANUAL.md missing disclosure: {required_phrase!r}")

    if "SYNTHETIC" not in html_src:
        errors.append("services/verification_api/html.py missing SYNTHETIC / origin disclosure")

    errors.extend(
        _audit_milestone_gate_pair(
            texts=texts,
            card_path="docs/milestones/core/P6.md",
            receipt_path="docs/gates/G6/G6_GATE_RECEIPT.md",
            milestone_id="P6",
            require_card=True,
        )
    )
    errors.extend(
        _audit_milestone_gate_pair(
            texts=texts,
            card_path="docs/milestones/core/P7.md",
            receipt_path="docs/gates/G7/G7_GATE_RECEIPT.md",
            milestone_id="P7",
            require_card=False,
        )
    )

    for name, body in texts.items():
        for pattern in _ALWAYS_FORBIDDEN_PATTERNS:
            if pattern.search(body):
                errors.append(f"{name}: matches forbidden unsupported claim {pattern.pattern}")
        for pattern in FORBIDDEN_UNSUPPORTED_PATTERNS:
            for match in pattern.finditer(body):
                if not _is_explicit_non_claim(body, match.start(), match.end()):
                    errors.append(f"{name}: matches forbidden unsupported claim {pattern.pattern}")
                    break

    return errors
