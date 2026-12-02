# Decision Log / Nhat ky quyet dinh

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
