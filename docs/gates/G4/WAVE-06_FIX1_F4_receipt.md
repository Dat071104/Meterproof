# WAVE-06 FIX1 F4 receipt

Status: IN_PROGRESS -- evidence complete, advisor review pending. No G4signoff.

Failing-first fix1-f4-before.log/.exit1: wrong sinktenant and empty committedvector both stillreturnedEQUAL (2failed/15passed). Fix requires sink.tenant_id==descriptor.tenant_id and sink.last_committed_offset_vector==descriptor.offsets before unchangedCorecomparator; completion.endpoints already mustequal samevector. Missing/mismatching fields raiseCutBlocked (NOT_COMPARABLEboundary), neverEQUAL/DIFFERENT. Positivefixture bindsactualdeclaredvalues. Separate negative test perfield.

After fix1-f4-after.log/.exit0:17passed. ScopedRuff/format/Mypy0. Sourcechangesonlyp4_handshake/tests; no Corecomparator, frozencontract, P2manifest or JARbusinesslogic change. USD0/no key/provider/cloud/push/merge/signoff; dataforgeuntouched. FinalJAR/fullregression and packetreconciliation remain afteritemcommit.
