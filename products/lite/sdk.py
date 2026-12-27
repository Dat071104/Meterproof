"""Minimal typed local-only Python SDK for METERPROOF Lite (L2.2)."""

from __future__ import annotations

import copy
import os
from dataclasses import dataclass, field
from typing import Any

from . import _adapter_io, export_adapters
from ._local_output import check_outputs, write_outputs
from .adapters import AuditError
from .render_html import render_html
from .report import ReportValidationError, to_json_bytes, validate_report

SDK_API_VERSION = "0.1.0"
ORIGINS = ("USER_LOCAL_EXPORT", "SANDBOX", "SYNTHETIC")
PARTIAL_CHOICES = ("app-logs", "provider-records", "invoice")
STORE_BACKENDS = ("auto", "duckdb", "sqlite")


def _coerce_path(value: Any, role: str) -> str:
    if isinstance(value, str):
        path = value
    elif isinstance(value, os.PathLike):
        raw = os.fspath(value)
        if not isinstance(raw, str):
            raise AuditError(f"{role}: invalid path type")
        path = raw
    else:
        raise AuditError(f"{role}: invalid path type")
    _adapter_io._validate_local_path(path, role)
    return path


@dataclass(frozen=True)
class AuditRequest:
    """Validated immutable local audit request."""

    app_logs: str
    provider_records: str
    policy: str
    invoice: str | None = None
    partial: tuple[str, ...] = ()
    origin: str = "USER_LOCAL_EXPORT"
    store_backend: str = "auto"

    def __post_init__(self) -> None:
        app_logs = _coerce_path(self.app_logs, "app_logs")
        provider_records = _coerce_path(self.provider_records, "provider_records")
        policy = _coerce_path(self.policy, "policy")
        invoice = _coerce_path(self.invoice, "invoice") if self.invoice is not None else None
        partial_value = self.partial
        if isinstance(partial_value, (str, bytes)) or not isinstance(partial_value, (tuple, list)):
            raise AuditError("partial: invalid partial declaration")
        normalized_partial: list[str] = []
        for item in partial_value:
            if not isinstance(item, str):
                raise AuditError("partial: invalid partial declaration")
            if item not in PARTIAL_CHOICES:
                raise AuditError("partial: unsupported partial source")
            if item not in normalized_partial:
                normalized_partial.append(item)
        if "invoice" in normalized_partial and invoice is None:
            raise AuditError("invoice: --partial invoice requires --invoice")
        if not isinstance(self.origin, str):
            raise AuditError("origin: invalid origin type")
        if self.origin not in ORIGINS:
            raise AuditError("origin: unsupported origin")
        if not isinstance(self.store_backend, str):
            raise AuditError("store-backend: invalid store backend type")
        if self.store_backend not in STORE_BACKENDS:
            raise AuditError("store-backend: unsupported store backend")
        object.__setattr__(self, "app_logs", app_logs)
        object.__setattr__(self, "provider_records", provider_records)
        object.__setattr__(self, "policy", policy)
        object.__setattr__(self, "invoice", invoice)
        object.__setattr__(self, "partial", tuple(normalized_partial))

    def run(self) -> AuditResult:
        from .engine import audit_files

        try:
            report, exit_code = audit_files(
                app_logs_path=self.app_logs,
                provider_records_path=self.provider_records,
                policy_path=self.policy,
                invoice_path=self.invoice,
                partial=self.partial,
                origin=self.origin,
                store_backend=self.store_backend,
            )
        except ModuleNotFoundError as exc:
            if self.store_backend == "duckdb":
                raise AuditError("store-backend: duckdb is not available") from exc
            raise
        input_paths = [self.app_logs, self.provider_records, self.policy]
        if self.invoice is not None:
            input_paths.append(self.invoice)
        return AuditResult(
            _report=report,
            exit_code=exit_code,
            _input_paths=tuple(input_paths),
        )


@dataclass(frozen=True)
class AuditResult:
    """Immutable audit result with safe copies and deterministic JSON/HTML artifacts."""

    _report: dict[str, Any] = field(repr=False)
    exit_code: int = 0
    _input_paths: tuple[str, ...] = field(default=(), repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self._report, dict):
            raise AuditError("result: invalid report type")
        copied = copy.deepcopy(self._report)
        try:
            validate_report(copied)
        except ReportValidationError as exc:
            raise AuditError("result: invalid audit report") from exc
        object.__setattr__(self, "_report", copied)
        object.__setattr__(self, "_input_paths", tuple(self._input_paths))

    @property
    def report(self) -> dict[str, Any]:
        return copy.deepcopy(self._report)

    @property
    def business_verdict(self) -> str:
        return str(self._report["business_verdict"])

    @property
    def guarantee_tier(self) -> str:
        return str(self._report["guarantee_tier"])

    @property
    def core_streaming_replay_executed(self) -> bool:
        return bool(self._report["core_streaming_replay_executed"])

    @property
    def coverage(self) -> dict[str, Any]:
        return copy.deepcopy(self._report["coverage"])

    @property
    def totals(self) -> dict[str, Any]:
        return copy.deepcopy(self._report["totals"])

    @property
    def findings(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self._report["findings"])

    def to_json_bytes(self) -> bytes:
        return to_json_bytes(self._report)

    def to_html(self) -> str:
        return render_html(self._report).decode("utf-8")

    def write_outputs(
        self,
        json_path: str | os.PathLike[str] | None = None,
        html_path: str | os.PathLike[str] | None = None,
    ) -> None:
        if json_path is None and html_path is None:
            raise AuditError("output: at least one output path is required")
        outputs: list[tuple[str, str, bytes]] = []
        if json_path is not None:
            resolved_json = _coerce_path(json_path, "output-json")
            outputs.append(("output-json", resolved_json, self.to_json_bytes()))
        if html_path is not None:
            resolved_html = _coerce_path(html_path, "output-html")
            outputs.append(("output-html", resolved_html, self.to_html().encode("utf-8")))
        check_outputs(
            [(label, path) for label, path, _ in outputs],
            list(self._input_paths),
        )
        write_outputs(outputs)


@dataclass(frozen=True)
class ConvertResult:
    """Immutable local export conversion result."""

    format_name: str
    target: str
    converted: int
    skipped: int
    unattributed_timeouts: int
    _metadata: dict[str, int] = field(repr=False)
    _records: list[dict[str, Any]] = field(repr=False)
    _output_bytes: bytes = field(repr=False)
    duplicates_ignored: int = 0
    _input_path: str = field(default="", repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_metadata", dict(self._metadata))
        object.__setattr__(self, "_records", copy.deepcopy(self._records))
        object.__setattr__(self, "_output_bytes", bytes(self._output_bytes))
        object.__setattr__(self, "duplicates_ignored", int(self.duplicates_ignored))
        if not isinstance(self._input_path, str):
            object.__setattr__(self, "_input_path", "")

    @property
    def metadata(self) -> dict[str, int]:
        return dict(self._metadata)

    @property
    def records(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self._records)

    @property
    def output_bytes(self) -> bytes:
        return self._output_bytes

    def to_bytes(self) -> bytes:
        return self._output_bytes

    def write_output(self, output_path: str | os.PathLike[str]) -> None:
        resolved = _coerce_path(output_path, "output")
        inputs = [self._input_path] if self._input_path else []
        check_outputs([("output", resolved)], inputs)
        write_outputs([("output", resolved, self._output_bytes)])


def audit_local(
    app_logs: str | os.PathLike[str],
    provider_records: str | os.PathLike[str],
    policy: str | os.PathLike[str],
    *,
    invoice: str | os.PathLike[str] | None = None,
    partial: tuple[str, ...] = (),
    origin: str = "USER_LOCAL_EXPORT",
    store_backend: str = "auto",
) -> AuditResult:
    """Run a local-only Lite audit and return an immutable typed result."""
    request = AuditRequest(
        app_logs=app_logs,  # type: ignore[arg-type]
        provider_records=provider_records,  # type: ignore[arg-type]
        policy=policy,  # type: ignore[arg-type]
        invoice=invoice,  # type: ignore[arg-type]
        partial=partial,
        origin=origin,
        store_backend=store_backend,
    )
    return request.run()


def convert_export(
    format_name: str,
    input_path: str | os.PathLike[str],
    *,
    target: str,
) -> ConvertResult:
    """Convert one verified local export into Lite input bytes without network access."""
    resolved_input = _coerce_path(input_path, "input")
    records, metadata, canonical_format, canonical_target = export_adapters.convert_export_data(
        format_name, resolved_input, target
    )
    output_bytes = export_adapters.records_to_bytes(canonical_target, records)
    return ConvertResult(
        format_name=canonical_format,
        target=canonical_target,
        converted=metadata["converted"],
        skipped=metadata["skipped"],
        unattributed_timeouts=metadata["unattributed_timeouts"],
        duplicates_ignored=metadata["duplicates_ignored"],
        _metadata=metadata,
        _records=records,
        _output_bytes=output_bytes,
        _input_path=resolved_input,
    )
