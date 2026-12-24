"""Fail-closed coverage over a declared sealed scope; no fixture labels are inputs."""

from typing import Any


def evaluate_coverage(
    snapshot: dict[str, Any], rows: list[dict[str, Any]], scope: str
) -> dict[str, Any]:
    manifest = snapshot["source_manifest"]
    declared = manifest["candidate_receipt_ids"].get(scope, [])
    admitted = set(manifest["receipt_ids"])
    exported = {r["source_receipt_id"] for r in snapshot["tables"]["source_receipts"]}
    matching = [r for r in rows if r["case_id"] == scope and r["origin"] == manifest["origin"]]
    unresolved = []
    exclusions = list(manifest.get("source_exclusions", []))
    external = manifest["external_provider_scope"]
    if not declared or not set(declared) <= exported or not admitted <= exported:
        unresolved.append("MISSING_SOURCE_SEGMENT")
    if len(matching) != 1:
        unresolved.append("MISSING_OR_DUPLICATE_CANDIDATE")
    else:
        facts = matching[0]["facts"]
        unresolved.extend(facts.get("unresolved_items", ["MISSING_UNRESOLVED_EVIDENCE"]))
        exclusions.extend(facts.get("source_exclusions", ["MISSING_EXCLUSION_EVIDENCE"]))
        if (
            facts.get("known_provider_spend_usd") is None
            or facts.get("customer_charge_usd") is None
        ):
            unresolved.append("UNKNOWN_MONEY")
    for key in (
        "missing_generation_ids",
        "unknown_attempt_ids",
        "unlinked_provider_generation_ids",
    ):
        if key not in external or external[key]:
            unresolved.append("PROVIDER_SCOPE_" + key)
    imports = {
        r["invoice_import_id"]: r["export_sha256"] for r in snapshot["tables"]["invoice_imports"]
    }
    expected = manifest["invoice_scope"].get("export_sha256_by_import_id")
    if expected is None or any(imports.get(k) != v for k, v in expected.items()):
        unresolved.append("MISSING_INVOICE_SEGMENT")
    coverage = manifest["invoice_scope"].get("coverage_by_import_id", {})
    persisted = {
        r["invoice_import_id"]: r.get("coverage_evidence")
        for r in snapshot["tables"]["invoice_imports"]
    }
    if not expected:
        unresolved.append("ABSENT_INVOICE_COVERAGE")
    period_imports = manifest["invoice_scope"].get("period_import_ids")
    declared_imports = manifest["invoice_scope"].get("import_ids")
    if (
        not isinstance(period_imports, list)
        or not isinstance(declared_imports, list)
        or any(not isinstance(item, str) or not item for item in period_imports)
        or not set(period_imports) <= set(declared_imports)
        or not set(period_imports) <= set(expected or {})
    ):
        unresolved.append("UNDECLARED_INVOICE_IMPORT")
    for import_id, export_hash in (expected or {}).items():
        evidence = coverage.get(import_id)
        if not isinstance(evidence, dict) or evidence != persisted.get(import_id):
            unresolved.append("ABSENT_INVOICE_COVERAGE")
            continue
        sealed = manifest["invoice_scope"].get("event_ids_by_import_id", {}).get(import_id)
        candidate_events = {
            r["source_event_id"]
            for r in snapshot["tables"]["outbox_events"]
            if r.get("invoice_import_id") == import_id
            and r["payload"].get("source_receipt_id") in declared
            and r["payload"].get("source_receipt_id") in admitted
        }
        received_events = {
            item.get("source_event_id") for item in evidence.get("source_timestamps", [])
        }
        if sealed is None or set(sealed) != candidate_events or set(sealed) != received_events:
            unresolved.append("INVOICE_POPULATION_MISMATCH")
        segments = evidence.get("segments", {})
        wanted = segments.get("expected")
        received = segments.get("received")
        if (
            evidence.get("schema") != "meterproof.source-coverage.v1"
            or evidence.get("source_kind") != "INVOICE"
            or evidence.get("origin") != manifest["origin"]
            or evidence.get("file_sha256") != export_hash
            or evidence.get("evidence_state") != "COMPLETE"
            or not isinstance(wanted, list)
            or not wanted
            or not isinstance(received, list)
            or not set(wanted) <= set(received)
            or segments.get("missing") != []
            or evidence.get("exclusions") != []
        ):
            unresolved.append("INCOMPLETE_INVOICE_COVERAGE")
    correction = manifest.get("correction_window_policy")
    if correction != "first-observed-at-as-known-at-cut-v1":
        unresolved.append("UNKNOWN_CORRECTION_POLICY")
    return {
        "manifest_sha256": manifest["manifest_sha256"],
        "passed": not unresolved and not exclusions,
        "receipt_ids": sorted(admitted),
        "declared_receipt_ids": sorted(declared),
        "unresolved_items": sorted(set(unresolved)),
        "source_exclusions": sorted(set(exclusions)),
        "correction_policy": correction,
        "origin": manifest["origin"],
        "scope": scope,
    }
