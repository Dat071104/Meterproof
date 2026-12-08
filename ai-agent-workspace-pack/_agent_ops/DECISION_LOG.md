# Decision Log / Nhat ky quyet dinh

## WAVE-08B FIX3 current disposition (2026-12-08)

**N1 PENDING; N2, N3, N4 and N5 CLOSED within their documented scope. Full live acceptance is incomplete.** The one authorized FPW fix is retained at `520f4b285c509f26aec7f8c493e74bed2818bfcd`: 37 targeted unit tests, 406 offline tests, CI checks and fresh standalone WAL controls passed before commit; standalone measured 69,858,776 bytes in 70.543 s with a 918,480-byte batch reservation and C4 zero. The later full healthy-rule run FAILED native1 at the shared deadline before fresh-cut recovery completed. Last persisted sample: 118.952 s; max paused delta: 172,184 bytes. A causal run completed in 116.988 s. These passes do not override the full-run failure. No second N1 fix was made. The checkpoint/query 256 KiB reservation also stays empirical/PENDING; no blanket hard-bound claim is made.

The remaining verifier traversed all 8 runbooks: 28 steps PASSED, 6 PENDING, 0 FAILED (see actual crosswalk). Missing healthy-alert artifacts and the absent current checkpoint job on the restored stack remain PENDING, not reconstructed as successful observations. 8 fresh independent live tests passed; the exhausted positive N1 case was explicitly deselected and its real failure retained. Published history was restored from the real consistent SYNTHETIC archive only to finish independent procedures, with no new publication/comparison claim. N2 validates complete causal-run samples and rejects the breached-series/healthy-summary mutant; it does not label the failed healthy series PASSED. N3 option(b) keeps every mutant rejected. N4 documents exact explicit-password `create_cdc_slot=False` rotation; N5 fixes the external exact AND path/secret condition, config unchanged.

Evidence: `wave08/wave08b/fix3/fpw-attempt-20261207/`. All completed C4 comparisons and project teardowns report zero historical diffs; final project resources are absent and dataforge remains healthy/untouched. Windows termination 1073807364 is not a pytest verdict; earlier interrupted runs are incomplete history. Historical FIX1 procedure-completeness and FIX2 R1/R3/R4 completion overclaims are superseded. R2/R5/R6/R7 are retained under their reviewed scope.

P6 IN_PROGRESS; G6 PENDING_OWNER_SIGNOFF. Owner boxes/signatures/C1 decisions remain blank, C1 risk OPEN. Full C3 is not required by the scoped P6-tools/tests exception; FIX1 202/0/0 at `0f6c0942507a070c6a5c98b67bdcffa84c903965` remains historical only. USD 0; no keys/provider/cloud/JDK/pulls/push/merge/signoff. Current evidence and limitations: [FIX3 receipt](../../docs/gates/G6/WAVE-08B_FIX3_receipt.md).


## DEC-0001 — Repository layout (2026-11-19)

- **Context:** GitHub repo was empty; `D:\DATA_ENGINEER\METERPROOF` held the source pack clone (with its own `.git` and the pack's own `_agent_ops`), the overlay zip/extraction and PDFs.
- **Options:** A) make `D:\DATA_ENGINEER\METERPROOF` the repo (nested pack `.git`, foreign memory, zip/PDF in tree); B) clone into `D:\DATA_ENGINEER\METERPROOF\Meterproof` and embed the pack from the outside source checkout.
- **Decision:** B.
- **Rationale:** fresh project-owned memory, no nested repository, source pack stays updatable with `embed_pack.py --update`, source material stays out of the public repo.
- **Consequences:** the parent folder is a workspace for source material; the repo root is `Meterproof/`.

## DEC-0002 — Advisor/executor split (2026-11-19)

- **Context:** owner wants Claude Code as advisor from start to finish and Codex as executor.
- **Decision:** one subphase per work order; Codex implements on a branch and commits locally; Claude reviews diff + receipt and re-runs cheap checks; owner merges, pushes, signs gates. Defined in `docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md`; Claude skill `.claude/skills/meterproof-advisor/`.
- **Consequences:** slower per subphase, but each merge on `main` has an independent review and an evidence trail.

## DEC-0003 — Just-in-time open-source study (2026-11-19)

- **Context:** an external research pass proposed studying 12+ repositories, partly inside P0.
- **Decision:** keep the list in `docs/research/OSS_REFERENCE_REGISTER.md`; study each only at the milestone that needs it, bounded, with a review file; AGPL/ELv2/archived are study-only.
- **Rationale:** P0 must freeze contracts, not become a reading phase; the proposed "new ideas" already exist in v3.4 (P5.4 capsule, publication gate).

## DEC-0004 — Validator status rule (2026-11-19)

- **Context:** `validate_overlay.py` asserted every milestone is `NOT_STARTED`, so CI would fail as soon as P0 legitimately started.
- **Decision:** allow the contract's gate states; `PASS`/`HUMAN_GO`/`HUMAN_CONDITIONAL_GO` require `docs/gates/<GATE>/<GATE>_GATE_RECEIPT.md`. CI installs `jsonschema==4.23.0` so schema checks run.
- **Evidence:** positive run exit 0; PASS without receipt exit 3; unknown status exit 3 (scratch copy, 2026-11-19).

## DEC-0005 — Re-embed the pack from an LF checkout (2026-11-19)

- **Context:** `PACK_MANIFEST.json` hashes raw bytes. The source pack checkout uses `core.autocrlf=true`, so 62/145 shipped files were CRLF on disk while Git stores LF (this repo's `.gitattributes` forces `eol=lf`). Fresh clones would mismatch 62 manifest hashes and `embed_pack.py --update` would treat them as host-modified.
- **Decision:** before the first commit, removed the just-created pack folder and generated root adapters, re-ran `embed_pack.py` from a `core.autocrlf=false` clone of the same commit `d4df794` (scratch dir), restored the filled memory files.
- **Consequences:** manifest hashes equal Git-normalized bytes. Future `--update` must also run from an LF checkout. Upstream fix recommended in the pack repository: ship a `.gitattributes` (`* text=auto eol=lf`) or hash normalized bytes.

## DEC-0006 — Waves allowed (owner, 2026-11-19)

- **Context:** after P0.1 the owner allowed larger prompts ("prompt phase lớn / wave lớn cũng được") and asked that every prompt load its skills explicitly.
- **Decision:** a work order may run several consecutive subphases as a wave. It never crosses an owner-signed gate or an unapproved cost. Each subphase keeps its own receipt, commit, checkpoint and review verdict. Policy decisions are pre-approved in the order as D1…Dn. Every order starts with `@start-here` and a START_HERE tiered skill-loading block. Rules: `docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md` → Waves.
- **Trade-off:** fewer round-trips and less copy-paste, but larger diffs per review and a later stop when something goes wrong. The per-subphase checkpoints and verdicts contain that risk.
- **First use:** WAVE-01 = P0.1 FIX1 + P0.2 + P0.3. P0.4 stays separate (dependencies, Docker downloads, LICENSE).

## DEC-0007 — Overlay installer retired (owner, 2026-11-19)

- **Context:** After the first import, a refused dry run still planned two `ADD` entries for `data/fixtures/`, which had been relocated to `tests/fixtures/`; six intentional conflicts caused refusal before any write.
- **Decision:** Overlay installer retired for this repository after the first import (2026-11-19). Future overlay revisions are merged by reviewed diff under a work order; install_overlay.py --apply is never run here. The two ADD lines for data/fixtures/ are plan output of a refused run, not writes.
- **Evidence:** Final clarified dry-run pair returned process exit 2 twice; stdout SHA-256 matched across runs (`F23FA1BCE8BEFBDEA0461BDEA48D53834E20D4CFF35F2DCA9D2C71E73C4F270A`), stderr SHA-256 matched (`C60AE641A8E3E398CC7437F768C781CD10713BB235B2B02553FA93352F45BD97`); no installer-created Git changes; PACK_MANIFEST 145/145.
- **Consequences:** Do not run this installer with `--apply` in this repository. Merge future overlay changes only as a reviewed diff under an owner-authorized work order.

## DEC-0008 — Comparison status and business verdict are two axes (owner, 2026-11-20)

- **Context:** WAVE-01 review C1. `DOMAIN_SPEC_v1.md` truth table and `LINEAGE_AND_TRACE.md` mapped "invoice differs from policy charge" to comparator `DIFFERENT`, while `DOMAIN_AND_EVIDENCE_CONTRACT.md:23` says the comparator (batch vs stream vs oracle) is not the business decision. `verification_decision.v1` accepted `MISMATCH` with `NOT_COMPARABLE`/`ERROR`/`DIFFERENT`, contradicting SOURCE_CUT_PROTOCOL §9.
- **Decision:** `comparison_status` states whether the independent computations (SQL/dbt, Flink, oracle where applicable) agree on a comparable cut. `business_verdict` states what the evidence says about the declared scope. Only `EQUAL` permits a positive conclusion, `VERIFIED` or `MISMATCH`. `DIFFERENT`, `NOT_COMPARABLE` and `ERROR` permit only `INCOMPLETE` or `UNDETERMINED`, block the candidate and require a failure slice (§11). F1 = `EQUAL` + `MISMATCH`. The MP-004 wrong-rule regression = `DIFFERENT` + `UNDETERMINED` (or `INCOMPLETE` when a known segment is missing).
- **Options rejected:** allow `DIFFERENT` + `MISMATCH` (an engine disagreement is not evidence about the bill); keep the spec table and patch only §9 (still contradicts contract line 23 when F1 runs for real).
- **Consequences:** contract v1 is edited in place before freeze (WAVE-02 Step 0). A positive claim, in either direction, needs independent agreement.

## DEC-0009 — License Apache-2.0 (owner, 2026-11-20)

- **Decision:** the public repository is licensed Apache-2.0 (patent grant; same family as the Flink/Kafka/Debezium references). WAVE-02 adds the canonical `LICENSE` text. Study-only references (AGPL/ELv2) are still never copied.
- **Closes:** RISK-0008 once `LICENSE` is committed and merged.

## DEC-0010 — P0.4 local Docker authorization (owner, 2026-11-20)

- **Decision:** WAVE-02 may pull pinned official images (PostgreSQL, Kafka, Debezium Connect, Flink, an S3-compatible store only if an official maintained image exists, gitleaks, and a JDK 17 build image), run per-profile smoke checks, and run the full local lab once to measure memory/disk. It must then tear everything down (`down -v`, no leftover containers/volumes). No cloud, registry push, paid API or public port. Host ports bind to 127.0.0.1 only.

## DEC-0011 — WAVE-02 Amendment 01, P0.4 dependency, network route and Gitleaks allowlist (owner-delegated advisor amendment, 2026-11-20)

- **Context:** WAVE-02 P0.4 could not complete `uv sync` with dbt-core 1.12.7 because `dbt-core-experimental-parser` builds by fetching an unhashed binary from GitHub. The host's normal route to GitHub and GHCR also times out. The advisor issued `docs/ops/prompts/WAVE-02_AMENDMENT-01.md` with the owner's delegation; A1-1 through A1-6 override only the cited W2-D8 and AUTHORIZATION lines.
- **Decision:** apply A1-1..A1-6: artifacts `NOT_PINNED`, omitted from `full`, object-store choice P3 and no license request; dbt-core `>=1.11.17,<1.12` with the latest dbt-postgres 1.11.x and Python 3.13; Gitleaks via the maintainer's Docker Hub image at its verified digest; official GitHub reads by per-command address override to `140.82.112.3` with TLS verification; mypy pinned to 1.19.1, the newest version resolving in the one lock with dbt 1.11; `.gitleaks.toml` has exactly one AND allowlist scoped to the pack manifest path and 64-lowercase-hex digest shape. Do not split the uv groups or edit the pack manifest/history.
- **Evidence:** the Gitleaks README lists both images; Docker Hub reports the v8.30.1 index digest `sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f`; `git ls-remote` resolves both action tags through the approved override. Full lock sync has 69 packages; `dbt --version` reports core 1.11.17 and postgres 1.11.0; lock scan finds no experimental parser and 0 sdist-only entries. Mypy 2.4.1's `pathspec>=1.0.0` conflicts with dbt-core 1.11.17's `pathspec<0.13`; A1-5 authorizes 1.19.1. A1-6 classifies the original `PACK_MANIFEST.json` digest hit as a false positive; configured history and working-tree scans report no leaks, and controls detect the non-hex manifest token and digest under `api_token` elsewhere (2 findings, exit 1).
- **Consequences:** no license request, GHCR pull, global Git/network/DNS/hosts/proxy setting, or Docker Desktop setting change. The full-lab measurement excludes an object store. Gitleaks false positive is cleared with no pack manifest or history changes; configured scans and negative controls pass. Step 1.7 full profile and measurement pass; any new finding triggers STOP.

## DEC-0012 — Exact hygiene exception for the required Compose placeholder (owner, 2026-11-20)

- **Context:** W2-D9 requires a tracked `infra/compose/.env.example`, but the existing `ai-agent-workspace-pack/_agent_ops/tools/check_repo_hygiene.py` treated every tracked `.env.*` file as forbidden. In the first offline clean clone, the runbook hygiene command exited 1 on this required placeholder, so Checkpoint 1 could not pass.
- **Decision:** allow only the exact path `infra/compose/.env.example` in the tracked-file and filesystem-artifact checks. Keep all other `.env.*` paths forbidden; do not change the placeholder path or loosen the pattern globally.
- **Evidence:** added an exact one-path exception and unit controls for the allowed Compose example, `infra/compose/.env.local`, and `other/.env.example`. The 14-test Step 1.5 suite and local hygiene check pass. The fresh no-hardlinks offline checkout at `aff1b2f8809b8d52349d8452767c3e96428cb4cd` passes all runbook commands with no tracked forbidden files or filesystem artifact findings.
- **Consequences:** this owner-authorized exception is narrow and tied to the W2-required placeholder; all other `.env.*` files remain blocked. Checkpoint 1 passes.

## DEC-0013 — OPEN-Q-1 confirmed: unlinked billed provider records (owner, 2026-11-21)

- **Decision:** a provider record that is billed but cannot be correlated with any app attempt counts only as unattributed known spend. It is never attached to a logical request, and the affected provider-spend scope stays `UNDETERMINED`. This is the existing `DOMAIN_SPEC_v1.md` default (line 71, OPEN-Q-1 at line 109), now confirmed.
- **Consequence:** P1.2 does not stop when such a record appears. It records the record in the unknown register.

## DEC-0014 — G1 spike provider policy: OpenRouter free variants only, USD 0 spend (owner, 2026-11-21)

- **Context:** P1 needs real provider calls. The owner has an OpenRouter key and chose free model variants. Their limit is a daily request quota, not money. The owner wants a fallback list of models in one request, to keep the request count low.
- **Decision:**
  - **Provider and models.** OpenRouter only. Each chat call sends a `models` fallback list of at most 3 IDs. Every ID must end in `:free` and have `pricing.prompt`, `pricing.completion` and `pricing.request` equal to "0" in the live `/api/v1/models` listing at run time. The client refuses to dispatch any other model.
  - **Owner's preference order** (live IDs checked on 2026-11-21): `nvidia/nemotron-3-ultra-550b-a55b:free`, `nvidia/nemotron-3.5-super-vl:free`, `particle-ai/particle-1:free`. Re-check them at run time and drop any that has disappeared.
  - **Spend cap: USD 0.00.** `GET /api/v1/key` runs before and after every live session. If key usage changes, stop and report.
  - **Request cap: 150 HTTP calls to OpenRouter for the whole wave.** Chat calls, generation lookups and key checks all count. The cap drops further if the live key reports a lower daily limit: then it is that limit minus 20%. A ledger is kept outside the repository.
  - **Key handling:**
    - the key lives only in `D:\DATA_ENGINEER\METERPROOF\.meterproof\openrouter.env` (`OPENROUTER_API_KEY=...`), outside the repository; the advisor created the file with an empty value;
    - only the spike client loads it, and agents never print, cat or echo it;
    - error messages redact it.
  - **Runs.** Codex may run the live calls under these guards. No spend means no exception to "the executor does not spend" is needed.
  - **Origin.** Live provider-backed records are `SANDBOX`; hand-made fixtures stay `SYNTHETIC`. Prompts are synthetic and contain no personal data, because free endpoints may retain prompts.
- **Consequence:**
  - no non-zero provider charge will be observed in G1;
  - cost provenance is proven only for a provider-stated cost of 0;
  - G1 must state this limitation, and a later paid or owner-export run would be needed to prove non-zero cost.

## DEC-0015 — WAVE-03 / WAVE-04 shape, subagents and verify loop (owner, 2026-11-21)

- **Decision:**
  - WAVE-03 = G0 close-out (Step 0) + P1.1–P1.4 + the G1 packet, drafted and unsigned. P1.5 is the owner's decision.
  - WAVE-04 = P2.1–P2.4 + the G2 packet. It is written now, but its Step 0 stops unless the G1 receipt shows the owner's `HUMAN_GO`, or a `CONDITIONAL_GO` whose conditions the advisor has reconciled.
  - Both waves use skill-loaded, read-only verifier subagents in a bounded verify loop: at most 3 fix rounds per subphase, then STOP.
  - In P1.4, the SQL reducer and the pure-Python oracle are written by two isolated subagents, in sequence, each limited to its own path. Neither reads the other's code.

## DEC-0016 — WAVE-04 FIX1→G2 two-lane execution (owner, 2026-12-01)

- **Context:** The pasted order supersedes the never-pasted FIX1 prompt and runner Phase C/D resume. It reauthorizes P2.1 after the earlier 3/3 verification STOP with two fresh FIX1 rounds; cycles 1–3 remain history.
- **Decision:** For this wave only, L-D1..L-D4 and T-D1 replace the single-writer rule in DEC-0006 and DEC-0015. Lane A is the root and owns shared files, integrations and wave-branch commits. Lane B uses one isolated worktree and explicit allowlist at a time; it may run concurrently with Lane A only on disjoint paths. Read-only verifiers may run alongside.
- **Sequence:** Lane B p2.3 overlaps P2.1; Lane B p2.4 starts after the P2.1 commit and overlaps P2.2. Acceptance and integrations remain P2.1 → P2.2 → P2.3 → P2.4 → G2. Each Lane B scratch branch is committed with explicit paths and integrated by Lane A.
- **Verification budget:** P2.1 has two FIX1 rounds; P2.2, P2.3 and P2.4 have three rounds each. Use targeted checks in the inner loop and full suites at checkpoints. Tear down the database at every checkpoint, STOP and end.
- **Trade-off:** Estimated token use is 1.3–1.5× a single-writer run. It overlaps independent adapter and dbt work while keeping acceptance order, branch integrations and shared-file writes serialized.
- **Authorization:** Approved by the owner pasting `docs/ops/prompts/WAVE-04_FIX1-G2_CODEX.md` on 2026-12-01. Cost remains USD 0; no provider call, push or merge is authorized.

## DEC-0017 — Provider identity binding at API-client ingest (owner via pasted order, 2026-12-01)

- **Context:** `source_receipt.v1` is frozen and contains no provider/account identity fields, while P2.1 provider-attempt and provider-observation records need those identities for generation attribution.
- **Decision (R-D1/R-D2):** The server derives `provider_id` and `provider_account_ref` from the verified API client configuration, not from a receipt body. A client may define `provider_binding: {provider_id, provider_account_ref}`; the provider slug is lowercase and the account reference is an operator-assigned opaque label, never a credential/key hash, email, user/org/workspace identifier or provider response field. A receipt with a generation ID from an unbound client is rejected with HTTP 422 before any write; a generation-free receipt does not require a binding. `source_receipt.v1` remains unchanged and rejects provider identity fields in its body.
- **Persistence:** New revision `0003` adds nullable `provider_id` and `provider_account_ref` to `source_receipts`, requires the pair to be both null or both set, and requires both when a generation ID is present. The API stores the binding with the receipt and outbox row in one transaction. The worker copies it into `provider_attempts` and `provider_observations` from the persisted receipt, without a worker-time lookup. A duplicate key with the same payload digest but a different binding returns 409. The ERD documents these server-derived columns without changing keys, indexes or FKs; revision `0002` is immutable.
- **Test configuration:** SANDBOX app and provider-evidence clients use `openrouter` / `openrouter-sandbox-01`; this configured label is not evidence about a real provider account.
- **Limitations:** One binding per client means multi-account apps need one client per account; an incorrect operator binding can misattribute evidence and P2 cannot detect it. F1-D3 remains unchanged. These limitations are recorded in P2.2 evidence and RISK-0020.
- **Authorization:** Approved by the owner by pasting `docs/ops/prompts/WAVE-04_RESUME-P2.2-G2_CODEX.md` on 2026-12-01. No provider call, spend, push or merge is authorized.
## DEC-0018 — FIX2 pre-approved evidence policies and OPEN-Q-2 (2026-12-02)

Owner authorization: WAVE-04 FIX2 and Amendment 01 pasted by owner. D1 keeps one
canonical provider receipt per binding/generation in P2; RISK-0022 defers
re-observation history and link upgrades to P3.1. D5 keeps PROVIDER occurred_at
on the APP clock in P2, as FIELD_ORIGIN_MAP.md:18 specifies. **OPEN-Q-2 / P3.1:**
reconcile that meaning with DOMAIN_SPEC_v1.md:17 and
services/spike_app/provider_evidence.py:124-125 (provider created_at).
No contract was changed. D7' selects the freezer default for the engine while
replay_manifest.v1 and schema_examples.json remain permissive and frozen;
implementation awaits Phase 3, blocked at D6 on the seeded dbt sidecar.

## DEC-0019 — G1 cost-evidence timing (owner, 2026-12-02)

The G1 condition "non-zero provider cost evidence (paid run or owner export)"
now applies before G3 signoff instead of before P3. It remains OPEN in the G3
packet. This WAVE-05 order authorizes P3 work without provider calls; budget
remains USD 0.

## DEC-0020 — WAVE-05 pre-approved P3 decisions (owner order, 2026-12-02)

WAVE-05 implements D2-D10 as written in
`docs/ops/prompts/WAVE-05_P3.1-P3.4_CODEX.md`: provider event time uses
provider-stated `created_at` normalized to UTC; unlinked provider evidence is
unattributed and UNDETERMINED; append-only provider observation revisions
support as-known-at selection; `published_at` is report-version-only; a new
sealed bundle contract and immutable writer/verifier are additive; migration
0005 supplies append-only history and publication CAS state; deterministic SQL
replay runs against isolated schemas; publication requires the full decision
and coverage gate; the oracle generation key includes provider/account binding;
RISK-0021 is unchanged unless P3.1 resolves it naturally. Frozen v1 schemas,
schema examples, revisions 0001-0004, SQL spike and oracle dependencies remain
constrained exactly as in the order. No provider call, key file, cloud or spend.


## DEC-0020 Amendment 01 clarification (owner order, 2026-12-02)

The owner-invoked Amendment01/ADDENDA supersede the initial summary above:
0005=P3.1,0006=P3.2,0007=P3.4; oracle D2/D3/D9 allowed; pinned committed
receipt/revision membership and earliest admitted APP anchor; independently
selected raw history; typed P2 sidecar sealed with one snapshot; scoped
execution fence before candidate computation. No new policy was selected by
the executor. Execution stopped at P3.1 for missing negative-first evidence;
existing test-first requirement is enforced without a retrospective waiver.

Recovery01 is owner-authorized (57f3600): mutation controls replace missing chronology. No exemption from R4 protected paths inferred; R2/R4 lint conflict sent to advisor. No policy changed.

## Recovery01/A authority and implementation notes (2026-12-02)

Owner-invoked addendumA (5ffccc2) resolves R2/R4: provider_evidence.py WIP is in
scope; G1C files, G1 receipts, attributes and pinned fixture bytes stay protected.
Recovery mutation controls replace the missing chronological evidence. No new
billing/coverage/gate policy was invented. P3.1-P3.4 checkpoints are8a9503a,
aad1a49,3fa537c,ab16988; final integrity refinement7eb05a6. G3 stays unsigned,
G1 nonzero-cost condition OPEN. Windows-only no-overwrite directory publication
fails closed on other platforms. Full configured Mypy uses a module-only
attr-defined override for the already checkpoint-frozen0005 dynamic Alembic op
substitution; runtime migration tests remain required. No frozen revision edit.

Phase5 platform refinement supersedes the Windows-only implementation note above: supported Windows/Linux native atomic no-overwrite primitives now tested. No new dependency,lock or business policy. Other unsupported platforms fail closed.



## Phase 5 local-main integration (2026-12-02; authoritative current state)

Owner explicitly authorized this records closeout and local main merge. Packet
f54cb32 and merge 1817047 incorporate main 21f2ed1. Source conflict: none;
pyproject.toml retains main's config-relative mypy_path/stub exclusion and the
branch's frozen-0005 override. Both implementation-log histories are retained.
G1 non-zero-cost condition is CLOSED by Dat: see G1_GATE_RECEIPT.md Owner decision
and G1C_receipt.md (SANDBOX provider total USD 0.00000099; bounded spike evidence).
G1 retains CONDITIONAL_GO. G3 remains IN_PROGRESS / UNSIGNED; owner decision blank,
release checklist unchecked. No P4 authorization, push or new provider call.
Main's -text fixture rule restores the historical committed CRLF bytes; earlier
closeout warnings about external normalization are superseded by this authorized
merge and post-merge offline checks. Historical OPEN/no-merge notes describe the
prior execution, not current condition state. WAVE-05 itself incurred USD 0.
RESUME_POINT: /meterproof-advisor review WAVE-05; Dat alone may sign G3.

## DEC-0021 ? FIX1 pinned period exclusions (executor implementation of F3)
For pinned temporal cuts, retain cross-period anchors/history, select the latest
admitted revision before period filtering, and apply [start,end) to monetary facts.
Ordinary period filtering is not an incomplete-evidence exclusion. Missing anchors,
unresolved provider obligations, missing invoice coverage and explicit exclusions
remain fail-closed. dbt and stdlib oracle implement independently; real sealed full
canonical comparisons cover both periods and linking corrections. Legacy non-pinned
fixture semantics remain unchanged. Owner-authorized FIX1 scope; no gate decision.

### DEC-0021 additive clarification ? FIX2 R2
Invoice monetary facts/counts use event time [start,end), regardless of period-labelled imports. Candidate unresolved_items follow the same period; external_provider_scope remains cut-scoped and unresolved obligations fail closed. Whole-import population equality precedes period filtering. Independent oracle already implements these predicates; SQL now aligns.

## DEC-0022 ? WAVE-06 owner-approved decisions D1?D18
Authority: owner-launched WAVE-06 Rev 2; order commit 023c271. Implement these decisions without reinterpretation; frozen conflicts STOP.
DECISIONS (pre-approved; implement, do not re-decide; a real conflict with code or a frozen contract -> STOP)
D1 Scope and cost. P4.1–P4.4 plus an unsigned G4 packet. Local Docker only (compose profiles cdc/stream/full),
   SYNTHETIC/SANDBOX origins only, no provider/cloud/paid calls. USD 0.
D2 Resources [C14]. Docker allocation ~7.61 GiB shared with unrelated containers. Start with: PG 512MiB; Kafka 1GiB
   with -Xms256m/-Xmx512m; Connect 1280MiB with -Xms256m/-Xmx640m; JM 1GiB/process 768MiB; TM 1640MiB/process
   1280MiB; parallelism 1. Build Maven sequentially while heavy services are down, with its own memory cap. Report
   per-container peaks/OOM flags, total Docker usage incl. unrelated containers, and disk headroom. Tune within the
   pins/allocation before calling anything incompatible; if the runtime cannot fit with a measured margin -> STOP
   with numbers. Never stop unrelated workloads or change the Docker allocation.
D3 Outbox reality [C4]. Source receipt history is append-only; outbox_events carries mutable delivery bookkeeping
   used by services/durable_worker/worker.py — preserve that behavior. Revision 0009 rejects DELETE and any change to
   outbox business identity/payload/hash/routing/import fields while permitting only the existing worker bookkeeping
   columns. Capture INSERT and initial-snapshot rows; filter bookkeeping UPDATEs before the router, with live evidence
   that they cause no new business delivery/effect. Never disable existing source/admission/revision triggers.
   UPDATE/DELETE/tombstone coverage comes from an isolated raw probe (D5). No source-table polling may replace WAL
   delivery; bounded health/status polling for orchestration is allowed.
D4 Router, keys, converters [C3]. Configure the pinned Outbox Event Router explicitly for the real 0002 columns:
   event id = source_event_id, routing discriminator = source_kind, payload = payload, event type = event_type, and
   exact APP/PROVIDER/INVOICE topic mappings from ADR-005. Kafka keys are unambiguous tuples containing the ADR-005
   fields, never aggregate_id alone. A small packaging-only Connect SMT is authorized if built-in transforms cannot
   preserve these keys and source metadata; it contains no billing/selection logic and preserves payload semantics.
   Define and test converter key/value settings (JsonConverter, no schema registry, no Confluent-licensed parts),
   JSON payload expansion vs string encoding, headers, null/tombstone handling. Preserve Debezium op/snapshot status,
   source LSN and txId in the transport envelope/audit before routing; snapshot-unavailable coordinates stay
   explicitly null with provenance. Golden captures from the real 3.7.1 router prove all three keys/topics and
   snapshot-to-WAL metadata, including an invoice without logical_request_id.
D5 Privileges and setup [C11]. Run Alembic through the new revision first. A local admin step (tools/meterproof/
   p4_setup*.py) then provisions env-secret-backed NOSUPERUSER/NOCREATEDB/NOCREATEROLE/NOINHERIT CDC and sink login
   roles; passwords never appear in migrations, recorded commands, config dumps or committed files. CDC role: CONNECT,
   USAGE on meterproof, SELECT only on outbox_events; admin pre-creates the fixed pgoutput publication
   FOR TABLE meterproof.outbox_events; publication.autocreate.mode=disabled; one fixed slot; heartbeats on;
   snapshot.mode=initial. State explicitly that REPLICATION is an elevated local-lab capability, not table-level WAL
   authorization. Sink role: USAGE + required DML on its pre-created schema/tables/sequences only; no ownership or
   inherited/PUBLIC grants reaching Core tables. Prove real CDC capture and real-role denied writes to source,
   decision, report and pointer tables. The raw probe (test-only table in its own schema, created by the test fixture,
   never by a migration) has its own publication/slot/privileges/connector and is removed after its sequential test.
D6 Retention and backpressure [C12]. Slot-loss drill only on a disposable, explicitly named scratch DB/connector/slot,
   connector stopped first, never the primary lab slot: delete the slot, keep stored offsets, and show the resume
   preflight REFUSES (invalidates the old cut) instead of silently accepting a new initial snapshot; recovery needs an
   explicit fresh snapshot, new cut/descriptor and re-proven identities. No unbounded WAL generation: record a fixed
   write/time budget and abort thresholds before the drill; monitor pg_replication_slots state, retained WAL, Kafka
   log-start/end offsets, log bytes and Docker disk. Pre-create non-compacted business topics with explicit
   partitions and retention longer than the test/recovery horizon. A scratch Kafka expiry test proves an unavailable
   required start offset BLOCKS with no earliest/latest fallback; a capped downstream pause/resume shows observed
   lag/retained-byte growth, recovery without gap and no unbounded buffering.
D7 Java independence [C5]. Phase 0 commits docs/contracts/P4_STREAM_ADDENDUM.md containing EXACTLY these neutral
   rules (cite DOMAIN_SPEC_v1, DOMAIN_AND_EVIDENCE_CONTRACT, DEC-0021; no new semantics):
   - PROVIDER: latest admitted revision ordered by first_observed_at, then DB-allocated revision_number.
   - APP anchor: earliest admitted APP receipt ordered by occurred_at, first_observed_at, source_receipt_id.
   - Select the revision BEFORE period attribution/filtering; linked PROVIDER period attribution follows the admitted
     APP anchor; half-open [start,end) on money; ordinary period filtering is not an incompleteness exclusion.
   - Unresolved obligations are cut-scoped and fail closed; timeouts/unlinked provider evidence stay UNDETERMINED
     items, never zero cost; whole-import invoice coverage per the P3 coverage rules.
   Java receives receipt bodies through real Kafka and may receive, from the same sealed snapshot via a
   packaging-only, hash-bound sidecar: raw provider bindings (provider_id, provider_account_ref), admission/revision
   facts, invoice import/coverage facts, price-policy values and case membership. Missing required metadata BLOCKS;
   no live DB lookup, no inferred binding. Java independently selects revisions, links anchors, computes amounts and
   unresolved items; it must NOT consume SQL-selected anchor_receipt_ids, selected winners, SQL facts or oracle
   answers, and you must not read/port dbt, sql_spike, oracle or core/replay/temporal.py as algorithm sources.
   Record raw-input lineage and hand-worked temporal/tie/cross-period cases in the P4.3 receipt.
D8 Time and state [C9]. Bounded lab watermark: 5-second bounded out-of-orderness, 1-second partition idleness —
   recorded as test configuration, not a provider-completeness guarantee. Membership only from the sealed knowledge
   cut. Retain admitted raw observations/revisions through terminal closure; beyond-watermark admitted evidence goes
   through correction/recomputation, never dropped silently. State TTL disabled for this finite replay; state bounded
   by the sealed population and released only after durable final receipts. Unbounded-stream TTL safety: unproven
   (risk entry). Later knowledge needs a new cut, never mutation of an old one.
D9 Identities and schema [C2][C10]. Raw-delivery audit per record: source identity (tenant_id, source_kind,
   source_event_id, source_receipt_id, payload_sha256), Debezium LSN/txId/op/snapshot, transport_delivery_id =
   (topic, partition, offset), and read-attempt id (distinct from coordinates). Transport ids never enter
   source_receipt.v1. A duplicate delivery or connector retry produces another audit row, no second canonical
   effect, never a new provider attempt; APP/PROVIDER/INVOICE stay distinct streams. Keep strict frozen v1 receipt
   validation: unknown receipt fields, unknown schema versions, missing required fields and invalid source/outcome
   pairs produce a retained rejection/dead-letter record and BLOCK the cut; only explicitly extensible
   transport-envelope fields may be ignored, with audit. Probe-table additive DDL is tested separately and labelled
   as transport-only scope.
D10 Sink and replay isolation [C6]. Revision 0009 adds a separate schema (e.g. meterproof_stream) with: candidate
   rows keyed by execution_id + tenant/origin/period/policy/business key; an inbox keyed by (execution_id,
   tenant_id, source_kind, source_event_id) — document this source-qualified clarification of ADR-005 in the
   addendum; sink commit receipts. Each independent replay uses a fresh execution_id; recovery keeps it. One serial
   JDBC writer transaction inserts the inbox identity and all affected deterministic candidate effects; any failure
   rolls back both; a payload-hash conflict BLOCKS. Replayed inputs must rebuild restored Flink state even when the DB
   already has their effects (never suppress upstream state reconstruction via the inbox); prove replay cannot
   overwrite a newer complete candidate with a stale partial aggregate. Tests: duplicate input, rollback, partial-run
   restart then a new event, cross-source identical event ids, three fresh executions without deleting shared source
   evidence. At-least-once delivery + idempotent effect; no end-to-end exactly-once claim.
D11 Checkpoint semantics [C7]. RuntimeExecutionMode.STREAMING explicitly, KafkaSource with explicit start offsets and
   setBounded(exclusive end offsets), checkpointing, declared restart strategy; never BATCH/AUTOMATIC as a
   substitute. Enable checkpoints after tasks finish via the pinned 2.2.1 API/config and prove end-of-input behavior
   on the real job. One persistent host directory bound to the same Linux checkpoint URI in JM and TM. Success needs:
   source progress covering every vector endpoint, terminal finalization, a completed checkpoint covering that
   finalized state, flushed JDBC effects and a matching sink commit receipt. A timer checkpoint before the last input,
   job FINISHED, Kafka group offsets or a savepoint alone are insufficient. Run a tiny pinned-version compatibility
   probe first; if covering completion cannot be evidenced -> BLOCKED, never an invented checkpoint id.
D12 Same-cut proof and P4 artifacts [C1][C2]. Keep the P2 source manifest, sealed bundle, DB rows and hashes
   unchanged; do not claim new artifacts validate as replay_manifest.v1; do not rewrite a bundle's NOT_RUN stream
   fields. Freeze with include_snapshot=True and seal the same-transaction export. New versioned P4 input descriptor
   (schema under pipelines/flink_java/contracts/) binds: source manifest SHA, bundle digest, PG snapshot/LSN, CDC
   snapshot/handoff evidence, explicit Kafka start/end vectors as arrays of {topic, partition, offset} (end exclusive),
   pinned topic identity/partition topology, Flink code SHA + JAR SHA, policy/config, external scope hashes. Seal it
   before Flink runs; write a separate immutable completion receipt (checkpoint id, final watermark, sink
   keys/count/digest, commit evidence). Fail on topic recreation, truncation, missing partitions or unavailable
   starts; auto offset reset disabled. Reconcile deduplicated (tenant_id, source_kind, source_event_id,
   source_receipt_id, payload_sha256) against admitted sealed rows; classify/audit out-of-scope records without
   applying them; undeclared in-scope extras, missing identities or changed payloads -> NOT_COMPARABLE/BLOCKED with a
   diff. Never substitute lag, max LSN or counts. Negative controls: missing event, changed payload, foreign-scope
   event, duplicate boundary delivery, unavailable start offset.
D13 Comparison [C15]. Export exactly one {case_id, origin, facts} row per declared case, sorted, full agreed fact
   fields, decimal scales, sorted unordered arrays, stable provenance. Preflight both bindings, unique/exact case
   membership, policy/coverage/correction closure, descriptor integrity and completed sink/checkpoint evidence;
   reject duplicate cases and missing/extra fields; then call the UNCHANGED core.comparator.compare_candidates
   (never hard-code equal hashes as a substitute for preflight). Adapters serialize/select only. Record
   EQUAL/DIFFERENT/NOT_COMPARABLE/ERROR and differing keys; disagreement is not business MISMATCH. P5 verifier,
   mutants and MP-004 stay deferred.
D14 Faults [C8][C9]. T03: record completed checkpoint C0 and its source progress; commit a distinguishable event E
   beyond C0 to JDBC, emit an external durable COMMIT marker, hold a test-only barrier preventing any checkpoint
   containing E; verify marker + checkpoint state, then SIGKILL the actual TaskManager (keep container id, PID,
   exit/restart logs, checkpoint timeline). Resume the same execution from C0; prove E's coordinates were re-read and
   its effect applied once; release finalization; complete a new covering checkpoint; compare final business keys,
   counts and canonical digest with the fault-free run (checkpoint ids/timestamps may differ). Negative control:
   sink idempotency disabled -> double apply detected. Connect kill mid-stream is part of P4.1. T04: permute real
   Kafka consumption/delay partitions (never insert a linked provider before its required DB attempt exists):
   provider-before-APP consumption, within/beyond-bound lateness, equal-time revisions, cross-period anchors, a
   receipt first observed after the cut; finalize only after all endpoints/corrections drain; equal to in-order
   output. T10 stream half: 3 fresh executions of one descriptor -> equal canonical digests.
D15 Phase dependencies [C13]. Phase 1 proves real snapshot/WAL delivery, connector-offset resume, identity coverage
   and retention-loss refusal via the raw audit — not the final JDBC effect guarantee. Phase 2 proves identity
   separation, schema rejection, retention/backpressure and unchanged source attempt identities. Canonical-effect
   assertions from P4.1/P4.2 are discharged in Phase 4 (live T01/T03); record that dependency in both receipts and
   link the evidence before the G4 packet. These named dependencies permit continuation; any other missing
   acceptance evidence still stops the wave.
D16 Java packaging [C16]. Pin exact Flink, Kafka connector 5.0.0-2.2, PostgreSQL JDBC, serializer, test and Maven
   plugin versions; record dependency tree and licenses (Apache-2.0/BSD/MIT only). Flink runtime deps provided;
   package Kafka/JDBC runtime deps without duplicate Flink classes; keep SPI metadata; strip invalid shaded
   signatures. Verify JAR SHA, Java 17 bytecode, deserialization, JDBC connection and bounded submission on the
   unchanged 2.2.1 images; verify the 5.0.0-2.2 KafkaSource API against the pinned artifacts (do not trust older
   examples). Download pinned artifacts once, then show a cached/offline rebuild. No pin upgrade.
D17 CI. GitHub CI stays light: one optional job running `mvn -B test` (unit only) in the pinned Maven image; live
   CDC/Flink tests stay local and opt-in (env-gated, like METERPROOF_DB_SMOKE).
D18 Claims and records. No exactly-once, no provider completeness from lag/checkpoints, no global accuracy, no
   money-saved claims; the stream path produces a candidate, never a publication (only the existing Core publisher
   writes reports/pointers; nothing in P4 calls it). DEC-0022 summarizes D1–D18; RISK entries for every guarantee
   left unproven. OSS study just-in-time per the register; study-only licenses never copied.



## WAVE-06 FIX2 local retirement decision (2026-12-04)

Owner-authorized order: docs/ops/prompts/WAVE-06_FIX2_CODEX.md. Select an external local SQLite control ledger rather than a table in a disposable Compose database or hand-rolled JSON locking. Record old cut/descriptor and recovery generation before recovery side effects; bind new descriptors explicitly; setup/deploy/preflight refuse old or unbound generations. No source schema, Java, JAR, migration 0001-0010, accepted F2-F4 logic, or Core publication change. Details and limits: docs/contracts/P4_STREAM_ADDENDUM.md and docs/architecture/ARCHITECTURE_DECISIONS.md. Evidence is still in progress; this decision is not gate acceptance.


## WAVE-06 FIX3 explicit control-state bootstrap (2026-12-04)
Owner order WAVE-06_FIX3_CODEX.md. Choose one-time explicit SQLite bootstrap/adoption with path-bound identity and immutable declared legacy eligibility. Reject automatic reader initialization, which cannot distinguish lost history from legacy. Preserve FIX2 history in place; do not add an external identity service or modify Java/migrations. Namespace declarations intentionally authorize initial artifacts for that named lab namespace; exact descriptors can be listed instead. Restore lost control evidence at its identity path. This is a local single-writer decision, not gate acceptance.


## DEC-0023 - WAVE-07A verifier and mutation scope
Owner-approved D1-D14: docs/ops/prompts/WAVE-07A_P5.1-P5.2_CODEX.md. D1 local P5.1/P5.2 USD 0; D2 serial capped Docker/pinned offline Maven; D3 additive verifier and publication-owned admission, no legacy fallback; D4 complete P4 proof, typed errors, preserved ledger; D5 written semantics/manual fixture before healthy parity. Latest admitted revision precedes period attribution: (a) explicit attempt link resolves UNKNOWN, spend uses admitted APP anchor; (b) account-qualified generation correlation does the same; (c) no correlation leaves UNKNOWN and provider evidence unlinked in its own period; (d) superseded revision cannot resolve or spend. D6 external patch mutants and isolated integrity-bound execution, invalid trials never kills; D7 dependency-relevant slices and replay; D8 forced-EQUAL NULL invoice controls/cross-period regression; D9 defer cosmetics; D10 independence; D11 measured-population metrics; D12 offline CI; D13 code/artifact evidence binding; D14 honest claims and unproven-risk records. Reuse frozen primitives; no gate acceptance implied.


## WAVE-07A D3 boundary clarification STOP (2026-12-04)
Phase 0 records committed at 4b0ca82 and 2a341b8. P5 implementation NOT_RUN. D3 says Core never imports tools; existing core/replay/isolated.py:25-26 and seal_snapshot.py:15 import tools.meterproof. D10 names the narrower comparator/publication boundary. Replay behavior is frozen and replay writes are outside ALLOWED WRITES. The order expressly requires STOP for a decision conflicting with existing code. No import was changed. Evidence: external wave07/phase0-d3-boundary-stop.json. This is an order clarification, not a hard-bug attempt or claimed runtime failure.
RESUME_POINT: advisor clarifies that D3/D10 prohibit tools/oracle imports in the new comparator/publication modules while grandfathering existing frozen replay imports, or explicitly amends scope for a separate boundary refactor. After clarification, reverify git/resources, complete Phase 1 intake and implement failing-first verifier/proof/DB publication controls. No branch recreation or Phase 0 repeat. USD 0; all protected artifacts/resources retained and untouched.


WAVE-07A execution is stopped under D5: admission-time edge is unresolved in the written specification. No new admission rule selected. See docs/contracts/P5_SEMANTICS_NOTE.md and the P5.1 receipt for the exact scenario and requested clarification.


## WAVE-07A final reconciliation
WAVE-07A final reconciliation: apply Amendments1/2/3 and exact D-A3.8 conditional shape. Admission proven by sealed membership plus first-observed cut; empty provider scope retains known subtotal NULL rather than zero. Final evidence READY_FOR_REVIEW, owner alone signs G5.


## WAVE-07A FIX1 wrapper boundary (2026-12-04)
- Trusted context is established by load_proof_snapshot; failure raises TrustedContextError before any finalization (non-publishable).
- Post-context failures (descriptor, oracle, proof validation, completion.json) map through one error boundary to finalize_p5_execution with status ERROR and original type: message diagnostic (preserving CutBlocked/RetiredCutError -> NOT_COMPARABLE); finalize_p5_execution accepts optional None oracle/flink rows only for ERROR/NOT_COMPARABLE proofs and persists diagnostic into coverage_summary and unresolved_items.


## DEC-0024 — WAVE-08 P6.1–P6.4 pre-approved decisions F1–F14 and critique amendments G1–G19 (2026-12-05)
Owner signed G5 PASS (`a7ff5d5`) and authorized P6 via `docs/ops/prompts/WAVE-08_P6.md` (Rev 2) on branch `p6/wave-08-p6`.
- **F1–F4 / G1–G5 / G12 / G14 (P6.1):** Local Docker only (`SYNTHETIC`/`SANDBOX`, USD 0). Separate FastAPI `services/verification_api` under `/v1` (GET-only, 405 on writes) with view-backed read adapter matching `core/publication/publisher.py` `read_report` wire bytes via a shared pure serializer. Separate read-client bearer registry (`verification_api` only) plus single runner-seeded `public_demo` anonymous tenant (`SYNTHETIC` only); private/foreign returns 404. Separate `meterproof_read_model` schema in migration 0011 (cluster-safe role checks, no creds in migration) + security-barrier owner-context views owned by dedicated `NOLOGIN`/`NOSUPERUSER`/`NOBYPASSRLS` `meterproof_view_owner`, `SELECT`-only `meterproof_read` role. Escaped plain HTML UI + CSP (no new dependency edits).
- **F5–F6 / G6–G8 / G15 (P6.3):** SELECT RLS on `report_versions`, `report_pointers`, `pointer_movements`, and `meterproof_read_model.*` tables for `meterproof_view_owner` keyed on parameterized `set_config('meterproof.tenant_id', ..., true)` (fail-closed when unset/empty), preserving existing writer roles. `THREAT_MODEL.md` & `SECURITY_MATRIX.md`; T12 extended to `verification_api`; malicious JSON + private guarded local-CSV import entry point (rejection-only, no source-fact rewrite); in-process per-client rate/size limits (413/429); consistent `pg_dump`/restore proof with `meterproof_read` login controls; bounded disposable WAL pressure drill (obs-dependent alert firing/resolution deferred to WAVE-08B); pinned Gitleaks + negative control; credential-free dependency/image advisory scan (USD 0); end-user provider key prohibition proof.
- **F7–F11 / G9–G11 / G16–G18 (WAVE-08B):** `p6_trace` join graph + minimal Prometheus text exporter (no `prometheus_client` edit) + optional `obs` compose profile (digest-pinned Prometheus & Grafana) + live alert firing/resolution drills + fixed-seed `p6_load` with `n>=20` percentile guard + 3+ recovery trials + 8 executed runbooks + local-demo release/rollback/egress firewall/teardown proof. Split dispatch (G18): WAVE-08A executes Phase 0, Phase 1 (P6.1), and non-obs Phase 2 (P6.3), ending `READY_FOR_REVIEW` with obs-dependent P6.3 items `PENDING`.
- **F12–F14 / G13 / G19:** P6.1–P6.4 receipts (`WAVE-07B` R9 provenance), unsigned `G6_GATE_RECEIPT.md` (`PENDING_OWNER_SIGNOFF`), INV-01..INV-12 claims crosswalk + negative control, and F14/G13 external checkpoints in `wave08/` and `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08A_EXECUTION_REPORT.md`.

## DEC-0025 - FIX3 destination reservation through transaction outcome (2026-12-06)
Implementation of the advisor-directed FIX3 work order (`docs/ops/prompts/WAVE-08A_FIX3.md`; not an explicit owner design decision; corrected by advisor per WAVE-08A_FIX3_COADVISOR_REVIEW F01): exclusive O_CREAT|O_EXCL sibling reservation before existing-file adoption or persistence; hold until commit or rollback cleanup. Preserve atomic hard-link no-clobber installation and inode-owned cleanup. This coordinates cooperating wrapper callers across processes on Windows/Linux without changing the frozen adapter or DB contracts. Wait at most 30 seconds; never steal an existing reservation. Session/process crash recovery and ambiguous commit outcome are not claimed by this local exception-safety control.

## DEC-0026 - WAVE-08B C1 per-CVE residual-risk disposition (2026-12-06)

Advisor-directed by WAVE-08B DISPATCH/C1. Keep the exact image digests used by the Phase 4 runs; do not imply that the CVEs were fixed. Scan the pinned P6 and local-demo image digests with pinned Trivy and list each HIGH/CRITICAL CVE with package/version, reachability status and conditional impact in docs/security/BASE_IMAGE_CVE_DISPOSITION.md. Reachability remains UNPROVEN, so each finding is OPEN; the internal demo network, no-public-deployment posture and absence of mounted provider/cloud credentials reduce exposure but do not waive the risk. A future patched digest requires the affected regression/release checks to be rerun. This disposition is not an owner signoff or gate PASS.

## DEC-0027 — WAVE-08B FIX1 observability, runbook, demo-obs, and runtime C1 disposition (`0f6c0942507a070c6a5c98b67bdcffa84c903965`, 2026-12-07)
- Executed `docs/ops/prompts/WAVE-08B_FIX1.md` remediating findings `F01`–`F11`: bounded route labels & Windows-safe atomic metrics snapshot writes, cut-bound + P5 proof `p6_trace`, G7-bounded disposable WAL drill (`tools/meterproof/p6_wal_drill.py`), all-10 causal alert controls, `MeterproofSourceUnavailable` outage omission (no zero dip), live 8/8 (historical procedure-completeness claim superseded by FIX2/FIX3) runbooks (`tools/meterproof/p6_runbook_verify.py`, documenting `meterproof_metrics` restore prerequisite), bounded Flink execution offset lag (`p6_load.py`), per-class claims audit mutants, collision-safe `ensure_metrics_role`, exact 64-hex Prometheus pin + isolated demo `--profile obs` (`prometheus.demo.yml` + Grafana mounts), and exact single-path/single-name `.gitleaks.toml` allowlist for `MeterproofApi429Rate`.
- Upgraded C1 `BASE_IMAGE_CVE_DISPOSITION.md` from `UNPROVEN` to container runtime inspection equivalence groups (`EQ-*`) + explicit `libxml2`/`ssl` unknowns while preserving `OPEN` status (no silent waiver) and recording Phase 3's 10-commit overrun as advisor-ratified.


## DEC-0028 — WAVE-08B FIX2 WAL admission budgets, fresh-cut snapshot, runbook crosswalk, claims negation, C1 table, membership collision, and R7 ratification (`fae1bf6a2b65a577c6bc4e50e52e91513df6acfd`, 2026-12-07)
- Executed `docs/ops/prompts/WAVE-08B_FIX2.md` (`R1`–`R7`) without touching `services/`, `core/`, `app.py`, or Alembic `0001`–`0011`:
  - **R1:** Explicit WAL switch allowance up to live `wal_segment_size` (`16,777,216` B); pre-op admission checks before every insert/switch/checkpoint/consume; remaining-time statement timeout; failure/refusal series JSON persistence. [Historical FIX2 claim superseded; PENDING in FIX3.]
  - **R2:** `CREATE_REPLICATION_SLOT ... LOGICAL pgoutput (SNAPSHOT 'export')` + `SET TRANSACTION SNAPSHOT` + `pgoutput` binary decode and full source reconciliation (`population_equals_source: true`, failing closed on missing rows or zero messages).
  - **R3:** Step-level 8-runbook crosswalk validating referenced JSON assertions, Flink `/jobs/<jid>/checkpoints`, old-accepted -> rotate/reload -> old-rejected & new-accepted across all 4 DB roles and both APIs, and marking unexecuted steps `PENDING` (`teardown` `TD-2` in Phase 3 lab). [Historical FIX2 claim superseded; PENDING in FIX3.]
  - **R4:** `_CLAUSE_BOUNDARY` negation scope in `test_p6_claims_audit.py`. [Historical FIX2 claim superseded; PENDING in FIX3.]
  - **R5:** C1 owner-disposition table in `G6_GATE_RECEIPT.md` with upstream no-newer-digest record and blank owner decisions.
  - **R6:** Live `p6_writer_probe` membership collision control for `meterproof_metrics`.
  - **R7:** `.gitleaks.toml` single-path/single-name allowlist (`0f6c094`) recorded as `advisor-ratified (WAVE-08B FIX2 R7)`.

## DEC-0029 - FIX3 empirical reservation and attempt ceiling

Advisor order permits labelling checkpoint/query reservation empirical; selected that PENDING option. Shared client deadline uses pinned psycopg waits. No P4/service/Core/migration changes. Stop after second unsuccessful N3 control; no third attempt or acceptance inferred.

## 2026-12-08 FIX3 final partial disposition

DEC-0030 - retain the one FPW scoped improvement after valid commit controls, but downgrade full N1 acceptance after composite deadline failure. No second fix. Restore only real synthetic published history to execute independent procedures; missing observations remain PENDING. No code assertions weakened, no gate decision.


## DEC-0031 - FIX4 unchanged-cap single attempt (advisor-directed)

Propagate one absolute caller deadline; preserve default metrics-role behavior. Validate225-row FPW reservation973898B; reuse fresh per-batch disk observations only while charging every intervening reservation. Scope startup/teardown out; all setup/alerts/recovery share120s. Retain empirical256KiB checkpoint/query PENDING regardless of healthy outcomes. This is the FIX4 advisor order, not owner risk acceptance.

## DEC-0032 - Advisor acceptance of WAVE-08B and G6 readiness (2026-12-08)

Advisor accepts WAVE-08B at `a96de3d` with one disclosed residual: the 256 KiB checkpoint/query WAL reservation stays empirical (N1, co-advisor PARTIAL). Rationale: every other SEC-13 bound (per-batch, per-switch, total, time, disk) is admission-enforced and live-verified twice under unchanged caps; an honest PENDING beats an overclaim. Advisor recommends owner Option A (accept the narrowed claim) over Option B (one more cycle). The Phase 3 round-budget deviation and the `.gitleaks.toml` single-path allowlist remain advisor-ratified, subject to owner override. This is not owner risk acceptance; G6 stays PENDING_OWNER_SIGNOFF.

## DEC-0033 - Owner G6 signoff decisions (Dat, 2026-12-08)

Dat's words: "N1 chọn A, C1 đồng ý theo đề xuất , làm tối ưu cho tôi là được, go". Dat then confirmed the advisor's option "PASS + CI + merge (Recommended)". Decisions:
- N1: Option A. The narrowed SEC-13 claim is accepted; the 256 KiB checkpoint/query WAL cost stays an empirical reservation.
- C1: every equivalence group as proposed. Accept `EQ-PG-KRB5`, `EQ-PY-PIP-VENDORED`, `EQ-OS-PERL-SQLITE`, `EQ-OS-UNUSED-UTILS`. Defer `EQ-PG-GOSU-STDLIB`, `EQ-PG-SSL`/`EQ-PY-SSL`, `EQ-PG-LIBXML2`, `EQ-OS-COMPRESS` with remediation triggers.
- Ratified: the Phase 3 round-budget deviation and the `.gitleaks.toml` single-path allowlist.
- G6 = PASS, with no conditions beyond the known limits in `G6_GATE_REVIEW.md`.
- Push and merge: push the branch, run remote CI, and fast-forward `main` only on green CI.

The advisor recorded the decisions and did not make them. The verdict and the ratifications follow the advisor's recommendation under Dat's explicit delegation and confirmation.


## DEC-0034 — WAVE-09 P7.1–P7.4 pre-approved decisions D1–D12 and binding critique amendments H1–H19 (2026-12-08)

Authority: owner-approved WAVE-09 Rev 2 (`docs/ops/prompts/WAVE-09_P7.md`, sha256 `668c10216d378b191d40ecf41e090d4c174e75b0cf2f681c6a4c9240efab38b1`, committed at `d123c84`) on branch `p7/wave-09-p7` from `main @ 2d89bc0` (G6 signed PASS). `H1–H19` are binding and supersede conflicting `D1–D12` clauses.
- **D1 / H11 / H12 / H18 (Scope, cost, resources, bootstrap):** P7.1–P7.4 only; Core semantics/frozen runners/migrations `0001`–`0011`/contracts v1/healthy JAR untouched; USD 0; no new Docker image pulls (`docker build --pull=false` only, demo `verify-api` built during `ONLINE_BOOTSTRAP` with `pip freeze` recorded); credential-free PyPI/Maven Central downloads allowed ONLY during `ONLINE_BOOTSTRAP` of the clean clone (`uv` locked + explicit Python 3.13 + `--offline` Tier A verification; pinned Maven image online resolve + offline rebuild proof + explicit clean-built JAR/SMT in Tier C); WAVE-07A D2 ~7.61 GiB / parallelism 1 / 2 GiB free disk reserve / bounded timeouts (10 min download/build, 60 min live group, 4 hr benchmark) / max 3 rounds per subphase & 2 attempts per root cause.
- **D2 (Data origin):** `SYNTHETIC` only plus existing `SANDBOX` evidence cited by hash; P7.2 "real scope" arm is `NOT_RUN` (no real/PILOT/PRODUCTION data acquired).
- **D3 / H11 / H12 / H13 / H14 (P7.1 reproduction, evidence index, architecture, hygiene):** `docs/REPRODUCE.md` separates `ONLINE_BOOTSTRAP` from `OFFLINE_TIER_A`, covers Tier B (`compose.p6-demo.yaml` via new `p7_reproduce*` wrapper) and Tier C (source-built SMT/JAR via pinned Maven image + MP-004); `SELF_REPRODUCTION` runs verbatim in `wave09/09a/p7.1/clean-clone/` with fresh `wave09` uv/m2 caches; JAR differences require ZIP/class/resource/dependency evidence (`UNEXPLAINED` if unexplained; behavioral match on V0/SQL mutant/V1/timeout without substituting frozen JAR); `tools/meterproof/p7_evidence_index.py` builds `docs/evidence/TEST_EVIDENCE_INDEX.md` + `evidence_index.v1.json` with versioned receipt adapters, separate raw/normalized fields, `--index-ref` + per-binding git refs, `IN_REPO` vs `OWNER_LOCAL` (`<EVIDENCE_ROOT>` placeholder, `MISSING_LOCAL` explicit), replacing `.meterproof/wave08/fix3/validate_receipt_hashes.py`; `tools/meterproof/p7_schema_inventory.py` aligns `ERD.md` and `LINEAGE_AND_TRACE.md` with freshly migrated DB; 2-page editable `METERPROOF_CORE_ATLAS_LITE.drawio` updated (SVG labelled pre-P7 rendering unless renderer installed); strict hygiene + Gitleaks clean.
- **D4 / H1–H10 (P7.2 prospective preregistration & benchmark):** Prospective preregistration of replication analysis (`PROTOCOL.md`, hand-derived `labels.v1.json`/gold/manifest/dedup/eligibility, `p7_bench_*` collectors/evaluators incl. `p7_bench_sql` adapter, AST import guards & causal unit tests) committed in WAVE-09A1 BEFORE live cohort (WAVE-09A2). Separate facets (report truth, evidence sufficiency, reconciliation, SQL–Flink agreement, comparability, expected differing tuples) and non-overlapping primary classes (`NOT_COMPARABLE`, `MUST_ABSTAIN`, `MUST_NOT_VERIFY`, `SHADOW_DIVERGENT_REPORT_CORRECT`, `SHOULD_VERIFY`). Tiered cohort inventory (`FULL_STACK_REPORT` paired primary vs auxiliary `DB_FIXTURE`/`LEGACY_SQL_ORACLE`/`META_VERIFIER`/`SECURITY`/`RECOVERY_CONTROL`). Read-only collector distinguishes `comparison_status`, `business_verdict`, `published_eligible`, `DIFFERENT+ABSTAIN`, and `PUBLISHED`/`DENIED`/`STALE`/`NOT_ATTEMPTED`. Fair counterfactuals, exact field/null contracts for `B0`/`B1`/`B2`/`METERPROOF`, deduplicated scenario-family denominators, descriptive Wilson 95% intervals (`n>0`), and `n>=20` percentile guard.
- **D5 / D6 (P7.3 & P7.4 in WAVE-09B):** Case study, demo script, Q&A, CV evidence with `[evidence: path@sha]` + citation/claims audit tests; `p7_release_manifest.py`, `PUBLIC_GUARANTEES.md`, Atlas-absent AST + `git archive` verification, unsigned `G7_GATE_RECEIPT.md` (`core-v1.0.0` tag created only by owner/advisor after signoff).
- **D7 / D8 / D9 / H16 / H17 (Receipts, test-first, C4 integrity, env routing):** R9 provenance fields + git-object binding; failing-before/causal controls per invariant; `p7_integrity` supervisor brackets `wave06`/`wave07`/`wave07b`/`wave08` + ledger (excluding secret key files without hashing them) before startup and in `finally:`; all `H16` env vars exported to `wave09` before imports/child processes.
- **D10 / H15 (Step 0):** Extract `audit_claims_texts` into `tools/meterproof/claims_audit.py` with explicit signoff-aware P6/G6 (and P7/G7 when supplied) header parsing and negative controls; repair invalid UTF-8 (`0x97`) and NUL byte in `PROJECT_STATUS.md` and `PROJECT_CONTEXT_CARD.md` with byte-level diff only.
- **D11 / D12 / H19 (Checkpoints & split dispatch):** WAVE-09A1 covers Phase 0, Step 0, P7.1 self-reproduction, P7.2 preregistration, and Phase 4A (`Stage: WAVE-09A1 PROTOCOL_REVIEW_REQUESTED` / `Result: READY_FOR_REVIEW`); advisor independently reproduces P7.1 and reviews protocol/gold/manifest before WAVE-09A2 live cohort; WAVE-09B follows.


## DEC-0035 - P7.2 pre-registration lock and LF/CRLF mutation catalog compatibility (2026-12-08)

- **Decision:** Lock `P7.2` benchmark protocol (`docs/benchmark/PROTOCOL.md`), gold labels/case manifest (`docs/benchmark/labels.v1.json`, `75` inventoried / `30` primary independent = `10 SHOULD_VERIFY + 4 MUST_NOT_VERIFY + 3 SHADOW_DIVERGENT_REPORT_CORRECT + 12 MUST_ABSTAIN + 1 NOT_COMPARABLE`, `45` deduplicated/auxiliary/not-run per H8), collectors (`p7_bench_{baselines,meterproof,sql,collect}`), isolated scorer (`p7_bench_score`), metrics (`p7_bench_metrics`), manifest validator (`p7_bench_manifest`), and unit tests at pre-registration commit `43874bf01b88e0355ad50960e3a43e20e3f5257e` (`tree 20158bbea6a23298be1d006f4ff738d6a85afa9a`) before executing the live cohort in `WAVE-09A2`.
- **LF vs CRLF frozen catalog compatibility (`PROTOCOL.md` §6):** Frozen `tests/mutation/mutants.json` and `tests/mutation/p5_mutants.json` pin CRLF (`\r\n`) SHA-256 digests for `sql-{bill-attempt,round-half-up,closed-end,wrong-revision-key}` and `flink-{skip-supersede,reverse-anchor,drop-late-admitted}` (plus CRLF `parent_file_sha256` on `stg_source_receipts.sql`), whereas `.gitattributes` enforces LF on checkout. Rather than altering frozen Phase 5 catalogs, `labels.v1.json` records both `expected_patch_sha256` and `expected_patch_lf_sha256`, and `tools/meterproof/p7_bench_sql.py:materialize_p7_mutant` handles LF/CRLF deterministically. Flagged explicitly in `docs/gates/G7/P7.2_receipt.md` for advisor pre-09A2 review.
