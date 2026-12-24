"""Fail-closed controls for D11 terminal checkpoint acceptance."""

import argparse
from copy import deepcopy

import pytest

from tools.meterproof import p4_d11_verify
from tools.meterproof.p4_d11_verify import verify


@pytest.fixture
def evidence():
    args = argparse.Namespace(
        execution_id="fresh-run",
        job_id="job1",
        topic="probe",
        partition=0,
        start_offset=3,
        end_offset=5,
    )
    job = {"jid": "job1", "state": "FINISHED"}
    checkpoints = {"history": [{"id": 8, "status": "COMPLETED"}]}
    commit = {
        **vars(args),
        "final_count": 2,
        "finalized": True,
        "covering_snapshot_finalized": True,
        "covering_checkpoint_id": 7,
        "checkpoint_id": 8,
    }
    return job, checkpoints, commit, args


def test_accept_completed_covering_checkpoint(evidence):
    verify(*evidence)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("execution_id", "stale-run"),
        ("job_id", "other-job"),
        ("topic", "other-topic"),
        ("partition", 1),
        ("start_offset", 2),
        ("end_offset", 6),
        ("final_count", 1),
        ("final_count", True),
        ("finalized", False),
        ("covering_snapshot_finalized", False),
        ("covering_checkpoint_id", -1),
        ("covering_checkpoint_id", 9),
        ("checkpoint_id", 6),
        ("checkpoint_id", 9),
    ],
)
def test_reject_unbound_or_uncovered_commit(evidence, field, value):
    job, checkpoints, commit, args = deepcopy(evidence)
    commit[field] = value
    with pytest.raises(ValueError):
        verify(job, checkpoints, commit, args)


@pytest.mark.parametrize("state", ["RUNNING", "FAILED", "CANCELED"])
def test_reject_nonfinished_job(evidence, state):
    job, checkpoints, commit, args = evidence
    job["state"] = state
    with pytest.raises(ValueError, match="not FINISHED"):
        verify(job, checkpoints, commit, args)


def test_reject_pending_checkpoint_even_if_job_finished(evidence):
    job, checkpoints, commit, args = evidence
    checkpoints["history"][0]["status"] = "IN_PROGRESS"
    with pytest.raises(ValueError, match="not COMPLETED"):
        verify(job, checkpoints, commit, args)


def test_timeout_sends_explicit_cancel(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(p4_d11_verify.time, "monotonic", iter([0, 2]).__next__)

    def record_cancel(url, method):
        calls.append((url, method))
        return {}

    monkeypatch.setattr(p4_d11_verify, "request_json", record_cancel)
    args = argparse.Namespace(
        rest_url="http://localhost:8081",
        job_id="job1",
        timeout=1,
        job_file=tmp_path / "job.json",
    )
    with pytest.raises(ValueError, match="explicit cancel sent"):
        p4_d11_verify.capture(args)
    assert calls == [("http://localhost:8081/jobs/job1?mode=cancel", "PATCH")]
    assert (tmp_path / "job.cancel.json").is_file()
