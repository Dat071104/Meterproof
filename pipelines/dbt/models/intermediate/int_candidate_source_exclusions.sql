with candidate_invoice_exclusions as (
    select
        candidate.tenant_id,
        candidate.run_id,
        candidate.case_id,
        format(
            '%s: first_observed_at %s is after source cut %s',
            candidate.source_event_id,
            to_char(candidate.first_observed_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
            to_char(candidate.as_known_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"')
        ) as source_exclusion
    from {{ ref('int_candidate_receipts') }} as candidate
    where candidate.source_kind = 'INVOICE'
      and not candidate.is_in_source_cut
      and candidate.first_observed_at > candidate.as_known_at
),
declared_scope_exclusions as (
    select
        candidate.tenant_id,
        candidate.run_id,
        candidate.case_id,
        exclusion.value as source_exclusion
    from {{ ref('int_candidate_scope') }} as candidate
    cross join lateral jsonb_array_elements_text(
        candidate.candidate_source_exclusions -> candidate.case_id
    ) as exclusion(value)
),
all_exclusions as (
    select * from candidate_invoice_exclusions
    union all
    select * from declared_scope_exclusions
)
select
    tenant_id,
    run_id,
    case_id,
    array_agg(source_exclusion order by source_exclusion) as source_exclusions
from all_exclusions
group by tenant_id, run_id, case_id
