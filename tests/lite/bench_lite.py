"""Local size benchmark helper for Lite (not a pass/fail target test).

Usage:
  python tests/lite/bench_lite.py --dir <work_dir> --generate
  python tests/lite/bench_lite.py --dir <work_dir> --run --rows <n> --backend <duckdb|sqlite>
  python tests/lite/bench_lite.py --dir <work_dir> --all
"""

from __future__ import annotations

import argparse
import ctypes
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COUNTS = (10_000, 100_000, 1_000_000)
ROWS_PER_ATTEMPT = 10


def _peak_memory_bytes() -> int:
    if sys.platform == "win32":
        from ctypes import wintypes

        class ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(ProcessMemoryCounters)
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        handle = kernel32.GetCurrentProcess()
        psapi = ctypes.windll.psapi  # type: ignore[attr-defined]
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(ProcessMemoryCounters),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
        return int(counters.PeakWorkingSetSize)
    import resource

    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return int(usage)
    return int(usage) * 1024


def generate(folder: Path, count: int) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    attempts = count // ROWS_PER_ATTEMPT
    price = "0.01"
    charge = f"{attempts * 1 / 100:.2f}"
    policy = {
        "schema_version": "policy.v1",
        "policy_version": "bench-v1",
        "currency": "USD",
        "unit_price": price,
        "rounding": "ROUND_HALF_EVEN",
        "period_start": "2026-12-01T00:00:00Z",
        "period_end": "2026-12-02T00:00:00Z",
        "timezone": "UTC",
    }
    (folder / "policy.json").write_text(json.dumps(policy) + "\n", encoding="utf-8")
    app_header = (
        "schema_version,source_receipt_id,source_event_id,logical_request_id,"
        "occurred_at,timezone,outcome,provider,model,provider_attempt_id,"
        "provider_generation_id,http_status,latency_ms\n"
    )
    with (folder / "app_logs.csv").open("w", encoding="utf-8", newline="") as handle:
        handle.write(app_header)
        for attempt in range(attempts):
            attempt_id = f"att-{attempt}"
            request_id = f"req-{attempt}"
            generation_id = f"gen-{attempt}"
            for copy_index in range(ROWS_PER_ATTEMPT):
                row = (
                    f"app_logs.v1,r-{attempt}-{copy_index},evt-{attempt}-{copy_index},"
                    f"{request_id},2026-12-01T10:00:00Z,UTC,APP_OBSERVED_SUCCESS,"
                    f"p,m,{attempt_id},{generation_id},200,10\n"
                )
                handle.write(row)
    provider_header = (
        "schema_version,source_receipt_id,provider_generation_id,provider,model,"
        "observed_at,outcome,provider_cost_usd,provider_attempt_id,currency\n"
    )
    with (folder / "provider_records.csv").open("w", encoding="utf-8", newline="") as handle:
        handle.write(provider_header)
        for attempt in range(attempts):
            handle.write(
                f"provider_records.v1,p-{attempt},gen-{attempt},p,m,"
                f"2026-12-01T10:00:05Z,PROVIDER_CONFIRMED_BILLED,0.000001,"
                f"att-{attempt},USD\n"
            )
    invoice_header = (
        "schema_version,invoice_id,invoice_line_id,period_start,period_end,"
        "timezone,currency,invoice_amount,line_amount\n"
    )
    with (folder / "invoice.csv").open("w", encoding="utf-8", newline="") as handle:
        handle.write(invoice_header)
        handle.write(
            f"invoice_export.v1,inv-bench,l1,2026-12-01T00:00:00Z,"
            f"2026-12-02T00:00:00Z,UTC,USD,{charge},\n"
        )


def run_one(folder: Path, rows: int, backend: str) -> None:
    sys.path.insert(0, str(ROOT))
    from products.lite.engine import audit_files

    start = time.perf_counter()
    report, exit_code = audit_files(
        app_logs_path=str(folder / "app_logs.csv"),
        provider_records_path=str(folder / "provider_records.csv"),
        policy_path=str(folder / "policy.json"),
        invoice_path=str(folder / "invoice.csv"),
        origin="SYNTHETIC",
        store_backend=backend,
    )
    elapsed = time.perf_counter() - start
    result = {
        "rows": rows,
        "backend": backend,
        "seconds": round(elapsed, 3),
        "peak_memory_bytes": _peak_memory_bytes(),
        "peak_memory_mib": round(_peak_memory_bytes() / (1024 * 1024), 1),
        "verdict": report["business_verdict"],
        "exit_code": exit_code,
        "findings": len(report["findings"]),
    }
    print(json.dumps(result, sort_keys=True))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", type=Path, required=True)
    parser.add_argument("--generate", action="store_true")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--rows", type=int, default=10_000)
    parser.add_argument("--backend", choices=("duckdb", "sqlite"), default="duckdb")
    args = parser.parse_args()
    if args.generate:
        for count in COUNTS:
            generate(args.dir / str(count), count)
        return 0
    if args.run:
        run_one(args.dir / str(args.rows), args.rows, args.backend)
        return 0
    if args.all:
        for count in COUNTS:
            generate(args.dir / str(count), count)
        for count in COUNTS:
            for backend in ("duckdb", "sqlite"):
                subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        __file__,
                        "--dir",
                        str(args.dir),
                        "--run",
                        "--rows",
                        str(count),
                        "--backend",
                        backend,
                    ],
                    check=True,
                )
        return 0
    parser.error("choose --generate, --run or --all")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
