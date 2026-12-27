"""Offline honesty and privacy audits for Adoption U0.1/U0.3 artifacts (honest unvalidated posture)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
U0_1 = ROOT / "docs" / "adoption" / "U0_1_PERSONA_JTBD_AND_SCREENER.md"
U0_3 = ROOT / "docs" / "adoption" / "U0_3_ADOPTION_MEASUREMENT_AND_PRIVACY.md"

HYPOTHESIS_TAG = "HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews)"

_DEMAND_HEADING_MARKERS = (
    "demand",
    "persona",
    "job-to-be-done",
    "jtbd",
    "alternatives",
)

_FABRICATED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bwe\s+(?:interviewed|spoke\s+with|conducted)\s+\d+", re.IGNORECASE),
    re.compile(
        r"\b\d+\s+(?:participants|engineers|users)\s+(?:said|reported|confirmed|told)",
        re.IGNORECASE,
    ),
    re.compile(r"\bN\s*=\s*\d+", re.IGNORECASE),
    re.compile(r"\b\d+%\s+of\s+(?:users|engineers|participants)", re.IGNORECASE),
    re.compile(r"\btestimonials?\s*:", re.IGNORECASE),
    re.compile(r"\b(?:a|one)\s+(?:user|customer|engineer)\s+said\b", re.IGNORECASE),
)

_U0_3_BAN_GROUPS: tuple[tuple[str, ...], ...] = (
    ("github star", "user"),
    ("view", "user"),
    ("ci install", "user"),
    ("duplicate", "user"),
    ("raw usage",),
    ("raw prompt",),
    ("raw completion",),
    ("api key",),
)

_PROHIBITION_WORDS = re.compile(
    r"\b(?:never|must\s+not|must\s+never|forbid(?:den)?|prohibited|not\s+counted)\b",
    re.IGNORECASE,
)


def _markdown_sections(text: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    heading = ""
    body: list[str] = []
    for line in text.splitlines():
        if line.startswith("## "):
            if heading or body:
                sections.append((heading, "\n".join(body)))
            heading = line[3:].strip()
            body = []
        else:
            body.append(line)
    sections.append((heading, "\n".join(body)))
    return sections


def _is_table_separator(line: str) -> bool:
    if not line.startswith("|"):
        return False
    cells = [cell.strip() for cell in line.strip("|").split("|")]
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells)


def audit_u0_1_hypothesis_tags(text: str) -> list[str]:
    """Require explicit hypothesis tagging on every demand-section statement and table row."""
    errors: list[str] = []
    if text.count(HYPOTHESIS_TAG) < 10:
        errors.append(f"expected at least 10 occurrences of {HYPOTHESIS_TAG!r}")

    demand_sections = 0
    for heading, body in _markdown_sections(text):
        lowered = heading.lower()
        if not any(marker in lowered for marker in _DEMAND_HEADING_MARKERS):
            continue
        demand_sections += 1
        lines = body.splitlines()
        index = 0
        while index < len(lines):
            stripped = lines[index].strip()
            if not stripped or stripped.startswith(("#", "```")):
                index += 1
                continue
            if stripped.startswith("|"):
                if _is_table_separator(stripped):
                    index += 1
                    continue
                if index + 1 < len(lines) and _is_table_separator(lines[index + 1].strip()):
                    index += 2
                    continue
                if HYPOTHESIS_TAG not in stripped:
                    errors.append(f"demand table row missing tag: {stripped[:80]!r}")
            elif HYPOTHESIS_TAG not in stripped:
                errors.append(f"demand statement line missing tag: {stripped[:80]!r}")
            index += 1

    if demand_sections < 4:
        errors.append(f"expected at least 4 demand sections, found {demand_sections}")
    return errors


def audit_u0_1_no_fabricated_claims(text: str) -> list[str]:
    errors: list[str] = []
    lowered = text.lower()
    if "no interviews have been conducted" not in lowered:
        errors.append("missing explicit statement that no interviews have been conducted")
    for pattern in _FABRICATED_PATTERNS:
        match = pattern.search(text)
        if match:
            errors.append(f"fabricated/unsupported claim pattern matched: {match.group(0)!r}")
    required_sections = (
        "ai application engineer",
        "job-to-be-done",
        "alternatives",
        "screener",
        "capture sheet",
    )
    for term in required_sections:
        if term not in lowered:
            errors.append(f"missing required U0.1 section/marker: {term!r}")
    return errors


def audit_u0_3(text: str) -> list[str]:
    """Verify explicit measurement definitions, consent, and privacy/counting bans."""
    errors: list[str] = []
    lowered = text.lower()
    for term in (
        "activation",
        "retention",
        "explicit consent",
        "opt-in",
        "privacy",
        "raw usage",
        "raw prompts",
        "raw completions",
        "api keys",
    ):
        if term not in lowered:
            errors.append(f"missing required U0.3 term: {term!r}")

    lines = text.splitlines()
    for group in _U0_3_BAN_GROUPS:
        found = False
        for line in lines:
            line_lower = line.lower()
            if all(term in line_lower for term in group) and _PROHIBITION_WORDS.search(line):
                found = True
                break
        if not found:
            errors.append(f"missing explicit prohibition line covering {group}")
    return errors


def test_u0_1_document_exists_and_passes_honesty_audits() -> None:
    assert U0_1.is_file(), U0_1
    text = U0_1.read_text(encoding="utf-8")
    assert audit_u0_1_hypothesis_tags(text) == []
    assert audit_u0_1_no_fabricated_claims(text) == []


def test_u0_1_negative_control_removing_hypothesis_tag_fails_audit() -> None:
    text = U0_1.read_text(encoding="utf-8")
    assert audit_u0_1_hypothesis_tags(text) == []
    mutant = text.replace(HYPOTHESIS_TAG, "", 1)
    assert mutant != text
    assert audit_u0_1_hypothesis_tags(mutant), "removing a hypothesis tag must fail the audit"


def test_u0_1_mentions_zero_interviews_and_no_fabricated_evidence_inventory() -> None:
    text = U0_1.read_text(encoding="utf-8").lower()
    assert "no interviews have been conducted" in text
    assert "zero fabricated" in text
    assert "u0.2" in text
    assert "not_started" in text or "not started" in text


def test_u0_3_document_exists_and_passes_privacy_ban_audit() -> None:
    assert U0_3.is_file(), U0_3
    text = U0_3.read_text(encoding="utf-8")
    assert audit_u0_3(text) == []
    lowered = text.lower()
    for term in (
        "github stars",
        "views",
        "ci installs",
        "duplicates",
        "raw prompts",
        "completions",
        "api keys",
        "explicit consent",
    ):
        assert term in lowered, term


def test_u0_3_negative_control_removing_a_ban_line_fails_audit() -> None:
    text = U0_3.read_text(encoding="utf-8")
    assert audit_u0_3(text) == []
    lines = text.splitlines()
    mutant_lines = [line for line in lines if "github star" not in line.lower()]
    assert len(mutant_lines) < len(lines)
    assert audit_u0_3("\n".join(mutant_lines)), "removing a ban line must fail the audit"
