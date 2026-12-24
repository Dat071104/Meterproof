# OpenAPI Contract Changelog

| Contract | Change | Reason | Invariant / Decision | Verification |
|---|---|---|---|---|
| `docs/contracts/openapi/ingestion_api.v1.json` | Initial private ingestion API v1 contract (`P2.2`). | Authenticated source-receipt ingestion and read-back. | INV-01..INV-05 | `tests/unit/test_ingestion_api_openapi.py` |
| `docs/contracts/openapi/verification_api.v1.json` | Initial versioned read-only verification API v1 contract (`P6.1`). | Separate read-only published reports, scope summaries, sanitized incident explorer, and demo UI boundary. | F2, F3, G1–G3, A1.2 | `tests/unit/test_p6_verification_openapi.py` |
