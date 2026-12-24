with selected_attempts as (
    select distinct
        receipt.tenant_id,
        receipt.run_id,
        receipt.provider_attempt_id
    from {{ ref('stg_source_receipts') }} as receipt
    where receipt.provider_attempt_id is not null
      and receipt.is_in_source_cut
)
select
    selected.tenant_id,
    selected.run_id,
    attempt.provider_attempt_id,
    attempt.logical_request_id,
    attempt.provider_id,
    attempt.provider_account_ref,
    attempt.provider_generation_id,
    attempt.created_at
from selected_attempts as selected
inner join {{ source('meterproof', 'provider_attempts') }} as attempt
    on selected.tenant_id = attempt.tenant_id
   and selected.provider_attempt_id = attempt.provider_attempt_id
