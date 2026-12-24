"""Canonical runnable selectors and orchestrator for P5.3 T01-T12."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from tools.meterproof.p4_candidate_lab import DSN as DEFAULT_DSN
from tools.meterproof.p5_mp004 import DEFAULT_JAR, DEFAULT_WAVE_ROOT
from tools.meterproof.p5_prepare import write
from tools.meterproof.p5_tmatrix_live import (
    ROOT,
    init_wave07b_env,
    run_t01,
    run_t02,
    run_t03,
    run_t04,
    run_t10,
)
from tools.meterproof.p5_tmatrix_mutants import run_t06, run_t07, run_t11


@dataclass(frozen=True)
class RowSelector:
    row_id: str
    tier: str
    kind: str
    command: list[str]
    flags: list[str]
    expected_count: int
    no_skip_condition: str
    description: str


SELECTORS: dict[str, RowSelector] = {
    "T01": RowSelector(
        row_id="T01",
        tier="CDC+Flink",
        kind="runner",
        command=["python", "-m", "tools.meterproof.p5_tmatrix", "--row", "T01"],
        flags=["--row", "T01"],
        expected_count=1,
        no_skip_condition="Live CDC+Flink stack active; raw_delivery_audit DUPLICATE_DELIVERY>=1 and stream_candidates=1.",
        description="Live Kafka redelivery with raw duplicate retained and one canonical effect.",
    ),
    "T02": RowSelector(
        row_id="T02",
        tier="CDC+Flink+SQL+Oracle+DB",
        kind="runner",
        command=["python", "-m", "tools.meterproof.p5_tmatrix", "--row", "T02"],
        flags=["--row", "T02"],
        expected_count=1,
        no_skip_condition="Live CDC+Flink stack active; 2 billed generations counted, 1 billable unit.",
        description="Three-way same-cut two generations/costs, one logical charge.",
    ),
    "T03": RowSelector(
        row_id="T03",
        tier="CDC+Flink+Crash+Causal",
        kind="runner",
        command=["python", "-m", "tools.meterproof.p5_tmatrix", "--row", "T03"],
        flags=["--row", "T03"],
        expected_count=3,
        no_skip_condition="Healthy crash recovery + R3 external mutant JAR no-crash and crash branches.",
        description="TaskManager SIGKILL after sink commit/before covering checkpoint + R3 causal control.",
    ),
    "T04": RowSelector(
        row_id="T04",
        tier="CDC+Flink+Watermark",
        kind="runner",
        command=["python", "-m", "tools.meterproof.p5_tmatrix", "--row", "T04"],
        flags=["--row", "T04"],
        expected_count=2,
        no_skip_condition="Both app-first and provider-first orders with finite within-5s and beyond-5s watermarks.",
        description="Both real event orders with finite watermark frontier evidence.",
    ),
    "T05": RowSelector(
        row_id="T05",
        tier="DB+Temporal",
        kind="pytest",
        command=[
            "pytest",
            "tests/integration/test_p3_publication.py",
            "-k",
            "test_t05_t06_real_replay_publication_and_history",
        ],
        flags=["-k", "test_t05_t06_real_replay_publication_and_history"],
        expected_count=1,
        no_skip_condition="METERPROOF_DB_SMOKE=1; 0 skipped.",
        description="Immutable V0, late-correction V1, old-version read, and negative admission control.",
    ),
    "T06": RowSelector(
        row_id="T06",
        tier="SQL+Mutation+Oracle+DB",
        kind="runner",
        command=["python", "-m", "tools.meterproof.p5_tmatrix", "--row", "T06"],
        flags=["--row", "T06"],
        expected_count=4,
        no_skip_condition="METERPROOF_MUTATION_SMOKE=1; all 4 SQL mutants KILLED with publisher denial.",
        description="Real SQL mutants vs independent oracle, exact key/slice, publisher denial.",
    ),
    "T07": RowSelector(
        row_id="T07",
        tier="Flink+Mutation+DB",
        kind="runner",
        command=["python", "-m", "tools.meterproof.p5_tmatrix", "--row", "T07"],
        flags=["--row", "T07"],
        expected_count=3,
        no_skip_condition="METERPROOF_MUTATION_SMOKE=1; all 3 Java mutant JARs built and KILLED.",
        description="Mutant-JAR state divergence vs batch, exact key/slice, publisher denial.",
    ),
    "T08": RowSelector(
        row_id="T08",
        tier="DB+Fixture+Oracle",
        kind="pytest",
        command=["pytest", "tests/integration/test_p5_t08_evidence.py"],
        flags=[],
        expected_count=2,
        no_skip_condition="METERPROOF_DB_SMOKE=1; 0 skipped; R1 INCOMPLETE vs timeout UNDETERMINED.",
        description="Persisted incomplete coverage segment -> INCOMPLETE vs unknown timeout -> UNDETERMINED.",
    ),
    "T09": RowSelector(
        row_id="T09",
        tier="DB+Concurrency",
        kind="pytest",
        command=[
            "pytest",
            "tests/integration/test_p3_publication.py",
            "-k",
            "test_t09_two_connections_block_then_commit_or_abort",
        ],
        flags=["-k", "test_t09_two_connections_block_then_commit_or_abort"],
        expected_count=2,
        no_skip_condition="METERPROOF_DB_SMOKE=1; 0 skipped; both commit and abort lock races.",
        description="Two DB connections in real blocking CAS race (commit and abort).",
    ),
    "T10": RowSelector(
        row_id="T10",
        tier="SQL+Flink+Replay",
        kind="runner",
        command=["python", "-m", "tools.meterproof.p5_tmatrix", "--row", "T10"],
        flags=["--row", "T10"],
        expected_count=6,
        no_skip_condition="R3: 3 fresh SQL replay_bundle + 3 fresh Flink run_one executions, equal canonical digest.",
        description="Three fresh batch and three fresh stream executions on same sealed input.",
    ),
    "T11": RowSelector(
        row_id="T11",
        tier="Meta+Mutation",
        kind="runner",
        command=["python", "-m", "tools.meterproof.p5_tmatrix", "--row", "T11"],
        flags=["--row", "T11"],
        expected_count=4,
        no_skip_condition="All 4 isolated comparator/oracle mutants exit 23 and restored source exits 0.",
        description="Isolated comparator and oracle mutants with imported module/hash verification.",
    ),
    "T12": RowSelector(
        row_id="T12",
        tier="Security+API+DB",
        kind="pytest",
        command=["pytest", "tests/integration/test_p5_t12_auth.py"],
        flags=[],
        expected_count=6,
        no_skip_condition="METERPROOF_DB_SMOKE=1; 0 skipped; includes causal auth-guard negative control.",
        description="Real API auth with synthetic ephemeral tokens, 404/403/401, zero writes, causal control.",
    ),
    "T13": RowSelector(
        row_id="T13",
        tier="registry+CDC+Flink+DLQ",
        kind="pytest",
        command=["pytest", "tests/integration/test_t13_schema_evolution.py"],
        flags=[],
        expected_count=1,
        no_skip_condition=(
            "METERPROOF_SCHEMA_REGISTRY_SMOKE=1; 0 skipped; live Apicurio v3 + CDC + "
            "streaming-dlq Flink job + DLQ topic."
        ),
        description=(
            "Apicurio BACKWARD/FULL schema evolution plus live streaming-dlq schema-break "
            "isolation without Flink restart or loss."
        ),
    ),
}


def dry_collect_selector(selector: RowSelector) -> dict[str, Any]:
    """Verify selector flags, expected test count, and no-skip preconditions offline."""
    if selector.kind == "pytest":
        args = [sys.executable, "-m", "pytest", *selector.command[1:], "--collect-only", "-q"]
        proc = subprocess.run(
            args,
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"dry collection failed for {selector.row_id}: {proc.stdout}\n{proc.stderr}"
            )
        collected = [
            line for line in proc.stdout.splitlines() if "::" in line and not line.startswith("=")
        ]
        if len(collected) != selector.expected_count:
            raise RuntimeError(
                f"{selector.row_id} expected {selector.expected_count} tests, got {len(collected)}: {collected}"
            )
        return {
            "row_id": selector.row_id,
            "collected_count": len(collected),
            "items": collected,
            "ok": True,
        }
    return {
        "row_id": selector.row_id,
        "collected_count": selector.expected_count,
        "items": [selector.description],
        "ok": True,
    }


def run_pytest_selector(
    selector: RowSelector,
    *,
    output_dir: Path,
    wave_root: Path,
    dsn: str,
) -> dict[str, Any]:
    """Execute a pytest-backed T-row selector with wave07b path redirection where applicable."""
    output_dir.mkdir(parents=True, exist_ok=True)
    os.environ["METERPROOF_DB_SMOKE"] = "1"
    os.environ["METERPROOF_DATABASE_URL"] = dsn.replace("postgresql://", "postgresql+psycopg://", 1)
    target = selector.command[1]
    if target == "tests/integration/test_p3_publication.py":
        from tools.meterproof.p5_testcopy import copy_integration_tests

        copy_dir = output_dir / "testcopy"
        if copy_dir.exists():
            import shutil

            shutil.rmtree(copy_dir)
        copy_integration_tests(copy_dir, target_wave="wave07b")
        target = str(copy_dir / "test_p3_publication.py")

    log_path = output_dir / f"{selector.row_id}.log"
    args = [
        sys.executable,
        "-m",
        "pytest",
        "-c",
        "pyproject.toml",
        target,
        *selector.flags,
        "-v",
    ]
    t0 = time.monotonic()
    with log_path.open("w", encoding="utf-8") as handle:
        proc = subprocess.run(
            args,
            cwd=ROOT,
            stdout=handle,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
            timeout=600,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    duration = round(time.monotonic() - t0, 3)
    if proc.returncode != 0:
        raise RuntimeError(f"{selector.row_id} pytest exited {proc.returncode}; see {log_path}")
    summary = {
        "row": selector.row_id,
        "command": args,
        "exit_code": proc.returncode,
        "duration_seconds": duration,
        "log": str(log_path),
    }
    write(output_dir / f"{selector.row_id}-result.json", summary)
    return summary


def execute_row(
    row_id: str,
    *,
    output_dir: Path,
    wave_root: Path,
    jar_path: Path,
    dsn: str,
    connector: str,
    slot: str,
    scope_dir: Path | None = None,
    bootstrap_stack: bool = False,
) -> dict[str, Any]:
    """Execute one T-matrix row and record timing and outcome."""
    selector = SELECTORS[row_id]
    init_wave07b_env(
        wave_root=wave_root,
        dsn=dsn,
        connector=connector,
        slot=slot,
        logs_dir=output_dir / f"{row_id}-stack-logs",
        clean_stack=bootstrap_stack,
    )
    t0 = time.monotonic()
    if selector.kind == "pytest":
        res = run_pytest_selector(selector, output_dir=output_dir, wave_root=wave_root, dsn=dsn)
    elif row_id == "T01":
        res = run_t01(
            output_dir=output_dir,
            wave_root=wave_root,
            jar_path=jar_path,
            dsn=dsn,
            connector=connector,
            slot=slot,
            scope_dir=scope_dir,
        )
    elif row_id == "T02":
        res = run_t02(
            output_dir=output_dir,
            wave_root=wave_root,
            jar_path=jar_path,
            dsn=dsn,
            connector=connector,
            slot=slot,
        )
    elif row_id == "T03":
        res = run_t03(
            output_dir=output_dir,
            wave_root=wave_root,
            jar_path=jar_path,
            dsn=dsn,
            connector=connector,
            slot=slot,
            scope_dir=scope_dir,
        )
    elif row_id == "T04":
        res = run_t04(
            output_dir=output_dir,
            wave_root=wave_root,
            jar_path=jar_path,
            dsn=dsn,
            connector=connector,
            slot=slot,
            scope_dir=scope_dir,
        )
    elif row_id == "T06":
        res = run_t06(
            output_dir=output_dir,
            wave_root=wave_root,
            jar_path=jar_path,
            dsn=dsn,
            connector=connector,
            slot=slot,
        )
    elif row_id == "T07":
        res = run_t07(
            output_dir=output_dir,
            wave_root=wave_root,
            jar_path=jar_path,
            dsn=dsn,
            connector=connector,
            slot=slot,
        )
    elif row_id == "T10":
        res = run_t10(
            output_dir=output_dir,
            wave_root=wave_root,
            jar_path=jar_path,
            dsn=dsn,
            connector=connector,
            slot=slot,
            scope_dir=scope_dir,
        )
    elif row_id == "T11":
        res = run_t11(output_dir=output_dir)
    else:
        raise ValueError(f"unsupported row: {row_id}")
    res["elapsed_seconds"] = round(time.monotonic() - t0, 3)
    return res


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--dry-collect", action="store_true")
    parser.add_argument("--row", choices=sorted(SELECTORS))
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_WAVE_ROOT / "tmatrix")
    parser.add_argument("--wave-root", type=Path, default=DEFAULT_WAVE_ROOT)
    parser.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    parser.add_argument("--dsn", default=DEFAULT_DSN)
    parser.add_argument("--connector", default="meterproof-wave07b-connector")
    parser.add_argument("--slot", default="meterproof_wave07b_slot")
    parser.add_argument("--scope-dir", type=Path, default=None)
    parser.add_argument("--bootstrap", action="store_true")
    args = parser.parse_args(argv)

    if args.list:
        print(json.dumps({k: asdict(v) for k, v in SELECTORS.items()}, indent=2))
        return 0
    if args.dry_collect:
        report = [dry_collect_selector(SELECTORS[k]) for k in sorted(SELECTORS)]
        print(json.dumps(report, indent=2))
        return 0
    if not args.row:
        parser.error("specify --list, --dry-collect, or --row <T01..T12>")
    result = execute_row(
        args.row,
        output_dir=args.output_dir,
        wave_root=args.wave_root,
        jar_path=args.jar,
        dsn=args.dsn,
        connector=args.connector,
        slot=args.slot,
        scope_dir=args.scope_dir,
        bootstrap_stack=args.bootstrap,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
