with candidate_receipt_ids as (
    select
        candidate.tenant_id,
        candidate.run_id,
        candidate.origin,
        candidate.billing_period_id,
        candidate.price_policy_version,
        candidate.manifest_sha256,
        candidate.as_known_at,
        candidate.manifest_receipt_ids,
        candidate.run_source_exclusions,
        candidate.invoice_scope,
        candidate.external_provider_scope,
        candidate.case_id,
        receipt_id.value as source_receipt_id
    from {{ ref('int_candidate_scope') }} as candidate
    cross join lateral jsonb_array_elements_text(candidate.candidate_receipt_ids) as receipt_id(value)
)
select
    candidate.tenant_id,
    candidate.run_id,
    candidate.origin,
    candidate.billing_period_id,
    candidate.price_policy_version,
    candidate.manifest_sha256,
    candidate.as_known_at,
    candidate.manifest_receipt_ids,
    candidate.run_source_exclusions,
    candidate.invoice_scope,
    candidate.external_provider_scope,
    candidate.case_id,
    receipt.source_receipt_id,
    receipt.source_event_id,
    receipt.payload_sha256,
    receipt.origin as receipt_origin,
    receipt.source_kind,
    receipt.logical_request_id,
    receipt.provider_attempt_id,
    receipt.resolved_provider_attempt_id,
    receipt.resolved_logical_request_id,
    receipt.provider_generation_id,
    receipt.provider_id,
    receipt.provider_account_ref,
    receipt.revision_number,
    receipt.anchor_receipt_id,
    receipt.period_effective_at,
    receipt.is_latest_revision,
    receipt.is_effective_for_period,
    receipt.attribution_unresolved,
    receipt.occurred_at,
    receipt.first_observed_at,
    receipt.outcome,
    receipt.known_provider_cost_usd,
    receipt.billing_period_id as receipt_billing_period_id,
    receipt.source_reference,
    receipt.invoice_amount_usd,
    receipt.is_in_source_cut
from candidate_receipt_ids as candidate
inner join {{ ref('stg_source_receipts') }} as receipt
    on candidate.tenant_id = receipt.tenant_id
   and candidate.run_id = receipt.run_id
   and candidate.source_receipt_id = receipt.source_receipt_id
