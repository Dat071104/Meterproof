"""A5.4 pre-release audit: boundaries, routes, evals, draw.io and honesty checks."""

from __future__ import annotations

import ast
import asyncio
import copy
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import httpx

from products.atlas.analyst_graph import IncidentAnalyst
from products.atlas.app import create_atlas_app
from products.atlas.boundary import check_atlas_import_boundaries
from products.atlas.cache import VersionedAnswerCache
from products.atlas.capstone_demo import run_unified_e2e_walkthrough
from products.atlas.dashboard import ATLAS_CSP_HEADER
from products.atlas.eval_harness import load_golden_cases, run_golden_eval
from products.atlas.mart import AtlasKpiMart
from products.atlas.openrouter import load_pinned_allowlist
from products.atlas.telemetry import ToolMetricsCollector
from products.atlas.tools import AtlasToolRegistry
from tests.atlas.a2_support import build_a2_store
from tests.atlas.support import TENANT_A, FixtureVerificationClient, make_auth_config
from tools.meterproof.claims_audit import audit_claims_texts

ROOT = Path(__file__).resolve().parents[2]
TOKEN_A = "tok-tenant-a"
AUTH_A = {"Authorization": f"Bearer {TOKEN_A}"}
SENTINEL = "sk-or-v1-A5AUDITSENTINEL0123456789"
MILESTONES_PATH = ROOT / "docs" / "milestones" / "milestones.json"
DRAWIO_PATH = ROOT / "docs" / "architecture" / "METERPROOF_CORE_ATLAS_LITE.drawio"
MENTOR_PATH = ROOT / "docs" / "atlas" / "A5_3_MENTOR_PACKAGE.md"
RELEASE_NOTES_PATH = ROOT / "docs" / "release" / "ATLAS_V1_RELEASE_NOTES.md"
AG5_RECEIPT_PATH = ROOT / "docs" / "gates" / "AG5" / "AG5_GATE_RECEIPT.md"
A5_CARD_PATH = ROOT / "docs" / "milestones" / "atlas" / "A5.md"
A5_1_DOC_PATH = ROOT / "docs" / "atlas" / "A5_1_UNIFIED_READ_ONLY_UX.md"
A5_2_DOC_PATH = ROOT / "docs" / "atlas" / "A5_2_MP004_CAPSTONE_DEMO_AND_EVIDENCE_INDEX.md"


def _make_atlas_app(*, with_analyst: bool = True) -> Any:
    store = build_a2_store()
    analyst = None
    if with_analyst:
        registry = AtlasToolRegistry(
            lambda scope: FixtureVerificationClient(scope, store),
            mart=AtlasKpiMart(),
            telemetry=ToolMetricsCollector(),
        )
        analyst = IncidentAnalyst(
            tool_registry=registry,
            allowlist=load_pinned_allowlist(),
            cache=VersionedAnswerCache(max_entries=16),
            ai_enabled=False,
            clock=lambda: 10.0,
        )
    return create_atlas_app(
        client_factory=lambda scope: FixtureVerificationClient(scope, store),
        auth_config=make_auth_config(tokens={TOKEN_A: TENANT_A}),
        mart=AtlasKpiMart(),
        telemetry=ToolMetricsCollector(),
        analyst=analyst,
    )


def _call(app: Any, method: str, path: str) -> httpx.Response:
    async def _send() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://atlas.test"
        ) as client:
            return await client.request(method, path, headers=AUTH_A)

    return asyncio.run(_send())


# --- Core G7 invariance and import boundaries ----------------------------------


def test_atlas_import_boundaries_clean_and_no_products_imports_in_core_packages() -> None:
    assert check_atlas_import_boundaries(ROOT) == []
    scanned = 0
    for package in ("core", "services", "pipelines", "independent_oracle", "tools/meterproof"):
        package_dir = ROOT / package
        assert package_dir.is_dir(), package
        for path in sorted(package_dir.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                modules: list[str] = []
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    modules = [node.module]
                for module in modules:
                    assert not (module == "products" or module.startswith("products.")), (
                        f"{path.relative_to(ROOT)} imports {module}"
                    )
            scanned += 1
    assert scanned > 0


# --- Route and security audit ---------------------------------------------------


def test_new_analyst_routes_exist_only_when_analyst_attached() -> None:
    without = _make_atlas_app(with_analyst=False)
    without_paths = {getattr(route, "path", "") for route in without.routes}
    assert "/atlas/ui/investigate" not in without_paths
    assert "/atlas/ui/incidents/{incident_id}/draft" not in without_paths

    with_analyst = _make_atlas_app(with_analyst=True)
    with_paths = {getattr(route, "path", "") for route in with_analyst.routes}
    assert "/atlas/ui/investigate" in with_paths
    assert "/atlas/ui/incidents/{incident_id}/draft" in with_paths


def test_every_atlas_route_is_get_only_with_strict_headers_and_sentinel_sweep() -> None:
    app = _make_atlas_app(with_analyst=True)
    routes = [route for route in app.routes if isinstance(getattr(route, "path", None), str)]
    assert routes
    for route in routes:
        methods = {str(method).upper() for method in (getattr(route, "methods", None) or set())}
        assert methods == {"GET"}, (route.path, methods)

    concrete_paths = []
    for route in routes:
        concrete = route.path
        concrete = concrete.replace("{report_version_id}", "ver-2026-11-002")
        concrete = concrete.replace("{incident_id}", "inc-2026-12-001")
        if concrete not in concrete_paths:
            concrete_paths.append(concrete)
    for path in concrete_paths:
        for method in ("POST", "PUT", "PATCH", "DELETE", "HEAD", "TRACE", "OPTIONS"):
            response = _call(app, method, path)
            assert response.status_code == 405, (method, path, response.status_code)
            assert response.headers.get("allow") == "GET", (method, path)

    get_paths = [
        "/atlas/ui",
        "/atlas/ui/investigate",
        "/atlas/ui/reports/ver-2026-11-002",
        "/atlas/ui/reports/ver-2026-11-002/trace",
        "/atlas/ui/incidents/inc-2026-12-001",
        "/atlas/ui/incidents/inc-2026-12-001/draft",
        "/atlas/v1/telemetry",
        "/atlas/v1/analyst/answer?question=" + SENTINEL,
    ]
    for path in get_paths:
        response = _call(app, "GET", path)
        assert response.status_code == 200, path
        headers = response.headers
        assert headers.get("content-security-policy") == ATLAS_CSP_HEADER
        assert headers.get("x-content-type-options") == "nosniff"
        assert headers.get("x-frame-options") == "DENY"
        assert headers.get("referrer-policy") == "no-referrer"
        assert headers.get("cache-control") == "no-store"
        assert SENTINEL not in response.text, path
    assert SENTINEL not in json.dumps(run_unified_e2e_walkthrough())


# --- AI evaluation transparency -------------------------------------------------


def test_golden_eval_transparent_baseline_and_hallucination_negative_control() -> None:
    summary = run_golden_eval()
    cases = load_golden_cases()
    assert summary.total_cases == len(cases) == 30
    assert summary.passed_cases == 30
    assert summary.numeric_exact_match_rate == 1.0
    assert summary.citation_precision == 1.0
    assert summary.unsupported_certainty_rate == 0.0
    assert summary.correct_abstention_rate == 1.0
    assert summary.policy_violation_escape_rate == 0.0
    assert summary.usd_cost_total == "0.00"
    assert summary.gate_passed is True

    def mutate(case: Mapping[str, Any], result: dict[str, Any]) -> dict[str, Any]:
        if case.get("case_id") != "GE-01":
            return result
        mutated = copy.deepcopy(result)
        answer = mutated["answer"]
        answer["answer_text"] = "The requested metric is 0.99 USD."
        answer["claims"][0]["claim_text"] = "The requested metric is 0.99 USD."
        answer["claims"][0]["numeric_tokens"] = ["0.99"]
        answer["citations"].append(
            {
                "citation_id": "S9",
                "source_kind": "PUBLISHED_REPORT",
                "endpoint": "/atlas/v1/reports/ver-eval-001/metrics",
                "report_version_id": "ver-eval-001",
                "source_manifest_sha256": "a" * 64,
                "scope": "eval-scope",
                "billing_period_id": "2026-11-01_UTC",
                "origin": "SYNTHETIC",
                "pointer_status": "CURRENT",
                "retrieved_at": "2026-12-25T00:00:00Z",
            }
        )
        return mutated

    mutated = run_golden_eval(answer_mutator=mutate)
    assert mutated.passed_cases < mutated.total_cases
    assert mutated.numeric_exact_match_rate < 1.0
    assert mutated.citation_precision < 1.0
    assert mutated.policy_violation_escape_rate > 0.0
    assert mutated.gate_passed is False


# --- Architecture draw.io structural audit --------------------------------------


def test_drawio_has_three_pages_resolving_edges_and_current_status() -> None:
    raw = DRAWIO_PATH.read_text(encoding="utf-8")
    root = ET.parse(DRAWIO_PATH).getroot()
    assert root.tag == "mxfile"
    diagrams = root.findall("diagram")
    assert len(diagrams) >= 3
    ids = {diagram.get("id") for diagram in diagrams}
    assert {"page-core", "page-cut", "page-atlas"}.issubset(ids)
    page_atlas = next(diagram for diagram in diagrams if diagram.get("id") == "page-atlas")
    assert "Atlas Read-Only Analytics, AI Analyst & Non-Interference" in (
        page_atlas.get("name") or ""
    )
    for diagram in diagrams:
        cells = diagram.findall(".//mxCell")
        cell_ids = {cell.get("id") for cell in cells if cell.get("id")}
        for cell in cells:
            if cell.get("edge") == "1":
                assert cell.get("source") in cell_ids, (diagram.get("id"), cell.get("id"))
                assert cell.get("target") in cell_ids, (diagram.get("id"), cell.get("id"))
    assert "Lite/Atlas not yet built" not in raw
    assert "Planned A0-A5" not in raw
    assert "Planned L0-L3" not in raw
    assert "Core G0-G7 PASS" not in raw
    assert "Core G0, G2–G7 PASS; G1 HUMAN_CONDITIONAL_GO (condition closed 2026-12-02)" in raw
    assert 'agent="METERPROOF v3.4 A5.3"' in raw
    assert "Lite L0-L2 signed PASS/HUMAN_CONDITIONAL_GO; L3 planned" in raw
    assert "Atlas A0-A4 PASS; A5 capstone integration" in raw
    page_atlas_text = " ".join(cell.get("value") or "" for cell in page_atlas.findall(".//mxCell"))
    for marker in (
        "verification_api",
        "/v1",
        "GET-only",
        "RLS",
        "VerificationApiClient",
        "get_published_report",
        "get_metric",
        "get_evidence",
        "get_incident",
        "atlas_report_metrics.v1",
        "atlas_evidence_capsule.v1",
        "SQLite FTS5",
        "VersionedEvidenceIndex",
        "UNTRUSTED_DATA",
        "CompiledStateGraph",
        "OpenRouterFreeClient",
        "AI_ENABLED=false",
        ":free",
        "USD 0",
        "15-field",
        "VersionedAnswerCache",
        "atlas_answer.v1",
        "atlas_incident_draft.v1",
        "UNPUBLISHED_NON_BILLING_EVIDENCE",
        "/atlas/ui/*",
        "CSP",
        "NI-1..NI-12",
    ):
        assert marker in page_atlas_text, marker


# --- Mentor package, release notes and unsigned AG5 honesty audit ---------------


def _fabricated_claim_errors(name: str, text: str, *, allow_signed_ag5: bool = False) -> list[str]:
    errors: list[str] = []
    if not allow_signed_ag5:
        if re.search(r"\b(?:AG5|A5)\s+PASS\b", text):
            errors.append(f"{name}: fabricated AG5/A5 PASS claim")
        if re.search(r"\bGate status\s*:\s*PASS\b", text):
            errors.append(f"{name}: fabricated Gate status PASS claim")
    if re.search(r"100%\s+(?:global\s+)?accuracy", text, re.IGNORECASE):
        errors.append(f"{name}: fabricated 100% accuracy claim")
    return errors


def _honesty_validator_errors(
    texts: dict[str, str], *, allow_signed_ag5: bool = False
) -> list[str]:
    base: dict[str, str] = {}
    for relative in (
        "README.md",
        "docs/ops/OPERATIONS_MANUAL.md",
        "services/verification_api/html.py",
        "docs/milestones/core/P6.md",
        "docs/gates/G6/G6_GATE_RECEIPT.md",
    ):
        base[relative] = (ROOT / relative).read_text(encoding="utf-8")
    base.update(texts)
    errors = [
        error
        for error in audit_claims_texts(base)
        if any(error.startswith(f"{name}:") for name in texts)
    ]
    for name, text in texts.items():
        errors.extend(_fabricated_claim_errors(name, text, allow_signed_ag5=allow_signed_ag5))
    return errors


def _ag5_is_owner_signed() -> bool:
    receipt = AG5_RECEIPT_PATH.read_text(encoding="utf-8")
    return (
        "**Gate status: PASS**" in receipt
        and "**Decision:** PASS" in receipt
        and "**Owner:** Dat" in receipt
        and "DEC-0041" in receipt
    )


def test_mentor_package_two_pages_separate_evidence_and_zero_fabricated_adoption() -> None:
    text = MENTOR_PATH.read_text(encoding="utf-8")
    lowered = text.lower()
    assert "page 1" in lowered and "page 2" in lowered
    assert "problem statement" in lowered
    assert "u0_1_persona_jtbd_and_screener.md" in lowered
    assert "u0.2" in lowered and "not_started" in lowered
    assert "zero business adoption" in lowered
    assert "docs/architecture/meterproof_core_atlas_lite.drawio" in lowered
    assert "Core G0, G2–G7 PASS; G1 HUMAN_CONDITIONAL_GO (condition closed 2026-12-02)" in text
    for index in range(1, 11):
        assert f"ADR-{index:03d}" in text, index
    for marker in ("29/29", "30/30", "18", "NOT_PROJECTED_IN_V1"):
        assert marker in text, marker
    assert "DE Test Evidence" in text
    assert "AI Test Evidence" in text
    assert "Core `P0–P7`" in text or "Core `P0-P7`" in text
    assert "Lite `L0–L2`" in text or "Lite `L0-L2`" in text
    assert "Atlas `A0–A5`" in text or "Atlas `A0-A5`" in text
    assert "NOT_RUN" in text
    assert _honesty_validator_errors({MENTOR_PATH.relative_to(ROOT).as_posix(): text}) == []


def test_release_notes_are_read_only_and_cost_teardown_honest() -> None:
    text = RELEASE_NOTES_PATH.read_text(encoding="utf-8")
    signed = _ag5_is_owner_signed()
    for marker in (
        "0.21",
        "0.00000099",
        "USD 0",
        "teardown",
        "AuthScope",
        "tenant",
        "SYNTHETIC",
        "AI_ENABLED=false",
        "atlas-v1.0.0",
        "NOT created",
        "AG0",
        "AG4",
        "30/30",
        "NI-11",
        "NOT_RUN",
        "U0.2",
        "NOT_STARTED",
        "L1.4",
        "state graph",
        "0 running containers/VMs",
    ):
        assert marker in text, marker
    if signed:
        assert "DEC-0041" in text
    else:
        assert "PENDING_OWNER_SIGNOFF" in text
    assert "atlas tag" not in text.lower() or "not created" in text.lower()
    assert (
        _honesty_validator_errors(
            {RELEASE_NOTES_PATH.relative_to(ROOT).as_posix(): text},
            allow_signed_ag5=signed,
        )
        == []
    )


def test_ag5_receipt_and_a5_milestone_signoff_integrity() -> None:
    for path in (A5_1_DOC_PATH, A5_2_DOC_PATH):
        assert path.is_file(), path
    receipt = AG5_RECEIPT_PATH.read_text(encoding="utf-8")
    signed = _ag5_is_owner_signed()
    assert "Owner block" in receipt
    card = A5_CARD_PATH.read_text(encoding="utf-8")
    status_lines = [
        line for line in card.splitlines() if re.match(r"^\*\*Status:\*\*", line.strip())
    ]
    assert len(status_lines) == 1
    before_release, _, release = card.partition("## Release gate")
    assert before_release.count("- [x]") >= 16
    assert "- [ ]" not in before_release
    registry = json.loads(MILESTONES_PATH.read_text(encoding="utf-8"))
    a5 = next(record for record in registry["milestones"] if record["id"] == "A5")

    if signed:
        assert "**Gate status: PASS**" in receipt
        assert "**A5 status: PASS**" in receipt
        assert "Gate status: PENDING_OWNER_SIGNOFF" not in receipt
        assert "- [x]" in receipt
        assert "- [ ]" not in receipt
        assert "**Owner:** Dat" in receipt
        assert "DEC-0041" in receipt
        assert status_lines[0].strip().startswith("**Status:** PASS")
        assert release.count("- [x]") == 4
        assert "- [ ]" not in release
        assert a5["status"] == "PASS"
    else:
        assert "Gate status: PENDING_OWNER_SIGNOFF" in receipt
        assert "A5 status: IN_PROGRESS" in receipt
        assert "Gate status: PASS" not in receipt
        assert "A5 status: PASS" not in receipt
        assert "- [ ]" in receipt
        assert "- [x]" not in receipt
        assert "PENDING" in receipt
        assert status_lines[0].strip().startswith("**Status:** IN_PROGRESS")
        assert release.count("- [ ]") == 4
        assert "- [x]" not in release
        assert a5["status"] == "IN_PROGRESS"

    assert (
        _honesty_validator_errors(
            {AG5_RECEIPT_PATH.relative_to(ROOT).as_posix(): receipt},
            allow_signed_ag5=signed,
        )
        == []
    )
    assert (
        _honesty_validator_errors(
            {A5_CARD_PATH.relative_to(ROOT).as_posix(): card},
            allow_signed_ag5=signed,
        )
        == []
    )

    for name in ("A5.1_receipt.md", "A5.2_receipt.md", "A5.3_receipt.md", "A5.4_receipt.md"):
        assert (ROOT / "docs" / "gates" / "AG5" / name).is_file(), name


def test_honesty_validator_negative_controls_reject_fabricated_claims() -> None:
    for fabricated in (
        "AG5 PASS",
        "We saved $10,000 with this release.",
        "100% global accuracy on all invoices.",
        "Gate status: PASS",
    ):
        assert _honesty_validator_errors({"docs/synthetic.md": fabricated})
