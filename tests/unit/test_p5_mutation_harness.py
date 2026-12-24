"""Invalid executions must never be reported as killed semantic mutants."""

import pytest

from tools.meterproof.p5_mutation_support import classify_trial


@pytest.mark.parametrize("failure", ["BUILD", "IMPORT", "RESOURCE", "PREFLIGHT", "INTEGRITY"])
def test_invalid_trials_are_not_kills(failure):
    assert (
        classify_trial(
            execution_error=failure,
            proof_status="VALIDATED",
            comparison="DIFFERENT",
            keys=["case.money"],
            has_slice=True,
        )
        == "INVALID"
    )


def test_proof_refusal_is_not_a_kill():
    assert (
        classify_trial(
            execution_error=None,
            proof_status="NOT_COMPARABLE",
            comparison="DIFFERENT",
            keys=["case.money"],
            has_slice=True,
        )
        == "INVALID"
    )


def test_real_localized_semantic_difference_kills():
    assert (
        classify_trial(
            execution_error=None,
            proof_status="VALIDATED",
            comparison="DIFFERENT",
            keys=["case.money"],
            has_slice=True,
        )
        == "KILLED"
    )


def test_unlocalized_difference_does_not_kill():
    assert (
        classify_trial(
            execution_error=None,
            proof_status="VALIDATED",
            comparison="DIFFERENT",
            keys=[],
            has_slice=False,
        )
        == "INVALID"
    )


def test_equal_output_survives():
    assert (
        classify_trial(
            execution_error=None,
            proof_status="VALIDATED",
            comparison="EQUAL",
            keys=[],
            has_slice=False,
        )
        == "SURVIVED"
    )
