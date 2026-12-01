with selected_requests as (
    select distinct
        receipt.tenant_id,
        receipt.run_id,
        receipt.logical_request_id
    from {{ ref('stg_source_receipts') }} as receipt
    where receipt.logical_request_id is not null
      and receipt.is_in_source_cut
)
select
    selected.tenant_id,
    selected.run_id,
    intent.logical_request_id,
    intent.origin,
    intent.created_at
from selected_requests as selected
inner join {{ source('meterproof', 'request_intents') }} as intent
    on selected.tenant_id = intent.tenant_id
   and selected.logical_request_id = intent.logical_request_id
