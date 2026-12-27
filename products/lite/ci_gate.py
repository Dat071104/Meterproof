"""CI verification gate producing honest JSON/SARIF/JUnit outputs (L2.3)."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any

from .adapters import AuditError
from .report import to_json_bytes

FAIL_ON_CHOICES = ("mismatch", "incomplete", "undetermined", "any-non-verified")
DEFAULT_FAIL_ON = ("any-non-verified",)
GATE_JSON_SCHEMA_VERSION = "meterproof.lite_gate_result.v1"
VERIFIED_VERDICT = "VERIFIED_LOCAL_SCOPE"
VERDICT_FAILURE_CHOICES = {
    "MISMATCH": "mismatch",
    "INCOMPLETE": "incomplete",
    "UNDETERMINED": "undetermined",
}
SEVERITY_LEVELS = {"ERROR": "error", "WARNING": "warning", "INFO": "note"}
VERDICT_LEVELS = {"MISMATCH": "error", "INCOMPLETE": "warning", "UNDETERMINED": "warning"}


@dataclass(frozen=True)
class GateDecision:
    business_verdict: str
    verified: bool
    not_verified: bool
    label: str
    passed: bool
    exit_code: int
    policy_tripped: bool
    fail_on: tuple[str, ...]


def parse_fail_on(values: list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    if values is None:
        return DEFAULT_FAIL_ON
    parsed: list[str] = []
    for value in values:
        if not isinstance(value, str):
            raise AuditError("fail-on: unsupported policy")
        for token in value.split(","):
            cleaned = token.strip()
            if not cleaned:
                raise AuditError("fail-on: unsupported policy")
            if cleaned not in FAIL_ON_CHOICES:
                raise AuditError("fail-on: unsupported policy")
            if cleaned not in parsed:
                parsed.append(cleaned)
    if not parsed:
        raise AuditError("fail-on: unsupported policy")
    return tuple(parsed)


def _label_for(verdict: str) -> str:
    if verdict == VERIFIED_VERDICT:
        return VERIFIED_VERDICT
    if verdict in ("INCOMPLETE", "UNDETERMINED"):
        return f"NOT VERIFIED ({verdict}, unknown != 0)"
    return f"NOT VERIFIED ({verdict})"


def _policy_tripped(verdict: str, fail_on: tuple[str, ...]) -> bool:
    if verdict == VERIFIED_VERDICT:
        return False
    if "any-non-verified" in fail_on:
        return True
    choice = VERDICT_FAILURE_CHOICES.get(verdict)
    return choice is not None and choice in fail_on


def evaluate_gate(
    report: dict[str, Any], *, fail_on: tuple[str, ...] | list[str] = DEFAULT_FAIL_ON
) -> GateDecision:
    normalized = parse_fail_on(list(fail_on))
    verdict = str(report.get("business_verdict", ""))
    if verdict not in (VERIFIED_VERDICT, "MISMATCH", "INCOMPLETE", "UNDETERMINED"):
        raise AuditError("gate: unsupported report verdict")
    verified = verdict == VERIFIED_VERDICT
    tripped = _policy_tripped(verdict, normalized)
    return GateDecision(
        business_verdict=verdict,
        verified=verified,
        not_verified=not verified,
        label=_label_for(verdict),
        passed=not tripped,
        exit_code=1 if tripped else 0,
        policy_tripped=tripped,
        fail_on=normalized,
    )


def gate_json_bytes(report: dict[str, Any], decision: GateDecision) -> bytes:
    document = {
        "schema_version": GATE_JSON_SCHEMA_VERSION,
        "guarantee_tier": report["guarantee_tier"],
        "core_streaming_replay_executed": report["core_streaming_replay_executed"],
        "origin": report["origin"],
        "business_verdict": decision.business_verdict,
        "verdict": decision.business_verdict,
        "label": decision.label,
        "verified": decision.verified,
        "not_verified": decision.not_verified,
        "passed": decision.passed,
        "gate_passed": decision.passed,
        "policy_tripped": decision.policy_tripped,
        "exit_code": decision.exit_code,
        "fail_on": list(decision.fail_on),
        "coverage": report["coverage"],
        "totals": report["totals"],
        "findings": report["findings"],
        "audit_report": report,
        "report": report,
    }
    return (json.dumps(document, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _sarif_message_for_finding(finding: dict[str, Any]) -> str:
    severity = str(finding.get("severity", ""))
    category = str(finding.get("category", ""))
    finding_id = str(finding.get("finding_id", ""))
    suggestion = str(finding.get("suggestion", ""))
    return f"{severity}: {category} ({finding_id}): {suggestion}"


def sarif_document(report: dict[str, Any], decision: GateDecision) -> dict[str, Any]:
    rules: list[dict[str, Any]] = []
    seen_rules: set[str] = set()
    verdict_rule = f"MP-VERDICT-{decision.business_verdict}"
    rules.append(
        {
            "id": verdict_rule,
            "name": verdict_rule,
            "shortDescription": {"text": f"Lite gate verdict rule {decision.business_verdict}"},
            "defaultConfiguration": {
                "level": VERDICT_LEVELS.get(decision.business_verdict, "note")
            },
            "properties": {"kind": "verdict"},
        }
    )
    seen_rules.add(verdict_rule)
    results: list[dict[str, Any]] = [
        {
            "ruleId": verdict_rule,
            "level": VERDICT_LEVELS.get(decision.business_verdict, "note"),
            "message": {"text": decision.label},
            "properties": {
                "business_verdict": decision.business_verdict,
                "verified": decision.verified,
                "not_verified": decision.not_verified,
                "gate_passed": decision.passed,
                "exit_code": decision.exit_code,
                "guarantee_tier": report["guarantee_tier"],
                "core_streaming_replay_executed": False,
            },
        }
    ]
    for finding in report["findings"]:
        category = str(finding["category"])
        if category not in seen_rules:
            rules.append(
                {
                    "id": category,
                    "name": category,
                    "shortDescription": {"text": f"Lite finding category {category}"},
                    "defaultConfiguration": {
                        "level": SEVERITY_LEVELS.get(str(finding["severity"]), "note")
                    },
                    "properties": {"kind": "finding", "severity": finding["severity"]},
                }
            )
            seen_rules.add(category)
        results.append(
            {
                "ruleId": category,
                "level": SEVERITY_LEVELS.get(str(finding["severity"]), "note"),
                "message": {"text": _sarif_message_for_finding(finding)},
                "properties": {
                    "finding_id": finding["finding_id"],
                    "category": finding["category"],
                    "severity": finding["severity"],
                },
            }
        )
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "meterproof-lite-gate",
                        "version": report["generator_version"],
                        "rules": rules,
                    }
                },
                "results": results,
                "properties": {
                    "business_verdict": decision.business_verdict,
                    "verified": decision.verified,
                    "not_verified": decision.not_verified,
                    "gate_passed": decision.passed,
                    "fail_on": list(decision.fail_on),
                    "guarantee_tier": report["guarantee_tier"],
                    "core_streaming_replay_executed": False,
                },
            }
        ],
    }


def sarif_bytes(report: dict[str, Any], decision: GateDecision) -> bytes:
    return (
        json.dumps(sarif_document(report, decision), indent=2, ensure_ascii=False) + "\n"
    ).encode("utf-8")


def junit_bytes(report: dict[str, Any], decision: GateDecision) -> bytes:
    findings = report["findings"]
    tests = len(findings) + 1
    failures = 1 if decision.policy_tripped else 0
    root = ET.Element(
        "testsuites",
        {
            "name": "meterproof-lite",
            "tests": str(tests),
            "failures": str(failures),
            "errors": "0",
        },
    )
    suite = ET.SubElement(
        root,
        "testsuite",
        {
            "name": "meterproof-lite-gate",
            "tests": str(tests),
            "failures": str(failures),
            "errors": "0",
            "skipped": "0",
            "time": "0",
        },
    )
    properties = ET.SubElement(suite, "properties")
    for name, value in (
        ("business_verdict", decision.business_verdict),
        ("verified", "true" if decision.verified else "false"),
        ("not_verified", "true" if decision.not_verified else "false"),
        ("gate_passed", "true" if decision.passed else "false"),
        ("fail_on", ",".join(decision.fail_on)),
        ("guarantee_tier", str(report["guarantee_tier"])),
        ("core_streaming_replay_executed", "false"),
    ):
        ET.SubElement(properties, "property", {"name": name, "value": value})
    for finding in findings:
        case = ET.SubElement(
            suite,
            "testcase",
            {
                "classname": "meterproof.lite.findings",
                "name": f"{finding['category']} {finding['finding_id']}",
            },
        )
        output = ET.SubElement(case, "system-out")
        output.text = str(finding["suggestion"])
    verdict_case = ET.SubElement(
        suite,
        "testcase",
        {"classname": "meterproof.lite.verdict", "name": decision.label},
    )
    if decision.policy_tripped:
        failure = ET.SubElement(
            verdict_case,
            "failure",
            {
                "type": "GATE_POLICY_TRIPPED",
                "message": (f"{decision.label}; gate policy tripped: {','.join(decision.fail_on)}"),
            },
        )
        failure.text = decision.label
    else:
        output = ET.SubElement(verdict_case, "system-out")
        output.text = f"{decision.label}; gate_passed=true; core_streaming_replay_executed=false"
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"


def gate_summary(report: dict[str, Any], decision: GateDecision) -> str:
    return (
        f"gate_passed={str(decision.passed).lower()} exit={decision.exit_code} "
        f"business_verdict={decision.business_verdict} "
        f"verified={str(decision.verified).lower()} "
        f"not_verified={str(decision.not_verified).lower()} "
        f"label={decision.label} findings={len(report['findings'])} "
        f"fail_on={','.join(decision.fail_on)}"
    )


def validate_report_shape(report: dict[str, Any]) -> None:
    if not isinstance(report, dict) or "business_verdict" not in report:
        raise AuditError("gate: invalid audit report")
    to_json_bytes(report)
