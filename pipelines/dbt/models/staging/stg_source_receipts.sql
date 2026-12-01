with manifest_receipt_ids as (
    select
        manifest.tenant_id,
        manifest.run_id,
        receipt_id.value as source_receipt_id
    from {{ ref('stg_source_manifest') }} as manifest
    cross join lateral unnest(manifest.receipt_ids) as receipt_id(value)

    union

    select
        manifest.tenant_id,
        manifest.run_id,
        candidate_receipt_id.value as source_receipt_id
    from {{ ref('stg_source_manifest') }} as manifest
    cross join lateral jsonb_each(manifest.candidate_receipt_ids) as candidate(case_id, receipt_ids)
    cross join lateral jsonb_array_elements_text(candidate.receipt_ids) as candidate_receipt_id(value)
)
select
    manifest.tenant_id,
    manifest.run_id,
    receipt.source_receipt_id,
    receipt.source_event_id,
    receipt.payload_sha256,
    receipt.origin,
    receipt.source_kind,
    receipt.logical_request_id,
    receipt.provider_attempt_id,
    receipt.provider_generation_id,
    receipt.occurred_at,
    receipt.source_committed_at,
    receipt.first_observed_at,
    receipt.outcome,
    receipt.known_provider_cost_usd,
    receipt.provider_amount_evidence_id,
    receipt.billing_period_id,
    receipt.source_reference,
    receipt.redaction_status,
    receipt.invoice_amount_usd,
    receipt.source_receipt_id = any(manifest.receipt_ids)
        and receipt.first_observed_at <= manifest.as_known_at as is_in_source_cut
from {{ source('meterproof', 'source_receipts') }} as receipt
inner join manifest_receipt_ids as receipt_id
    on receipt.tenant_id = receipt_id.tenant_id
   and receipt.source_receipt_id = receipt_id.source_receipt_id
inner join {{ ref('stg_source_manifest') }} as manifest
    on receipt_id.tenant_id = manifest.tenant_id
   and receipt_id.run_id = manifest.run_id
where receipt.payload_sha256 = manifest.payload_sha256_by_receipt_id ->> receipt.source_receipt_id
  and receipt.payload_sha256 is not null
