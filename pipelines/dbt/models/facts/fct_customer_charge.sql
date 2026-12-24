with invoice_totals as (
    select
        receipt.tenant_id,
        receipt.run_id,
        receipt.case_id,
        coalesce(
            sum(receipt.invoice_amount_usd) filter (where receipt.is_effective_for_period),
            0::numeric(24, 12)
        )::numeric(24, 12) as invoice_amount_usd,
        coalesce(
            array_agg(receipt.source_event_id order by receipt.source_event_id)
                filter (where receipt.is_effective_for_period),
            array[]::text[]
        ) as counted_invoice_source_event_ids
    from {{ ref('int_candidate_receipts') }} as receipt
    inner join {{ ref('stg_outbox_events') }} as event
        on receipt.tenant_id = event.tenant_id
       and receipt.run_id = event.run_id
       and receipt.source_kind = event.source_kind
       and receipt.source_event_id = event.source_event_id
    inner join {{ ref('stg_invoice_imports') }} as invoice_import
        on event.tenant_id = invoice_import.tenant_id
       and event.run_id = invoice_import.run_id
       and event.invoice_import_id = invoice_import.invoice_import_id
    where receipt.is_in_source_cut
      and receipt.source_kind = 'INVOICE'
      and receipt.outcome = 'INVOICE_OBSERVED'
    group by receipt.tenant_id, receipt.run_id, receipt.case_id
),
selected_policy as (
    select
        billable.tenant_id,
        billable.run_id,
        billable.case_id,
        billable.origin,
        billable.billing_period_id,
        billable.price_policy_version,
        billable.billable_units,
        policy.currency,
        policy.unit_price_usd,
        policy.rounding_mode
    from {{ ref('fct_billable_units') }} as billable
    inner join {{ ref('stg_price_policies') }} as policy
        on billable.tenant_id = policy.tenant_id
       and billable.run_id = policy.run_id
       and billable.price_policy_version = policy.price_policy_version
)
select
    policy.tenant_id,
    policy.run_id,
    policy.case_id,
    policy.origin,
    policy.billing_period_id,
    policy.price_policy_version,
    policy.billable_units,
    policy.currency,
    policy.unit_price_usd,
    policy.rounding_mode,
    {{ round_half_even('policy.billable_units * policy.unit_price_usd') }}::numeric(24, 2) as customer_charge_usd,
    invoice.invoice_amount_usd,
    (
        invoice.invoice_amount_usd
        - {{ round_half_even('policy.billable_units * policy.unit_price_usd') }}::numeric(24, 2)
    )::numeric(24, 12) as invoice_delta,
    coalesce(invoice.counted_invoice_source_event_ids, array[]::text[]) as counted_invoice_source_event_ids,
    invoice.invoice_amount_usd is not null as invoice_in_scope
from selected_policy as policy
left join invoice_totals as invoice
    on policy.tenant_id = invoice.tenant_id
   and policy.run_id = invoice.run_id
   and policy.case_id = invoice.case_id
