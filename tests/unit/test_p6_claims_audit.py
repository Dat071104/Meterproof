"""Static claims and topology honesty audit across public docs, receipts, and UI HTML (F11/F13/G19)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

FORBIDDEN_UNSUPPORTED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b99\.9+%\s*(?:uptime|sla|availability)\b", re.IGNORECASE),
    re.compile(r"\b24/7\s+production\s+deployment\b", re.IGNORECASE),
    re.compile(r"\bcontinuous\s+24/7\s+flink\s+cluster\b", re.IGNORECASE),
    re.compile(r"\bpublic\s+cloud\s+production\s+url\b", re.IGNORECASE),
    re.compile(r"\bsaved\s+\$\d+", re.IGNORECASE),
    re.compile(r"sk-or-v1-[a-zA-Z0-9]{10,}"),
)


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
        for pattern in FORBIDDEN_UNSUPPORTED_PATTERNS:
            if pattern.search(body):
                errors.append(f"{name}: matches forbidden unsupported claim {pattern.pattern}")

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
