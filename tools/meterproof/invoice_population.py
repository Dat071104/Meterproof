"""Derive whole-import event membership inside the freezer's repeatable snapshot."""

from typing import Any


def invoice_population(
    connection: Any, tenant: str, origin: str, cutoff: str, imports: list[str]
) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {key: [] for key in imports}
    rows = connection.execute(
        "SELECT e.invoice_import_id,r.source_event_id FROM meterproof.source_receipts r "
        "JOIN meterproof.source_admissions a USING (tenant_id,source_receipt_id) "
        "JOIN meterproof.outbox_events e USING (tenant_id,source_kind,source_event_id) "
        "WHERE r.tenant_id=%s AND r.origin=%s AND r.source_kind='INVOICE' "
        "AND r.first_observed_at<=%s AND e.invoice_import_id=ANY(%s)",
        (tenant, origin, cutoff, imports),
    ).fetchall()
    for import_id, event_id in rows:
        result[import_id].append(event_id)
    return {key: sorted(set(values)) for key, values in result.items()}


def period_invoice_imports(
    connection: Any, tenant: str, origin: str, billing_period_id: str, cutoff: str
) -> list[str]:
    rows = connection.execute(
        "SELECT DISTINCT i.invoice_import_id FROM meterproof.invoice_imports i "
        "JOIN meterproof.outbox_events e "
        "ON e.tenant_id=i.tenant_id AND e.invoice_import_id=i.invoice_import_id "
        "JOIN meterproof.source_receipts r "
        "ON r.tenant_id=e.tenant_id AND r.source_kind=e.source_kind AND r.source_event_id=e.source_event_id "
        "JOIN meterproof.source_admissions a "
        "ON a.tenant_id=r.tenant_id AND a.source_receipt_id=r.source_receipt_id "
        "WHERE i.tenant_id=%s AND i.origin=%s AND i.billing_period_id=%s "
        "AND r.origin=%s AND r.source_kind='INVOICE' AND r.first_observed_at<=%s "
        "ORDER BY i.invoice_import_id",
        (tenant, origin, billing_period_id, origin, cutoff),
    ).fetchall()
    return [str(row[0]) for row in rows]
