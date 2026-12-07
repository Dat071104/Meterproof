"""Static claims and topology honesty audit across public docs, receipts, and UI HTML (F11/F13/G19)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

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


def audit_claims_texts(texts: dict[str, str]) -> list[str]:
    """Validate required honest disclosures and reject unsupported operational/SLA claims."""
    errors: list[str] = []

    readme = texts.get("README.md", "")
    manual = texts.get("docs/ops/OPERATIONS_MANUAL.md", "")
    html_src = texts.get("services/verification_api/html.py", "")
    p6_card = texts.get("docs/milestones/core/P6.md", "")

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
    if "IN_PROGRESS" not in p6_card:
        errors.append("docs/milestones/core/P6.md must remain IN_PROGRESS without owner signoff")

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


def test_p6_claims_audit_passes_on_repository_files() -> None:
    targets = [
        "README.md",
        "docs/ops/OPERATIONS_MANUAL.md",
        "services/verification_api/html.py",
        "docs/milestones/core/P6.md",
    ]
    g6_dir = ROOT / "docs" / "gates" / "G6"
    if g6_dir.is_dir():
        for md in sorted(g6_dir.glob("*.md")):
            targets.append(str(md.relative_to(ROOT)).replace("\\", "/"))

    texts = {rel: (ROOT / rel).read_text(encoding="utf-8") for rel in targets}
    assert audit_claims_texts(texts) == []


def test_p6_claims_audit_negative_control_rejects_sla_and_missing_disclosure() -> None:
    bad_texts = {
        "README.md": "METERPROOF 99.99% uptime SLA public cloud production URL saved $50000!",
        "docs/ops/OPERATIONS_MANUAL.md": "Always-on continuous 24/7 Flink cluster.",
        "services/verification_api/html.py": "<div>no origin</div>",
        "docs/milestones/core/P6.md": "Status: PASS",
    }
    errors = audit_claims_texts(bad_texts)
    assert any("README.md missing disclosure" in e for e in errors)
    assert any("forbidden unsupported claim" in e for e in errors)
    assert any("OPERATIONS_MANUAL.md missing disclosure" in e for e in errors)
    assert any("P6.md must remain IN_PROGRESS" in e for e in errors)


def _valid_base_texts() -> dict[str, str]:
    return {
        "README.md": (
            "local demo; no public deployment; Flink lab on demand. "
            "VERIFIED applies strictly to the declared sealed scope."
        ),
        "docs/ops/OPERATIONS_MANUAL.md": (
            "local demo; no public deployment; Flink lab on demand. "
            "No production-ready, uptime, exactly-once, global completeness, or money-saved claim is made."
        ),
        "services/verification_api/html.py": (
            "<div>SYNTHETIC origin; never global completeness; "
            "no production-ready, availability, exactly-once, or savings claim.</div>"
        ),
        "docs/milestones/core/P6.md": "Status: IN_PROGRESS",
    }


@pytest.mark.parametrize(
    "affirmative_claim",
    [
        "No public deployment, uptime, or our service is production-ready claim.",
        "without public deploy it is production ready",
        "No public deployment, our service offers guaranteed availability.",
        "not public; production-ready",
        "No exactly-once guarantee, yet guaranteed availability",
        "Production-ready.",
        "Exactly-once processing is guaranteed.",
        "100% accurate and globally complete.",
        "Guaranteed availability.",
        "Money saved: $50000.",
        "Synthetic savings: $1200.",
        "No public deployment, but production-ready.",
        "No public deployment, but guaranteed availability.",
        "No public deployment, but 100% accurate and globally complete.",
        "No public deployment, but money saved: $50000.",
        "No public deployment; however, production-ready.",
        "No public deployment. Guaranteed availability.",
    ],
)
def test_p6_claims_audit_rejects_each_forbidden_affirmative_class_with_valid_disclosures(
    affirmative_claim: str,
) -> None:
    mutated = _valid_base_texts()
    mutated["README.md"] = f"{mutated['README.md']} {affirmative_claim}"
    errors = audit_claims_texts(mutated)
    assert errors, f"Expected audit failure for affirmative claim: {affirmative_claim!r}"
    assert any("forbidden unsupported claim" in e for e in errors)


def test_p6_claims_audit_allows_scoped_verdicts_and_explicit_limitations() -> None:
    assert audit_claims_texts(_valid_base_texts()) == []
    scoped = _valid_base_texts()
    scoped["README.md"] = (
        f"{scoped['README.md']} This local demo is not production-ready, "
        "offers no exactly-once guarantee, and is never globally complete."
    )
    assert audit_claims_texts(scoped) == []
