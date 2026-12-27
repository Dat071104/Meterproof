"""Internal pipeline steps 2-6 and finding accumulation for the Lite engine."""

from __future__ import annotations

from typing import Any

from .adapters import AppRow, AuditError, InvoiceRow, Policy, ProviderRow
from .store import Store, to_us

CATEGORY_ORDER = {
    "invoice_difference": 0,
    "conflicting_link": 1,
    "unattributed_provider_spend": 2,
    "multiple_generations": 3,
    "unlinked_timeout": 4,
    "unlinked_attempt": 5,
    "coverage_gap": 6,
    "outcome_normalized": 7,
    "duplicate_ignored": 8,
    "unlinked_not_billed": 9,
}
SEVERITY_BY_CATEGORY = {
    "invoice_difference": "ERROR",
    "conflicting_link": "WARNING",
    "unattributed_provider_spend": "WARNING",
    "multiple_generations": "WARNING",
    "unlinked_timeout": "WARNING",
    "unlinked_attempt": "WARNING",
    "coverage_gap": "WARNING",
    "outcome_normalized": "INFO",
    "duplicate_ignored": "INFO",
    "unlinked_not_billed": "INFO",
}
PREFIX_BY_CATEGORY = {
    "invoice_difference": "F-INVOICE",
    "conflicting_link": "F-CONFLICT",
    "multiple_generations": "F-MULTIGEN",
    "unlinked_timeout": "F-TIMEOUT",
    "unlinked_attempt": "F-UNLINKED",
    "coverage_gap": "F-COVERAGE",
    "outcome_normalized": "F-NORM",
    "duplicate_ignored": "F-DUP",
    "unlinked_not_billed": "F-NOTBILLED",
}


def _dedup_app(store: Store, rows: list[AppRow]) -> tuple[list[AppRow], dict[str, int]]:
    ordered = sorted(rows, key=lambda r: (r.source_event_id, r.source_receipt_id, r.content_key()))
    store.stage_app(ordered)
    bad = store.query(
        "SELECT source_event_id FROM app_raw GROUP BY source_event_id "
        "HAVING COUNT(DISTINCT content_key) > 1 ORDER BY source_event_id"
    )
    if bad:
        event = str(bad[0][0])
        second = [r for r in ordered if r.source_event_id == event][1]
        raise AuditError(
            f"app_logs row {second.row_no} field source_event_id: "
            "duplicate source_event_id with conflicting content"
        )
    bad_receipt = store.query(
        "SELECT source_receipt_id FROM app_raw GROUP BY source_receipt_id "
        "HAVING COUNT(DISTINCT source_event_id) > 1 ORDER BY source_receipt_id"
    )
    if bad_receipt:
        receipt = str(bad_receipt[0][0])
        second = [r for r in ordered if r.source_receipt_id == receipt][1]
        raise AuditError(
            f"app_logs row {second.row_no} field source_receipt_id: "
            "one source_receipt_id has two source_event_id values"
        )
    keep = store.query(
        "SELECT MIN(row_id) FROM app_raw GROUP BY source_event_id ORDER BY source_event_id"
    )
    dups = {
        str(event): int(count)
        for event, count in store.query(
            "SELECT source_event_id, COUNT(*) - 1 FROM app_raw GROUP BY source_event_id "
            "HAVING COUNT(*) > 1 ORDER BY source_event_id"
        )
    }
    return [ordered[int(item[0]) - 1] for item in keep], dups


def _dedup_provider(
    store: Store, rows: list[ProviderRow]
) -> tuple[list[ProviderRow], dict[str, tuple[int, str]]]:
    ordered = sorted(rows, key=lambda r: (r.source_receipt_id, r.content_key()))
    store.stage_provider(ordered)
    bad = store.query(
        "SELECT source_receipt_id FROM provider_raw GROUP BY source_receipt_id "
        "HAVING COUNT(DISTINCT content_key) > 1 ORDER BY source_receipt_id"
    )
    if bad:
        receipt = str(bad[0][0])
        second = [r for r in ordered if r.source_receipt_id == receipt][1]
        raise AuditError(
            f"provider_records row {second.row_no} field source_receipt_id: "
            "duplicate source_receipt_id with conflicting content"
        )
    keep = store.query(
        "SELECT MIN(row_id) FROM provider_raw GROUP BY source_receipt_id ORDER BY source_receipt_id"
    )
    dups = {
        str(receipt): (int(count), str(generation))
        for receipt, count, generation in store.query(
            "SELECT source_receipt_id, COUNT(*) - 1, MIN(provider_generation_id) "
            "FROM provider_raw GROUP BY source_receipt_id HAVING COUNT(*) > 1 "
            "ORDER BY source_receipt_id"
        )
    }
    return [ordered[int(item[0]) - 1] for item in keep], dups


def _dedup_invoice(
    store: Store, rows: list[InvoiceRow]
) -> tuple[list[InvoiceRow], dict[tuple[str, str], int]]:
    ordered = sorted(rows, key=lambda r: (r.invoice_id, r.invoice_line_id, r.content_key()))
    store.stage_invoice(ordered)
    bad = store.query(
        "SELECT invoice_id, invoice_line_id FROM invoice_raw GROUP BY invoice_id, invoice_line_id "
        "HAVING COUNT(DISTINCT content_key) > 1 ORDER BY invoice_id, invoice_line_id"
    )
    if bad:
        invoice_id, line_id = str(bad[0][0]), str(bad[0][1])
        matches = [r for r in ordered if (r.invoice_id, r.invoice_line_id) == (invoice_id, line_id)]
        raise AuditError(
            f"invoice row {matches[1].row_no} field invoice_line_id: "
            "duplicate line identity with conflicting content"
        )
    keep = store.query(
        "SELECT MIN(row_id) FROM invoice_raw GROUP BY invoice_id, invoice_line_id "
        "ORDER BY invoice_id, invoice_line_id"
    )
    dups = {
        (str(invoice_id), str(line_id)): int(count)
        for invoice_id, line_id, count in store.query(
            "SELECT invoice_id, invoice_line_id, COUNT(*) - 1 FROM invoice_raw "
            "GROUP BY invoice_id, invoice_line_id HAVING COUNT(*) > 1 "
            "ORDER BY invoice_id, invoice_line_id"
        )
    }
    return [ordered[int(item[0]) - 1] for item in keep], dups


def _attempts(
    deduped: list[AppRow], policy: Policy
) -> tuple[dict[str, dict[str, Any]], list[AppRow]]:
    intent: list[AppRow] = []
    grouped: dict[str, list[AppRow]] = {}
    for row in deduped:
        if row.outcome == "REQUEST_INTENT":
            intent.append(row)
        else:
            assert row.provider_attempt_id is not None
            grouped.setdefault(row.provider_attempt_id, []).append(row)
    attempts: dict[str, dict[str, Any]] = {}
    for attempt_id in sorted(grouped):
        rows = grouped[attempt_id]
        logicals = {r.logical_request_id for r in rows}
        if len(logicals) > 1:
            bad = sorted(rows, key=lambda r: r.row_no)[1]
            raise AuditError(
                f"app_logs row {bad.row_no} field logical_request_id: "
                "differing logical_request_id values for one provider_attempt_id"
            )
        normalized: list[tuple[AppRow, str, bool]] = []
        for row in rows:
            if (
                row.outcome == "APP_OBSERVED_FAILURE"
                and row.http_status is None
                and row.provider_generation_id is None
            ):
                normalized.append((row, "UNKNOWN_PROVIDER_OUTCOME", True))
            else:
                normalized.append((row, row.outcome, False))
        outcomes = {item[1] for item in normalized}
        if "APP_OBSERVED_SUCCESS" in outcomes and "APP_OBSERVED_FAILURE" in outcomes:
            bad = sorted(rows, key=lambda r: r.row_no)[1]
            raise AuditError(
                f"app_logs row {bad.row_no} field outcome: "
                "success and failure rows for one provider_attempt_id"
            )
        if "APP_OBSERVED_SUCCESS" in outcomes:
            effective = "APP_OBSERVED_SUCCESS"
        elif "APP_OBSERVED_FAILURE" in outcomes:
            effective = "APP_OBSERVED_FAILURE"
        else:
            effective = "UNKNOWN_PROVIDER_OUTCOME"
        candidates = [row for row, outcome, _ in normalized if outcome == effective]
        occurred = min(candidates, key=lambda r: (r.occurred_at, r.row_no)).occurred_at
        attempts[attempt_id] = {
            "attempt_id": attempt_id,
            "logical_request_id": rows[0].logical_request_id,
            "outcome": effective,
            "occurred_at": occurred,
            "occurred_us": to_us(occurred),
            "hints": {r.provider_generation_id for r in rows if r.provider_generation_id},
            "source_event_ids": {r.source_event_id for r in rows},
            "normalized_event_ids": {
                row.source_event_id for row, _, is_norm in normalized if is_norm
            },
            "rows": rows,
            "in_period": policy.period_start <= occurred < policy.period_end,
        }
    return attempts, intent


def _generations(
    deduped: list[ProviderRow],
) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[ProviderRow]] = {}
    for row in deduped:
        grouped.setdefault(row.provider_generation_id, []).append(row)
    generations: dict[str, dict[str, Any]] = {}
    for generation_id in sorted(grouped):
        rows = grouped[generation_id]
        base = rows[0]
        checks = [
            ("outcome", lambda r: r.outcome),
            ("provider", lambda r: r.provider),
            ("model", lambda r: r.model),
            ("provider_cost_usd", lambda r: r.provider_cost_dec),
        ]
        for field, getter in checks:
            first_value = getter(base)
            for row in rows:
                if getter(row) != first_value:
                    raise AuditError(
                        f"provider_records row {row.row_no} field {field}: "
                        "conflicting value for one provider_generation_id"
                    )
        explicit_ids = {r.provider_attempt_id for r in rows if r.provider_attempt_id is not None}
        if len(explicit_ids) == 1:
            target = next(iter(explicit_ids))
            candidates = [r for r in rows if r.provider_attempt_id == target] or rows
        else:
            candidates = rows
        kept = min(candidates, key=lambda r: r.source_receipt_id)
        observed = min(rows, key=lambda r: (r.observed_at, r.source_receipt_id)).observed_at
        generations[generation_id] = {
            "id": generation_id,
            "rows": rows,
            "kept": kept,
            "extra_rows": [r for r in rows if r is not kept],
            "all_receipts": sorted({r.source_receipt_id for r in rows}),
            "explicit_ids": explicit_ids,
            "conflict_merge": len(explicit_ids) > 1,
            "outcome": base.outcome,
            "cost_text": base.provider_cost_usd,
            "cost_dec": base.provider_cost_dec,
            "observed_at": observed,
            "observed_us": to_us(observed),
        }
    return generations


def _link(
    attempts: dict[str, dict[str, Any]],
    generations: dict[str, dict[str, Any]],
    policy: Policy,
) -> tuple[dict[str, set[str]], dict[str, list[str]]]:
    claims: dict[str, set[str]] = {gid: set(g["explicit_ids"]) for gid, g in generations.items()}
    for attempt_id, attempt in attempts.items():
        for hint in attempt["hints"]:
            if hint in claims:
                claims[hint].add(attempt_id)
    explicit_gens: dict[str, set[str]] = {}
    for gid, generation in generations.items():
        if len(claims[gid]) <= 1 and len(generation["explicit_ids"]) == 1:
            exp_attempt = next(iter(generation["explicit_ids"]))
            if exp_attempt in attempts:
                explicit_gens.setdefault(exp_attempt, set()).add(gid)
    contradicted_attempts: set[str] = set()
    for attempt_id, attempt in attempts.items():
        exp_gens = explicit_gens.get(attempt_id, set())
        if exp_gens and any(hint not in exp_gens for hint in attempt["hints"]):
            contradicted_attempts.add(attempt_id)
    linked_by_attempt: dict[str, list[str]] = {}
    for gid, generation in generations.items():
        claim_set = claims[gid]
        generation["linked_attempt"] = None
        generation["conflict"] = False
        generation["conflict_reason"] = None
        if len(claim_set) > 1 or generation["conflict_merge"]:
            generation["conflict"] = True
            generation["conflict_reason"] = "claims"
        elif len(generation["explicit_ids"]) == 1:
            exp_attempt = next(iter(generation["explicit_ids"]))
            if exp_attempt not in attempts:
                pass
            elif exp_attempt in contradicted_attempts:
                generation["conflict"] = True
                generation["conflict_reason"] = "contradiction"
            else:
                generation["linked_attempt"] = exp_attempt
                linked_by_attempt.setdefault(exp_attempt, []).append(gid)
        elif len(claim_set) == 1:
            claimant = next(iter(claim_set))
            if claimant in attempts:
                if claimant in contradicted_attempts:
                    generation["conflict"] = True
                    generation["conflict_reason"] = "contradiction"
                else:
                    generation["linked_attempt"] = claimant
                    linked_by_attempt.setdefault(claimant, []).append(gid)
        if generation["linked_attempt"] is not None:
            attempt = attempts[generation["linked_attempt"]]
            if attempt["in_period"]:
                generation["in_population"] = True
                generation["unattributed"] = False
                generation["excluded_reason"] = None
            else:
                generation["in_population"] = False
                generation["unattributed"] = False
                generation["excluded_reason"] = (
                    f"Provider record {generation['kept'].source_receipt_id} linked to "
                    f"out-of-period attempt {generation['linked_attempt']} was excluded."
                )
        elif generation["conflict"]:
            in_log = [a for a in claim_set if a in attempts]
            if in_log:
                in_pop = any(attempts[a]["in_period"] for a in in_log)
            else:
                in_pop = policy.period_start <= generation["observed_at"] < policy.period_end
            generation["in_population"] = in_pop
            generation["unattributed"] = (
                in_pop and generation["outcome"] == "PROVIDER_CONFIRMED_BILLED"
            )
            generation["excluded_reason"] = (
                None
                if in_pop
                else f"Conflicted provider generation {gid} was excluded from the audit period."
            )
        else:
            in_pop = policy.period_start <= generation["observed_at"] < policy.period_end
            generation["in_population"] = in_pop
            generation["unattributed"] = (
                in_pop and generation["outcome"] == "PROVIDER_CONFIRMED_BILLED"
            )
            generation["excluded_reason"] = (
                None
                if in_pop
                else (
                    f"Provider record {generation['kept'].source_receipt_id} "
                    "observed outside the audit period was excluded."
                )
            )
    return claims, linked_by_attempt


def _add_finding(
    findings: list[tuple[str, str, str, str, list[str], str]],
    category: str,
    summary: str,
    suggestion: str,
    source_ids: set[str] | list[str],
    *,
    prefix: str | None = None,
) -> None:
    ids = sorted({item for item in source_ids if item})
    findings.append(
        (
            category,
            SEVERITY_BY_CATEGORY[category],
            summary,
            suggestion,
            ids,
            prefix or PREFIX_BY_CATEGORY[category],
        )
    )
