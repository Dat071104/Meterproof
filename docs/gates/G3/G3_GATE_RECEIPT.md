# G3 Gate Receipt � unsigned WAVE-05 packet

| Field | Observed value |
|---|---|
| Gate | G3 / Core P3 temporal replay and publication |
| Status | PASS (owner signed: Dat, 2026-12-03, source c0ac4dd / code 4a12ac2) |
| Branch | p3/wave-05-p3.1-p3.4 |
| Final source | 5c5cd2b; executed final verification below |
| Origins | SANDBOX historical imports and SYNTHETIC controlled fixtures only |
| Cost / external authority | USD0; no provider/key/cloud access, push or merge |
| G1 condition | CLOSED by Dat (2026-12-02); G1 Owner decision and G1C receipt; bounded SANDBOX evidence |
| Advisor review | READY_FOR_OWNER_SIGNOFF: docs/ops/reviews/G3_GATE_REVIEW.md (P3.1-P3.4 APPROVE after FIX1-FIX3) |

## Executed subphase evidence

| Subphase | Checkpoint / tested source | Receipt |
|---|---|---|
| P3.1 |8a9503a; fresh integration80,offline133,mutation controls and supplemental11|P3.1_receipt.md|
| P3.2 |aad1a49; fresh combined227,final integrity/immutability11|P3.2_receipt.md|
| P3.3 |3fa537c; testedae794e8, five+post-live-mutation equal digests, concurrent pair, policy-v2 exact pricing diff|P3.3_receipt.md|
| P3.4 |ab16988; tested5389157,real T05/T06/T09 thirteen checks,typed coverage and rollback/CAS controls|P3.4_receipt.md|

P3.3 sourceae794e8 bundle3dfc42f3ed6828e583e9789386be69ce59158fe8065c03f51e5ffac0153f23a2
repeated digest0a0b5f815fefb8a0c9c544fe8286cbb9c4a5066850aeab56ae6e57998ff58a01
five times, including a concurrent pair, and after live APP append. Policy-v2
bundle0bdebfe8d1a5e24c9eebee0394b3466c6270c1c792c1abbae3414562194b273b changes
only customer_charge_usd0.05->0.06 and invoice_delta0.00->-0.01; comparator
NOT_COMPARABLE across policies, analytical row diff separately labelled.

P3.4 initial bundleec81821290a901c432ff4f4ccbdf2a8cbc1d47d31971444be19cba2621a32344;
v1/v2 manifests1e931b843640320876b326c8f4443a31a4848b3124ae86ca1b7a7f9a503ff04b /
bd3084d6fd39568339b58e772e2e1a6330d780b085a6c248193010c7fafacb48.
Late correction produces spend0.012 from0.020 with charge/invoice0.05 unchanged;
v1 remains addressable and its canonical wire bytes unchanged. Sealed same-policy
SQL mutant produces DIFFERENT on billable_units,customer_charge_usd,invoice_delta;
actual publisher refuses without pointer/version leakage. Two real READ COMMITTED
connections block on CAS; winner commit/abort paths retain one report and counter1.
Rollback increments counter/audit and rejects old fences/current/newer targets.

## Final source refinements and verification

Source7eb05a6 rejects a single appended descriptor byte (before/after mutation
logs) and explicitly replays the original cut after a later correction. Source
5c5cd2b keeps Windows atomic rename and adds Linux renameat2(RENAME_NOREPLACE),
stdlib-only; no overwrite fallback. Windows sealing10tests and a real network-free
cached Linux Python container verify seal/load,existing-target refusal and root
symlink rejection. Linux CI itself remains NOT_RUN until an authorized push.
Primary API reference is recorded in core/replay/atomic_directory.py.

Final verification at source5c5cd2bd430c7a3dcf5aee342976797bdccf58cc:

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

All final logs/artifacts are outside the repository at
D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/. Each subphase receipt identifies
expected/observed facts,negative controls,source/cut and code SHA. Stream fields
stay null/NOT_RUN; no fake Flink artifact,offset vector or checkpoint is invented.

## Bounds / conditions

VERIFIED applies to a declared covered scope. Hashes/LSN establish sealed-byte
integrity, never provider completeness/global accuracy. The live timestamp-only
view is best effort; historical stability uses pinned admission/revision IDs.

G1 cost condition is CLOSED by Dat; see G1 Owner decision and G1C receipt. RISK-0021 attempt-row generation backfill remains
OPEN. Core API handles new correction observation IDs; legacy P1 snapshot import
is a single-observation path (RISK-0024), not a live correction collector. Binding-
aware oracle spend keys are independently tested, not a global multi-account
coverage claim. The frozen0005 dynamic Alembic-op assignment has one scoped Mypy
attr-defined override; runtime migrations remain tested and revision bytes frozen.

No Flink/CDC/end-to-end exactly-once or real money-saved claim. P4 stream/failure
work and remaining Core P0-P7 scope are retained. Lite/Atlas/adoption unchanged.

## Release checklist � owner gate not released

- [x] Owner reviews all subphases and final evidence (accepted by signoff on the advisor gate review).
- [x] G1 nonzero-cost evidence condition is satisfied and reviewed (CLOSED by Dat, 2026-12-02).
- [x] Authorized advisor/human review is recorded (G3_GATE_REVIEW.md; co-advisor reports FIX1-FIX3).
- [x] Dat explicitly signs G3; P4 is separately authorized (WAVE-06 authorized by Dat, 2026-12-03).

## Owner decision

Decision: PASS
Owner: Dat (Đạt Nguyễn)
Date: 2026-12-03
Source SHA: c0ac4dd (code 4a12ac2), branch p3/wave-05-p3.1-p3.4
Conditions: none. Signed with the known limits listed in docs/ops/reviews/G3_GATE_REVIEW.md
(GitHub CI runs on push to main; legacy coverage fails closed; RISK-0021/RISK-0024 open; two MINOR P5 follow-ups).
Recorded by the advisor (Claude Code) on Dat's explicit instruction "G3 PASS, merge+push, chạy P4".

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

## WAVE-05 FIX1 final executor evidence (2026-12-03)

102 enabled integration tests passed in538.56s on a dedicated fresh database,
including T05/T06/T09/T10 and8new FIX1 cases. Fresh0001->0008 passed.
Offline164passed (one existing Starlette warning); P2E2E1passed113.38s.
Ruff/format136files,Mypy117files,structural overlay,6ADR scores,strict hygiene
(zero artifacts),pinned Gitleaks history/tree passed. Docker teardown exit0;
zero Meterproof containers/volumes remain; unrelated resources untouched.

F1-F5 commits34607cb,1aa13ba,439ee42,d3b442a,d661e5d. ProductionSHA`d661e5dca9ef70f83c2f34468fa00693fb5518e5`.
See WAVE-05_FIX1_receipt.md for failing-before evidence,manifest/cut hashes,
commands and recovery limits. E2E reset compatibility is test-only; production
downgrade protections retained. G1 condition CLOSED;G3 remains IN_PROGRESS/UNSIGNED,
owner block blank and release boxes unchanged. No P4 authorization,provider call,
push or merge. Next:advisor FIX1 review;Dat alone signs.

## FIX2 final executor evidence
R1-R4 commits069d22d,6edc4d1,493aa32,6b963dc. Fresh integration110passed/1skip plus explicit skipped SQL rounding1passed; offline164passed; configured P2E2E1passed. CI Ruff/format140/Mypy121, structural overlay,6ADRs, strict hygiene0artifacts and pinned Gitleaks history/tree passed. Meterproof Docker resources removed. See WAVE-05_FIX2_receipt.md for manifest/code SHA, negative controls, setup failures and limitations. G3 remains IN_PROGRESS/UNSIGNED; owner block unchanged. USD0; no provider/push/merge. Next: advisor FIX2 review.

## FIX3 final executor evidence (unsigned packet)
S1-S3 commits `36710a9`, `56b6c14`, `4a12ac2`; production code SHA `4a12ac223613a88893266e0ee270e351b87a0149`. Fresh DB (`fix3_accept`, 0001->0008) integration `117 passed` (0 skipped, `METERPROOF_SQL_DSN` set, incl. T05/T06/T09/T10 and FIX3 S1-S3 controls); offline `166 passed`; separate fresh DB (`fix3_e2e`) P2 E2E `1 passed` (repeated SANDBOX/SYNTHETIC digests, MP-004 `DIFFERENT` on `F1-S.billable_units`, `F1-S.customer_charge_usd`). CI Ruff/format (142 files), Mypy (123 files), structural overlay, 6 ADRs, strict hygiene (0 artifacts), and pinned Gitleaks history/tree scans all exit 0. Meterproof Docker resources removed (`dataforge-postgres` untouched). See `WAVE-05_FIX3_receipt.md` for manifest SHAs, expected/observed, negative controls, and limits. G3 remains `IN_PROGRESS — unsigned`; owner decision blank, release checklist unchecked. USD 0; no provider/push/merge. Next: `/meterproof-advisor review WAVE-05 FIX3`, then `/meterproof-advisor gate G3`; Dat alone signs.
