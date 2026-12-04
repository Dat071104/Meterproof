"""Public P5 cut rejection with retained sealed bytes; scratch ledgers only."""

import copy
import json
import os
import shutil
from pathlib import Path
from uuid import uuid4

import pytest

from tools.meterproof.p4_cut_registry import bootstrap, retire
from tools.meterproof.p4_handshake import seal_descriptor
from tools.meterproof.p5_proof import validate_p5_proof

pytestmark = pytest.mark.skipif(
    os.getenv("METERPROOF_P5_PROOF_SMOKE") != "1", reason="retained local evidence required"
)


@pytest.mark.parametrize(
    "fault",
    [
        "lsn",
        "offset",
        "policy-version",
        "policy-hash",
        "correction",
        "retired",
        "pending",
        "missing",
        "empty",
        "other-path",
    ],
)
def test_public_p5_refuses_unequal_cut(monkeypatch, fault):
    root = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof")
    source = root / "wave06/p44-b5a171287b"
    directory = root / "wave07/proof-negatives" / uuid4().hex
    directory.mkdir(parents=True)
    for name in ["descriptor.json", "metadata.json", "captures.json", "batch.json"]:
        shutil.copyfile(source / name, directory / name)
    shutil.copytree(source / "sealed", directory / "sealed")
    descriptor = json.loads((directory / "descriptor.json").read_text())
    descriptor["cdc_handoff"]["connector"] = "wave07-negative"
    descriptor = seal_descriptor(descriptor)
    (directory / "descriptor.json").write_text(json.dumps(descriptor))
    snapshot = json.loads((directory / "sealed/snapshot.json").read_text())
    manifest = snapshot["source_manifest"]
    batch = json.loads((directory / "batch.json").read_text())
    batch["p5_scope"] = {
        "postgres_lsn": manifest["app_source_cut"]["postgres_lsn"],
        "offsets": copy.deepcopy(descriptor["offsets"]),
        "policy_version": manifest["price_policy_version"],
        "policy_sha256": descriptor["policy_sha256"],
        "correction_window_policy": manifest["correction_window_policy"],
    }
    ledger = directory / "scratch.sqlite3"
    monkeypatch.setenv("METERPROOF_P4_CUT_REGISTRY", str(ledger))
    if fault not in {"missing", "empty"}:
        bootstrap(legacy_namespaces=["wave07-negative"])
    if fault == "empty":
        ledger.touch()
    if fault in {"retired", "pending"}:
        retire(
            retired_connector="wave07-negative",
            connector="wave07-negative",
            old_cut=descriptor["source_manifest_sha256"],
            old_descriptor=descriptor["descriptor_sha256"],
            new_cut="new-wave07-cut",
        )
    if fault == "other-path":
        moved = directory / "other.sqlite3"
        shutil.copyfile(ledger, moved)
        monkeypatch.setenv("METERPROOF_P4_CUT_REGISTRY", str(moved))
    field = {
        "lsn": "postgres_lsn",
        "offset": "offsets",
        "policy-version": "policy_version",
        "policy-hash": "policy_sha256",
        "correction": "correction_window_policy",
    }.get(fault)
    if field == "offsets":
        batch["p5_scope"][field][0]["end"] += 1
    elif field:
        batch["p5_scope"][field] = "wrong"
    result = validate_p5_proof(
        directory=directory,
        run=directory,
        jar=root / "wave06/fix1-final-jar/final.jar",
        connection=None,
        batch=batch,
        oracle_rows=[],
        run_id="negative",
    )
    assert result["status"] == "NOT_COMPARABLE", result
    assert result["reason_code"] == "SOURCE_CUT_BLOCKED"
    (directory / "result.json").write_text(json.dumps(result, sort_keys=True))
