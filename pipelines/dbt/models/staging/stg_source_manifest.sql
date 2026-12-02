with sidecar as materialized (
    select {{ source_manifest_json_literal() }} as payload
),
selected as materialized (
    select manifest.*
    from {{ source('meterproof', 'source_manifests') }} as manifest
    where manifest.tenant_id = '{{ var("manifest_tenant_id") | replace("'", "''") }}'
      and manifest.run_id = '{{ var("manifest_run_id") | replace("'", "''") }}'
),
validation as (
    select
        count(*) as selected_count,
        coalesce(bool_and(
            manifest.correction_window_policy = '{{ var("correction_window_policy") }}'
            and sidecar.payload ->> 'correction_window_policy' = '{{ var("correction_window_policy") }}'
        ), false) as correction_policy_matches,
        coalesce(
            bool_and(
                sidecar.payload ->> 'schema' = 'meterproof.p2.source-manifest.v1'
                and manifest.schema_version = '1'
                and manifest.tenant_id is not distinct from sidecar.payload ->> 'tenant_id'
                and manifest.run_id is not distinct from sidecar.payload ->> 'run_id'
                and manifest.billing_period_id is not distinct from sidecar.payload ->> 'billing_period_id'
                and manifest.origin is not distinct from sidecar.payload ->> 'origin'
                and manifest.manifest_sha256 is not distinct from sidecar.payload ->> 'manifest_sha256'
                and manifest.price_policy_version is not distinct from sidecar.payload ->> 'price_policy_version'
                and manifest.money_currency is not distinct from sidecar.payload ->> 'money_currency'
                and manifest.money_rounding_mode is not distinct from sidecar.payload ->> 'money_rounding_mode'
                and manifest.time_zone is not distinct from sidecar.payload ->> 'time_zone'
                and manifest.app_source_cut ->> 'as_known_at' is not distinct from sidecar.payload ->> 'as_known_at'
                and manifest.app_source_cut -> 'receipt_ids' is not distinct from sidecar.payload -> 'receipt_ids'
                and manifest.app_source_cut -> 'payload_sha256_by_receipt_id'
                    is not distinct from sidecar.payload -> 'payload_sha256_by_receipt_id'
                and manifest.external_provider_scope
                    is not distinct from sidecar.payload -> 'external_provider_scope'
                and manifest.invoice_scope is not distinct from sidecar.payload -> 'invoice_scope'
                and manifest.source_exclusions is not distinct from sidecar.payload -> 'source_exclusions'
                and jsonb_typeof(sidecar.payload -> 'receipt_ids') = 'array'
                and jsonb_typeof(sidecar.payload -> 'payload_sha256_by_receipt_id') = 'object'
                and jsonb_typeof(sidecar.payload -> 'candidate_receipt_ids') = 'object'
                and jsonb_typeof(sidecar.payload -> 'candidate_source_exclusions') = 'object'
                and not exists (
                    select 1
                    from jsonb_each(sidecar.payload -> 'candidate_receipt_ids') as candidate(case_id, receipt_ids)
                    where case
                        when jsonb_typeof(candidate.receipt_ids) = 'array'
                            then jsonb_array_length(candidate.receipt_ids) = 0
                        else true
                    end
                )
                and not exists (
                    select 1
                    from jsonb_each(sidecar.payload -> 'candidate_receipt_ids') as candidate(case_id, receipt_ids)
                    where not (sidecar.payload -> 'candidate_source_exclusions' ? candidate.case_id)
                       or jsonb_typeof(sidecar.payload -> 'candidate_source_exclusions' -> candidate.case_id)
                            is distinct from 'array'
                )
                and not exists (
                    select 1
                    from jsonb_each(sidecar.payload -> 'candidate_source_exclusions') as exclusions(case_id, exclusion_items)
                    where not (sidecar.payload -> 'candidate_receipt_ids' ? exclusions.case_id)
                       or jsonb_typeof(exclusions.exclusion_items) is distinct from 'array'
                )
                and not exists (
                    select 1
                    from jsonb_each(sidecar.payload -> 'candidate_receipt_ids') as candidate(case_id, receipt_ids)
                    cross join lateral jsonb_array_elements_text(candidate.receipt_ids) as receipt_id(value)
                    where sidecar.payload -> 'payload_sha256_by_receipt_id' ->> receipt_id.value is null
                )
                and jsonb_typeof(sidecar.payload -> 'external_provider_scope') = 'object'
                and jsonb_typeof(sidecar.payload -> 'external_provider_scope' -> 'retrieved_generation_ids') = 'array'
                and jsonb_typeof(sidecar.payload -> 'external_provider_scope' -> 'unknown_attempt_ids') = 'array'
                and jsonb_typeof(sidecar.payload -> 'invoice_scope') = 'object'
                and jsonb_typeof(sidecar.payload -> 'invoice_scope' -> 'import_ids') = 'array'
                and jsonb_typeof(sidecar.payload -> 'source_exclusions') = 'array'
            ),
            false
        ) as source_manifest_matches
    from selected as manifest
    cross join sidecar
),
selected_values as (
    select
        (array_agg(manifest.tenant_id))[1] as tenant_id,
        (array_agg(manifest.run_id))[1] as run_id,
        (array_agg(manifest.schema_version))[1] as schema_version,
        (array_agg(manifest.billing_period_id))[1] as billing_period_id,
        (array_agg(manifest.origin))[1] as origin,
        (array_agg(manifest.manifest_sha256))[1] as manifest_sha256,
        (array_agg(manifest.app_source_cut))[1] as app_source_cut,
        (array_agg(manifest.external_provider_scope))[1] as external_provider_scope,
        (array_agg(manifest.invoice_scope))[1] as invoice_scope,
        (array_agg(manifest.source_exclusions))[1] as source_exclusions,
        (array_agg(manifest.price_policy_version))[1] as price_policy_version,
        (array_agg(manifest.money_currency))[1] as money_currency,
        (array_agg(manifest.money_rounding_mode))[1] as money_rounding_mode,
        (array_agg(manifest.time_zone))[1] as time_zone
    from selected as manifest
),
validated as (
    select
        1 / case
            when validation.selected_count = 1 and validation.source_manifest_matches then 1
            else 0
        end as manifest_selection_guard,
        1 / case when validation.correction_policy_matches then 1 else 0 end
            as correction_policy_guard,
        selected_values.*,
        sidecar.payload -> 'price_policy' ->> 'unit_price_usd' as frozen_unit_price_usd,
        sidecar.payload -> 'price_policy' ->> 'effective_from' as frozen_effective_from,
        sidecar.payload ->> 'correction_window_policy' as correction_window_policy,
        sidecar.payload ->> 'as_known_at' as as_known_at_text,
        sidecar.payload -> 'candidate_receipt_ids' as candidate_receipt_ids,
        sidecar.payload -> 'candidate_source_exclusions' as candidate_source_exclusions,
        sidecar.payload -> 'payload_sha256_by_receipt_id' as payload_sha256_by_receipt_id
    from validation
    cross join selected_values
    cross join sidecar
)
select
    manifest_selection_guard,
    {{ source_manifest_json_literal() }} -> 'billing_period' ->> 'start' as period_start,
    {{ source_manifest_json_literal() }} -> 'billing_period' ->> 'end' as period_end,
    correction_policy_guard,
    frozen_unit_price_usd,
    frozen_effective_from,
    correction_window_policy,
    tenant_id,
    run_id,
    schema_version,
    billing_period_id,
    origin,
    manifest_sha256,
    price_policy_version,
    money_currency,
    money_rounding_mode,
    time_zone,
    as_known_at_text::timestamptz as as_known_at,
    array(
        select receipt_id.value
        from jsonb_array_elements_text(app_source_cut -> 'receipt_ids') as receipt_id(value)
        order by receipt_id.value
    ) as receipt_ids,
    payload_sha256_by_receipt_id,
    candidate_receipt_ids,
    candidate_source_exclusions,
    external_provider_scope,
    array(
        select generation_id.value
        from jsonb_array_elements_text(external_provider_scope -> 'retrieved_generation_ids')
            as generation_id(value)
        order by generation_id.value
    ) as retrieved_generation_ids,
    array(
        select attempt_id.value
        from jsonb_array_elements_text(external_provider_scope -> 'unknown_attempt_ids')
            as attempt_id(value)
        order by attempt_id.value
    ) as unknown_attempt_ids,
    invoice_scope,
    array(
        select import_id.value
        from jsonb_array_elements_text(invoice_scope -> 'import_ids') as import_id(value)
        order by import_id.value
    ) as invoice_import_ids,
    array(
        select exclusion.value
        from jsonb_array_elements_text(source_exclusions) as exclusion(value)
        order by exclusion.value
    ) as source_exclusions
from validated
