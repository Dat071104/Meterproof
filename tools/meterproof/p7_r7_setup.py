"""Offline route setup identity rehearsal; no source setup, JAR build or services."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from tools.meterproof import p7_bench_routes as routes
from tools.meterproof.p7_bench_score import check_healthy_jar_reference, check_patch_conformance
from tools.meterproof.p7_bench_sql import bind_mutant_identity, materialize_p7_mutant


def rehearse_setup_contract(
    *, repo_root: Path, case_ids: tuple[str, ...], scratch_dir: Path, healthy_jar: Path
) -> dict[str, Any]:
    """Apply real patches and check frozen label identities, without executing cases."""
    if scratch_dir.resolve().is_relative_to(repo_root.resolve()):
        raise ValueError("setup rehearsal requires fresh external scratch")
    labels_path = repo_root / "docs/benchmark/labels.v2.json"
    labels_bytes = labels_path.read_bytes()
    cases = json.loads(labels_bytes)["cases"]
    reference_path = repo_root / "docs/evidence/frozen_flink_jar_identity.v1.json"
    reference_bytes = reference_path.read_bytes()
    reference = json.loads(reference_bytes)
    with healthy_jar.open("rb") as jar_file:
        healthy_sha = hashlib.file_digest(jar_file, "sha256").hexdigest()
    if healthy_sha != reference["sha256"]:
        raise ValueError("HEALTHY_JAR_REFERENCE_MISMATCH: frozen manifest")
    scratch_dir.mkdir(parents=True, exist_ok=False)
    receipts: list[dict[str, Any]] = []
    for index, case_id in enumerate(case_ids):
        matches = [case for case in cases if case["case_id"] == case_id]
        if len(matches) != 1:
            raise ValueError(f"{case_id}: expected exactly one label case")
        case = matches[0]
        route = routes.resolve_case_route(case)
        if route is None:
            raise ValueError(f"{case_id}: route is not registered")
        expectations = case["setup_expectations"]
        setup: dict[str, Any] = {"healthy_jar_sha256": healthy_sha, "materialized": False}
        if expectations.get("requires_mutant_jar_differs_from_healthy"):
            healthy_ok, reason = check_healthy_jar_reference(case, setup)
            if not healthy_ok:
                raise ValueError(f"{case_id}: {reason}")
        else:
            expected = expectations.get("expected_jar_sha256") or case.get("expected_jar_sha256")
            if healthy_sha != expected:
                raise ValueError(f"{case_id}: JAR_SHA_MISMATCH:{healthy_sha}!={expected}")
        identity = None
        if route.get("mutant_name"):
            identity = routes.resolve_mutant_identity(case, repo_root=repo_root)
            materialization = materialize_p7_mutant(
                repository=repo_root, trial=scratch_dir / str(index), spec=identity["entry"]
            )
            bind_mutant_identity(materialization, identity)
            setup.update(materialization)
            setup["materialized"] = True
        patch_ok, reason = check_patch_conformance(case, setup)
        if not patch_ok:
            raise ValueError(f"{case_id}: {reason}")
        receipts.append(
            {
                "case_id": case_id,
                "route": route,
                "mutant_identity": identity,
                "setup_conformance": setup,
                "scorer_patch_check": reason,
                "healthy_jar_reference_check": "OK",
                "java_patch_apply_only": bool(identity and identity["kind"] == "java"),
            }
        )
    return {
        "schema": "meterproof.p7.offline_setup_identity.v1",
        "valid": True,
        "scope": "offline_setup_identity_only",
        "labels_sha256": hashlib.sha256(labels_bytes).hexdigest(),
        "healthy_jar_sha256": healthy_sha,
        "reference_manifest": str(reference_path),
        "reference_manifest_sha256": hashlib.sha256(reference_bytes).hexdigest(),
        "cases": receipts,
        "deferred_checks": [
            "Java Maven build and mutant JAR provenance/difference",
            "live source binding, source cut and coverage",
            "case execution, Core decision and scoring",
        ],
        "case_executed": False,
        "runner_c4_executed": False,
        "docker_executed": False,
    }
