select
    manifest.tenant_id,
    manifest.run_id,
    observation.source_receipt_id,
    observation.provider_id,
    observation.provider_account_ref,
    observation.provider_generation_id
from {{ source('meterproof', 'provider_observations') }} as observation
inner join {{ ref('stg_source_receipts') }} as receipt
    on observation.tenant_id = receipt.tenant_id
   and observation.source_receipt_id = receipt.source_receipt_id
   and observation.provider_generation_id = receipt.provider_generation_id
inner join {{ ref('stg_source_manifest') }} as manifest
    on receipt.tenant_id = manifest.tenant_id
   and receipt.run_id = manifest.run_id
where receipt.source_kind = 'PROVIDER'
  and receipt.is_in_source_cut
