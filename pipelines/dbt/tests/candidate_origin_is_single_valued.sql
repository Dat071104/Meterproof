select
    tenant_id,
    run_id,
    case_id
from {{ ref('int_candidate_receipts') }}
group by tenant_id, run_id, case_id
having count(distinct receipt_origin) <> 1
