# METERPROOF Core Evidence Index (v1)

- **Index commit ref:** `f59e103496f0be0332b2cd650b612793c6b487bd`
- **Entries indexed:** `53`
- **Owner-local evidence convention:** Files outside the public repository under `.meterproof/` are cited as `OWNER_LOCAL` under `<EVIDENCE_ROOT>/...` with SHA-256 digests; absent local files report `MISSING_LOCAL` during validation and never pass silently.

| Entry | Adapter | Receipt Path | Blob SHA | Status | Origin | Tested SHA(s) | Bindings |
|---|---|---|---|---|---|---|---|
| `G0_GATE_RECEIPT` | `p0_table.v1` | `docs/gates/G0/G0_GATE_RECEIPT.md` | `4566c6600aaf` | `PASS` | `SYNTHETIC` | `aff1b2f8809b`, `95be8bfe4bf5`, `f895e2d680d5` | 0 |
| `P0.1` | `p0_table.v1` | `docs/gates/G0/P0.1_receipt.md` | `1d6e6ed0baca` | `IN_PROGRESS` | `SYNTHETIC` | `95be8bfe4bf5`, `f895e2d680d5`, `9d5c09f328e6` | 0 |
| `P0.2` | `p0_table.v1` | `docs/gates/G0/P0.2_receipt.md` | `99767cfff365` | `IN_PROGRESS` | `SYNTHETIC` | `5551b243aaed`, `95be8bfe4bf5`, `231d9d72e1ed`, `d491345b5db5`, `e7b109627729` | 0 |
| `P0.3` | `p0_table.v1` | `docs/gates/G0/P0.3_receipt.md` | `c5f790b04d1d` | `IN_PROGRESS` | `SYNTHETIC` | `5551b243aaed`, `2c935d6f1f21` | 0 |
| `P0.4` | `p0_table.v1` | `docs/gates/G0/P0.4_receipt.md` | `577a73e219d7` | `IN_PROGRESS` | `SYNTHETIC` | `aff1b2f8809b`, `2b5f2031c271`, `78b129124c08` | 0 |
| `G1C` | `g1_spike.v1` | `docs/gates/G1/G1C_receipt.md` | `6f7d361b0720` | `BLOCKED` | `SANDBOX` | `ebc3575a0a74`, `e5ffecedb0b0`, `30c77b42bbbe` | 0 |
| `G1_GATE_RECEIPT` | `g1_spike.v1` | `docs/gates/G1/G1_GATE_RECEIPT.md` | `547cada63d78` | `CONDITIONAL_GO (condition CLOSED)` | `SANDBOX, SYNTHETIC` | `78c5fcd1fa8c`, `29ed43d18d53` | 0 |
| `P1.1` | `g1_spike.v1` | `docs/gates/G1/P1.1_receipt.md` | `1ef1b9063fda` | `IN_PROGRESS` | `SANDBOX` | `03fddaf3156d`, `97fdecb9743b`, `aad1499f5037`, `5cc589d9e047`, `ac43061a0eaf`, `e2dd3cdc7b6f` | 0 |
| `P1.2` | `g1_spike.v1` | `docs/gates/G1/P1.2_receipt.md` | `c8cbba66733b` | `IN_PROGRESS` | `SANDBOX` | `288e1349ee9b` | 0 |
| `P1.3` | `g1_spike.v1` | `docs/gates/G1/P1.3_receipt.md` | `d2dafd7aed11` | `IN_PROGRESS` | `SANDBOX, SYNTHETIC` | `abf988fc1de6`, `52ba1b8642e9`, `a6f28ce10ae1` | 0 |
| `P1.4` | `g1_spike.v1` | `docs/gates/G1/P1.4_receipt.md` | `df0d5ea201cd` | `IN_PROGRESS` | `SANDBOX, SYNTHETIC` | `f13b6b12d526`, `11ff1b746d83`, `abf988fc1de6` | 0 |
| `G2_GATE_RECEIPT` | `prose_packet.v1` | `docs/gates/G2/G2_GATE_RECEIPT.md` | `a9b18dc84237` | `PASS` | `SANDBOX, SYNTHETIC` | `f2d6832e0a7b`, `b21a3707b2e4`, `24df7f397dba`, `2803b779c9c5`, `adf651a27d14`, `ea88b6187386`, `a2caa901b4d8`, `144732ac820e`, `7d8d096f24f4`, `ecd910bc479e`, `e0755614b4bc` | 0 |
| `P2.1` | `prose_packet.v1` | `docs/gates/G2/P2.1_receipt.md` | `1537128380c9` | `IN_PROGRESS` | `NOT_STATED` | `4a74ac25fe6e`, `daf124ae200b` | 0 |
| `P2.2` | `prose_packet.v1` | `docs/gates/G2/P2.2_receipt.md` | `b97ba8b70288` | `IN_PROGRESS` | `SANDBOX, SYNTHETIC` | `8398af601efa`, `3ca5cb9e231c`, `d7eef795cc12` | 0 |
| `P2.3` | `prose_packet.v1` | `docs/gates/G2/P2.3_receipt.md` | `e04c33b01c28` | `IN_PROGRESS` | `SANDBOX, SYNTHETIC` | `b155aa80530f`, `36231ad985ca`, `335f6a7442fe`, `39b8ad54b5e3`, `fde03d227d3e` | 0 |
| `P2.4` | `prose_packet.v1` | `docs/gates/G2/P2.4_receipt.md` | `3b6d956763e0` | `IN_PROGRESS` | `SANDBOX, SYNTHETIC` | `b1b941c2111c`, `ea88b6187386`, `d7eef795cc12`, `a9fe257f2b1a`, `0bae30816251` | 0 |
| `G3_GATE_RECEIPT` | `prose_packet.v1` | `docs/gates/G3/G3_GATE_RECEIPT.md` | `9c433c5e85a1` | `PASS` | `SANDBOX, SYNTHETIC` | `5c5cd2bd430c`, `c0ac4dd06563`, `4a12ac223613`, `1aa13baec228`, `439ee424c621`, `d3b442a8c8c8`, `d661e5dca9ef`, `6edc4d138dc9`, `493aa32e253f`, `6b963dc91dca`, `36710a925e6b`, `56b6c142b1c7` | 0 |
| `P3.1` | `prose_packet.v1` | `docs/gates/G3/P3.1_receipt.md` | `3cec50e9c612` | `IN_PROGRESS` | `SYNTHETIC` | `9ca02dce6ff4`, `57f360021e40`, `5ffccc278c6a`, `6edc4d138dc9`, `493aa32e253f`, `6b963dc91dca`, `36710a925e6b`, `56b6c142b1c7`, `4a12ac223613` | 0 |
| `P3.2` | `prose_packet.v1` | `docs/gates/G3/P3.2_receipt.md` | `6f6cac1d0e47` | `IN_PROGRESS` | `SANDBOX, SYNTHETIC` | `NOT_STATED` | 0 |
| `P3.3` | `prose_packet.v1` | `docs/gates/G3/P3.3_receipt.md` | `4998623d3bd3` | `IN_PROGRESS` | `NOT_STATED` | `ae794e8ecde6`, `dae510419c7f`, `89909ecdffe9` | 0 |
| `P3.4` | `prose_packet.v1` | `docs/gates/G3/P3.4_receipt.md` | `cde47cd44702` | `IN_PROGRESS` | `SYNTHETIC` | `6edc4d138dc9`, `493aa32e253f`, `6b963dc91dca` | 0 |
| `G4_GATE_RECEIPT` | `prose_packet.v1` | `docs/gates/G4/G4_GATE_RECEIPT.md` | `c08090c66645` | `PASS` | `SYNTHETIC` | `efc881e2fcf2`, `a1edb103e966`, `a6cfc94f6d15`, `2266d46a0c0d`, `7dba90840a91`, `46c93ff33753` | 0 |
| `P4.1` | `prose_packet.v1` | `docs/gates/G4/P4.1_receipt.md` | `7addd43142e9` | `IN_PROGRESS` | `SYNTHETIC` | `efc881e2fcf2`, `a1edb103e966`, `a6cfc94f6d15`, `2266d46a0c0d`, `7dba90840a91` | 0 |
| `P4.2` | `prose_packet.v1` | `docs/gates/G4/P4.2_receipt.md` | `7b50ac9b1871` | `IN_PROGRESS` | `SYNTHETIC` | `NOT_STATED` | 0 |
| `P4.3` | `prose_packet.v1` | `docs/gates/G4/P4.3_receipt.md` | `640e8279d205` | `IN_PROGRESS` | `SYNTHETIC` | `efc881e2fcf2`, `a1edb103e966`, `a6cfc94f6d15` | 0 |
| `P4.4` | `prose_packet.v1` | `docs/gates/G4/P4.4_receipt.md` | `47f15518d32f` | `IN_PROGRESS` | `SYNTHETIC` | `efc881e2fcf2`, `a1edb103e966`, `a6cfc94f6d15` | 0 |
| `G5_GATE_RECEIPT` | `prose_packet.v1` | `docs/gates/G5/G5_GATE_RECEIPT.md` | `f6245ffbc37b` | `PASS` | `SYNTHETIC, SANDBOX` | `97a2cc559791`, `64e9cdd1b2b4`, `2a4a2c70586e`, `ca68f2d0903e`, `b2f9961e259f`, `a0bda1e2a280`, `20c7ea0e4657`, `eae41194a436`, `0e4d74a3395c`, `8804c7479b9f`, `229f132b9316`, `57e9e0db60e0` | 0 |
| `README` | `mp004_capsule.v1` | `docs/gates/G5/MP-004/README.md` | `808426214920` | `NOT_STATED` | `SYNTHETIC` | `NOT_STATED` | 0 |
| `P5.1` | `prose_packet.v1` | `docs/gates/G5/P5.1_receipt.md` | `3c64e84bc053` | `BLOCKED` | `SYNTHETIC` | `1f0286b7b80a`, `2a341b854cf0`, `0cc7863299b9`, `1e9c026f7267` | 0 |
| `P5.2` | `prose_packet.v1` | `docs/gates/G5/P5.2_receipt.md` | `917eec238ce9` | `IN_PROGRESS` | `SYNTHETIC` | `0167abd03304`, `7da61ba951de`, `02b0be8263bb`, `4d78c11526c8`, `496b867d0225`, `642244c0df30`, `41d1f04ce52d` | 0 |
| `P5.3` | `prose_packet.v1` | `docs/gates/G5/P5.3_receipt.md` | `f092bbf1f9b7` | `IN_PROGRESS` | `NOT_STATED` | `64e9cdd1b2b4`, `ca68f2d0903e`, `b2f9961e259f`, `a0bda1e2a280`, `2a4a2c70586e`, `20c7ea0e4657`, `229f132b9316` | 0 |
| `P5.4` | `prose_packet.v1` | `docs/gates/G5/P5.4_receipt.md` | `1c6fb6d5233b` | `IN_PROGRESS` | `SYNTHETIC` | `229f132b9316`, `2a4a2c70586e` | 0 |
| `T01` | `g5_tmatrix.v1` | `docs/gates/G5/T01_receipt.md` | `c5d0934139da` | `IN_PROGRESS` | `SYNTHETIC` | `2a4a2c70586e`, `64e9cdd1b2b4`, `39d0a6002667` | 0 |
| `T02` | `g5_tmatrix.v1` | `docs/gates/G5/T02_receipt.md` | `601d5d3ac96e` | `IN_PROGRESS` | `SYNTHETIC` | `2a4a2c70586e`, `64e9cdd1b2b4` | 0 |
| `T03` | `g5_tmatrix.v1` | `docs/gates/G5/T03_receipt.md` | `759836f88c2b` | `IN_PROGRESS` | `SYNTHETIC` | `2a4a2c70586e`, `64e9cdd1b2b4` | 0 |
| `T04` | `g5_tmatrix.v1` | `docs/gates/G5/T04_receipt.md` | `a75c5a904a42` | `IN_PROGRESS` | `SYNTHETIC` | `2a4a2c70586e`, `64e9cdd1b2b4` | 0 |
| `T05` | `g5_tmatrix.v1` | `docs/gates/G5/T05_receipt.md` | `f87e76b77e83` | `IN_PROGRESS` | `SYNTHETIC` | `64e9cdd1b2b4` | 0 |
| `T06` | `g5_tmatrix.v1` | `docs/gates/G5/T06_receipt.md` | `4aa77d90d9cd` | `IN_PROGRESS` | `SYNTHETIC` | `2a4a2c70586e`, `64e9cdd1b2b4` | 0 |
| `T07` | `g5_tmatrix.v1` | `docs/gates/G5/T07_receipt.md` | `08cc6e2bf974` | `IN_PROGRESS` | `SYNTHETIC` | `2a4a2c70586e`, `64e9cdd1b2b4` | 0 |
| `T08` | `g5_tmatrix.v1` | `docs/gates/G5/T08_receipt.md` | `67402635b252` | `IN_PROGRESS` | `SYNTHETIC` | `64e9cdd1b2b4` | 0 |
| `T09` | `g5_tmatrix.v1` | `docs/gates/G5/T09_receipt.md` | `6f6e4dce862d` | `IN_PROGRESS` | `SYNTHETIC` | `64e9cdd1b2b4` | 0 |
| `T10` | `g5_tmatrix.v1` | `docs/gates/G5/T10_receipt.md` | `6ea0983ad661` | `IN_PROGRESS` | `SYNTHETIC` | `2a4a2c70586e`, `64e9cdd1b2b4` | 0 |
| `T11` | `g5_tmatrix.v1` | `docs/gates/G5/T11_receipt.md` | `30355c8ad9bc` | `IN_PROGRESS` | `SYNTHETIC` | `eae41194a436`, `64e9cdd1b2b4` | 0 |
| `T12` | `g5_tmatrix.v1` | `docs/gates/G5/T12_receipt.md` | `1d92fb975288` | `IN_PROGRESS` | `SYNTHETIC` | `64e9cdd1b2b4`, `a0bda1e2a280` | 0 |
| `G6_GATE_RECEIPT` | `g6_amendment.v1` | `docs/gates/G6/G6_GATE_RECEIPT.md` | `b259a6529192` | `PASS` | `SYNTHETIC` | `a96de3d12e05`, `0a9c38f76624`, `0f6c0942507a`, `fae1bf6a2b65`, `f5bd58fd4874`, `4b46b609e33d` | 0 |
| `P6.1` | `g6_amendment.v1` | `docs/gates/G6/P6.1_receipt.md` | `ccd1a3d92c3a` | `IN_PROGRESS` | `SYNTHETIC` | `647bf93b41bc`, `98bbb993988c`, `f547f591afcb`, `0119bbaf9734`, `28ab20476c8c` | 18 |
| `P6.2` | `g6_amendment.v1` | `docs/gates/G6/P6.2_receipt.md` | `21b7d72b563c` | `IN_PROGRESS` | `SYNTHETIC` | `0a9c38f76624`, `fae1bf6a2b65`, `ede634f6a2de`, `27f20fc9e109`, `695c74cb7400`, `f2306efceddd`, `7be2c8983a9a`, `6a1ee090f6e5`, `bb40dc084ec3`, `3de0b6ec3b9f`, `31602eb553f9`, `127e0f341e5b`, `7fddb6b6b4bf`, `158d4d99ce68`, `fe7838106ff8`, `f52061b8f197`, `0f6c0942507a`, `ca3638e5a4bd` | 42 |
| `P6.3` | `g6_amendment.v1` | `docs/gates/G6/P6.3_receipt.md` | `16926fa1d7cd` | `IN_PROGRESS` | `SYNTHETIC` | `0a9c38f76624`, `ede634f6a2de`, `44abd842b47f`, `0f6c0942507a`, `fae1bf6a2b65`, `647bf93b41bc`, `98bbb993988c`, `f547f591afcb`, `0119bbaf9734`, `28ab20476c8c` | 18 |
| `P6.4` | `g6_amendment.v1` | `docs/gates/G6/P6.4_receipt.md` | `b041ca5a5218` | `IN_PROGRESS` | `SYNTHETIC` | `0a9c38f76624`, `fae1bf6a2b65`, `e4951010e720`, `44abd842b47f` | 41 |
| `WAVE-08B_FIX3` | `g6_amendment.v1` | `docs/gates/G6/WAVE-08B_FIX3_receipt.md` | `7552db8ea07f` | `IN_PROGRESS` | `SYNTHETIC` | `520f4b285c50`, `9e5a44573dc2` | 0 |
| `WAVE-08B_FIX4` | `g6_amendment.v1` | `docs/gates/G6/WAVE-08B_FIX4_receipt.md` | `f7ba5a7a6b3a` | `IN_PROGRESS` | `SYNTHETIC` | `0a9c38f76624` | 0 |
| `P7.1` | `g7_receipt.v1` | `docs/gates/G7/P7.1_receipt.md` | `180d2d2be288` | `IN_PROGRESS` | `SYNTHETIC` | `8e8b9796adc3`, `af30b34be59a`, `2232ef516946`, `4684141f6b80`, `37e4ce943971` | 28 |
| `P7.2` | `g7_receipt.v1` | `docs/gates/G7/P7.2_receipt.md` | `79f3f841d80a` | `IN_PROGRESS` | `SYNTHETIC, PILOT, PRODUCTION` | `595da889ec3e`, `8e8b9796adc3` | 0 |
