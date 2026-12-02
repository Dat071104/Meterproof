select
    candidate.tenant_id,
    candidate.run_id,
    candidate.case_id,
    origin.origin,
    candidate.billing_period_id,
    candidate.price_policy_version,
        {% if var("mp004_wrong_bill_per_attempt", false) %}
        count(distinct receipt.provider_attempt_id) filter (
            where receipt.source_kind = 'APP'
              and receipt.outcome = 'APP_OBSERVED_SUCCESS'
              and receipt.is_in_source_cut
              and receipt.is_effective_for_period
              and intent.logical_request_id is not null
        )::bigint
        {% else %}
        count(distinct receipt.logical_request_id) filter (
            where receipt.source_kind = 'APP'
              and receipt.outcome = 'APP_OBSERVED_SUCCESS'
              and receipt.is_in_source_cut
              and receipt.is_effective_for_period
              and intent.logical_request_id is not null
        )::bigint
        {% endif %} as billable_units
from {{ ref('int_candidate_scope') }} as candidate
inner join {{ ref('int_candidate_origin') }} as origin
    on candidate.tenant_id = origin.tenant_id
   and candidate.run_id = origin.run_id
   and candidate.case_id = origin.case_id
left join {{ ref('int_candidate_receipts') }} as receipt
    on candidate.tenant_id = receipt.tenant_id
   and candidate.run_id = receipt.run_id
   and candidate.case_id = receipt.case_id
left join {{ ref('stg_request_intents') }} as intent
    on receipt.tenant_id = intent.tenant_id
   and receipt.run_id = intent.run_id
   and receipt.logical_request_id = intent.logical_request_id
group by
    candidate.tenant_id,
    candidate.run_id,
    candidate.case_id,
    origin.origin,
    candidate.billing_period_id,
    candidate.price_policy_version
