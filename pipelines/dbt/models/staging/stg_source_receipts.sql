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
), history as (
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
    receipt.provider_id,
    receipt.provider_account_ref,
    revision.revision_number,
    manifest.period_start,
    manifest.period_end,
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
left join {{ source('meterproof', 'provider_observation_revisions') }} as revision
    on receipt.tenant_id = revision.tenant_id
   and receipt.source_receipt_id = revision.source_receipt_id
inner join manifest_receipt_ids as receipt_id
    on receipt.tenant_id = receipt_id.tenant_id
   and receipt.source_receipt_id = receipt_id.source_receipt_id
inner join {{ ref('stg_source_manifest') }} as manifest
    on receipt_id.tenant_id = manifest.tenant_id
   and receipt_id.run_id = manifest.run_id
where receipt.payload_sha256 = manifest.payload_sha256_by_receipt_id ->> receipt.source_receipt_id
  and receipt.payload_sha256 is not null
), ranked as (
    select history.*, row_number() over (
        partition by tenant_id, run_id, source_kind, provider_id, provider_account_ref,
                     provider_generation_id, is_in_source_cut
        order by first_observed_at desc, revision_number desc
    ) as revision_rank
    from history
), correlated as (
    select receipt.*,
        coalesce(receipt.logical_request_id, owner.logical_request_id) as resolved_logical_request_id,
        coalesce(receipt.provider_attempt_id, owner.provider_attempt_id) as resolved_provider_attempt_id
    from ranked receipt
    left join lateral (
        select app.logical_request_id, app.provider_attempt_id
        from history app
        where receipt.source_kind='PROVIDER' and receipt.provider_attempt_id is null
          and app.source_kind='APP' and app.is_in_source_cut
          and app.tenant_id=receipt.tenant_id and app.run_id=receipt.run_id
          and app.provider_id=receipt.provider_id and app.provider_account_ref=receipt.provider_account_ref
          and app.provider_generation_id=receipt.provider_generation_id
        order by app.occurred_at, app.first_observed_at, app.source_receipt_id limit 1
    ) owner on true
), attributed as (
    select receipt.*, anchor.source_receipt_id as anchor_receipt_id,
        case when receipt.source_kind='APP'
                   or (receipt.source_kind='PROVIDER' and receipt.resolved_provider_attempt_id is not null)
             then anchor.occurred_at else receipt.occurred_at end as period_effective_at
    from correlated receipt
    left join lateral (
        select app.source_receipt_id, app.occurred_at from history app
        where app.tenant_id=receipt.tenant_id and app.run_id=receipt.run_id
          and app.origin=receipt.origin and app.source_kind='APP' and app.is_in_source_cut
          and app.logical_request_id=receipt.resolved_logical_request_id
        order by app.occurred_at, app.first_observed_at, app.source_receipt_id limit 1
    ) anchor on true
)
select *,
    source_kind <> 'PROVIDER' or revision_rank=1 as is_latest_revision,
    period_start is null or (
        period_effective_at >= period_start::timestamptz
        and period_effective_at < period_end::timestamptz
    ) as is_effective_for_period,
    case when source_kind='PROVIDER' and resolved_provider_attempt_id is null
              then 'UNLINKED_PROVIDER_EVIDENCE'
         when source_kind='PROVIDER' and anchor_receipt_id is null
              then 'MISSING_ADMITTED_APP_ANCHOR' else null end as attribution_unresolved
from attributed
