"""Static claims and signoff-aware milestone/gate honesty audit (F11/F13/G19/H15)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools.meterproof.claims_audit import audit_claims_texts

ROOT = Path(__file__).resolve().parents[2]

_SIGNED_G6_EXAMPLE = """# G6 Gate Receipt — Example
Status: PASS (owner signed: Example Owner, 2026-12-08)
**Gate status: PASS** (owner signed: Example Owner, 2026-12-08)
**P6 status: PASS**

## Owner block

- **Decision:** PASS
- **Owner:** Example Owner
- **Signature:** Signed in example fixture
- **Date:** 2026-12-08
"""

_UNSIGNED_G6_EXAMPLE = """# G6 Gate Receipt — Example
**Gate status: PENDING_OWNER_SIGNOFF**
**P6 status: IN_PROGRESS**

## Owner block

- **Decision:** ______________________________
- **Owner:** _________________________________
- **Signature:** _____________________________
- **Date:** __________________________________
"""

_SIGNED_G7_EXAMPLE = """# G7 Gate Receipt — Example
Status: PASS (owner signed: Example Owner, 2026-12-09)
**Gate status: PASS**
**P7 status: PASS**

## Owner block

- **Decision:** PASS
- **Owner:** Example Owner
- **Signature:** Signed in example fixture
- **Date:** 2026-12-09
"""

_UNSIGNED_G7_EXAMPLE = """# G7 Gate Receipt — Example
**Gate status: PENDING_OWNER_SIGNOFF**
**P7 status: IN_PROGRESS**

## Owner block

- **Decision:** ______________________________
- **Owner:** _________________________________
- **Signature:** _____________________________
- **Date:** __________________________________
"""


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
    assert any("P6.md" in e for e in errors)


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
        "docs/milestones/core/P6.md": "**Status:** IN_PROGRESS · **Owner:** none",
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


def test_signoff_aware_valid_pairs_pass_with_historical_decoys() -> None:
    # Clean P6 PASS + signed G6 PASS (no historical IN_PROGRESS text)
    p6_clean_signed = _valid_base_texts()
    p6_clean_signed["docs/milestones/core/P6.md"] = "**Status:** PASS · **Owner:** Example Owner\n"
    p6_clean_signed["docs/gates/G6/G6_GATE_RECEIPT.md"] = _SIGNED_G6_EXAMPLE
    assert audit_claims_texts(p6_clean_signed) == []

    # P6 PASS + signed G6 PASS (with historical IN_PROGRESS decoy text)
    p6_signed = _valid_base_texts()
    p6_signed["docs/milestones/core/P6.md"] = (
        "# P6\nSections below that say IN_PROGRESS are historical.\n"
        "P6 IN_PROGRESS; G6 PENDING_OWNER_SIGNOFF.\n"
        "**Status:** PASS · **Evidence:** G6 signed PASS\n"
    )
    p6_signed["docs/gates/G6/G6_GATE_RECEIPT.md"] = (
        _SIGNED_G6_EXAMPLE + "\nHistorical snapshot: PENDING_OWNER_SIGNOFF and IN_PROGRESS.\n"
    )
    assert audit_claims_texts(p6_signed) == []

    # P6 IN_PROGRESS + unsigned G6 (with historical PASS mention in prose)
    p6_unsigned = _valid_base_texts()
    p6_unsigned["docs/milestones/core/P6.md"] = (
        "# P6\nG5 signed PASS earlier.\n**Status:** IN_PROGRESS · **Owner:** none\n"
    )
    p6_unsigned["docs/gates/G6/G6_GATE_RECEIPT.md"] = _UNSIGNED_G6_EXAMPLE
    assert audit_claims_texts(p6_unsigned) == []

    # P7 IN_PROGRESS + unsigned G7, and P7 PASS + signed G7
    p7_unsigned = dict(p6_signed)
    p7_unsigned["docs/milestones/core/P7.md"] = (
        "# P7\nG6 signed PASS earlier.\n**Status:** IN_PROGRESS · **Owner:** Dat\n"
    )
    p7_unsigned["docs/gates/G7/G7_GATE_RECEIPT.md"] = _UNSIGNED_G7_EXAMPLE
    assert audit_claims_texts(p7_unsigned) == []

    p7_signed = dict(p6_signed)
    p7_signed["docs/milestones/core/P7.md"] = "**Status:** PASS · **Owner:** Dat\n"
    p7_signed["docs/gates/G7/G7_GATE_RECEIPT.md"] = _SIGNED_G7_EXAMPLE
    assert audit_claims_texts(p7_signed) == []


def test_signoff_aware_rejects_mismatches_and_historical_decoy_without_header() -> None:
    # Card PASS + unsigned receipt -> error
    card_pass_unsigned = _valid_base_texts()
    card_pass_unsigned["docs/milestones/core/P6.md"] = "**Status:** PASS"
    card_pass_unsigned["docs/gates/G6/G6_GATE_RECEIPT.md"] = _UNSIGNED_G6_EXAMPLE
    assert audit_claims_texts(card_pass_unsigned)

    # Card PASS + missing receipt -> error
    card_pass_no_receipt = _valid_base_texts()
    card_pass_no_receipt["docs/milestones/core/P6.md"] = "**Status:** PASS"
    assert audit_claims_texts(card_pass_no_receipt)

    # Card IN_PROGRESS + signed receipt -> error
    card_prog_signed = _valid_base_texts()
    card_prog_signed["docs/milestones/core/P6.md"] = "**Status:** IN_PROGRESS"
    card_prog_signed["docs/gates/G6/G6_GATE_RECEIPT.md"] = _SIGNED_G6_EXAMPLE
    assert audit_claims_texts(card_prog_signed)

    # Historical IN_PROGRESS prose cannot satisfy P6 PASS + unsigned G6
    decoy = _valid_base_texts()
    decoy["docs/milestones/core/P6.md"] = "Historical note: IN_PROGRESS.\n**Status:** PASS\n"
    decoy["docs/gates/G6/G6_GATE_RECEIPT.md"] = _UNSIGNED_G6_EXAMPLE
    assert audit_claims_texts(decoy)

    # P7 PASS + unsigned G7 -> error, and P7 IN_PROGRESS + signed G7 -> error
    p7_bad_pass = _valid_base_texts()
    p7_bad_pass["docs/milestones/core/P7.md"] = "**Status:** PASS"
    p7_bad_pass["docs/gates/G7/G7_GATE_RECEIPT.md"] = _UNSIGNED_G7_EXAMPLE
    assert audit_claims_texts(p7_bad_pass)

    p7_bad_prog = _valid_base_texts()
    p7_bad_prog["docs/milestones/core/P7.md"] = "**Status:** IN_PROGRESS"
    p7_bad_prog["docs/gates/G7/G7_GATE_RECEIPT.md"] = _SIGNED_G7_EXAMPLE
    assert audit_claims_texts(p7_bad_prog)


@pytest.mark.parametrize(
    "bad_p6_card",
    [
        "# P6\nNo status header at all (IN_PROGRESS only in prose).",
        "Status:",
        "**Status:** UNKNOWN_TOKEN",
        "**Status:** PASS\nStatus: IN_PROGRESS",
        "Status: PASS\nStatus: PASS",
    ],
)
def test_signoff_aware_rejects_absent_malformed_and_duplicate_milestone_headers(
    bad_p6_card: str,
) -> None:
    texts = _valid_base_texts()
    texts["docs/milestones/core/P6.md"] = bad_p6_card
    texts["docs/gates/G6/G6_GATE_RECEIPT.md"] = _SIGNED_G6_EXAMPLE
    assert audit_claims_texts(texts)


@pytest.mark.parametrize(
    "bad_owner_block",
    [
        "",
        "## Owner block\n- **Decision:** PASS\n- **Owner:** TBD\n- **Signature:** ok\n- **Date:** 2026-12-08\n",
        "## Owner block\n- **Decision:** PASS\n- **Owner:** Dat\n- **Signature:** PENDING\n- **Date:** 2026-12-08\n",
        "## Owner block\n- **Decision:** PASS\n- **Owner:** Dat\n- **Signature:** _____\n- **Date:** 2026-12-08\n",
        "## Owner block\n- **Decision:** PASS\n- **Owner:** Dat\n- **Signature:** <sign>\n- **Date:** 2026-12-08\n",
        "## Owner block\n- **Decision:** PASS\n- **Owner:** Dat\n- **Signature:** signed\n- **Date:** not-a-date\n",
        "## Owner block\n- **Decision:** PENDING\n- **Owner:** Dat\n- **Signature:** signed\n- **Date:** 2026-12-08\n",
        "## Owner block\n- **Decision:** PASS\n- **Owner:** Dat\n- **Signature:** ok\n- **Date:** 2026-12-08\n\n## Owner block\n- **Decision:** PASS\n- **Owner:** Dat\n- **Signature:** ok\n- **Date:** 2026-12-08\n",
    ],
)
def test_signoff_aware_rejects_missing_duplicate_or_placeholder_owner_blocks(
    bad_owner_block: str,
) -> None:
    texts = _valid_base_texts()
    texts["docs/milestones/core/P6.md"] = "**Status:** PASS"
    texts["docs/gates/G6/G6_GATE_RECEIPT.md"] = (
        "# G6\nStatus: PASS\n**Gate status: PASS**\n\n" + bad_owner_block
    )
    assert audit_claims_texts(texts)
