"""Operator-only lineage trace CLI for P6.2 (F7/G9)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from core.observability.trace import TraceNotFoundError, trace_report_version
from tools.meterproof.p4_candidate_lab import DSN as DEFAULT_DSN


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Trace a published report_version_id back through Core/Stream/CDC lineage."
    )
    parser.add_argument("--report-version-id", required=True)
    parser.add_argument("--tenant-id", default=None)
    parser.add_argument(
        "--dsn",
        default=os.getenv("METERPROOF_DATABASE_URL", DEFAULT_DSN),
    )
    parser.add_argument(
        "--artifacts-root",
        action="append",
        default=[],
        help="Optional operator artifact root(s) containing descriptor.json/completion.json.",
    )
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    roots = [Path(p) for p in args.artifacts_root]
    try:
        graph = trace_report_version(
            args.dsn,
            args.report_version_id,
            tenant_id=args.tenant_id,
            artifacts_roots=roots,
        )
    except TraceNotFoundError as exc:
        print(f"TRACE_NOT_FOUND: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"TRACE_ERROR: {exc}", file=sys.stderr)
        return 2

    rendered = json.dumps(graph, indent=2, sort_keys=True)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered, encoding="utf-8")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
