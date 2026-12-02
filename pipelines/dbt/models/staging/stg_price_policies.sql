with manifest as (
    select *
    from {{ ref('stg_source_manifest') }}
),
selected as materialized (
    select policy.*
    from {{ source('meterproof', 'price_policies') }} as policy
    inner join manifest
        on policy.tenant_id = manifest.tenant_id
       and policy.price_policy_version = manifest.price_policy_version
       and policy.currency = manifest.money_currency
       and policy.rounding_mode = manifest.money_rounding_mode
),
validation as (
    select count(*) as selected_count
    from selected
)
select
    1 / case when validation.selected_count = 1 then 1 else 0 end as policy_selection_guard,
    1 / case
        when validation.selected_count = 1
         and selected.unit_price_usd = manifest.frozen_unit_price_usd::numeric
         and selected.effective_from = manifest.frozen_effective_from::timestamptz then 1
        else 0
    end as frozen_price_policy_guard,
    manifest.tenant_id,
    manifest.run_id,
    selected.price_policy_version,
    selected.currency,
    selected.unit_price_usd,
    selected.rounding_mode
from manifest
cross join validation
left join selected on true
