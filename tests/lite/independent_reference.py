# ruff: noqa: UP017, FURB157
# Author role: independent reviewer (different model)-authored reference implementation, copied for WAVE-11 FIX2 with only allowed changes
# (imports, type annotations, formatting, header). Logic unchanged.
# Date copied: 2026-12-25
# Original SHA-256: 9c56823b6c47665bac8534ebd6e515260a5993a68d229afa57cf215605e00b12

"""Independent reference implementation of the METERPROOF Lite local audit contract (L0.2).

Standard library only. Reads no files, touches no network, and does not import from products/lite.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MONEY_RE = re.compile(r"^(0|[1-9][0-9]{0,11})(\.[0-9]{1,12})?$")
RFC3339_RE = re.compile(
    r"^([0-9]{4})-([0-9]{2})-([0-9]{2})[Tt ]"
    r"([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.([0-9]+))?"
    r"([Zz]|[+-][0-9]{2}:[0-9]{2})$"
)
TOKEN_FIELD_RE = re.compile(r"^[a-z][a-z0-9_]*_tokens$")

ALLOWED_PARTIALS = frozenset({"app-logs", "provider-records", "invoice"})
ALLOWED_APP_OUTCOMES = frozenset(
    {
        "REQUEST_INTENT",
        "APP_OBSERVED_SUCCESS",
        "APP_OBSERVED_FAILURE",
        "UNKNOWN_PROVIDER_OUTCOME",
    }
)
ALLOWED_PROVIDER_OUTCOMES = frozenset(
    {"PROVIDER_CONFIRMED_BILLED", "PROVIDER_CONFIRMED_NOT_BILLED"}
)

SEVERITY_BY_CATEGORY = {
    "invoice_difference": "ERROR",
    "unlinked_timeout": "WARNING",
    "unlinked_attempt": "WARNING",
    "unattributed_provider_spend": "WARNING",
    "conflicting_link": "WARNING",
    "multiple_generations": "WARNING",
    "coverage_gap": "WARNING",
    "outcome_normalized": "INFO",
    "duplicate_ignored": "INFO",
    "unlinked_not_billed": "INFO",
}

EXIT_CODE_BY_VERDICT = {
    "VERIFIED_LOCAL_SCOPE": 0,
    "MISMATCH": 2,
    "INCOMPLETE": 3,
    "UNDETERMINED": 3,
}

KNOWN_PROVIDER_FIELDS = frozenset(
    {
        "schema_version",
        "source_receipt_id",
        "provider_generation_id",
        "provider",
        "model",
        "observed_at",
        "outcome",
        "provider_cost_usd",
        "provider_attempt_id",
        "currency",
    }
)


class _ContractError(Exception):
    """Internal error mapped to exit code 4."""


def _exit4(reason: str) -> dict[str, Any]:
    return {"exit_code": 4, "error": reason}


def _is_absent(value: Any) -> bool:
    return value is None or value == ""


def _req_non_blank_str(row: dict[str, Any], field: str, ctx: str) -> str:
    if field not in row or _is_absent(row[field]):
        raise _ContractError(f"missing_required:{ctx}.{field}")
    value = row[field]
    if not isinstance(value, str) or not value.strip():
        raise _ContractError(f"invalid_string:{ctx}.{field}")
    return value


def _opt_non_blank_str(row: dict[str, Any], field: str, ctx: str) -> str | None:
    if field not in row or _is_absent(row[field]):
        return None
    value = row[field]
    if not isinstance(value, str) or not value.strip():
        raise _ContractError(f"invalid_optional_string:{ctx}.{field}")
    return value


def _parse_money(value: Any, ctx: str) -> Decimal:
    if not isinstance(value, str):
        raise _ContractError(f"invalid_money_type:{ctx}")
    if not MONEY_RE.match(value):
        raise _ContractError(f"invalid_money_format:{ctx}")
    dec = Decimal(value)
    if dec < 0:
        raise _ContractError(f"negative_money:{ctx}")
    return dec


def _parse_rfc3339(value: Any, ctx: str) -> datetime:
    if not isinstance(value, str):
        raise _ContractError(f"invalid_timestamp_type:{ctx}")
    match = RFC3339_RE.match(value)
    if not match:
        raise _ContractError(f"invalid_timestamp_format:{ctx}")
    year, month, day, hour, minute, second, frac, tz_part = match.groups()
    if tz_part == "-00:00":
        # RFC 3339 section 4.3: -00:00 denotes an unknown local offset.
        raise _ContractError(f"ambiguous_offset:{ctx}")
    if tz_part not in ("Z", "z"):
        off_h = int(tz_part[1:3])
        off_m = int(tz_part[4:6])
        if off_h > 23 or off_m > 59:
            raise _ContractError(f"invalid_timestamp_offset:{ctx}")
    norm_tz = "+00:00" if tz_part in ("Z", "z") else tz_part
    frac_norm = ""
    if frac is not None:
        # datetime.fromisoformat supports up to microsecond precision; reject >6? Keep exactness check:
        if len(frac) > 6:
            # Handle sub-microsecond conservatively only if trailing zeros; otherwise fail closed.
            if frac[6:].strip("0"):
                raise _ContractError(f"unsupported_submicrosecond_precision:{ctx}")
            frac = frac[:6]
        frac_norm = f".{frac}"
    iso = f"{year}-{month}-{day}T{hour}:{minute}:{second}{frac_norm}{norm_tz}"
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError as exc:
        raise _ContractError(f"invalid_timestamp_value:{ctx}") from exc
    if dt.tzinfo is None:
        raise _ContractError(f"naive_timestamp:{ctx}")
    return dt.astimezone(timezone.utc)


def _validate_timezone(value: Any, ctx: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _ContractError(f"missing_timezone:{ctx}")
    if value.strip() != value:
        raise _ContractError(f"invalid_timezone:{ctx}")
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, KeyError) as exc:
        raise _ContractError(f"unknown_timezone:{ctx}") from exc
    return value


def _parse_int(value: Any, ctx: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _ContractError(f"invalid_int:{ctx}")
    return value


def _fmt_2(value: Decimal) -> str:
    with localcontext() as ctx:
        ctx.prec = 50
        ctx.rounding = ROUND_HALF_EVEN
        q = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
        if q == 0:
            q = Decimal("0.00")
        return f"{q:.2f}"


def _fmt_12(value: Decimal) -> str:
    with localcontext() as ctx:
        ctx.prec = 50
        ctx.rounding = ROUND_HALF_EVEN
        q = value.quantize(Decimal("0.000000000001"), rounding=ROUND_HALF_EVEN)
        if q == 0:
            q = Decimal("0.000000000000")
        return f"{q:.12f}"


def _finding(category: str, source_ids: Iterable[str]) -> tuple[str, str, tuple[str, ...]]:
    severity = SEVERITY_BY_CATEGORY[category]
    return (category, severity, tuple(sorted(set(source_ids))))


@dataclass
class _AppRow:
    source_receipt_id: str
    source_event_id: str
    logical_request_id: str
    provider_attempt_id: str | None
    occurred_at: datetime
    timezone_name: str
    outcome: str
    provider: str
    model: str
    provider_generation_id: str | None
    http_status: int | None
    latency_ms: int | None
    was_normalized: bool = False

    def content_key(self) -> tuple[Any, ...]:
        # App dedup ignores source_receipt_id.
        return (
            self.source_event_id,
            self.logical_request_id,
            self.provider_attempt_id,
            self.occurred_at,
            self.timezone_name,
            self.outcome,
            self.provider,
            self.model,
            self.provider_generation_id,
            self.http_status,
            self.latency_ms,
        )


@dataclass
class _Attempt:
    provider_attempt_id: str
    logical_request_id: str
    effective_outcome: str
    effective_occurred_at: datetime
    in_period: bool
    event_ids: tuple[str, ...]
    normalized_event_ids: tuple[str, ...]
    hinted_gen_ids: frozenset[str]
    row_count: int


@dataclass
class _ProviderRow:
    source_receipt_id: str
    provider_generation_id: str
    provider: str
    model: str
    observed_at: datetime
    outcome: str
    cost: Decimal | None
    provider_attempt_id: str | None
    currency: str
    usage_tokens: tuple[tuple[str, int | None], ...]

    def content_key(self) -> tuple[Any, ...]:
        # Receipt-level dedup compares full canonical content including usage tokens.
        return (
            self.source_receipt_id,
            self.provider_generation_id,
            self.provider,
            self.model,
            self.observed_at,
            self.outcome,
            self.cost,
            self.provider_attempt_id,
            self.currency,
            self.usage_tokens,
        )

    def gen_consistency_key(self) -> tuple[Any, ...]:
        # Same-generation merge compares outcome, cost, provider, model (not usage tokens).
        return (self.outcome, self.cost, self.provider, self.model)


@dataclass
class _Generation:
    gen_id: str
    outcome: str
    cost: Decimal | None
    observed_at: datetime
    in_period_obs: bool
    winner_receipt_id: str
    merge_conflict: bool
    explicit_attempt_ids: frozenset[str]
    surviving_receipt_ids: tuple[str, ...]
    step2_dup_receipt_ids: tuple[str, ...]
    step5_dup_receipt_ids: tuple[str, ...]
    total_raw_rows: int


@dataclass
class _InvoiceRow:
    invoice_id: str
    invoice_line_id: str
    period_start: datetime
    period_end: datetime
    timezone_name: str
    currency: str
    invoice_amount: Decimal
    line_amount: Decimal | None
    provider_generation_id: str | None
    provider: str | None
    model: str | None

    def content_key(self) -> tuple[Any, ...]:
        return (
            self.invoice_id,
            self.invoice_line_id,
            self.period_start,
            self.period_end,
            self.timezone_name,
            self.currency,
            self.invoice_amount,
            self.line_amount,
            self.provider_generation_id,
            self.provider,
            self.model,
        )


def _validate_policy(policy: Any) -> tuple[str, Decimal, datetime, datetime, str]:
    if not isinstance(policy, dict):
        raise _ContractError("invalid_policy_type")
    sv = _req_non_blank_str(policy, "schema_version", "policy")
    if sv != "policy.v1":
        raise _ContractError("unsupported_schema_version:policy")
    policy_version = _req_non_blank_str(policy, "policy_version", "policy")
    currency = _req_non_blank_str(policy, "currency", "policy")
    if currency != "USD":
        raise _ContractError("unsupported_currency:policy")
    if "unit_price" not in policy or _is_absent(policy["unit_price"]):
        raise _ContractError("missing_required:policy.unit_price")
    unit_price = _parse_money(policy["unit_price"], "policy.unit_price")
    rounding = _req_non_blank_str(policy, "rounding", "policy")
    if rounding != "ROUND_HALF_EVEN":
        raise _ContractError("unsupported_rounding:policy")
    if "period_start" not in policy or _is_absent(policy["period_start"]):
        raise _ContractError("missing_required:policy.period_start")
    if "period_end" not in policy or _is_absent(policy["period_end"]):
        raise _ContractError("missing_required:policy.period_end")
    period_start = _parse_rfc3339(policy["period_start"], "policy.period_start")
    period_end = _parse_rfc3339(policy["period_end"], "policy.period_end")
    if not (period_start < period_end):
        raise _ContractError("invalid_period_order:policy")
    tz = _validate_timezone(policy.get("timezone"), "policy.timezone")

    eff_from_raw = policy.get("effective_from")
    if not _is_absent(eff_from_raw):
        eff_from = _parse_rfc3339(eff_from_raw, "policy.effective_from")
        if eff_from > period_start:
            raise _ContractError("effective_window_does_not_cover_period:policy.effective_from")
    eff_to_raw = policy.get("effective_to")
    if not _is_absent(eff_to_raw):
        eff_to = _parse_rfc3339(eff_to_raw, "policy.effective_to")
        if eff_to < period_end:
            raise _ContractError("effective_window_does_not_cover_period:policy.effective_to")

    return policy_version, unit_price, period_start, period_end, tz


def _validate_partial(partial: Any, invoice_supplied: bool) -> set[str]:
    if partial is None:
        return set()
    if isinstance(partial, (str, bytes)):
        raise _ContractError("invalid_partial_type")
    try:
        items = list(partial)
    except TypeError as exc:
        raise _ContractError("invalid_partial_type") from exc
    result: set[str] = set()
    for item in items:
        if not isinstance(item, str) or item not in ALLOWED_PARTIALS:
            raise _ContractError("unknown_partial_role")
        result.add(item)
    if "invoice" in result and not invoice_supplied:
        raise _ContractError("partial_invoice_without_invoice")
    return result


def _parse_app_rows(app_rows: Any) -> list[_AppRow]:
    if not isinstance(app_rows, list):
        raise _ContractError("invalid_app_rows_type")
    parsed: list[_AppRow] = []
    for idx, row in enumerate(app_rows):
        ctx = f"app[{idx}]"
        if not isinstance(row, dict):
            raise _ContractError(f"invalid_row_type:{ctx}")
        sv = _req_non_blank_str(row, "schema_version", ctx)
        if sv != "app_logs.v1":
            raise _ContractError(f"unsupported_schema_version:{ctx}")
        receipt_id = _req_non_blank_str(row, "source_receipt_id", ctx)
        event_id = _req_non_blank_str(row, "source_event_id", ctx)
        req_id = _req_non_blank_str(row, "logical_request_id", ctx)
        if "occurred_at" not in row or _is_absent(row["occurred_at"]):
            raise _ContractError(f"missing_required:{ctx}.occurred_at")
        occurred_at = _parse_rfc3339(row["occurred_at"], f"{ctx}.occurred_at")
        tz = _validate_timezone(row.get("timezone"), f"{ctx}.timezone")
        outcome = _req_non_blank_str(row, "outcome", ctx)
        if outcome not in ALLOWED_APP_OUTCOMES:
            raise _ContractError(f"unknown_outcome:{ctx}")
        provider = _req_non_blank_str(row, "provider", ctx)
        model = _req_non_blank_str(row, "model", ctx)
        if outcome == "REQUEST_INTENT":
            attempt_id = _opt_non_blank_str(row, "provider_attempt_id", ctx)
        else:
            attempt_id = _req_non_blank_str(row, "provider_attempt_id", ctx)
        gen_id = _opt_non_blank_str(row, "provider_generation_id", ctx)
        http_raw = row.get("http_status")
        if _is_absent(http_raw):
            http_status = None
        else:
            http_status = _parse_int(http_raw, f"{ctx}.http_status")
            if http_status < 100 or http_status > 599:
                raise _ContractError(f"invalid_http_status:{ctx}")
        latency_raw = row.get("latency_ms")
        if _is_absent(latency_raw):
            latency_ms = None
        else:
            latency_ms = _parse_int(latency_raw, f"{ctx}.latency_ms")
            if latency_ms < 0:
                raise _ContractError(f"invalid_latency_ms:{ctx}")
        parsed.append(
            _AppRow(
                source_receipt_id=receipt_id,
                source_event_id=event_id,
                logical_request_id=req_id,
                provider_attempt_id=attempt_id,
                occurred_at=occurred_at,
                timezone_name=tz,
                outcome=outcome,
                provider=provider,
                model=model,
                provider_generation_id=gen_id,
                http_status=http_status,
                latency_ms=latency_ms,
            )
        )
    return parsed


def _parse_provider_rows(provider_rows: Any) -> list[_ProviderRow]:
    if not isinstance(provider_rows, list):
        raise _ContractError("invalid_provider_rows_type")
    parsed: list[_ProviderRow] = []
    for idx, row in enumerate(provider_rows):
        ctx = f"provider[{idx}]"
        if not isinstance(row, dict):
            raise _ContractError(f"invalid_row_type:{ctx}")
        sv = _req_non_blank_str(row, "schema_version", ctx)
        if sv != "provider_records.v1":
            raise _ContractError(f"unsupported_schema_version:{ctx}")
        receipt_id = _req_non_blank_str(row, "source_receipt_id", ctx)
        gen_id = _req_non_blank_str(row, "provider_generation_id", ctx)
        provider = _req_non_blank_str(row, "provider", ctx)
        model = _req_non_blank_str(row, "model", ctx)
        if "observed_at" not in row or _is_absent(row["observed_at"]):
            raise _ContractError(f"missing_required:{ctx}.observed_at")
        observed_at = _parse_rfc3339(row["observed_at"], f"{ctx}.observed_at")
        outcome = _req_non_blank_str(row, "outcome", ctx)
        if outcome not in ALLOWED_PROVIDER_OUTCOMES:
            raise _ContractError(f"unknown_outcome:{ctx}")
        cur_raw = row.get("currency")
        if _is_absent(cur_raw):
            currency = "USD"
        else:
            if not isinstance(cur_raw, str) or cur_raw != "USD":
                raise _ContractError(f"unsupported_currency:{ctx}")
            currency = "USD"
        cost_raw = row.get("provider_cost_usd")
        if outcome == "PROVIDER_CONFIRMED_BILLED":
            if _is_absent(cost_raw):
                raise _ContractError(f"billed_missing_cost:{ctx}")
            cost = _parse_money(cost_raw, f"{ctx}.provider_cost_usd")
        else:
            if not _is_absent(cost_raw):
                raise _ContractError(f"not_billed_carrying_cost:{ctx}")
            cost = None
        attempt_id = _opt_non_blank_str(row, "provider_attempt_id", ctx)
        tokens: list[tuple[str, int | None]] = []
        for k, v in sorted(row.items()):
            if k in KNOWN_PROVIDER_FIELDS:
                continue
            if TOKEN_FIELD_RE.match(k):
                if _is_absent(v):
                    tokens.append((k, None))
                else:
                    tv = _parse_int(v, f"{ctx}.{k}")
                    if tv < 0:
                        raise _ContractError(f"negative_tokens:{ctx}.{k}")
                    tokens.append((k, tv))
        parsed.append(
            _ProviderRow(
                source_receipt_id=receipt_id,
                provider_generation_id=gen_id,
                provider=provider,
                model=model,
                observed_at=observed_at,
                outcome=outcome,
                cost=cost,
                provider_attempt_id=attempt_id,
                currency=currency,
                usage_tokens=tuple(tokens),
            )
        )
    return parsed


def _parse_invoice_rows(invoice_rows: Any) -> list[_InvoiceRow]:
    if not isinstance(invoice_rows, list):
        raise _ContractError("invalid_invoice_rows_type")
    parsed: list[_InvoiceRow] = []
    amount_by_invoice: dict[str, Decimal] = {}
    for idx, row in enumerate(invoice_rows):
        ctx = f"invoice[{idx}]"
        if not isinstance(row, dict):
            raise _ContractError(f"invalid_row_type:{ctx}")
        sv = _req_non_blank_str(row, "schema_version", ctx)
        if sv != "invoice_export.v1":
            raise _ContractError(f"unsupported_schema_version:{ctx}")
        invoice_id = _req_non_blank_str(row, "invoice_id", ctx)
        invoice_line_id = _req_non_blank_str(row, "invoice_line_id", ctx)
        if "period_start" not in row or _is_absent(row["period_start"]):
            raise _ContractError(f"missing_required:{ctx}.period_start")
        if "period_end" not in row or _is_absent(row["period_end"]):
            raise _ContractError(f"missing_required:{ctx}.period_end")
        p_start = _parse_rfc3339(row["period_start"], f"{ctx}.period_start")
        p_end = _parse_rfc3339(row["period_end"], f"{ctx}.period_end")
        if not (p_start < p_end):
            raise _ContractError(f"invalid_period_order:{ctx}")
        tz = _validate_timezone(row.get("timezone"), f"{ctx}.timezone")
        currency = _req_non_blank_str(row, "currency", ctx)
        if currency != "USD":
            raise _ContractError(f"unsupported_currency:{ctx}")
        if "invoice_amount" not in row or _is_absent(row["invoice_amount"]):
            raise _ContractError(f"missing_required:{ctx}.invoice_amount")
        invoice_amount = _parse_money(row["invoice_amount"], f"{ctx}.invoice_amount")
        prev_amt = amount_by_invoice.get(invoice_id)
        if prev_amt is not None and prev_amt != invoice_amount:
            raise _ContractError(f"conflicting_invoice_amount:{invoice_id}")
        amount_by_invoice[invoice_id] = invoice_amount
        line_raw = row.get("line_amount")
        if _is_absent(line_raw):
            line_amount = None
        else:
            line_amount = _parse_money(line_raw, f"{ctx}.line_amount")
        gen_id = _opt_non_blank_str(row, "provider_generation_id", ctx)
        provider = _opt_non_blank_str(row, "provider", ctx)
        model = _opt_non_blank_str(row, "model", ctx)
        parsed.append(
            _InvoiceRow(
                invoice_id=invoice_id,
                invoice_line_id=invoice_line_id,
                period_start=p_start,
                period_end=p_end,
                timezone_name=tz,
                currency=currency,
                invoice_amount=invoice_amount,
                line_amount=line_amount,
                provider_generation_id=gen_id,
                provider=provider,
                model=model,
            )
        )
    return parsed


def reference_audit(
    policy: dict[str, Any],
    app_rows: list[dict[str, Any]],
    provider_rows: list[dict[str, Any]],
    invoice_rows: list[dict[str, Any]] | None,
    partial: Iterable[str] = (),
) -> dict[str, Any]:
    """Execute the fixed 10-step METERPROOF Lite local audit pipeline.

    Returns either {"exit_code": 4, "error": str} or a verdict/totals/coverage/findings dict.
    """
    try:
        # ------------------------------------------------------------------
        # Step 1: Parse and validate each supplied adapter file.
        # ------------------------------------------------------------------
        invoice_supplied = invoice_rows is not None
        partial_set = _validate_partial(partial, invoice_supplied)
        _policy_version, unit_price, period_start, period_end, _policy_tz = _validate_policy(policy)
        parsed_app = _parse_app_rows(app_rows)
        parsed_prov = _parse_provider_rows(provider_rows)
        parsed_inv = _parse_invoice_rows(invoice_rows) if invoice_supplied else []
        row: Any
        kept: Any
        att: Any
        r: Any
        att_id: Any

        # ------------------------------------------------------------------
        # Step 2: Deduplicate rows by source identity keys.
        # ------------------------------------------------------------------
        receipt_to_event: dict[str, str] = {}
        app_by_event: dict[str, _AppRow] = {}
        app_dup_events: list[
            tuple[str | None, str, bool]
        ] = []  # (attempt_id, source_event_id, is_intent)
        for row in parsed_app:
            existing_event = receipt_to_event.get(row.source_receipt_id)
            if existing_event is not None and existing_event != row.source_event_id:
                raise _ContractError(f"app_receipt_two_events:{row.source_receipt_id}")
            receipt_to_event[row.source_receipt_id] = row.source_event_id

            kept = app_by_event.get(row.source_event_id)
            if kept is None:
                app_by_event[row.source_event_id] = row
            else:
                if kept.content_key() != row.content_key():
                    raise _ContractError(f"app_duplicate_content_conflict:{row.source_event_id}")
                if row.source_receipt_id < kept.source_receipt_id:
                    app_by_event[row.source_event_id] = row
                app_dup_events.append(
                    (
                        kept.provider_attempt_id,
                        kept.source_event_id,
                        kept.outcome == "REQUEST_INTENT",
                    )
                )

        dedup_app = list(app_by_event.values())

        prov_by_receipt: dict[str, _ProviderRow] = {}
        prov_step2_dups_by_gen: dict[str, list[str]] = {}
        for row in parsed_prov:
            kept = prov_by_receipt.get(row.source_receipt_id)
            if kept is None:
                prov_by_receipt[row.source_receipt_id] = row
            else:
                if kept.content_key() != row.content_key():
                    raise _ContractError(
                        f"provider_duplicate_content_conflict:{row.source_receipt_id}"
                    )
                prov_step2_dups_by_gen.setdefault(kept.provider_generation_id, []).append(
                    kept.source_receipt_id
                )

        dedup_prov = list(prov_by_receipt.values())

        inv_by_line: dict[tuple[str, str], _InvoiceRow] = {}
        inv_dup_lines: list[tuple[str, str]] = []
        for row in parsed_inv:
            key = (row.invoice_id, row.invoice_line_id)
            kept = inv_by_line.get(key)
            if kept is None:
                inv_by_line[key] = row
            else:
                if kept.content_key() != row.content_key():
                    raise _ContractError(f"invoice_duplicate_content_conflict:{key}")
                inv_dup_lines.append(key)

        dedup_inv = list(inv_by_line.values())

        # ------------------------------------------------------------------
        # Step 3: Normalize statusless APP_OBSERVED_FAILURE without generation.
        # ------------------------------------------------------------------
        for row in dedup_app:
            if (
                row.outcome == "APP_OBSERVED_FAILURE"
                and row.http_status is None
                and row.provider_generation_id is None
            ):
                row.outcome = "UNKNOWN_PROVIDER_OUTCOME"
                row.was_normalized = True

        # ------------------------------------------------------------------
        # Step 4: Coalesce app rows per provider_attempt_id (excluding REQUEST_INTENT).
        # ------------------------------------------------------------------
        intent_rows = [r for r in dedup_app if r.outcome == "REQUEST_INTENT"]
        attempt_rows_by_id: dict[str, list[_AppRow]] = {}
        for row in dedup_app:
            if row.outcome == "REQUEST_INTENT":
                continue
            assert row.provider_attempt_id is not None
            attempt_rows_by_id.setdefault(row.provider_attempt_id, []).append(row)

        attempts: dict[str, _Attempt] = {}
        for att_id, rows in sorted(attempt_rows_by_id.items()):
            req_ids = {r.logical_request_id for r in rows}
            if len(req_ids) > 1:
                raise _ContractError(f"attempt_multiple_logical_requests:{att_id}")
            outcomes = {r.outcome for r in rows}
            if "APP_OBSERVED_SUCCESS" in outcomes and "APP_OBSERVED_FAILURE" in outcomes:
                raise _ContractError(f"attempt_success_and_failure:{att_id}")
            if "APP_OBSERVED_SUCCESS" in outcomes:
                eff_outcome = "APP_OBSERVED_SUCCESS"
            elif "APP_OBSERVED_FAILURE" in outcomes:
                eff_outcome = "APP_OBSERVED_FAILURE"
            else:
                eff_outcome = "UNKNOWN_PROVIDER_OUTCOME"
            eff_time = min(r.occurred_at for r in rows if r.outcome == eff_outcome)
            in_period = period_start <= eff_time < period_end
            event_ids = tuple(sorted(r.source_event_id for r in rows))
            norm_event_ids = tuple(sorted(r.source_event_id for r in rows if r.was_normalized))
            hints = frozenset(
                r.provider_generation_id for r in rows if r.provider_generation_id is not None
            )
            attempts[att_id] = _Attempt(
                provider_attempt_id=att_id,
                logical_request_id=next(iter(req_ids)),
                effective_outcome=eff_outcome,
                effective_occurred_at=eff_time,
                in_period=in_period,
                event_ids=event_ids,
                normalized_event_ids=norm_event_ids,
                hinted_gen_ids=hints,
                row_count=len(rows),
            )

        # ------------------------------------------------------------------
        # Step 5: Merge provider records sharing one provider_generation_id.
        # ------------------------------------------------------------------
        prov_by_gen: dict[str, list[_ProviderRow]] = {}
        for row in dedup_prov:
            prov_by_gen.setdefault(row.provider_generation_id, []).append(row)

        generations: dict[str, _Generation] = {}
        for gen_id, recs in sorted(prov_by_gen.items()):
            first_key = recs[0].gen_consistency_key()
            for r in recs[1:]:
                if r.gen_consistency_key() != first_key:
                    raise _ContractError(f"provider_generation_conflict:{gen_id}")
            earliest_obs = min(r.observed_at for r in recs)
            in_period_obs = period_start <= earliest_obs < period_end
            explicit_ids = frozenset(
                r.provider_attempt_id for r in recs if r.provider_attempt_id is not None
            )
            step2_dups = tuple(sorted(prov_step2_dups_by_gen.get(gen_id, ())))
            if len(explicit_ids) <= 1:
                if len(explicit_ids) == 1:
                    candidates = [r for r in recs if r.provider_attempt_id is not None]
                else:
                    candidates = recs
                winner = min(candidates, key=lambda r: r.source_receipt_id)
                step5_dups = tuple(sorted(r.source_receipt_id for r in recs if r is not winner))
                merge_conflict = False
            else:
                winner = min(recs, key=lambda r: r.source_receipt_id)
                step5_dups = ()
                merge_conflict = True
            generations[gen_id] = _Generation(
                gen_id=gen_id,
                outcome=recs[0].outcome,
                cost=recs[0].cost,
                observed_at=earliest_obs,
                in_period_obs=in_period_obs,
                winner_receipt_id=winner.source_receipt_id,
                merge_conflict=merge_conflict,
                explicit_attempt_ids=explicit_ids,
                surviving_receipt_ids=tuple(sorted(r.source_receipt_id for r in recs)),
                step2_dup_receipt_ids=step2_dups,
                step5_dup_receipt_ids=step5_dups,
                total_raw_rows=len(recs) + len(step2_dups),
            )

        # ------------------------------------------------------------------
        # Step 6: Resolve links against ALL non-REQUEST_INTENT app rows.
        # ------------------------------------------------------------------
        hinting_attempts_by_gen: dict[str, set[str]] = {}
        for att_id, att in attempts.items():
            for h in att.hinted_gen_ids:
                hinting_attempts_by_gen.setdefault(h, set()).add(att_id)

        gen_claims: dict[str, set[str]] = {}
        gen_multi_claim: dict[str, bool] = {}
        explicit_gens_by_attempt: dict[str, set[str]] = {att_id: set() for att_id in attempts}
        for gen_id, gen in generations.items():
            hinting = hinting_attempts_by_gen.get(gen_id, set())
            claims = set(gen.explicit_attempt_ids) | hinting
            gen_claims[gen_id] = claims
            is_multi = len(claims) > 1 or gen.merge_conflict
            gen_multi_claim[gen_id] = is_multi
            if not is_multi and len(gen.explicit_attempt_ids) == 1:
                exp_att_id = next(iter(gen.explicit_attempt_ids))
                if exp_att_id in explicit_gens_by_attempt:
                    explicit_gens_by_attempt[exp_att_id].add(gen_id)

        contradicted_attempts: set[str] = set()
        for att_id, att in attempts.items():
            exp_gens = explicit_gens_by_attempt[att_id]
            if exp_gens and any(h not in exp_gens for h in att.hinted_gen_ids):
                contradicted_attempts.add(att_id)

        # Classify every generation:
        #   ("linked", att_id)
        #   ("conflict", frozenset_of_claiming_attempt_ids)
        #   ("unlinked", None)
        gen_resolution: dict[str, tuple[str, Any]] = {}
        linked_gens_by_attempt: dict[str, list[str]] = {att_id: [] for att_id in attempts}

        for gen_id, gen in generations.items():
            claims = gen_claims[gen_id]
            if gen_multi_claim[gen_id]:
                gen_resolution[gen_id] = ("conflict", frozenset(claims))
            elif len(gen.explicit_attempt_ids) == 1:
                exp_att_id = next(iter(gen.explicit_attempt_ids))
                if exp_att_id not in attempts:
                    # Explicit attempt absent from whole log, no hinting attempt (else multi-claim).
                    gen_resolution[gen_id] = ("unlinked", None)
                elif exp_att_id in contradicted_attempts:
                    gen_resolution[gen_id] = ("conflict", frozenset({exp_att_id}))
                else:
                    gen_resolution[gen_id] = ("linked", exp_att_id)
                    linked_gens_by_attempt[exp_att_id].append(gen_id)
            else:
                # No explicit attempt ID: use generation hint.
                hinting = hinting_attempts_by_gen.get(gen_id, set())
                if not hinting:
                    gen_resolution[gen_id] = ("unlinked", None)
                else:
                    # len(hinting) == 1 (len > 1 handled by multi_claim).
                    h_att_id = next(iter(hinting))
                    if h_att_id in contradicted_attempts:
                        gen_resolution[gen_id] = ("conflict", frozenset({h_att_id}))
                    else:
                        gen_resolution[gen_id] = ("linked", h_att_id)
                        linked_gens_by_attempt[h_att_id].append(gen_id)

        # ------------------------------------------------------------------
        # Step 7: Filter attempts, provider generations and invoices by period.
        # ------------------------------------------------------------------
        exclusions: list[str] = []

        in_period_attempts: list[_Attempt] = []
        out_period_attempt_ids: set[str] = set()
        app_rows_accepted = 0
        app_rows_excluded = len(app_dup_events) + len(intent_rows)
        if intent_rows:
            exclusions.append(
                f"Excluded {len(intent_rows)} REQUEST_INTENT row(s) from attempt population."
            )
        if app_dup_events:
            exclusions.append(f"Ignored {len(app_dup_events)} duplicate app_logs row(s).")

        for att_id, att in sorted(attempts.items()):
            if att.in_period:
                in_period_attempts.append(att)
                app_rows_accepted += att.row_count
            else:
                out_period_attempt_ids.add(att_id)
                app_rows_excluded += att.row_count
                exclusions.append(
                    f"Out-of-period attempt {att_id} was excluded from the audit period."
                )

        in_pop_gens: list[_Generation] = []
        prov_rows_accepted = 0
        prov_rows_excluded = 0
        for gen_id, gen in sorted(generations.items()):
            kind, target = gen_resolution[gen_id]
            if kind == "linked":
                in_pop = attempts[target].in_period
            elif kind == "conflict":
                claiming_in_log = [attempts[a] for a in target if a in attempts]
                if claiming_in_log:
                    in_pop = any(a.in_period for a in claiming_in_log)
                else:
                    in_pop = gen.in_period_obs
            else:
                in_pop = gen.in_period_obs

            if in_pop:
                in_pop_gens.append(gen)
                prov_rows_accepted += 1
                prov_rows_excluded += (
                    len(gen.step2_dup_receipt_ids)
                    + len(gen.step5_dup_receipt_ids)
                    + (len(gen.surviving_receipt_ids) - 1 if gen.merge_conflict else 0)
                )
                for dup_r in gen.step2_dup_receipt_ids:
                    exclusions.append(
                        f"Provider duplicate receipt {dup_r} for generation {gen_id} was ignored."
                    )
                for dup_r in gen.step5_dup_receipt_ids:
                    exclusions.append(
                        f"Provider record {dup_r} duplicates generation {gen_id} and was ignored."
                    )
            else:
                prov_rows_excluded += gen.total_raw_rows
                exclusions.append(
                    f"Provider generation {gen_id} was excluded from the audit period."
                )

        inv_rows_accepted = 0
        inv_rows_excluded = 0
        outside_inv_ids: set[str] = set()
        remaining_inv_rows: list[_InvoiceRow] = []
        for row in dedup_inv:
            if row.period_end <= period_start or row.period_start >= period_end:
                outside_inv_ids.add(row.invoice_id)
                inv_rows_excluded += 1
            else:
                remaining_inv_rows.append(row)
                inv_rows_accepted += 1

        for inv_id in sorted(outside_inv_ids):
            exclusions.append(f"Out-of-period invoice {inv_id} was excluded from the audit period.")

        remaining_inv_ids = {r.invoice_id for r in remaining_inv_rows}
        inv_in_pop_dups: list[tuple[str, str]] = []
        for inv_id, line_id in inv_dup_lines:
            inv_rows_excluded += 1
            if inv_id in remaining_inv_ids:
                inv_in_pop_dups.append((inv_id, line_id))
                exclusions.append(f"Invoice duplicate line {inv_id}/{line_id} was ignored.")

        # ------------------------------------------------------------------
        # Step 8: Decide coverage flags, exclusions and unlinked_timeouts_count.
        # ------------------------------------------------------------------
        app_logs_covered = (len(in_period_attempts) > 0) and ("app-logs" not in partial_set)
        if len(in_period_attempts) == 0:
            exclusions.append("No usable in-period app_logs rows; app coverage is not established.")
        elif "app-logs" in partial_set:
            exclusions.append("app_logs export declared partial; coverage is not established.")

        provider_records_covered = (len(in_pop_gens) > 0) and (
            "provider-records" not in partial_set
        )
        if len(in_pop_gens) == 0:
            exclusions.append(
                "No usable in-population provider_records rows; provider coverage is not established."
            )
        elif "provider-records" in partial_set:
            exclusions.append(
                "provider_records export declared partial; coverage is not established."
            )

        if not invoice_supplied:
            invoice_covered = False
            exclusions.append(
                "No invoice was supplied; verified for app-log, provider and policy checks only."
            )
        else:
            inv_issue: str | None = None
            if "invoice" in partial_set:
                inv_issue = "Invoice export is partial; invoice coverage is not established."
            elif not remaining_inv_rows:
                inv_issue = "No invoice matches the declared audit period."
            else:
                overlapping_non_matching = [
                    r.invoice_id
                    for r in remaining_inv_rows
                    if not (r.period_start == period_start and r.period_end == period_end)
                ]
                if overlapping_non_matching:
                    inv_issue = "Invoice overlaps the declared period without matching it."
                else:
                    lines_by_inv: dict[str, list[_InvoiceRow]] = {}
                    for r in remaining_inv_rows:
                        lines_by_inv.setdefault(r.invoice_id, []).append(r)
                    for inv_id, lines in sorted(lines_by_inv.items()):
                        has_line_amt = [r.line_amount is not None for r in lines]
                        if any(has_line_amt):
                            if not all(has_line_amt):
                                inv_issue = f"Invoice {inv_id} has incomplete line_amount values."
                                break
                            with localcontext() as ctx:
                                ctx.prec = 50
                                line_sum = sum(
                                    (r.line_amount for r in lines if r.line_amount is not None),
                                    Decimal("0"),
                                )
                            if line_sum != lines[0].invoice_amount:
                                inv_issue = f"Invoice {inv_id} line_amount sum does not equal invoice_amount."
                                break
            if inv_issue is not None:
                invoice_covered = False
                exclusions.append(inv_issue)
            else:
                invoice_covered = True

        unlinked_timeout_attempts: list[_Attempt] = []
        unlinked_non_timeout_attempts: list[_Attempt] = []
        for att in in_period_attempts:
            if not linked_gens_by_attempt[att.provider_attempt_id]:
                if att.effective_outcome == "UNKNOWN_PROVIDER_OUTCOME":
                    unlinked_timeout_attempts.append(att)
                else:
                    unlinked_non_timeout_attempts.append(att)
        unlinked_timeouts_count = len(unlinked_timeout_attempts)

        # ------------------------------------------------------------------
        # Step 9: Compute totals.
        # ------------------------------------------------------------------
        with localcontext() as ctx:
            ctx.prec = 50
            ctx.rounding = ROUND_HALF_EVEN

            if len(in_period_attempts) == 0:
                billable_units: int | None = None
                customer_charge: Decimal | None = None
                customer_charge_str: str | None = None
            else:
                billable_reqs = {
                    att.logical_request_id
                    for att in in_period_attempts
                    if att.effective_outcome == "APP_OBSERVED_SUCCESS"
                }
                billable_units = len(billable_reqs)
                customer_charge = (Decimal(billable_units) * unit_price).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_EVEN
                )
                if customer_charge == 0:
                    customer_charge = Decimal("0.00")
                customer_charge_str = _fmt_2(customer_charge)

            if len(in_pop_gens) == 0:
                known_provider_spend_str: str | None = None
                unattributed_provider_spend_str: str | None = None
            else:
                known_spend = Decimal("0")
                unattributed_spend = Decimal("0")
                for gen in in_pop_gens:
                    if gen.outcome == "PROVIDER_CONFIRMED_BILLED":
                        assert gen.cost is not None
                        known_spend += gen.cost
                        kind, _target = gen_resolution[gen.gen_id]
                        if kind != "linked":
                            unattributed_spend += gen.cost
                known_provider_spend_str = _fmt_12(known_spend)
                unattributed_provider_spend_str = _fmt_12(unattributed_spend)

            if not invoice_covered:
                invoice_amount_dec: Decimal | None = None
                invoice_amount_str: str | None = None
                matching_inv_ids: list[str] = []
            else:
                inv_amounts: dict[str, Decimal] = {}
                for r in remaining_inv_rows:
                    inv_amounts[r.invoice_id] = r.invoice_amount
                matching_inv_ids = sorted(inv_amounts.keys())
                invoice_amount_dec = sum(inv_amounts.values(), Decimal("0"))
                invoice_amount_str = _fmt_12(invoice_amount_dec)

        # ------------------------------------------------------------------
        # Step 10: Emit findings and choose verdict & exit code.
        # ------------------------------------------------------------------
        findings: list[tuple[str, str, tuple[str, ...]]] = []

        # Coverage gaps.
        if not app_logs_covered:
            findings.append(_finding("coverage_gap", ("app_logs",)))
        if not provider_records_covered:
            findings.append(_finding("coverage_gap", ("provider_records",)))
        if invoice_supplied and not invoice_covered:
            findings.append(_finding("coverage_gap", ("invoice",)))

        # App duplicate_ignored (only when effective attempt is in-period; never REQUEST_INTENT).
        for att_id, evt_id, is_intent in app_dup_events:
            if is_intent or att_id is None:
                continue
            att = attempts.get(att_id)
            if att is not None and att.in_period:
                findings.append(_finding("duplicate_ignored", (att_id, evt_id)))

        # App outcome_normalized (one per in-period attempt; fixture G6 cites normalized event IDs).
        for att in in_period_attempts:
            if att.normalized_event_ids:
                findings.append(
                    _finding(
                        "outcome_normalized",
                        (att.provider_attempt_id, *att.normalized_event_ids),
                    )
                )

        # Unlinked attempts & timeouts.
        for att in unlinked_timeout_attempts:
            findings.append(_finding("unlinked_timeout", (att.provider_attempt_id, *att.event_ids)))
        for att in unlinked_non_timeout_attempts:
            findings.append(_finding("unlinked_attempt", (att.provider_attempt_id, *att.event_ids)))

        # Provider findings (only for in-population generations).
        for gen in in_pop_gens:
            for dup_r in gen.step2_dup_receipt_ids:
                findings.append(_finding("duplicate_ignored", (gen.gen_id, dup_r)))
            for dup_r in gen.step5_dup_receipt_ids:
                findings.append(_finding("duplicate_ignored", (gen.gen_id, dup_r)))

            kind, _target = gen_resolution[gen.gen_id]
            if kind == "conflict":
                conflict_sources = (gen.gen_id, *gen.surviving_receipt_ids)
                findings.append(_finding("conflicting_link", conflict_sources))
                if gen.outcome == "PROVIDER_CONFIRMED_BILLED":
                    findings.append(_finding("unattributed_provider_spend", conflict_sources))
            elif kind == "unlinked":
                if gen.outcome == "PROVIDER_CONFIRMED_BILLED":
                    findings.append(
                        _finding(
                            "unattributed_provider_spend",
                            (gen.gen_id, gen.winner_receipt_id),
                        )
                    )
                else:
                    findings.append(
                        _finding(
                            "unlinked_not_billed",
                            (gen.gen_id, gen.winner_receipt_id),
                        )
                    )

        # Multiple generations linked to one in-period attempt.
        for att in in_period_attempts:
            gen_ids = linked_gens_by_attempt[att.provider_attempt_id]
            if len(gen_ids) >= 2:
                src: list[str] = []
                for gid in gen_ids:
                    g = generations[gid]
                    src.append(gid)
                    src.append(g.winner_receipt_id)
                findings.append(_finding("multiple_generations", src))

        # Invoice duplicate_ignored (only for invoices not excluded by period filtering).
        for inv_id, line_id in inv_in_pop_dups:
            findings.append(_finding("duplicate_ignored", (inv_id, line_id)))

        # Invoice difference (only when both app_logs_covered and invoice_covered are true).
        if app_logs_covered and invoice_covered:
            assert customer_charge is not None and invoice_amount_dec is not None
            if invoice_amount_dec != customer_charge:
                findings.append(_finding("invoice_difference", matching_inv_ids))

        findings.sort()

        # Verdict precedence: INCOMPLETE > UNDETERMINED > MISMATCH > VERIFIED_LOCAL_SCOPE.
        if (
            not app_logs_covered
            or not provider_records_covered
            or (invoice_supplied and not invoice_covered)
        ):
            business_verdict = "INCOMPLETE"
        elif any(sev == "WARNING" for _cat, sev, _src in findings):
            business_verdict = "UNDETERMINED"
        elif any(cat == "invoice_difference" for cat, _sev, _src in findings):
            business_verdict = "MISMATCH"
        else:
            business_verdict = "VERIFIED_LOCAL_SCOPE"

        exit_code = EXIT_CODE_BY_VERDICT[business_verdict]

        inputs_summary: dict[str, dict[str, int]] = {
            "app_logs": {
                "rows_accepted": app_rows_accepted,
                "rows_excluded": app_rows_excluded,
            },
            "provider_records": {
                "rows_accepted": prov_rows_accepted,
                "rows_excluded": prov_rows_excluded,
            },
            "policy": {"rows_accepted": 1, "rows_excluded": 0},
        }
        if invoice_supplied:
            inputs_summary["invoice"] = {
                "rows_accepted": inv_rows_accepted,
                "rows_excluded": inv_rows_excluded,
            }

        return {
            "exit_code": exit_code,
            "business_verdict": business_verdict,
            "coverage": {
                "app_logs_covered": app_logs_covered,
                "provider_records_covered": provider_records_covered,
                "invoice_supplied": invoice_supplied,
                "invoice_covered": invoice_covered,
                "unlinked_timeouts_count": unlinked_timeouts_count,
                "exclusions": exclusions,
            },
            "unlinked_timeouts_count": unlinked_timeouts_count,
            "totals": {
                "currency": "USD",
                "billable_units": billable_units,
                "customer_charge": customer_charge_str,
                "known_provider_spend": known_provider_spend_str,
                "unattributed_provider_spend": unattributed_provider_spend_str,
                "invoice_amount": invoice_amount_str,
            },
            "inputs": inputs_summary,
            "findings": findings,
        }
    except _ContractError as exc:
        return _exit4(str(exc))
