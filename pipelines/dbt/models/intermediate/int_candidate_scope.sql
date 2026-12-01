select
    manifest.tenant_id,
    manifest.run_id,
    manifest.origin,
    manifest.billing_period_id,
    manifest.price_policy_version,
    manifest.manifest_sha256,
    manifest.as_known_at,
    manifest.receipt_ids as manifest_receipt_ids,
    manifest.source_exclusions as run_source_exclusions,
    manifest.invoice_scope,
    manifest.external_provider_scope,
    manifest.candidate_source_exclusions,
    candidate.case_id,
    candidate.receipt_ids as candidate_receipt_ids
from {{ ref('stg_source_manifest') }} as manifest
cross join lateral jsonb_each(manifest.candidate_receipt_ids) as candidate(case_id, receipt_ids)
