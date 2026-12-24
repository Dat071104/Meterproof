# Provider Key Policy — owner-local G1 spike

## Authority and storage

- The only credential accepted by the spike is the owner's local OpenRouter key. The local app does not accept caller-supplied or user-uploaded management keys.
- The spike client's `OpenRouterClient.from_env_file()` flow is the only code path that reads the owner-local settings file; the small config helper is internal to that client package. The value stays in memory for the request. The app, verifier, fixtures, receipts, request ledger, exceptions, and logs never store or print the key.
- The settings file remains outside the repository. `METERPROOF_OPENROUTER_ENV_FILE` can point the client to an owner-selected alternate file. The parser ignores blank and comment lines.
- The key response's `label` may contain a masked key string. The client records only the requested safe usage, limit, free-tier, rate-limit, and daily free-request fields; it never serializes the full key response.

## Hard request and cost guards

- HTTPS is restricted to `openrouter.ai` and the authorized `/api/v1/models`, `/api/v1/key`, `/api/v1/chat/completions`, and `/api/v1/generation` endpoints. Tests may inject a loopback stub only.
- Free-only is always enforced, even if the settings say otherwise. Before each chat dispatch, the client refreshes `/api/v1/models`, then accepts only preferred IDs ending in `:free` with `pricing.prompt`, `pricing.completion`, and `pricing.request` each exactly the string `"0"`. Missing pricing is rejected. The request carries at most three accepted IDs in preference order; an empty list is rejected before chat dispatch.
- Effective spend remains USD 0. The request cap is the minimum of the configured cap, 150 calls, and—when the returned free-model daily limit is below 150—80% of that live daily limit, rounded down. Every HTTP dispatch is recorded in the external JSONL request ledger before the network call; the ledger holds endpoint, purpose, status, attempt count and a call ID, never headers or bodies.
- Current OpenRouter docs label `rate_limit` deprecated, but this wave records it as returned per W3-D1. The daily cap is derived from `free_model_daily_requests.limit`; the hourly `rate_limit` object is recorded, not treated as a daily quota.
- Chat dispatches are at least four seconds apart. HTTP 429 and 5xx may retry at most three times with 4/8/16-second backoff. A timeout is never retried by the client. Provider-generation lookups follow the separate P1.2 four-try schedule.
- Each live session records the safe `GET /api/v1/key` reading before and after. Any difference in monetary `usage` stops the wave. The free-model request counter is recorded as quota use, not as monetary spend.

## Hygiene and rotation

- Synthetic prompts contain no personal data. Evidence and committed fixtures keep only their SHA-256 hashes, never the raw prompt or completion.
- The key is not copied into a receipt, test fixture, command line, child-agent capsule, source file, or environment dump. Redaction is applied to exception text. Tests use a generated fake key-shaped value.
- If exposure is suspected, stop the wave and have the owner revoke/rotate the key through OpenRouter; replace the local value outside the repository. Do not paste the replacement into chat or logs.
- Free variants can establish only provider-stated zero-cost observations. This spike cannot prove non-zero provider cost; the owner condition requires a paid run or owner export before P3.

## OpenRouter documentation read for this phase

Official pages fetched with GET on 2026-11-21: [Authentication](https://openrouter.ai/docs/api_reference/authentication.md), [Models API](https://openrouter.ai/docs/api/api-reference/models/list-all-models-and-their-properties.md), [Key metadata](https://openrouter.ai/docs/api/api-reference/api-keys/get-current-api-key.md), [Chat completions](https://openrouter.ai/docs/api/api-reference/chat/create-a-chat-completion.md), [Streaming](https://openrouter.ai/docs/api_reference/streaming.md), [Model fallbacks](https://openrouter.ai/docs/guides/routing/model-fallbacks), and [Generation metadata](https://openrouter.ai/docs/api/api-reference/generations/get-request-&-usage-metadata-for-a-generation.md).
