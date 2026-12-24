"""Verify only the bounded D11 lifecycle probe, using commit + Flink REST evidence.

Live mode saves REST responses and explicitly cancels the job on timeout.
Offline mode rechecks saved responses, including historical negative controls.
No JDBC/recovery or full P4.3 guarantee is asserted by this probe.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def verify(
    job: dict[str, Any],
    checkpoints: dict[str, Any],
    commit: dict[str, Any],
    args: argparse.Namespace,
) -> None:
    require(job.get("jid") == args.job_id, "REST job id differs")
    require(job.get("state") == "FINISHED", "job is not FINISHED")
    for field in ("execution_id", "job_id", "topic", "partition", "start_offset", "end_offset"):
        require(commit.get(field) == getattr(args, field), f"commit {field} differs")
    require(commit.get("finalized") is True, "commit is not finalized")
    require(
        commit.get("covering_snapshot_finalized") is True,
        "covering snapshot was not taken after finalization",
    )
    require(
        type(commit.get("final_count")) is int
        and commit["final_count"] == args.end_offset - args.start_offset,
        "final_count differs from declared [start,end) population",
    )
    covering = commit.get("covering_checkpoint_id")
    completed = commit.get("checkpoint_id")
    if type(covering) is not int or covering <= 0:
        raise ValueError("invalid covering checkpoint id")
    require(
        type(completed) is int and completed >= covering,
        "commit checkpoint does not cover finalized snapshot",
    )
    # Retained history may be short; latest.completed is also authoritative REST evidence.
    candidates = [*checkpoints.get("history", []), checkpoints.get("latest", {}).get("completed")]
    require(
        any(c and c.get("id") == completed and c.get("status") == "COMPLETED" for c in candidates),
        "commit checkpoint is not COMPLETED in REST /checkpoints",
    )


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def request_json(url: str, method: str = "GET") -> dict[str, Any]:
    with urlopen(Request(url, method=method), timeout=5) as response:
        body = response.read()
    return json.loads(body) if body else {}


def capture(args: argparse.Namespace) -> tuple[dict[str, Any], dict[str, Any]]:
    base = f"{args.rest_url.rstrip('/')}/jobs/{args.job_id}"
    deadline = time.monotonic() + args.timeout
    last_error = ""
    while time.monotonic() < deadline:
        try:
            job = request_json(base)
            checkpoints = request_json(f"{base}/checkpoints")
            args.job_file.write_text(json.dumps(job, indent=2), encoding="utf-8")
            args.checkpoints_file.write_text(json.dumps(checkpoints, indent=2), encoding="utf-8")
            if job.get("state") in {"FINISHED", "FAILED", "CANCELED", "SUSPENDED"}:
                return job, checkpoints
        except OSError as exc:
            last_error = str(exc)
        time.sleep(min(0.5, max(0, deadline - time.monotonic())))
    # Timeout never leaves this probe running without an explicit cancel attempt.
    cancel = request_json(f"{base}?mode=cancel", method="PATCH")
    args.job_file.with_suffix(".cancel.json").write_text(json.dumps(cancel), encoding="utf-8")
    raise ValueError(f"verifier timeout; explicit cancel sent; last REST error: {last_error}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execution-id", required=True)
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--topic", required=True)
    parser.add_argument("--partition", type=int, default=0)
    parser.add_argument("--start-offset", type=int, required=True)
    parser.add_argument("--end-offset", type=int, required=True)
    parser.add_argument("--commit-file", type=Path, required=True)
    parser.add_argument("--job-file", type=Path, required=True)
    parser.add_argument("--checkpoints-file", type=Path, required=True)
    parser.add_argument("--rest-url", help="omit to recheck saved REST JSON offline")
    parser.add_argument("--timeout", type=float, default=90)
    args = parser.parse_args()
    try:
        require(args.start_offset >= 0 and args.end_offset >= args.start_offset, "invalid offsets")
        require(args.timeout > 0, "timeout must be positive")
        job, checkpoints = (
            capture(args)
            if args.rest_url
            else (read_json(args.job_file), read_json(args.checkpoints_file))
        )
        require(args.commit_file.is_file(), "no execution-specific durable commit record")
        verify(job, checkpoints, read_json(args.commit_file), args)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"D11 REJECTED: {exc}")
        return 1
    print(f"D11 ACCEPTED: {args.execution_id}; FINISHED + finalized snapshot + completed commit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
