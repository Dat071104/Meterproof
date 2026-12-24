select
    provider_id,
    provider_account_ref,
    provider_generation_id
from {{ source('meterproof', 'provider_attempts') }}
where provider_generation_id is not null
group by provider_id, provider_account_ref, provider_generation_id
having count(*) > 1
