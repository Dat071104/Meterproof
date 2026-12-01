# Source adapter exception codes

These stable codes are emitted by the source adapters in validation errors or
coverage exclusions. Public messages carry the code only; source row contents
and provider metadata are not included in logs.

| Code | Meaning |
|---|---|
| `INVALID_JSON` | A P1.2 JSON input could not be read or decoded as JSON. |
| `INVALID_SNAPSHOT` | A P1.2 artifact or record does not match the sanitized snapshot mapping. |
| `INVALID_CSV_ENCODING` | The invoice file could not be read as strict UTF-8. |
| `INVALID_CSV_HEADER` | The invoice file has a missing or unexpected header. |
| `INVALID_CSV_ROW` | An invoice row is malformed or required caller context is invalid. |
| `INVALID_TIMESTAMP` | A required timestamp is not RFC 3339 with an explicit timezone. |
| `INVALID_DECIMAL` | A monetary value is not an exact supported decimal string or JSON number. |
| `COVERAGE_WRITE_FAILED` | The requested coverage JSON could not be written without replacing an input file. |
| `MISSING_EXPECTED_SEGMENT` | A declared source segment was not received; coverage is `INCOMPLETE`. |
| `UNKNOWN_PROVIDER_OUTCOME` | A dispatched attempt has no attributable provider generation; coverage is `UNDETERMINED`. |
| `PROVIDER_METADATA_NOT_FOUND` | A looked-up generation has no metadata record; no receipt or amount is inferred. |

The adapters do not convert an unknown provider outcome into zero cost. A
missing known segment takes precedence as `INCOMPLETE`; otherwise an
irreducible provider uncertainty makes the affected provider scope
`UNDETERMINED`.
