# L3.3 — Community Support Loop, Issue/PR Templates and Compatibility Matrix (Lite)

**Status:** `IN_PROGRESS` — offline templates, maintainer policy, and
compatibility tests complete; external community adoption remains honestly `0`.

## Maintainer triage workflow and support rubric

1. **Acknowledge and classify** new issues/PRs using the rubric below; require
   the `meterproof doctor --json` output and exit code for bug reports.
2. **Enforce zero-custody hygiene first:** if an issue contains secrets or raw
   billing/prompt data, hide/delete the content immediately and direct the
   reporter to the remediation steps below before technical triage.
3. **Reproduce only with sanitized SYNTHETIC data:** never request raw exports,
   customer PII, prompts, or provider keys.
4. **Record outcome in the public thread:** closed/fixed/needs-synthetic-repro/
   out-of-scope, with no unsupported completeness or accuracy claim.

| Priority | Category | Examples | Target handling |
|---|---|---|---|
| P0 | Security / correctness silent-wrong-verdict | Secret leakage, unsafe output overwrite, report marked verified when evidence is incomplete/unknown, wrong financial verdict | Triage immediately, private security path per `SECURITY.md`, block release until fixed. |
| P1 | Crash / exit `4` regression | Valid documented `v1` input failing unexpectedly, output-path or adapter regression, wrong exit code | Reproduce with a SYNTHETIC fixture and fix in the next completed subphase. |
| P2 | Adapter / UX enhancement | New provider/gateway export request, diagnostics wording, documentation clarity | Label `adapter`/`enhancement`; require a SYNTHETIC schema-only sample with fabricated IDs and amounts. |
| Out-of-scope | Core streaming / enterprise hosting | Kafka/Debezium/Flink shadow execution, WAL/CDC verification, CAS publication, hosted SaaS or multi-tenant operations in Lite | Explain Lite boundary (`LITE_LOCAL_EXPORT_ONLY`, `core_streaming_replay_executed: false`) and refer to Core scope. |

## Zero-Custody Secret and Billing Policy

Maintainers apply the **Zero-Custody** rule: maintainers **never accept, request,
store, or commit** raw billing exports, raw billing logs, customer invoices, raw production prompts,
customer PII, provider API keys, `.env` contents, or credentials. All examples
must be `SYNTHETIC` with fabricated identifiers and amounts.

If a contributor accidentally posts sensitive data:

1. Remove or edit the public content as soon as possible (issue/PR comment,
   attachment, or log).
2. Rotate the exposed credential immediately at the provider; assume compromise.
3. Notify maintainers privately via the GitHub Security Advisory path described
   in `SECURITY.md` so repository history/artifacts can be reviewed.
4. Do not copy the sensitive content into another issue, PR, or commit while
   investigating; use redacted placeholders only.
5. Re-open technical triage only after a sanitized SYNTHETIC reproduction exists.

## Compatibility Matrix

| Component | Supported / tested state | Evidence and honest limits |
|---|---|---|
| Python | `3.13.*` (tested locally `3.13.9`) | Locked offline venv and Lite test suite; other Python versions are unsupported. |
| Windows | Tested locally (wheel build/install and full Lite suite) | Local offline evidence only. |
| Linux Debian 12 | Tested in Cloud Session 1 | `docs/gates/LG1/L1.4_linux_cloud_receipt.md` (historical bounded run only). |
| macOS | `NOT_RUN` | No macOS execution evidence exists and none is claimed. |
| DuckDB / SQLite | `DuckDB 2.0.1` primary + stdlib SQLite fallback; parity verified | Byte-identical JSON/HTML reports across backends; `doctor --store-backend` discloses fallback. |
| Export adapters | Narrow `openrouter_generations.v1` and `litellm_spend_logs.v1` adapters | No universal provider export support; unsupported shapes exit `4`. Unlinked timeouts stay explicit and are never assumed zero. |
| GitHub Action | `.github/actions/meterproof-lite-gate/action.yml` tested locally via Git Bash in L2 | Remote GitHub Actions CI is `NOT_RUN` before push; no hosted workflow execution is claimed. |

## Roadmap Feedback and Honest Usage Analytics Methodology

- Lite guarantees **zero silent telemetry**: no background network calls, no automatic
  upload, and no default usage analytics; `meterproof doctor` reports
  `telemetry_default: DISABLED` and `network_calls_made: 0`.
- Feedback is collected only through public opt-in channels (issues,
  discussions, pull requests) after explicit release publication; any future
  package-index download aggregates would be reported only as coarse public
  counts, never linked to individuals.
- **Current external adoption = `0`.** There are no fabricated users, customers,
  interviews, or adoption numbers: `U0.2` external interviews are `NOT_STARTED`,
  `U1` onboarding activation is `NOT_STARTED`, `U1-U2` activation evidence is
  `NOT_STARTED`, and `L1.4` external human user testing is `NOT_RUN`.
- Proposed release tags are `NOT created`, PyPI publication is `NOT_PUBLISHED`,
  and remote CI is `NOT_RUN` until explicit Owner authorization and push.
- External median onboarding time remains `UNMEASURED`; internal synthetic
  smoke timings, if cited, must be labeled
  `INTERNAL_SYNTHETIC_NOT_USER_ACTIVATION`.
