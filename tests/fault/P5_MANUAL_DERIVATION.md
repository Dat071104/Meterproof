# Hand-worked P5 reference

Origin: SYNTHETIC. `p5_manual_reference.json` is a handwritten specification
fixture; no production reducer or oracle generated its answers. Boilerplate
identity qualification does not calculate business outcomes. All periods are
November `[2026-11-01,2026-12-01)` UTC; knowledge cut is December 4 at midnight.
Receipts are admitted in the seal even when their server admission is later.
Invoice inputs are absent in these narrowly declared arithmetic cases, so invoice
amount/delta are NULL; this is not invoice-coverage or publication acceptance.

| Case | Inputs → rule → arithmetic / exact diagnostics |
|---|---|
| revision-supersede | One successful request; provider revisions .012 then .020 → latest revision before attribution → spend .020, charge 1×.05=.05. |
| equal-time-tie | Equal first-observed timestamps; revision 2 is .030 → larger revision number wins → spend .030, charge .05. |
| cross-period-anchor | APP anchors October 31 and November 15 for the same logical request; provider observation November 15 → spend follows earliest APP anchor → November spend 0; the November success contributes one unit and charge .05. |
| half-open-end | APP at December 1 exactly → half-open end excluded → units/spend 0, no incompleteness exclusion. |
| truth-a | UNKNOWN November APP, explicitly linked billed revision occurred December 2 → D5(a) anchors cost in November → units 0, spend .012, no unresolved item. |
| truth-b | UNKNOWN APP and unlinked provider share account-qualified generation → D5(b) resolves and attributes through APP anchor → spend .012, unattributed 0, no unresolved item. |
| truth-c | UNKNOWN APP has no generation correlation; unrelated provider is in December → D5(c) cannot resolve APP → known November subtotal 0 with the explicit UNKNOWN timeout item; no claim of zero total cost. |
| truth-d | Linked .012 revision superseded by unlinked December .020 revision, APP has no generation hint → D5(d) prohibits old revision resolution/spend → November known subtotal 0, UNKNOWN remains. |
| timeout | Only UNKNOWN APP with no generation → D7 unresolved item, known subtotal 0, provider spend UNDETERMINED. |
| two-attempts | Two successful attempts for one logical request; costs .012 and .009 → two generations, one charge unit → spend .021, charge .05. |
| admission-after-cut | APP first observed in November, admitted December 4 after knowledge cut but present in seal → Amendment 2 inclusion → unit 1, charge .05. |
| half-even | One successful request, price .025, with empty declared `external_provider_scope` and no in-cut PROVIDER receipt → single final half-even rounding to cents → .02; `known_provider_spend_usd` is `null` and `unattributed_known_spend_usd` / `provider_generation_ids_counted` are absent per `DOMAIN_SPEC_v1:71` and D-A3.7/D-A3.8 (unknown spend, never emitted as zero). |
| unlinked | Uncorrelated November provider .004 → known spend .004, unattributed .004, exact UNLINKED_PROVIDER_EVIDENCE item, no request assignment. |

Expected fact arrays and exact diagnostic strings are explicit in the JSON and
specified in `docs/contracts/P5_SEMANTICS_NOTE.md`. Tests must compare all fields,
including unresolved items and exclusions; comparator translation is prohibited.
