select
    manifest.tenant_id,
    manifest.run_id,
    event.source_kind,
    event.source_event_id,
    event.invoice_import_id,
    event.event_type,
    event.payload_sha256,
    event.created_at,
    event.processed_at
from {{ source('meterproof', 'outbox_events') }} as event
inner join {{ ref('stg_source_receipts') }} as receipt
    on event.tenant_id = receipt.tenant_id
   and event.source_kind = receipt.source_kind
   and event.source_event_id = receipt.source_event_id
inner join {{ ref('stg_source_manifest') }} as manifest
    on receipt.tenant_id = manifest.tenant_id
   and receipt.run_id = manifest.run_id
where receipt.is_in_source_cut
