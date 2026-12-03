# WAVE-06 FIX1 F3 receipt

Status: IN_PROGRESS -- F3 causal control evidence complete, advisor review pending.

The old billable_units+1/hash corruption control is INVALID as a disabled-idempotency proof and is superseded, not reused. New control temporarily bypasses the actual `inserted>0` conditional effect write and changes stable candidate effect key to case+read_attempt. No businessfact value or candidatehash is corrupted; rowfacts and hashes remainvalid. A control-only serialization adapter removes the attempt suffix when projecting businesscase identity, retaining duplicate rows. Corecomparator/preflight unchanged.

Failing-first fix1-f3-before exit2: causal boundary transformer absent in oldhelper. Unit after0 checks removal of realconditional/keyboundary and absence of arithmeticmutation. Actualvariant no-crash0: onepersisted businessrow, validhash, EQUAL. SAMEvariant T03crash1: actualC0/Ecommit/TaskManagerkill/restore, threepersisted rows for onenormalizedbusinesskey, validhashes, independently detected membership/count/facts mismatch. `fix1-f3-controls-aligned.log/.exit0`; `fix1-f3-control-ab8ef6e9/{no-crash,crash}/independent-effects.json`, exactrunprocess0/1 and kill/REST/DB artifacts. Old terminal-reapplyconfound excluded by healthybranch.

Source restored byte-for-byte in finally; `source-restoration.json` recorded. ScopedRuff/format/Mypy/unit and canonicalrebuild must begreen beforecommit; logs `fix1-f3-canonical-restored.*`. Initialcontrol invocation stopped beforebuild due CRLFmatching; helper now normalizes only in-memory mutation text, preserving originalbytes onrestore. This is controlpackaging, not businessbehavior.

USD0/localDocker/pinnedMaven/nohostJDK; no key/provider/cloud/push/merge/signoff, dataforgeuntouched. FinalJAR/runtimeregression remains afterF4. D15 and G4negativeclaims refer to this causal control rather than earlierhashcorruption.
