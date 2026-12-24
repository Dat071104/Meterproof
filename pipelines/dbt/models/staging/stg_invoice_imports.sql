select distinct
    event.tenant_id,
    event.run_id,
    import.invoice_import_id,
    import.billing_period_id,
    import.origin,
    import.export_sha256,
    import.first_observed_at
from {{ ref('stg_outbox_events') }} as event
inner join {{ source('meterproof', 'invoice_imports') }} as import
    on event.tenant_id = import.tenant_id
   and event.invoice_import_id = import.invoice_import_id
where event.source_kind = 'INVOICE'
