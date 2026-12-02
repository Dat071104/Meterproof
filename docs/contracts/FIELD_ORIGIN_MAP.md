# Field Origin Map — P1.1 app and provider observations

**Scope:** P1.1 local app receipts and P1.2 provider generation receipts. The v1 source receipt schema remains frozen. Live app/provider observations in this wave are `SANDBOX`; hand-built cases remain `SYNTHETIC`.

## `source_receipt.v1` fields

| Field | Source / authority | What it cannot prove |
|---|---|---|
| `schema_version` | App/schema constant `1` | Contract compatibility beyond the validator that checked it. |
| `source_receipt_id` | Locally generated ID for one persisted observation | A provider generation, source event, or delivery identity. |
| `source_event_id` | Locally generated ID for the app evidence event | A Kafka delivery, provider event, or deduplication key outside this local ledger. |
| `origin` | Explicit fixture/run label; `SANDBOX` for live free-tier observations | Production provenance or provider/invoice completeness. |
| `source_kind` | The recorder that observed the fact: `APP`, `PROVIDER`, or `INVOICE` | Another source's conclusion. |
| `tenant_id` | Fixed local sandbox namespace owned by this spike app | A verified production user or tenant identity. This app does not implement multi-tenant authentication. |
| `logical_request_id` | App-generated UUID, one per local business request | A customer delivery, provider charge, or real production action. |
| `provider_attempt_id` | App-generated UUID before each actual chat-completion HTTP dispatch | That OpenRouter received or billed the request. A metadata GET is not an app provider attempt. |
| `provider_generation_id` | `X-Generation-Id` response header; for streamed chat only, the documented generation-form SSE `id` may be retained with its source | Billing, successful completion, or client delivery. P1.2 performs a separate metadata lookup. |
| `occurred_at` | App's UTC clock when it records the intent/outcome | Provider creation time or source database commit time. |
| `source_committed_at` | Not emitted by this spike app | Any inferred commit time. Unknown remains absent. |
| `first_observed_at` | App's UTC clock when the local ledger records the observation | Provider-side event time or later replay time. |
| `outcome` | App-observed request flow: `REQUEST_INTENT`, success, HTTP error body, or unknown outcome | Whether a timeout was billed. Unknown never means zero. |
| `known_provider_cost_usd` | Provider metadata only after a generation lookup; null on APP receipts | Cost from an app response, aggregate usage, or invoice. |
| `provider_amount_evidence_id` | ID of the sanitized provider metadata snapshot for a confirmed provider receipt | A cost association when the generation ID is unlinked. |
| `billing_period_id` | Versioned period registry on applicable invoice records | A period inferred from app event time. P1.1 app receipts omit it. |
| `source_reference` | Owner export/invoice row reference on applicable invoice records | Invoice correctness or customer charge correctness. P1.1 app receipts omit it. |
| `redaction_status` | Sanitizer output; `SANITIZED` on committed fixtures | That a source is complete or authentic. |
| `invoice_amount_usd` | Imported owner invoice/export bytes on applicable invoice records | App-observed success, provider spend, or customer pricing. P1.1 app receipts omit it. |

## App-only observations outside the frozen receipt schema

The local JSONL ledger wraps each schema-valid receipt with `prompt_sha256`, `completion_sha256`, response-body ID, generation-ID source, `send_at`, `response_observed_at`, HTTP status, served model, normalized token counts, finish reason, stream-cut state, and whether the successful response was deliberately discarded for the retry drill. Before each chat dispatch it also records the sanitized free-model allowlist (IDs and three pricing strings). The raw provider prompt and completion are not persisted. An explicit `POST /v1/acks` writes a separate `CLIENT_ACK` event with `client_ack_at`; no request or app success writes that event implicitly.

`send_at` is the local instant immediately before the stdlib HTTP dispatch begins. It cannot prove that bytes reached OpenRouter. `response_observed_at` records the local observation of the response body (or first streamed chunk); it cannot prove that a caller received or accepted it. `client_ack_at` exists only after the explicit local ack call and does not prove a human read the response.

The OpenRouter chat response-body `id` is kept as an app response ID; it is not assigned to `provider_generation_id`. The provider's documented generation source is the `X-Generation-Id` response header. For streaming, the SSE event's generation-form `id` is captured separately with its source. A mismatch or missing ID is not guessed away.

## Provider metadata and key usage

The metadata client parses JSON numeric values with `Decimal`. `total_cost` is copied as an exact decimal string. Unknown/missing generation metadata remains unresolved; aggregate account usage never supplies per-attempt cost. Key readings are reduced to the required usage, limit, free-tier, rate-limit, and free-model daily request fields; the key response's human-readable label is excluded because it can contain a masked key string.

## OpenRouter documentation read for this phase

Official pages were fetched with GET on 2026-11-21:

- Chat completion response shape and endpoint: <https://openrouter.ai/docs/api/api-reference/chat/create-a-chat-completion.md>
- Model catalog and pricing fields: <https://openrouter.ai/docs/api/api-reference/models/list-all-models-and-their-properties.md>
- Generation metadata and `total_cost`: <https://openrouter.ai/docs/api/api-reference/generations/get-request-&-usage-metadata-for-a-generation.md>
- Current key metadata: <https://openrouter.ai/docs/api/api-reference/api-keys/get-current-api-key.md>
- SSE streaming and generation header: <https://openrouter.ai/docs/api_reference/streaming.md>
- Model fallback routing: <https://openrouter.ai/docs/guides/routing/model-fallbacks>
- Bearer authentication: <https://openrouter.ai/docs/api_reference/authentication.md>

These pages describe the API; they do not establish account-specific coverage, billing behavior, or a non-zero charge.

## P3 temporal attribution (WAVE-05)

For PROVIDER receipts, `occurred_at` is provider-stated `created_at`, normalized
to UTC; missing provider time is rejected. The APP row above describes APP time
only. Linked provider evidence uses the earliest admitted APP anchor ordered by
(occurred_at, first_observed_at, source_receipt_id) for period attribution.
Unlinked evidence is provisional UNDETERMINED in its provider event period.
Pinned repeatable-read descriptors carry receipt/revision membership and anchor
IDs under earliest-admitted-app-receipt-v1. Timestamp-only live queries are
best-effort diagnostics. `published_at` belongs only to report versions.
