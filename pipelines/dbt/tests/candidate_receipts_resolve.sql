with expected as (
    select
        candidate.tenant_id,
        candidate.run_id,
        candidate.case_id,
        count(*) as candidate_receipt_count
    from {{ ref('int_candidate_scope') }} as candidate
    cross join lateral jsonb_array_elements_text(candidate.candidate_receipt_ids) as receipt_id(value)
    group by candidate.tenant_id, candidate.run_id, candidate.case_id
),
observed as (
    select
        tenant_id,
        run_id,
        case_id,
        count(*) as candidate_receipt_count
    from {{ ref('int_candidate_receipts') }}
    group by tenant_id, run_id, case_id
)
select
    expected.tenant_id,
    expected.run_id,
    expected.case_id,
    expected.candidate_receipt_count as expected_count,
    coalesce(observed.candidate_receipt_count, 0) as observed_count
from expected
left join observed
    on expected.tenant_id = observed.tenant_id
   and expected.run_id = observed.run_id
   and expected.case_id = observed.case_id
where expected.candidate_receipt_count <> coalesce(observed.candidate_receipt_count, 0)
