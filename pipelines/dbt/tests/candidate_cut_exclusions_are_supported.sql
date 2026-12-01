select
    case_id,
    source_kind,
    source_receipt_id
from {{ ref('int_candidate_receipts') }}
where not is_in_source_cut
  and first_observed_at <= as_known_at
