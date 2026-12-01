with metrics as (
    select
        charge.tenant_id,
        charge.run_id,
        charge.case_id,
        charge.origin,
        charge.billing_period_id,
        charge.price_policy_version,
        charge.billable_units,
        charge.customer_charge_usd,
        charge.invoice_amount_usd,
        charge.invoice_delta,
        charge.counted_invoice_source_event_ids,
        charge.invoice_in_scope,
        spend.provider_spend_in_scope,
        spend.known_provider_spend_usd,
        spend.unattributed_known_spend_usd,
        spend.provider_generation_ids_counted,
        spend.unresolved_items
    from {{ ref('fct_customer_charge') }} as charge
    inner join {{ ref('fct_provider_spend') }} as spend
        on charge.tenant_id = spend.tenant_id
       and charge.run_id = spend.run_id
       and charge.case_id = spend.case_id
),
exclusions as (
    select
        tenant_id,
        run_id,
        case_id,
        source_exclusions
    from {{ ref('int_candidate_source_exclusions') }}
)
select
    metrics.case_id,
    metrics.origin,
    jsonb_build_object(
        'billable_units', metrics.billable_units,
        'customer_charge_usd', to_char(metrics.customer_charge_usd, 'FM999999999990.00'),
        'invoice_amount_usd', to_char(metrics.invoice_amount_usd, 'FM999999999990.000000000000'),
        'invoice_delta', to_char(metrics.invoice_delta, 'FM999999999990.000000000000'),
        'known_provider_spend_usd', to_char(metrics.known_provider_spend_usd, 'FM999999999990.000000000000'),
        'source_exclusions', to_jsonb(coalesce(exclusions.source_exclusions, array[]::text[])),
        'unresolved_items', to_jsonb(metrics.unresolved_items)
    )
    || case
        when metrics.provider_spend_in_scope then
            jsonb_build_object(
                'provider_generation_ids_counted', to_jsonb(metrics.provider_generation_ids_counted),
                'unattributed_known_spend_usd',
                    to_char(metrics.unattributed_known_spend_usd, 'FM999999999990.000000000000')
            )
        else '{}'::jsonb
    end
    || case
        when metrics.invoice_in_scope then
            jsonb_build_object('counted_invoice_source_event_ids', to_jsonb(metrics.counted_invoice_source_event_ids))
        else '{}'::jsonb
    end as facts
from metrics
left join exclusions
    on metrics.tenant_id = exclusions.tenant_id
   and metrics.run_id = exclusions.run_id
   and metrics.case_id = exclusions.case_id
