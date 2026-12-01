select
    receipt.tenant_id,
    receipt.case_id,
    receipt.source_receipt_id,
    receipt.provider_attempt_id,
    receipt.provider_generation_id,
    attempt.provider_generation_id as attempt_generation_id
from {{ ref('int_candidate_receipts') }} as receipt
left join {{ ref('stg_provider_attempts') }} as attempt
    on receipt.tenant_id = attempt.tenant_id
   and receipt.run_id = attempt.run_id
   and receipt.provider_attempt_id = attempt.provider_attempt_id
where receipt.is_in_source_cut
  and receipt.source_kind = 'PROVIDER'
  and receipt.provider_attempt_id is not null
  and (
      attempt.provider_attempt_id is null
      or receipt.provider_generation_id is distinct from attempt.provider_generation_id
  )
