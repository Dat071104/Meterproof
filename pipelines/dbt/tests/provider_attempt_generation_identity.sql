select
    tenant_id,
    provider_attempt_id,
    provider_id,
    provider_account_ref,
    provider_generation_id
from {{ source('meterproof', 'provider_attempts') }}
where (provider_id is null and provider_account_ref is not null)
   or (provider_id is not null and provider_account_ref is null)
   or (provider_generation_id is not null and (provider_id is null or provider_account_ref is null))
