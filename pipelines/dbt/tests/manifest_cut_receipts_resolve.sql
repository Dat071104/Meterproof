with expected as (
    select
        manifest.tenant_id,
        manifest.run_id,
        count(*) as receipt_count
    from {{ ref('stg_source_manifest') }} as manifest
    cross join lateral unnest(manifest.receipt_ids) as receipt_id(value)
    group by manifest.tenant_id, manifest.run_id
),
observed as (
    select
        tenant_id,
        run_id,
        count(*) as receipt_count
    from {{ ref('stg_source_receipts') }}
    where is_in_source_cut
    group by tenant_id, run_id
)
select
    expected.tenant_id,
    expected.run_id,
    expected.receipt_count as expected_count,
    coalesce(observed.receipt_count, 0) as observed_count
from expected
left join observed
    on expected.tenant_id = observed.tenant_id
   and expected.run_id = observed.run_id
where expected.receipt_count <> coalesce(observed.receipt_count, 0)
