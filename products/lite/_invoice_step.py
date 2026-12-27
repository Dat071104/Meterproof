"""Internal invoice coverage and exclusion step for the Lite engine."""

from __future__ import annotations

from typing import Any

from ._engine_steps import _add_finding, _dedup_invoice
from .adapters import AuditError, InvoiceRow, Policy
from .report import decimal_sum, fmt12
from .store import Store


def process_invoice(
    store: Store,
    rows: list[InvoiceRow],
    *,
    supplied: bool,
    policy: Policy,
    partial_set: set[str],
    findings: list[tuple[str, str, str, str, list[str], str]],
    exclusions: set[str],
    app_logs_covered: bool,
    provider_records_covered: bool,
) -> dict[str, Any]:
    accepted = 0
    excluded = 0
    covered = False
    amount: str | None = None
    matching_ids: list[str] = []
    if not supplied:
        if app_logs_covered and provider_records_covered:
            exclusions.add(
                "No invoice was supplied; verified for app-log, provider and policy checks only."
            )
        else:
            exclusions.add("No invoice was supplied; invoice coverage is not established.")
        return {
            "invoice_covered": covered,
            "invoice_amount": amount,
            "matching_ids": matching_ids,
            "accepted": accepted,
            "excluded": excluded,
        }
    deduped, dups = _dedup_invoice(store, rows)
    excluded += sum(dups.values())
    groups: dict[str, list[InvoiceRow]] = {}
    for row in deduped:
        groups.setdefault(row.invoice_id, []).append(row)
    for invoice_id in sorted(groups):
        group_rows = groups[invoice_id]
        if len({(r.period_start, r.period_end) for r in group_rows}) > 1:
            bad = sorted(group_rows, key=lambda r: r.row_no)[1]
            raise AuditError(
                f"invoice row {bad.row_no} field period_start: "
                "conflicting invoice period for one invoice_id"
            )
        if len({r.invoice_amount_dec for r in group_rows}) > 1:
            bad = sorted(group_rows, key=lambda r: r.row_no)[1]
            raise AuditError(
                f"invoice row {bad.row_no} field invoice_amount: "
                "differing invoice_amount values within one invoice_id"
            )
    outside_ids: set[str] = set()
    overlap_ids: list[str] = []
    for invoice_id in sorted(groups):
        row = groups[invoice_id][0]
        if row.period_end <= policy.period_start or row.period_start >= policy.period_end:
            outside_ids.add(invoice_id)
            excluded += len(groups[invoice_id])
            exclusions.add(
                f"Invoice {invoice_id} lies entirely outside the audit period and was excluded."
            )
        else:
            accepted += len(groups[invoice_id])
            if row.period_start == policy.period_start and row.period_end == policy.period_end:
                matching_ids.append(invoice_id)
            else:
                overlap_ids.append(invoice_id)
    for (invoice_id, line_id), count in sorted(dups.items()):
        exclusions.add(
            f"Invoice line {invoice_id}/{line_id} duplicates an earlier line and was ignored."
        )
        if invoice_id not in outside_ids:
            for _ in range(count):
                _add_finding(
                    findings,
                    "duplicate_ignored",
                    f"Invoice line {invoice_id}/{line_id} duplicates an earlier line and counts once.",
                    "Remove duplicate invoice lines at export time.",
                    [invoice_id, line_id],
                )
    if "invoice" in partial_set:
        exclusions.add("Invoice export is partial; invoice coverage is not established.")
    else:
        reasons: list[str] = []
        if overlap_ids:
            reasons.append(
                "Invoice period overlaps the audit period without matching it; invoice coverage is "
                "not established."
            )
        if not matching_ids and not overlap_ids:
            reasons.append(
                "No invoice matched the declared audit period; invoice coverage is not established."
            )
        for invoice_id in matching_ids:
            group_rows = groups[invoice_id]
            with_line = [r.line_amount_dec is not None for r in group_rows]
            if any(with_line):
                if not all(with_line):
                    reasons.append(
                        f"Invoice {invoice_id} has line_amount on only some lines; invoice coverage "
                        "is not established."
                    )
                else:
                    line_sum = decimal_sum(
                        [r.line_amount_dec for r in group_rows if r.line_amount_dec is not None]
                    )
                    if line_sum != group_rows[0].invoice_amount_dec:
                        reasons.append(
                            f"Invoice {invoice_id} line amounts do not sum to invoice_amount; "
                            "invoice coverage is not established."
                        )
        if reasons:
            exclusions.update(reasons)
        else:
            covered = True
            amount = fmt12(
                decimal_sum(
                    [groups[invoice_id][0].invoice_amount_dec for invoice_id in matching_ids]
                )
            )
    return {
        "invoice_covered": covered,
        "invoice_amount": amount,
        "matching_ids": matching_ids,
        "accepted": accepted,
        "excluded": excluded,
    }
