"""METERPROOF Lite local-first package scaffold (L0.4, extended L2.2 SDK)."""

from __future__ import annotations

LITE_PACKAGE_VERSION = "0.1.0"
LITE_REPORT_SCHEMA_ID = "meterproof.lite_audit_report.v1"
GUARANTEE_TIER = "LITE_LOCAL_EXPORT_ONLY"

from .adapters import AuditError
from .diagnostics import DIAGNOSTICS_SCHEMA_VERSION, run_doctor
from .sdk import (
    SDK_API_VERSION,
    AuditRequest,
    AuditResult,
    ConvertResult,
    audit_local,
    convert_export,
)

__all__ = [
    "DIAGNOSTICS_SCHEMA_VERSION",
    "GUARANTEE_TIER",
    "LITE_PACKAGE_VERSION",
    "LITE_REPORT_SCHEMA_ID",
    "SDK_API_VERSION",
    "AuditError",
    "AuditRequest",
    "AuditResult",
    "ConvertResult",
    "audit_local",
    "convert_export",
    "run_doctor",
]
