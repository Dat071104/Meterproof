# LG1 Gate Receipt — Track Lite L1 One-Command Local Usage Audit

**Gate status: HUMAN_CONDITIONAL_GO** (Owner approval waiving L1.4 external human user as `NOT_RUN`, 2026-12-25; see Owner block)
**L1 status: HUMAN_CONDITIONAL_GO**

> `L1.1–L1.3` are complete and independently reviewed (`READY - APPROVED` at `120a56f`, code `35a0ce9`), and Linux Debian 12 clean wheel installation + DuckDB/SQLite byte-identical parity is verified (`docs/gates/LG1/L1.4_linux_cloud_receipt.md`, Cloud Session 1). On 2026-12-25, Owner Dat explicitly waived the L1.4 external human tester requirement to unblock Lite `L2` (`DEC-0038`). **L1.4 external human user validation remains honestly `NOT_RUN`**, macOS and remote CI remain `NOT_RUN` until push, and no external user adoption/demand claim is made.

## Subphases

| Subphase | Evidence | State |
|---|---|---|
| L1.1 CLI and adapters | `docs/gates/LG1/L1.1_receipt.md` | Complete, reviewed |
| L1.2 Local engine | `docs/gates/LG1/L1.2_receipt.md` | Complete, reviewed |
| L1.3 HTML and JSON report | `docs/gates/LG1/L1.3_receipt.md` | Complete, reviewed |
| L1.4 External installation | `docs/gates/LG1/L1.4_linux_cloud_receipt.md` (Debian 12 Linux wheel + DuckDB/SQLite parity) | **Partial / Owner-waived for L2 unblock:** Windows (PowerShell/Git Bash) + Debian 12 Linux fresh wheel verified; **external human user = `NOT_RUN` (waived by Owner 2026-12-25, `DEC-0038`)**; macOS & remote CI `NOT_RUN` until push |

Fix rounds: `WAVE-11_FIX1_receipt.md`, `WAVE-11_FIX2_receipt.md`, `WAVE-11_FIX3_receipt.md`. Code commit `35a0ce9`, receipts `120a56f`.

## Reviews

- **Advisor (Claude Code):** read the engine and later diffs, found the first wrong `VERIFIED` (contradicted hint), and rejected the original "2,000 generated sets" evidence as
  27 repeated templates.
- **Independent reviewer (Gemini Helium xhigh, different model from the executor):** wrote a reference from the contract without seeing the engine, then reviewed
  the rest: 2 BLOCKER, 6 MAJOR, 5 MINOR. Closure check at `120a56f`: `READY - APPROVED`, no open BLOCKER or MAJOR.
- **Advisor's own error:** the FIX2 decision to truncate sub-microsecond time could produce a wrong `VERIFIED`. The reviewer proved it and FIX3 reversed it.

## Checks rerun by the advisor at `120a56f`

| Check | Observed |
|---|---|
| Contracts / unit / Lite tests | 98 / 717 / 193 passed |
| Engine against independent reference, seeds 201-202 | 1,200 random cases, 0 differences; 60 store comparisons identical |
| Same comparison at the FIX2 commit, 8 seeds | 8,000 random cases, 0 differences |
| ruff, format, mypy, overlay, ADR, `git diff --check` | pass |

## Limits that stay visible

- Undeclared usage-token fields are ignored, so the reference exits `4` where the engine does not when two records with one receipt ID differ only there (seen once in the executor's seed 15 and once in seed 24).
- CI jobs, Linux and macOS have not run: the branch is local. Fresh installs were done on one Windows machine.
- All data is `SYNTHETIC`. No external user, demand, adoption or savings claim. No PyPI release.
- Size, single machine at the first L1 commit: 1M app rows took about 43-47 s and about 2 GB of memory.
- Eight minor notes from the closure check are open; none affects a verdict.

## Release boxes

- [x] L1.1-L1.3 receipts and negative controls reviewed.
- [x] Security and cost checked: no network code found, USD 0.
- [ ] L1.4 external human user evidence recorded (**explicitly waived as `NOT_RUN` by Owner on 2026-12-25 to unblock L2; never claimed run**; Windows + Debian 12 Linux fresh wheel verified).
- [ ] CI executed on Ubuntu, Windows and macOS, or untested systems labelled (macOS & remote CI remain `NOT_RUN` before push).
- [x] Owner signoff (`HUMAN_CONDITIONAL_GO` / L1.4 external user waived, `DEC-0038`).

## Owner block

- **Decision:** HUMAN_CONDITIONAL_GO (conditional LG1 pass waiving L1.4 external human user as `NOT_RUN` to unlock L2)
- **Owner:** Dat
- **Signature:** Explicit Owner approval recorded 2026-12-25 ("AG0 pass, LG1 pass (waive L1.4), chạy tiếp A1–A2 và L2"; see `DEC-0038`).
- **Date:** 2026-12-25
- **Conditions / honest limits retained:** L1.4 external human user audit stays `NOT_RUN` (must not be claimed as completed); macOS and remote CI stay `NOT_RUN` until authorized push; 8 minor notes from `WAVE-11_FIX3_REVIEW.md` carried into L2 cleanup.

**RESUME_POINT:** `LG1` conditionally authorized (`DEC-0038`, L1.4 external user honestly `NOT_RUN`). Lite `L2` (`WAVE-14`) is unlocked after `WAVE-13` (Atlas A1–A2). Never push the internal branch.
