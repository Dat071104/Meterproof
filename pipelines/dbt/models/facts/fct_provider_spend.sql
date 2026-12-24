with provider_scope as (
    select
        candidate.tenant_id,
        candidate.run_id,
        candidate.case_id,
        (
            exists (
                select 1
                from jsonb_each(coalesce(candidate.external_provider_scope, '{}'::jsonb)) as eps(scope_key, scope_items)
                where jsonb_typeof(eps.scope_items) = 'array'
                  and jsonb_array_length(eps.scope_items) > 0
            )
            or coalesce(
                bool_or(
                    receipt.source_kind = 'PROVIDER'
                ),
                false
            )
        ) as is_in_scope
    from {{ ref('int_candidate_scope') }} as candidate
    left join {{ ref('int_candidate_receipts') }} as receipt
        on candidate.tenant_id = receipt.tenant_id
       and candidate.run_id = receipt.run_id
       and candidate.case_id = receipt.case_id
       and receipt.is_in_source_cut
    group by candidate.tenant_id, candidate.run_id, candidate.case_id, candidate.external_provider_scope
),
billed_generations as (
    select
        receipt.tenant_id,
        receipt.run_id,
        receipt.case_id,
        observation.provider_id,
        observation.provider_account_ref,
        observation.provider_generation_id,
        receipt.known_provider_cost_usd,
        receipt.resolved_provider_attempt_id is null as is_unattributed
    from {{ ref('int_candidate_receipts') }} as receipt
    inner join {{ ref('stg_provider_observations') }} as observation
        on receipt.tenant_id = observation.tenant_id
       and receipt.run_id = observation.run_id
       and receipt.source_receipt_id = observation.source_receipt_id
       and receipt.provider_generation_id = observation.provider_generation_id
    where receipt.is_in_source_cut
      and receipt.is_latest_revision
      and receipt.is_effective_for_period
      and receipt.source_kind = 'PROVIDER'
      and receipt.outcome = 'PROVIDER_CONFIRMED_BILLED'
    group by
        receipt.tenant_id,
        receipt.run_id,
        receipt.case_id,
        observation.provider_id,
        observation.provider_account_ref,
        observation.provider_generation_id,
        receipt.known_provider_cost_usd,
        receipt.resolved_provider_attempt_id
),
billed_totals as (
    select
        tenant_id,
        run_id,
        case_id,
        sum(known_provider_cost_usd) as known_provider_spend_usd,
        sum(known_provider_cost_usd) filter (where is_unattributed) as unattributed_known_spend_usd,
        array_agg(provider_generation_id order by provider_id, provider_account_ref, provider_generation_id)
            as provider_generation_ids_counted
    from billed_generations
    group by tenant_id, run_id, case_id
),
unresolved as (
    select
        attempt.tenant_id,
        attempt.run_id,
        attempt.case_id,
        array_agg(
            case
                when attempt.provider_generation_id is null then
                    format(
                        '%s: UNKNOWN_PROVIDER_OUTCOME with no linked provider receipt',
                        attempt.provider_attempt_id
                    )
                else
                    format(
                        '%s: UNKNOWN_PROVIDER_OUTCOME with provider_generation_id %s but no linked provider receipt; cost is not inferred',
                        attempt.provider_attempt_id,
                        attempt.provider_generation_id
                    )
            end
            order by attempt.provider_attempt_id
        ) as unresolved_items
    from {{ ref('int_candidate_receipts') }} as attempt
    where attempt.is_in_source_cut
      and attempt.is_effective_for_period
      and attempt.source_kind = 'APP'
      and attempt.outcome = 'UNKNOWN_PROVIDER_OUTCOME'
      and not exists (
          select 1
          from {{ ref('int_candidate_receipts') }} as provider
          left join {{ ref('stg_provider_observations') }} as observation
              on provider.tenant_id = observation.tenant_id
             and provider.run_id = observation.run_id
             and provider.source_receipt_id = observation.source_receipt_id
             and provider.provider_generation_id = observation.provider_generation_id
          left join {{ ref('stg_provider_attempts') }} as attempt_identity
              on attempt.tenant_id = attempt_identity.tenant_id
             and attempt.run_id = attempt_identity.run_id
             and attempt.provider_attempt_id = attempt_identity.provider_attempt_id
          where provider.tenant_id = attempt.tenant_id
            and provider.run_id = attempt.run_id
            and provider.case_id = attempt.case_id
            and provider.is_in_source_cut
            and provider.is_latest_revision
            and provider.source_kind = 'PROVIDER'
            and (
                (attempt.provider_attempt_id is not null
                    and provider.provider_attempt_id = attempt.provider_attempt_id)
                or (
                    attempt.provider_generation_id is not null
                    and provider.provider_generation_id = attempt.provider_generation_id
                    and observation.provider_id = attempt_identity.provider_id
                    and observation.provider_account_ref = attempt_identity.provider_account_ref
                )
            )
      )
    group by attempt.tenant_id, attempt.run_id, attempt.case_id
), attribution_unknowns as (
    select tenant_id, run_id, case_id,
        array_agg(case when attribution_unresolved='UNLINKED_PROVIDER_EVIDENCE' then
            format('UNLINKED_PROVIDER_EVIDENCE: provider %s, account %s, generation %s',
                   provider_id, provider_account_ref, provider_generation_id)
            else source_receipt_id || ': ' || attribution_unresolved end order by source_receipt_id) as items,
        bool_or(attribution_unresolved='MISSING_ADMITTED_APP_ANCHOR') as missing_anchor
    from {{ ref('int_candidate_receipts') }}
    where source_kind='PROVIDER' and is_in_source_cut and is_latest_revision
      and attribution_unresolved is not null
      and (is_effective_for_period or period_effective_at is null)
    group by tenant_id, run_id, case_id
)
select
    scope.tenant_id,
    scope.run_id,
    scope.case_id,
    provider_scope.is_in_scope as provider_spend_in_scope,
    case
        when attribution_unknowns.missing_anchor then null::numeric
        when provider_scope.is_in_scope then coalesce(totals.known_provider_spend_usd, 0::numeric)
        else null::numeric
    end as known_provider_spend_usd,
    case
        when provider_scope.is_in_scope then coalesce(totals.unattributed_known_spend_usd, 0::numeric)
        else null::numeric
    end as unattributed_known_spend_usd,
    case
        when provider_scope.is_in_scope then coalesce(totals.provider_generation_ids_counted, array[]::text[])
        else null::text[]
    end as provider_generation_ids_counted,
    coalesce(unresolved.unresolved_items, array[]::text[]) || coalesce(attribution_unknowns.items, array[]::text[]) as unresolved_items
from {{ ref('int_candidate_scope') }} as scope
inner join provider_scope
    on scope.tenant_id = provider_scope.tenant_id
   and scope.run_id = provider_scope.run_id
   and scope.case_id = provider_scope.case_id
left join billed_totals as totals
    on scope.tenant_id = totals.tenant_id
   and scope.run_id = totals.run_id
   and scope.case_id = totals.case_id
left join unresolved
    on scope.tenant_id = unresolved.tenant_id
   and scope.run_id = unresolved.run_id
   and scope.case_id = unresolved.case_id
left join attribution_unknowns
    on scope.tenant_id=attribution_unknowns.tenant_id
   and scope.run_id=attribution_unknowns.run_id
   and scope.case_id=attribution_unknowns.case_id
