"""P5 proof must bind the current execution and all compared rows."""

from core.comparator import canonical_sha256
from core.comparator.p5_preflight import validate_proof


def proof():
    return {
        "run_id": "run",
        "manifest_sha256": "manifest",
        "rows_sha256": {r: canonical_sha256([]) for r in ("sql", "flink", "oracle")},
        "status": "VALIDATED",
    }


def test_missing_proof_blocks():
    assert (
        validate_proof(
            None,
            run_id="run",
            manifest_sha256="manifest",
            rows={r: [] for r in ("sql", "flink", "oracle")},
        )
        == "ABSENT_PROOF"
    )


def test_stale_execution_blocks():
    assert (
        validate_proof(
            proof(),
            run_id="other",
            manifest_sha256="manifest",
            rows={r: [] for r in ("sql", "flink", "oracle")},
        )
        == "STALE_PROOF"
    )


def test_changed_candidate_blocks():
    assert (
        validate_proof(
            proof(),
            run_id="run",
            manifest_sha256="manifest",
            rows={"sql": [], "flink": [{"case_id": "changed"}], "oracle": []},
        )
        == "STALE_PROOF"
    )


def test_bound_proof_accepts():
    assert (
        validate_proof(
            proof(),
            run_id="run",
            manifest_sha256="manifest",
            rows={r: [] for r in ("sql", "flink", "oracle")},
        )
        is None
    )
