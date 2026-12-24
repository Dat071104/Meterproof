select
    tenant_id,
    run_id,
    case_id,
    min(receipt_origin) as origin
from {{ ref('int_candidate_receipts') }}
group by tenant_id, run_id, case_id
