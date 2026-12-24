select
    receipt.tenant_id,
    receipt.case_id,
    receipt.source_receipt_id,
    receipt.provider_attempt_id,
    receipt.provider_generation_id,
    attempt.provider_generation_id as attempt_generation_id,
    observation.provider_generation_id as observation_generation_id
from {{ ref('int_candidate_receipts') }} as receipt
left join {{ ref('stg_provider_attempts') }} as attempt
    on receipt.tenant_id = attempt.tenant_id
   and receipt.run_id = attempt.run_id
   and receipt.provider_attempt_id = attempt.provider_attempt_id
left join {{ ref('stg_provider_observations') }} as observation
    on receipt.tenant_id = observation.tenant_id
   and receipt.run_id = observation.run_id
   and receipt.source_receipt_id = observation.source_receipt_id
where receipt.is_in_source_cut
  and receipt.source_kind = 'PROVIDER'
  and receipt.provider_attempt_id is not null
  and (
      attempt.provider_attempt_id is null
      or attempt.logical_request_id is distinct from receipt.logical_request_id
      or observation.source_receipt_id is null
      or receipt.provider_generation_id is distinct from observation.provider_generation_id
      or attempt.provider_id is distinct from observation.provider_id
      or attempt.provider_account_ref is distinct from observation.provider_account_ref
      or (
          attempt.provider_generation_id is not null
          and receipt.provider_generation_id is distinct from attempt.provider_generation_id
      )
      or exists (
          select 1
          from {{ ref('int_candidate_receipts') }} as app_receipt
          where app_receipt.tenant_id = receipt.tenant_id
            and app_receipt.run_id = receipt.run_id
            and app_receipt.case_id = receipt.case_id
            and app_receipt.source_kind = 'APP'
            and app_receipt.provider_attempt_id = receipt.provider_attempt_id
            and app_receipt.provider_generation_id is not null
            and app_receipt.provider_generation_id is distinct from receipt.provider_generation_id
      )
  )
