from __future__ import annotations

import copy

import pytest

from tools.meterproof.freeze_manifest import (
    ManifestIntegrityError,
    canonical_manifest_sha256,
    dbt_vars_for_manifest,
    verify_manifest_sha256,
)


def _candidate_manifest() -> dict[str, object]:
    manifest: dict[str, object] = {
        "schema": "meterproof.p2.source-manifest.v1",
        "tenant_id": "meterproof-sandbox",
        "run_id": "p2-manifest-run-1",
        "candidate_receipt_ids": {"F1-S": ["receipt-a", "receipt-b"]},
        "candidate_source_exclusions": {"F1-S": ["No invoice evidence is in scope for F1-S."]},
    }
    manifest["manifest_sha256"] = canonical_manifest_sha256(manifest)
    return manifest


def test_manifest_sha_is_canonical_sorted_json() -> None:
    left = {
        "schema": "meterproof.p2.source-manifest.v1",
        "candidate_source_exclusions": {"F1-S": ["scope note"]},
        "tenant_id": "meterproof-sandbox",
    }
    right = {
        "tenant_id": "meterproof-sandbox",
        "schema": "meterproof.p2.source-manifest.v1",
        "candidate_source_exclusions": {"F1-S": ["scope note"]},
    }

    assert canonical_manifest_sha256(left) == canonical_manifest_sha256(right)


def test_manifest_integrity_check_covers_per_case_exclusions() -> None:
    manifest = _candidate_manifest()
    variables = dbt_vars_for_manifest(manifest)
    assert variables["source_manifest"] == manifest
    assert set(variables) == {"manifest_tenant_id", "manifest_run_id", "source_manifest"}

    tampered = copy.deepcopy(manifest)
    tampered["candidate_source_exclusions"]["F1-S"] = ["altered scope note"]  # type: ignore[index]

    with pytest.raises(ManifestIntegrityError):
        dbt_vars_for_manifest(tampered)


def test_manifest_integrity_check_rejects_missing_digest() -> None:
    with pytest.raises(ManifestIntegrityError):
        verify_manifest_sha256({"schema": "meterproof.p2.source-manifest.v1"})
