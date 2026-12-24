# MP-004 reviewer clean-environment replay (P5.4 Verification)

**Reviewer:** Claude Code (METERPROOF advisor/reviewer). The replay was not run by the executor. Date: 2026-12-05.

## Environment

- **Checkout:** a new, independent clone of the repository at `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07b\advisor-replay-checkout`.
  - Detached at `97a2cc559791801363371f4686f759a756fa4cf0`: WAVE-07B FIX1 docs, executable freeze v5 `64e9cdd`.
  - Made with a local clone only; nothing was fetched over the network.
  - The execution branch did not move.
- **Stack:** before the run there were no meterproof containers or volumes. The runner brought up a fresh Docker Compose stack: PG, Debezium/Kafka Connect, Kafka and Flink 2.2.1. The stack was torn down afterwards with `docker compose ... --profile full down -v --remove-orphans` (exit 0). After teardown: 0 meterproof containers, 0 volumes, and `dataforge-postgres` untouched.
- **JAR:** `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f`, the healthy JAR after F-07B-1.

## Command

This is the documented command from `README.md`, run from the clean clone:

```text
uv run --locked python -m tools.meterproof.p5_mp004 \
  --output-dir D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/mp004-reviewer-replay \
  --wave-root  D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b \
  --jar        D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/java-postcut-after/meterproof-flink-candidate-0.1.0.jar
```

- Exit 0. It ran from 17:23:43 to 17:33:25, about 9 min 42 s.
- Log: `wave07b/mp004-reviewer-replay.log`.
- Summary: `wave07b/mp004-reviewer-replay/mp004-summary.json`, SHA-256 `23665af4f793d409e1967f9aaca03fb8a13636c68ea4a7bf621a553e548c8829`. Its `code_sha` is `97a2cc5…` and its `jar_sha256` is `cbafb8fa…`.

## Observed results versus the executor freeze run

The executor freeze run is `wave07b/mp004-freeze/mp004-summary.json`.

### Identical business results

| Item | Observed (identical in both runs) |
|---|---|
| V0 | EQUAL / VERIFIED. Business digest `a57381af…`, report business digest `f4f55565…`. Spend 0.020, charge 0.05, invoice delta 0, generations `mp004-gen-a`, `mp004-gen-b`. |
| Mutant | DIFFERENT / UNDETERMINED / KILLED. Affected keys are exactly `MP004-BILLED.customer_charge_usd` and `MP004-BILLED.invoice_delta`. SQL charge is 0.10 while Flink and the oracle give 0.05. `published_eligible=false`. Diff digest `96150727…`. |
| V1 | EQUAL / VERIFIED. Business digest `29e95566…`, report digest `47f231ad…`. Spend 0.021 after the late correction; charge unchanged at 0.05. Final report count 2, pointer version 2. `stale_republish_refused=true`, `v0_bytes_unchanged=true`. |
| Scope (b) timeout | EQUAL / UNDETERMINED. Digest `c220984e…`. Unresolved item `mp004-timeout-att-1: UNKNOWN_PROVIDER_OUTCOME with no linked provider receipt`. Report count 0, pointer 0, never published. |
| Duplicate delivery | API duplicate returns 200. Raw audit: 6 ADMITTED and 1 DUPLICATE_DELIVERY. |

In total, 155 business, verdict, count and pointer fields compared, and all were equal.

### Fields that differ, all expected

Only these runtime fields differ:

- the V0, V1 and timeout bundle digests;
- the V1 parent bundle digest;
- the `published_at` timestamps;
- the snapshot, LSN and manifest identities inside the failure slice.

These differences are expected under WAVE-07B E4/R8, because each run produces a fresh snapshot, LSN and manifest.

### The same comparison against the earlier executor runs

| Run | Business fields | Expected differences |
|---|---|---|
| `mp004-run1` | equal | the historical JAR `aec260b5…` and the runtime identities |
| `mp004-run2` | equal | the historical JAR `aec260b5…` and the runtime identities |

## Trace

The run reproduces the full trace from claim to new report version:

1. **Claim:** V0 VERIFIED for `mp004-covered-synthetic` in 2026-11.
2. **Receipt:** the provider A and B billed records, the dropped A response and the duplicate delivery.
3. **Manifest:** the sealed V0 bundle, and its child bundle that admits the late correction.
4. **Row-level diff:** the mutant DIFFERENT on the two exact keys, with the failure slice.
5. **New report version:** V1 published under its stored fence 1. The stale republish is refused, and V0 read by version is byte-identical.

## Limits

- The evidence covers the declared local SYNTHETIC scope only.
- This replay exercises the current executable freeze. Replaying historical bundles at their original SHA follows the separate R4 procedure.
- It makes no claim about production, completeness or savings.
- It is not a G5 decision. The owner alone signs G5.
