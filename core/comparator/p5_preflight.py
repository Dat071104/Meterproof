"""Bind runner-validated transport evidence to the exact admission inputs."""

from typing import Any

from core.comparator import canonical_sha256


def validate_proof(
    proof: dict[str, Any] | None,
    *,
    run_id: str,
    manifest_sha256: str,
    rows: dict[str, list[dict[str, Any]]],
) -> str | None:
    if proof is None:
        return "ABSENT_PROOF"
    if proof.get("status") != "VALIDATED":
        return str(proof.get("reason_code", "UNVALIDATED_PROOF"))
    if (
        proof.get("run_id") != run_id
        or proof.get("manifest_sha256") != manifest_sha256
        or proof.get("rows_sha256")
        != {role: canonical_sha256(value) for role, value in rows.items()}
    ):
        return "STALE_PROOF"
    return None
