with expected_exclusions as (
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
)
select
    expected.tenant_id,
    expected.run_id,
    expected.case_id,
    expected.source_exclusion
from expected_exclusions as expected
left join {{ ref('int_candidate_source_exclusions') }} as actual
    on expected.tenant_id = actual.tenant_id
   and expected.run_id = actual.run_id
   and expected.case_id = actual.case_id
where actual.case_id is null
   or not actual.source_exclusions @> array[expected.source_exclusion]
