select
    case_id,
    source_kind,
    source_receipt_id
from {{ ref('int_candidate_receipts') }}
where is_in_source_cut is distinct from (
    source_receipt_id = any(manifest_receipt_ids)
    and first_observed_at <= as_known_at
)
