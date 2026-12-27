"""Command-line interface for METERPROOF Lite (L1.1-L1.3)."""

from __future__ import annotations

import argparse
import os
import re
import sys
from typing import Any

from . import LITE_PACKAGE_VERSION
from .adapters import MAX_FILE_BYTES, MAX_RECORD_BYTES, AuditError

ORIGINS = ("USER_LOCAL_EXPORT", "SANDBOX", "SYNTHETIC")
PARTIAL_CHOICES = ("app-logs", "provider-records", "invoice")


class UsageError(Exception):
    pass


_KNOWN_OPTIONS = frozenset(
    {
        "--app-logs",
        "--provider-records",
        "--policy",
        "--invoice",
        "--partial",
        "--origin",
        "--output-json",
        "--output-html",
        "--format",
        "--target",
        "--input",
        "--output",
        "--fail-on",
        "--output-sarif",
        "--output-junit",
        "--scenario",
        "--output-dir",
        "--version",
        "--json",
        "--store-backend",
        "--output-report",
        "--help",
        "-h",
    }
)


def _sanitize_usage_message(message: str) -> str:
    clean = "".join(ch if ch.isprintable() else " " for ch in message).strip()
    option_match = re.match(r"argument (?P<option>[^:]+):(?P<rest>.*)$", clean)
    if option_match:
        option = option_match.group("option").strip()
        rest = option_match.group("rest").strip()
        if option in ("command", "playground_command") and "invalid choice" in rest:
            return "unknown command: invalid choice"
        known = option if option in _KNOWN_OPTIONS else "argument"
        if "invalid choice" in rest:
            return f"argument {known}: invalid choice"
        if "expected one argument" in rest:
            return f"argument {known}: expected one argument"
        if "invalid" in rest:
            return f"argument {known}: invalid value"
        return f"argument {known}: invalid argument"
    if clean.startswith("unrecognized arguments"):
        return "unrecognized arguments"
    if clean.startswith("the following arguments are required"):
        required = [
            token.strip(", ")
            for token in clean.split(":", 1)[1].split()
            if token.strip(", ") in _KNOWN_OPTIONS
        ]
        if required:
            return "missing required arguments: " + ", ".join(required)
        return "missing required argument"
    return "invalid usage"


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise UsageError(_sanitize_usage_message(message))

    def exit(self, status: int = 0, message: str | None = None) -> None:  # type: ignore[override]
        if message:
            stream = sys.stderr if status else sys.stdout
            stream.write(message)
        raise SystemExit(status)


def _add_audit_inputs(target: argparse.ArgumentParser) -> None:
    target.add_argument("--app-logs", required=True, help="Local app_logs.v1 JSONL/CSV export")
    target.add_argument(
        "--provider-records", required=True, help="Local provider_records.v1 JSON/CSV export"
    )
    target.add_argument("--policy", required=True, help="Local policy.v1 JSON policy")
    target.add_argument("--invoice", default=None, help="Optional local invoice_export.v1 CSV")
    target.add_argument(
        "--partial",
        action="append",
        choices=PARTIAL_CHOICES,
        default=[],
        metavar="app-logs|provider-records|invoice",
        help="Declare an export partial (repeatable); forces that source coverage false",
    )
    target.add_argument(
        "--origin",
        choices=ORIGINS,
        default="USER_LOCAL_EXPORT",
        help="Provenance label for the report (default: USER_LOCAL_EXPORT)",
    )


def _build_parser() -> _Parser:
    limits = (
        f"Limits: 256 MiB per file ({MAX_FILE_BYTES} bytes), 1,000,000 rows per file, "
        f"1 MiB per record ({MAX_RECORD_BYTES} bytes): provider JSON counts the compact "
        "serialized record; CSV counts raw record bytes including quoted line breaks; "
        "app JSONL counts line bytes. The 256 MiB per-file limit covers JSON whitespace "
        "padding. Python 3.13 is required."
    )
    parser = _Parser(
        prog="meterproof",
        description="METERPROOF Lite local-only audit of user-supplied exports.",
        epilog=limits,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=(
            f"meterproof-lite {LITE_PACKAGE_VERSION} (schema meterproof.lite_audit_report.v1, "
            "tier LITE_LOCAL_EXPORT_ONLY)"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    audit = sub.add_parser(
        "audit",
        help="Run a local audit over app logs, provider records, policy and optional invoice.",
        description="Run a local-only audit over supplied local files; no network calls are made.",
        epilog=limits,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    _add_audit_inputs(audit)
    audit.add_argument("--output-json", default=None, help="Write deterministic JSON report")
    audit.add_argument("--output-html", default=None, help="Write deterministic HTML report")
    convert = sub.add_parser(
        "convert",
        help="Convert verified local OpenRouter or LiteLLM exports into Lite input formats.",
        description=(
            "Convert verified local export envelopes/JSONL/CSV offline; no network calls are made."
        ),
        epilog=limits,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    convert.add_argument(
        "--format",
        required=True,
        choices=("openrouter-generations", "litellm-spend-logs"),
        help="Verified input export format",
    )
    convert.add_argument(
        "--target",
        required=True,
        choices=("provider-records", "app-logs"),
        help="Target Lite input format",
    )
    convert.add_argument("--input", required=True, help="Local source export path")
    convert.add_argument("--output", required=True, help="New local output file path")
    gate = sub.add_parser(
        "gate",
        help="Run a local audit CI gate and emit honest JSON/HTML/SARIF/JUnit artifacts.",
        description=(
            "Run a local-only audit gate; never marks INCOMPLETE/UNDETERMINED as verified and "
            "makes no network calls."
        ),
        epilog=limits,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    _add_audit_inputs(gate)
    gate.add_argument(
        "--fail-on",
        action="append",
        default=None,
        metavar="mismatch|incomplete|undetermined|any-non-verified",
        help=(
            "Gate failure policy (repeatable/comma-separated); default any-non-verified. "
            "Gate pass never means verified for INCOMPLETE/UNDETERMINED."
        ),
    )
    gate.add_argument("--output-json", default=None, help="Write deterministic gate JSON")
    gate.add_argument("--output-html", default=None, help="Write deterministic HTML report")
    gate.add_argument("--output-sarif", default=None, help="Write SARIF 2.1.0 JSON")
    gate.add_argument("--output-junit", default=None, help="Write JUnit XML")
    playground = sub.add_parser(
        "playground",
        help="List or run reproducible synthetic MP-004 local failure scenarios.",
        description=(
            "Local synthetic MP-004 failure playground; no Kafka/Flink/CAS execution and no "
            "network calls."
        ),
        epilog=limits,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    playground_sub = playground.add_subparsers(
        dest="playground_command", required=True, parser_class=_Parser
    )
    playground_sub.add_parser(
        "list",
        help="List synthetic playground scenarios with expected verdicts and exit codes.",
        description="List the versioned SYNTHETIC MP-004 Lite failure scenarios.",
    )
    playground_run = playground_sub.add_parser(
        "run",
        help="Materialize scenarios, run local audits and verify expected verdicts.",
        description=(
            "Materialize SYNTHETIC MP-004 slices into a new output folder, run local audits, "
            "write deterministic JSON/HTML reports and verify observed verdicts."
        ),
    )
    playground_run.add_argument(
        "--scenario",
        required=True,
        help="Scenario name or 'all'",
    )
    playground_run.add_argument(
        "--output-dir",
        required=True,
        help="New or empty local output folder (refuses overwrite)",
    )
    doctor = sub.add_parser(
        "doctor",
        help="Run offline local diagnostics with zero network calls and zero telemetry.",
        description=(
            "Report safe local runtime facts and run an in-memory synthetic self-check; "
            "no environment/secrets/paths are read and no network calls are made."
        ),
        epilog=limits,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    doctor.add_argument(
        "--json",
        action="store_true",
        help="Print canonical diagnostic JSON to stdout instead of a one-line summary",
    )
    doctor.add_argument(
        "--store-backend",
        default="auto",
        choices=("auto", "duckdb", "sqlite"),
        help="Local store backend to probe (default: auto)",
    )
    doctor.add_argument(
        "--output-report",
        default=None,
        help="Write deterministic sanitized diagnostic JSON to a new local file",
    )
    return parser


def _err(message: str) -> None:
    single = "".join(ch if ch.isprintable() else " " for ch in message).strip()
    sys.stderr.write(single + "\n")


def _normalized(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


def _check_outputs(outputs: list[tuple[str, str]], inputs: list[str]) -> None:
    from ._local_output import check_outputs

    check_outputs(outputs, inputs)


def _write_outputs(outputs: list[tuple[str, str, bytes]]) -> None:
    from ._local_output import write_outputs

    write_outputs(outputs)


def _summary(report: dict[str, Any], exit_code: int) -> str:
    coverage = report["coverage"]
    return (
        f"business_verdict={report['business_verdict']} exit={exit_code} "
        f"findings={len(report['findings'])} "
        f"app_logs_covered={str(coverage['app_logs_covered']).lower()} "
        f"provider_records_covered={str(coverage['provider_records_covered']).lower()} "
        f"invoice_supplied={str(coverage['invoice_supplied']).lower()} "
        f"invoice_covered={str(coverage['invoice_covered']).lower()}"
    )


def _run_convert(args: argparse.Namespace) -> int:
    from .export_adapters import convert_to_bytes

    data, metadata, _, _ = convert_to_bytes(args.format, args.input, args.target)
    _check_outputs([("output", args.output)], [args.input])
    _write_outputs([("output", args.output, data)])
    sys.stdout.write(
        f"format={args.format} target={args.target} converted={metadata['converted']} "
        f"skipped={metadata['skipped']} duplicates_ignored={metadata['duplicates_ignored']} "
        f"unattributed_timeouts={metadata['unattributed_timeouts']}\n"
    )
    return 0


def _run_gate(args: argparse.Namespace) -> int:
    from .ci_gate import (
        evaluate_gate,
        gate_json_bytes,
        gate_summary,
        junit_bytes,
        parse_fail_on,
        sarif_bytes,
    )

    fail_on = parse_fail_on(args.fail_on)
    partial = tuple(dict.fromkeys(args.partial))
    if "invoice" in partial and not args.invoice:
        raise AuditError("invoice: --partial invoice requires --invoice")
    from .engine import audit_files

    report, _audit_exit = audit_files(
        app_logs_path=args.app_logs,
        provider_records_path=args.provider_records,
        policy_path=args.policy,
        invoice_path=args.invoice,
        partial=partial,
        origin=args.origin,
    )
    decision = evaluate_gate(report, fail_on=fail_on)
    outputs: list[tuple[str, str, bytes]] = []
    if args.output_json is not None:
        if args.output_json == "":
            raise AuditError("output-json: output path is empty")
        outputs.append(("output-json", args.output_json, gate_json_bytes(report, decision)))
    if args.output_html is not None:
        if args.output_html == "":
            raise AuditError("output-html: output path is empty")
        from .render_html import render_html

        outputs.append(("output-html", args.output_html, render_html(report)))
    if args.output_sarif is not None:
        if args.output_sarif == "":
            raise AuditError("output-sarif: output path is empty")
        outputs.append(("output-sarif", args.output_sarif, sarif_bytes(report, decision)))
    if args.output_junit is not None:
        if args.output_junit == "":
            raise AuditError("output-junit: output path is empty")
        outputs.append(("output-junit", args.output_junit, junit_bytes(report, decision)))
    if outputs:
        input_paths = [args.app_logs, args.provider_records, args.policy]
        if args.invoice:
            input_paths.append(args.invoice)
        _check_outputs([(label, path) for label, path, _ in outputs], input_paths)
        _write_outputs(outputs)
    sys.stdout.write(gate_summary(report, decision) + "\n")
    return decision.exit_code


def _run_playground(args: argparse.Namespace) -> int:
    from .playground import scenario_listing, summary_line

    if args.playground_command == "list":
        for item in scenario_listing():
            sys.stdout.write(
                f"scenario={item['scenario']} origin={item['origin']} "
                f"expected_verdict={item['expected_verdict']} "
                f"expected_exit={item['expected_exit_code']} "
                f"guarantee_tier={item['guarantee_tier']} "
                f"core_streaming_replay_executed=false "
                f"partial={','.join(item['partial'])} "
                f"description={item['description']}\n"
            )
        return 0
    if args.playground_command == "run":
        from .playground import run_playground

        results = run_playground(args.scenario, args.output_dir)
        for item in results:
            sys.stdout.write(summary_line(item) + "\n")
        return 0
    raise AuditError("playground: unsupported playground command")


def _run_doctor(args: argparse.Namespace) -> int:
    from .diagnostics import doctor_json_bytes, doctor_summary_line, run_doctor

    payload = run_doctor(store_backend=args.store_backend)
    data = doctor_json_bytes(payload)
    if args.output_report is not None:
        _check_outputs([("output-report", args.output_report)], [])
        _write_outputs([("output-report", args.output_report, data)])
    if args.json:
        sys.stdout.write(data.decode("utf-8"))
    else:
        sys.stdout.write(doctor_summary_line(payload) + "\n")
    return 0 if payload["ready"] else 4


def main(argv: list[str] | None = None) -> int:
    """Run the CLI; return one of exit codes 0, 2, 3, 4."""
    try:
        parser = _build_parser()
        try:
            args = parser.parse_args(argv)
        except UsageError as exc:
            _err(f"meterproof: error: {exc}")
            return 4
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 4)
            return code
        if args.command == "convert":
            return _run_convert(args)
        if args.command == "gate":
            return _run_gate(args)
        if args.command == "playground":
            return _run_playground(args)
        if args.command == "doctor":
            return _run_doctor(args)
        if args.command != "audit":
            _err("meterproof: error: unsupported command")
            return 4
        partial = tuple(dict.fromkeys(args.partial))
        if "invoice" in partial and not args.invoice:
            raise AuditError("invoice: --partial invoice requires --invoice")
        from .engine import audit_files

        report, exit_code = audit_files(
            app_logs_path=args.app_logs,
            provider_records_path=args.provider_records,
            policy_path=args.policy,
            invoice_path=args.invoice,
            partial=partial,
            origin=args.origin,
        )
        outputs: list[tuple[str, str, bytes]] = []
        if args.output_json is not None:
            if args.output_json == "":
                raise AuditError("output-json: output path is empty")
            from .report import to_json_bytes

            outputs.append(("output-json", args.output_json, to_json_bytes(report)))
        if args.output_html is not None:
            if args.output_html == "":
                raise AuditError("output-html: output path is empty")
            from .render_html import render_html

            outputs.append(("output-html", args.output_html, render_html(report)))
        if outputs:
            input_paths = [args.app_logs, args.provider_records, args.policy]
            if args.invoice:
                input_paths.append(args.invoice)
            _check_outputs([(label, path) for label, path, _ in outputs], input_paths)
            _write_outputs(outputs)
        else:
            sys.stdout.write(_summary(report, exit_code) + "\n")
        return exit_code
    except KeyboardInterrupt:
        _err("meterproof: error: interrupted")
        return 4
    except AuditError as exc:
        _err(f"meterproof: error: {exc}")
        return 4
    except Exception:  # noqa: BLE001 - J3 requires one-line exit 4 on internal errors
        _err("meterproof: internal error")
        return 4
