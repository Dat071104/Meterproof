"""Local audit engine orchestrating L0.2 pipeline steps 7-10 (L1.2)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from ._engine_steps import (
    CATEGORY_ORDER,
    _add_finding,
    _attempts,
    _dedup_app,
    _dedup_provider,
    _generations,
    _link,
)
from ._invoice_step import process_invoice
from .adapters import (
    AuditError,
    InvoiceRow,
    parse_app_logs,
    parse_invoice,
    parse_policy,
    parse_provider_records,
)
from .report import (
    build_inputs,
    build_report,
    charge_amount,
    check_report_amount,
    decimal_sum,
    exit_code_for,
    finalize_findings,
    fmt2,
    fmt12,
)
from .store import open_store


def audit_files(
    *,
    app_logs_path: str,
    provider_records_path: str,
    policy_path: str,
    invoice_path: str | None = None,
    partial: tuple[str, ...] | list[str] = (),
    origin: str = "USER_LOCAL_EXPORT",
    store_backend: str = "auto",
) -> tuple[dict[str, Any], int]:
    """Run the local audit pipeline and return a schema-valid report and exit code."""
    partial_set = set(partial)
    if "invoice" in partial_set and invoice_path is None:
        raise AuditError("invoice: --partial invoice requires --invoice")
    policy, policy_sha = parse_policy(policy_path)
    app_rows, app_sha = parse_app_logs(app_logs_path)
    provider_rows, provider_sha = parse_provider_records(provider_records_path)
    invoice_supplied = invoice_path is not None
    invoice_rows: list[InvoiceRow] = []
    invoice_sha = ""
    if invoice_path is not None:
        invoice_rows, invoice_sha = parse_invoice(invoice_path)

    store = open_store(store_backend)
    try:
        findings: list[tuple[str, str, str, str, list[str], str]] = []
        exclusions: set[str] = set()

        # App logs: dedup, normalize, coalesce, period filter.
        deduped_app, app_dups = _dedup_app(store, app_rows)
        attempts, intent_rows = _attempts(deduped_app, policy)
        app_dup_total = sum(app_dups.values())
        event_to_row = {r.source_event_id: r for r in deduped_app}
        for event_id, count in sorted(app_dups.items()):
            exclusions.add(
                f"App-log row for event {event_id} duplicates source_event_id and was ignored."
            )
            row = event_to_row.get(event_id)
            if row is not None and row.outcome != "REQUEST_INTENT" and row.provider_attempt_id:
                attempt = attempts.get(row.provider_attempt_id)
                if attempt is not None and attempt["in_period"]:
                    for _ in range(count):
                        _add_finding(
                            findings,
                            "duplicate_ignored",
                            f"App-log event {event_id} repeats source_event_id and counts once.",
                            "Remove duplicate app-log redeliveries at export time.",
                            [row.provider_attempt_id, event_id],
                        )
        for row in intent_rows:
            exclusions.add(
                f"REQUEST_INTENT row {row.source_event_id} was excluded from attempt population."
            )
        in_period_attempts: list[dict[str, Any]] = []
        app_accepted = 0
        app_excluded = app_dup_total + len(intent_rows)
        for attempt_id in sorted(attempts):
            attempt = attempts[attempt_id]
            if attempt["in_period"]:
                in_period_attempts.append(attempt)
                app_accepted += len(attempt["rows"])
            else:
                app_excluded += len(attempt["rows"])
                exclusions.add(
                    f"Out-of-period attempt {attempt_id} was excluded from the audit period."
                )
        app_has_usable = bool(in_period_attempts)
        store.stage_attempts(
            [
                (
                    a["attempt_id"],
                    a["logical_request_id"],
                    a["outcome"],
                    a["occurred_us"],
                    1 if a["in_period"] else 0,
                    ",".join(sorted(a["hints"])),
                )
                for a in sorted(attempts.values(), key=lambda item: item["attempt_id"])
            ]
        )
        app_units_row = store.query(
            "SELECT COUNT(DISTINCT logical_request_id) FROM attempts "
            "WHERE in_period = 1 AND effective_outcome = 'APP_OBSERVED_SUCCESS'"
        )
        billable_units = int(app_units_row[0][0]) if app_has_usable else None
        customer_charge = (
            fmt2(charge_amount(billable_units, policy.unit_price_dec))
            if billable_units is not None
            else None
        )
        check_report_amount(
            customer_charge,
            "policy row 1 field unit_price: computed customer charge is too large for the report",
        )
        app_logs_covered = app_has_usable and "app-logs" not in partial_set
        if not app_has_usable:
            exclusions.add(
                "App-log export had no usable in-period rows; app-log coverage is not established."
            )
        if "app-logs" in partial_set:
            exclusions.add("App-log export is partial; app-log coverage is not established.")

        # Provider records: dedup, merge generation, link, period filter.
        deduped_provider, provider_dups = _dedup_provider(store, provider_rows)
        generations = _generations(deduped_provider)
        _claims, linked_by_attempt = _link(attempts, generations, policy)
        provider_accepted = 0
        for gid in sorted(generations):
            generation = generations[gid]
            kept_receipt = generation["kept"].source_receipt_id
            if generation["in_population"]:
                provider_accepted += 1
                for extra in generation["extra_rows"]:
                    if not generation["conflict_merge"]:
                        _add_finding(
                            findings,
                            "duplicate_ignored",
                            f"Provider record {extra.source_receipt_id} repeats generation {gid} "
                            "with equal outcome and cost; it counts once using the known attempt ID.",
                            "Keep one canonical provider record per generation and remove duplicate "
                            "redeliveries at export time.",
                            [gid, extra.source_receipt_id],
                        )
                    exclusions.add(
                        f"Provider record {extra.source_receipt_id} duplicates generation {gid} "
                        "and was ignored."
                        if not generation["conflict_merge"]
                        else f"Provider record {extra.source_receipt_id} collapsed into conflicting "
                        f"generation {gid} and was excluded."
                    )
                if generation["conflict"]:
                    reason = (
                        f"Generation {gid} conflicts with an app hint because none of its explicitly "
                        "linked generations equals the hint; no link is made."
                        if generation["conflict_reason"] == "contradiction"
                        else f"Generation {gid} is claimed by more than one attempt; no link is made."
                    )
                    _add_finding(
                        findings,
                        "conflicting_link",
                        reason,
                        "Reconcile the provider generation and attempt identifiers with the source "
                        "systems before attributing the charge.",
                        [gid, *generation["all_receipts"]],
                    )
                    if generation["outcome"] == "PROVIDER_CONFIRMED_BILLED":
                        _add_finding(
                            findings,
                            "unattributed_provider_spend",
                            f"Billed provider record {kept_receipt} for generation {gid} has no "
                            "unambiguous linked attempt and remains unattributed.",
                            "Resolve the conflicting attempt link or review the unattributed provider "
                            "spend separately.",
                            [gid, *generation["all_receipts"]],
                            prefix="F-UNATTR",
                        )
                elif generation["linked_attempt"] is None:
                    if generation["outcome"] == "PROVIDER_CONFIRMED_BILLED":
                        _add_finding(
                            findings,
                            "unattributed_provider_spend",
                            f"Billed provider generation {gid} has no linked app attempt and remains "
                            "unattributed.",
                            "Supply an explicit provider_attempt_id or review the unattributed provider "
                            "spend separately.",
                            [gid, kept_receipt],
                            prefix="F-ORPHAN",
                        )
                    else:
                        _add_finding(
                            findings,
                            "unlinked_not_billed",
                            f"Provider generation {gid} is confirmed not billed and has no linked "
                            "app attempt.",
                            "Keep provider evidence for the confirmed zero spend or supply an explicit "
                            "provider_attempt_id.",
                            [gid, kept_receipt],
                        )
            else:
                exclusions.add(generation["excluded_reason"])
                for extra in generation["extra_rows"]:
                    exclusions.add(
                        f"Provider record {extra.source_receipt_id} collapsed into excluded "
                        f"generation {gid} and was excluded."
                    )
        for receipt, (count, gid) in sorted(provider_dups.items()):
            exclusions.add(
                f"Provider record {receipt} duplicates source_receipt_id {receipt} and was ignored."
            )
            generation_opt = generations.get(gid)
            if generation_opt is not None and generation_opt["in_population"]:
                for _ in range(count):
                    _add_finding(
                        findings,
                        "duplicate_ignored",
                        f"Provider record {receipt} repeats source_receipt_id for generation {gid} "
                        "and was ignored.",
                        "Keep one canonical provider record per generation and remove duplicate "
                        "redeliveries at export time.",
                        [gid, receipt],
                    )
        provider_has_usable = any(g["in_population"] for g in generations.values())
        provider_records_covered = provider_has_usable and "provider-records" not in partial_set
        if not provider_has_usable:
            exclusions.add(
                "Provider export had no usable in-period rows; provider coverage is not established."
            )
        if "provider-records" in partial_set:
            exclusions.add("Provider export is partial; provider coverage is not established.")
        store.stage_generations(
            [
                (
                    gid,
                    g["outcome"],
                    g["cost_text"],
                    g["observed_us"],
                    g["kept"].source_receipt_id,
                    1 if g["in_population"] else 0,
                    1 if g["unattributed"] else 0,
                    1 if g["conflict"] else 0,
                )
                for gid, g in sorted(generations.items())
            ]
        )
        known_rows = store.query(
            "SELECT cost_text FROM generations WHERE in_population = 1 "
            "AND outcome = 'PROVIDER_CONFIRMED_BILLED' ORDER BY generation_id"
        )
        unattr_rows = store.query(
            "SELECT cost_text FROM generations WHERE in_population = 1 "
            "AND outcome = 'PROVIDER_CONFIRMED_BILLED' AND unattributed = 1 ORDER BY generation_id"
        )
        if provider_has_usable:
            known_spend = fmt12(decimal_sum([Decimal(str(row[0])) for row in known_rows]))
            unattributed_spend = fmt12(decimal_sum([Decimal(str(row[0])) for row in unattr_rows]))
        else:
            known_spend = None
            unattributed_spend = None
        check_report_amount(
            known_spend,
            "provider_records field provider_cost_usd: total provider spend is too large for the report",
        )
        check_report_amount(
            unattributed_spend,
            "provider_records field provider_cost_usd: unattributed provider spend is too large for the report",
        )
        provider_excluded = len(provider_rows) - provider_accepted

        invoice_result = process_invoice(
            store,
            invoice_rows,
            supplied=invoice_supplied,
            policy=policy,
            partial_set=partial_set,
            findings=findings,
            exclusions=exclusions,
            app_logs_covered=app_logs_covered,
            provider_records_covered=provider_records_covered,
        )
        invoice_accepted = invoice_result["accepted"]
        invoice_excluded = invoice_result["excluded"]
        invoice_covered = invoice_result["invoice_covered"]
        invoice_amount = invoice_result["invoice_amount"]
        matching_ids = invoice_result["matching_ids"]
        check_report_amount(
            invoice_amount,
            "invoice field invoice_amount: total invoice amount is too large for the report",
        )

        # Attempt-level findings and coverage gaps.
        unlinked_timeouts = 0
        for attempt in in_period_attempts:
            attempt_id = attempt["attempt_id"]
            linked = linked_by_attempt.get(attempt_id, [])
            if linked:
                if len(linked) > 1:
                    ids: set[str] = set()
                    for gid in linked:
                        ids.add(gid)
                        ids.add(generations[gid]["kept"].source_receipt_id)
                    _add_finding(
                        findings,
                        "multiple_generations",
                        f"Attempt {attempt_id} is linked to {len(linked)} distinct provider "
                        "generations; each billed generation counts once.",
                        "Confirm the attempt-to-generation linkage and reconcile multiple provider "
                        "generations.",
                        ids,
                    )
            else:
                if attempt["outcome"] == "UNKNOWN_PROVIDER_OUTCOME":
                    unlinked_timeouts += 1
                    _add_finding(
                        findings,
                        "unlinked_timeout",
                        f"Timed-out attempt {attempt_id} has no linked provider record; its cost "
                        "remains unknown.",
                        "Obtain provider-side evidence or review the timeout manually; never treat "
                        "it as zero cost.",
                        [attempt_id, *attempt["source_event_ids"]],
                    )
                else:
                    _add_finding(
                        findings,
                        "unlinked_attempt",
                        f"Attempt {attempt_id} has no valid provider link and is not priced as zero.",
                        "Obtain provider-side evidence that unambiguously links this attempt to a "
                        "provider generation.",
                        [attempt_id, *attempt["source_event_ids"]],
                    )
            if attempt["normalized_event_ids"]:
                _add_finding(
                    findings,
                    "outcome_normalized",
                    f"Statusless failure row(s) {', '.join(sorted(attempt['normalized_event_ids']))} "
                    f"for attempt {attempt_id} were normalized to UNKNOWN_PROVIDER_OUTCOME.",
                    "Include http_status or provider_generation_id on app failure rows so "
                    "normalization is not required.",
                    [attempt_id, *attempt["normalized_event_ids"]],
                )

        gap_roles: list[str] = []
        if not app_logs_covered:
            gap_roles.append("app_logs")
        if not provider_records_covered:
            gap_roles.append("provider_records")
        if invoice_supplied and not invoice_covered:
            gap_roles.append("invoice")
        for role in gap_roles:
            _add_finding(
                findings,
                "coverage_gap",
                f"Coverage for {role} is not established for the declared local export scope.",
                "Obtain a complete export for the declared period and rerun the local audit.",
                [role],
            )

        if (
            app_logs_covered
            and invoice_covered
            and customer_charge is not None
            and invoice_amount is not None
            and Decimal(invoice_amount) != Decimal(customer_charge)
        ):
            _add_finding(
                findings,
                "invoice_difference",
                f"Observed invoice amount {Decimal(invoice_amount)} differs from the policy-derived "
                f"customer charge {Decimal(customer_charge)}.",
                "Review the invoice difference within the declared covered period.",
                matching_ids,
            )

        if gap_roles:
            verdict = "INCOMPLETE"
        elif any(item[1] == "WARNING" for item in findings):
            verdict = "UNDETERMINED"
        elif any(item[0] == "invoice_difference" for item in findings):
            verdict = "MISMATCH"
        else:
            verdict = "VERIFIED_LOCAL_SCOPE"

        rendered_findings = finalize_findings(findings, CATEGORY_ORDER)
        inputs = build_inputs(
            app_sha=app_sha,
            app_accepted=app_accepted,
            app_excluded=app_excluded,
            provider_sha=provider_sha,
            provider_accepted=provider_accepted,
            provider_excluded=provider_excluded,
            policy_sha=policy_sha,
            invoice_supplied=invoice_supplied,
            invoice_sha=invoice_sha,
            invoice_accepted=invoice_accepted,
            invoice_excluded=invoice_excluded,
        )
        report = build_report(
            origin=origin,
            policy=policy,
            app_logs_covered=app_logs_covered,
            provider_records_covered=provider_records_covered,
            invoice_supplied=invoice_supplied,
            invoice_covered=invoice_covered,
            unlinked_timeouts_count=unlinked_timeouts,
            exclusions=sorted(exclusions),
            known_provider_spend=known_spend,
            unattributed_provider_spend=unattributed_spend,
            customer_charge=customer_charge,
            billable_units=billable_units,
            invoice_amount=invoice_amount if invoice_covered else None,
            business_verdict=verdict,
            findings=rendered_findings,
            inputs=inputs,
        )
        return report, exit_code_for(verdict)
    finally:
        store.close()
