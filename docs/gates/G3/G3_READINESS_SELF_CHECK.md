# G3 readiness self-check � executor draft

Status: IN_PROGRESS; G3 unsigned. No release checkbox is checked.

- Each P3 subphase has a checkpoint and an executed receipt.
- Recovery01/A resolves the old scope/chronology STOPs; original WIP retained.
- Four frozen v1 schemas/examples,SQL spike and earlier checkpointed revisions
  remain unchanged. New additive bundle contract and0005-0007 implement the order.
- Independent raw-history oracle has no production reducer import. Core consumes
  externally computed oracle rows in the controlled verification harness.
- SQL replay reads isolated sealed inputs; role denial of live tables is executed.
- T05/T06/T09 and batch T10 use real DB/dbt evidence. Stream T10 and P4 faults are
  explicitly NOT_RUN. No totals-only/source-unaligned comparison is called mismatch.
- Publication coverage is fail closed and manifest-bound; immutable candidate
  money supplies reports. Original execution fence precedes computation and is
  never refreshed. Rollback points only to an older immutable same-key version.
- Scope invoice order,coverage gaps,report money/missing coverage,wrong policy,
  stale fence,post-start capture and rollback have negative/mutation evidence.
- Final descriptor-byte and Linux-CI portability controls exposed and fixed real
  defects; Windows and Linux atomic no-overwrite primitives are tested locally.
- Final verification at source5c5cd2bd430c7a3dcf5aee342976797bdccf58cc:

| Command/check | Exit / observed | External wave05 log |
|---|---|---|
| Independent contracts+unit pytest |0;153passed|v2-delivery-offline.log/.exit|
| Fresh0001->0007,full enabled integration |0;94passed,321.55s|final3-integration.log/.exit|
| Separate fresh DB,P2 E2E pytest |0;1passed,90.21s|final-e2e.log/.exit|
| P3 replay/publication faults in full integration |0;five+post-live-mutation same digest,old-cut replay after correction,T05/T06/T09|p33-delivery-receipt.json,p34-delivery-receipt.json|
| Ruff/format/configured Mypy |0;129formatted files,112typed files|delivery-ruff/format/mypy.log|
| Structural validator / six ADR score tables |0;structural only|delivery-validator.log,delivery-adr.log|
| Strict hygiene |0;no forbidden tracked files,0filesystem artifacts|delivery-hygiene.log|
| Pinned Gitleaks history/tree |0;offline,no leaks|final-gitleaks-history.log,final-gitleaks-tree.log|
| Windows/Linux atomic seal controls |0;Windows10tests;real Linux kernel no-overwrite collision/refusal and symlink controls|final-platform-windows.log,final-linux-after.log|

Final batch bundle d6978ee8b8041e976701afe08c70159fb7219c555477344b6257bfedf0df8792:
five identical digests and the post-live-mutation digest are
275740c49e388ff3fd09f83b1bd9140b029b112b50b4ead3146afd1a7b1b479b.
Final policy-v2 bundlede9cd1a9440cbfddc26530f9754424bde8ed1a373efa3ab2306a760885325b1b
again changes exactly the two pricing-dependent fields.
T05 initial bundle10c8b9d7df3c03d0587cf4bda9a715718c2243cae2235cd94c3c515dec05d8c3;
old cut replayed after the correction repeats
5a96246df6a6bfae3fa63e98005b6f4983e25a355ec2c7ddfc3162a85a666378.

P2 E2E repeated SANDBOX digestb6e14cce91ed1546667ca956c05c49bb16355755675bee75b6231c165a6b6822
and SYNTHETIC digest3438040df4c4e1b7e6e126817b4991ab1a9add1662860232aeae630f95f4110f
across two fresh baselines with different manifest hashes. MP-004 still returns
DIFFERENT on F1-S.billable_units and F1-S.customer_charge_usd,with no publication.
Five E2E manifests record the actual committed source5c5cd2b;positive builds run
16models/115tests each. Full GitHub CI is NOT_RUN: no push is authorized.

Hygiene initially found one retained dbt log from earlier diagnostics; it was
moved with boundary-checked native PowerShell to external retained-repo-dbt-logs,
then strict hygiene passed. All project Docker containers/volumes were removed;
label-filtered inventories empty. Unrelated resources untouched; probe containers
used cached images,--network none,--rm. USD0.
- G1 cost condition CLOSED by owner; RISK-0021 and the legacy collector limit remain explicit.
- Owner block blank; no gate approval,push,merge,provider/key/cloud call or spend.

Closure records updated; project DB profile torn down with empty label-filtered inventories.

## Live-state reconciliation at closeout

During final recordkeeping, HEAD advanced externally to f54cb32 (unsigned Phase5
packet); this continuation did not issue that commit. Its intended packet paths
are preserved. The protected fixture working bytes also changed externally from
the tested CRLF SHAcae50fc8c276fcdb62c5aa786df959104d0bb32a3392a0c471dcb74eecd9f95e
to LF SHA703a67d33e18881a08d06ef8a86054d7db83faf61f8ac5e57ff1c647a86eedc9.
No source or fixture bytes were changed by this closeout in response. The final
153/94/1 test results apply to source5c5cd2b with the historical pinned CRLF fixture.
They do not certify the currently normalized LF fixture against the old pin.
Owner/advisor confirmation of that external normalization was requested; no
approval or answer is inferred. The G1C merge/attribute repair remains owner work.

## Final claims audit and closure evidence

Claims scan:13changed documentation paths,25qualified matches; external
wave05/delivery-claims-hits.log. Matches are bounded VERIFIED-scope statements,
explicit completeness/exactly-once limitations, historical results or review
criteria; no unqualified product accuracy/savings claim found. External planted
negative control matched exit0 and was removed; delivery-claims-negative.log.

Closure Receipt:
- CURRENT_TASK: completed executor scope,final source/tests,next advisor command,
  teardown and external packet/fixture-state distinction recorded.
- SESSION_BRIEF: same final state and tested-source SHA; owner-only gate next.
- IMPLEMENTATION_LOG: appended executed final evidence; rotated three old entries
  to archive/IMPLEMENTATION_LOG_2026-12.md,retaining history and newest10entries.
- PROJECT_CONTEXT_CARD: checkpoint/final state,limits and live-state difference.
- DECISION_LOG: Recovery01/A authority and platform refinement; no policy waiver.
- RISK_REGISTER: RISK-0021 retained,legacy collector/platform/fixture limits recorded.
- REPO_MAP: refreshed with every source commit; final source5c5cd2b map verified
  unchanged for documentation-only closeout.
G3 remains unsigned,owner block blank,release boxes unchecked; G1 condition OPEN.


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


### Post-merge verification at 1817047
All process exits are 0; logs and .exit files: external wave05/postmerge-*. Offline
contracts/unit: 164 passed, one existing Starlette warning. Ruff check/format
(project + independent_oracle + pipelines): green. Mypy: 112 files, no issues;
no MYPYPATH. Overlay (structural only), hygiene (zero artifacts), six ADRs: green.
Commands match merged .github/workflows/meterproof-ci.yml Python-check scopes.
DB/integration/E2E not rerun: no source conflict; final 94/1 evidence stays pinned
to 5c5cd2b. Docker and full remote CI not run in this records-only continuation.
