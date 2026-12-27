# ruff: noqa: UP017, FURB157
# Author role: independent reviewer (different model)-authored random input generator, copied for WAVE-11 FIX2 with only allowed changes
# (imports, type annotations, formatting, header). Logic unchanged.
# Date copied: 2026-12-25
# Original SHA-256: ff639831851eacbb68b26796d3ed62c6d6e0ce9af4de30a8778f51695edfbcba

"""Seeded random input generator for METERPROOF Lite local audit contract testing.

Builds every case row by row from small ID pools so collisions, duplicates, merges,
conflicts, period-edge instants, invoice mismatches, partial flags, empty files, and
exit-4 contract errors all emerge organically with no fixed scenario templates.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

TIMEZONES = ("UTC", "America/New_York", "Asia/Ho_Chi_Minh", "Europe/London")
OFFSETS = (
    ("Z", timezone.utc),
    ("+00:00", timezone.utc),
    ("+07:00", timezone(timedelta(hours=7))),
    ("-05:00", timezone(timedelta(hours=-5))),
    ("+01:00", timezone(timedelta(hours=1))),
)
UNIT_PRICES = ("0.00", "0.005", "0.015", "0.025", "0.05", "0.125", "0.033333333333")
PROVIDER_COSTS = (
    "0",
    "0.00",
    "0.003",
    "0.008",
    "0.009",
    "0.010",
    "0.012",
    "0.015",
    "0.020",
    "0.000000000001",
)
PROVIDERS = ("prov-a", "prov-b")
MODELS = ("mod-x", "mod-y")
HTTP_STATUSES = (200, 201, 400, 429, 500, 502)


def _format_ts(dt_utc: datetime, rng: random.Random) -> str:
    label, tz = rng.choice(OFFSETS)
    local = dt_utc.astimezone(tz)
    base = local.strftime("%Y-%m-%dT%H:%M:%S")
    if label == "Z":
        return f"{base}Z"
    return f"{base}{label}"


def _sample_row_count(rng: random.Random) -> int:
    # Small cases (0..8 rows), skewed slightly toward 1..3 so clean VERIFIED/MISMATCH
    # and rich collision cases (4..8) are both common.
    r = rng.random()
    if r < 0.06:
        return 0
    if r < 0.62:
        return rng.randint(1, 3)
    return rng.randint(4, 8)


def _sample_ts_near_period(start: datetime, end: datetime, rng: random.Random) -> datetime:
    r = rng.random()
    if r < 0.07:
        return start - timedelta(seconds=rng.choice((1, 60, 3600)))
    if r < 0.14:
        return start
    if r < 0.21:
        return start + timedelta(seconds=rng.choice((1, 60)))
    if r < 0.28:
        return end - timedelta(seconds=rng.choice((1, 60)))
    if r < 0.35:
        return end
    if r < 0.42:
        return end + timedelta(seconds=rng.choice((1, 60, 3600)))
    span = int((end - start).total_seconds())
    return start + timedelta(seconds=rng.randint(0, max(1, span - 1)))


def _bad_money(rng: random.Random) -> Any:
    return rng.choice(
        ("-0.01", "01.00", "1e-2", 0.05, "1.", ".5", "1234567890123", "0.0000000000001")
    )


def _bad_timestamp(dt_utc: datetime, rng: random.Random) -> str:
    return rng.choice(
        (
            dt_utc.strftime("%Y-%m-%dT%H:%M:%S"),  # naive
            dt_utc.strftime("%Y-%m-%dT%H:%M:%S-00:00"),  # unknown local offset
            dt_utc.strftime("%Y-%m-%d"),  # date only
            "2026-02-30T00:00:00Z",  # impossible calendar date
            "2026-12-01T00:00:00+25:00",  # invalid offset
        )
    )


def _round_2_str(value: Decimal) -> str:
    q = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
    if q == 0:
        q = Decimal("0.00")
    return f"{q:.2f}"


def _build_policy(rng: random.Random) -> tuple[dict[str, Any], datetime, datetime, str, Decimal]:
    base_day = rng.choice((1, 2, 15))
    start_hour = rng.choice((0, 5, 17))
    p_start = datetime(2026, 12, base_day, start_hour, 0, 0, tzinfo=timezone.utc)
    dur_hours = rng.choice((1, 6, 24))
    p_end = p_start + timedelta(hours=dur_hours)
    tz = rng.choice(TIMEZONES)
    unit_price_str = rng.choice(UNIT_PRICES)
    unit_price = Decimal(unit_price_str)

    policy: dict[str, Any] = {
        "schema_version": "policy.v1",
        "policy_version": rng.choice(("v1", "v2")),
        "currency": "USD",
        "unit_price": unit_price_str,
        "rounding": "ROUND_HALF_EVEN",
        "period_start": _format_ts(p_start, rng),
        "period_end": _format_ts(p_end, rng),
        "timezone": tz,
    }
    if rng.random() < 0.25:
        policy["effective_from"] = _format_ts(p_start - timedelta(hours=rng.choice((0, 24))), rng)
    if rng.random() < 0.25:
        policy["effective_to"] = _format_ts(p_end + timedelta(hours=rng.choice((0, 24))), rng)
    if rng.random() < 0.2:
        policy["billing_period_id"] = rng.choice(("bp-1", "bp-2"))

    # Small independent probability of a policy-level exit-4 defect.
    if rng.random() < 0.010:
        defect = rng.choice(
            (
                "version",
                "currency",
                "rounding",
                "money",
                "period_order",
                "tz",
                "eff_from",
                "eff_to",
                "naive_ts",
            )
        )
        if defect == "version":
            policy["schema_version"] = "policy.v2"
        elif defect == "currency":
            policy["currency"] = "EUR"
        elif defect == "rounding":
            policy["rounding"] = "ROUND_HALF_UP"
        elif defect == "money":
            policy["unit_price"] = _bad_money(rng)
        elif defect == "period_order":
            policy["period_end"] = _format_ts(p_start, rng)
        elif defect == "tz":
            policy["timezone"] = "Mars/Olympus_Mons"
        elif defect == "eff_from":
            policy["effective_from"] = _format_ts(p_start + timedelta(seconds=1), rng)
        elif defect == "eff_to":
            policy["effective_to"] = _format_ts(p_end - timedelta(seconds=1), rng)
        elif defect == "naive_ts":
            policy["period_start"] = _bad_timestamp(p_start, rng)

    return policy, p_start, p_end, tz, unit_price


def _build_app_rows(
    rng: random.Random,
    p_start: datetime,
    p_end: datetime,
    req_pool: list[str],
    att_pool: list[str],
    gen_pool: list[str],
    evt_pool: list[str],
    app_rcpt_pool: list[str],
) -> list[dict[str, Any]]:
    n_rows = _sample_row_count(rng)
    rows: list[dict[str, Any]] = []
    seen_by_evt: dict[str, dict[str, Any]] = {}
    req_by_att: dict[str, str] = {}
    known_outcome_by_att: dict[str, str] = {}
    rcpt_counter = 0

    for _ in range(n_rows):
        evt_id = rng.choice(evt_pool)
        if evt_id in seen_by_evt and rng.random() < 0.96:
            # Redelivery of an existing event (same content, usually new source_receipt_id).
            dup = dict(seen_by_evt[evt_id])
            if rng.random() < 0.85:
                rcpt_counter += 1
                dup["source_receipt_id"] = f"ar-{rcpt_counter}"
            rows.append(dup)
            continue

        outcome = rng.choices(
            (
                "APP_OBSERVED_SUCCESS",
                "APP_OBSERVED_FAILURE",
                "UNKNOWN_PROVIDER_OUTCOME",
                "REQUEST_INTENT",
            ),
            weights=(0.50, 0.20, 0.18, 0.12),
            k=1,
        )[0]

        if rng.random() < 0.015:
            rcpt_id = rng.choice(app_rcpt_pool)
        else:
            rcpt_counter += 1
            rcpt_id = f"ar-{rcpt_counter}"

        att_id: str | None
        if outcome == "REQUEST_INTENT":
            att_id = rng.choice(att_pool) if rng.random() < 0.45 else None
        else:
            att_id = rng.choice(att_pool)

        if (
            outcome != "REQUEST_INTENT"
            and att_id is not None
            and att_id in req_by_att
            and rng.random() < 0.96
        ):
            req_id = req_by_att[att_id]
        else:
            req_id = rng.choice(req_pool)

        # Avoid accidental success+statusful-failure clashes on the same attempt most of the time
        # so non-exit-4 outcomes stay common; ~8% still collide organically.
        if (
            outcome in ("APP_OBSERVED_SUCCESS", "APP_OBSERVED_FAILURE")
            and att_id is not None
            and att_id in known_outcome_by_att
            and known_outcome_by_att[att_id] != outcome
            and rng.random() < 0.92
        ):
            outcome = known_outcome_by_att[att_id]

        # Generation hint: absent, matching, or colliding by chance.
        gen_id = rng.choice(gen_pool) if rng.random() < 0.35 else None

        if outcome == "APP_OBSERVED_FAILURE":
            # Make statusless failures frequent so outcome_normalized is well covered.
            http_status = rng.choice(HTTP_STATUSES) if rng.random() < 0.25 else None
        elif outcome == "APP_OBSERVED_SUCCESS":
            http_status = 200 if rng.random() < 0.50 else None
        else:
            http_status = rng.choice((408, 504)) if rng.random() < 0.20 else None

        row: dict[str, Any] = {
            "schema_version": "app_logs.v1",
            "source_receipt_id": rcpt_id,
            "source_event_id": evt_id,
            "logical_request_id": req_id,
            "occurred_at": _format_ts(_sample_ts_near_period(p_start, p_end, rng), rng),
            "timezone": rng.choice(TIMEZONES),
            "outcome": outcome,
            "provider": rng.choice(PROVIDERS),
            "model": rng.choice(MODELS),
        }
        if att_id is not None:
            row["provider_attempt_id"] = att_id
        if gen_id is not None:
            row["provider_generation_id"] = gen_id
        if http_status is not None:
            row["http_status"] = http_status
        if rng.random() < 0.30:
            row["latency_ms"] = rng.randint(5, 5000)

        # Small rare field defect for exit 4.
        if rng.random() < 0.005:
            defect = rng.choice(
                (
                    "version",
                    "missing_attempt",
                    "bad_outcome",
                    "bad_http",
                    "naive_ts",
                    "bad_tz",
                    "missing_req",
                )
            )
            if defect == "version":
                row["schema_version"] = "app_logs.v2"
            elif defect == "missing_attempt" and outcome != "REQUEST_INTENT":
                row.pop("provider_attempt_id", None)
            elif defect == "bad_outcome":
                row["outcome"] = "APP_MAYBE"
            elif defect == "bad_http":
                row["http_status"] = rng.choice((99, 600, True, "200"))
            elif defect == "naive_ts":
                row["occurred_at"] = _bad_timestamp(p_start, rng)
            elif defect == "bad_tz":
                row["timezone"] = "Invalid/Zone"
            elif defect == "missing_req":
                row.pop("logical_request_id", None)

        seen_by_evt.setdefault(evt_id, dict(row))
        if outcome != "REQUEST_INTENT" and att_id is not None:
            req_by_att.setdefault(att_id, req_id)
            if outcome == "APP_OBSERVED_SUCCESS" or (
                outcome == "APP_OBSERVED_FAILURE"
                and (http_status is not None or gen_id is not None)
            ):
                known_outcome_by_att.setdefault(att_id, outcome)
        rows.append(row)

    return rows


def _build_provider_rows(
    rng: random.Random,
    p_start: datetime,
    p_end: datetime,
    att_pool: list[str],
    gen_pool: list[str],
    prov_rcpt_pool: list[str],
) -> list[dict[str, Any]]:
    n_rows = _sample_row_count(rng)
    rows: list[dict[str, Any]] = []
    seen_by_rcpt: dict[str, dict[str, Any]] = {}
    seen_by_gen: dict[str, dict[str, Any]] = {}

    for _ in range(n_rows):
        rcpt_id = rng.choice(prov_rcpt_pool)
        if rcpt_id in seen_by_rcpt and rng.random() < 0.96:
            rows.append(dict(seen_by_rcpt[rcpt_id]))
            continue

        gen_id = rng.choice(gen_pool)
        if gen_id in seen_by_gen and rng.random() < 0.96:
            # Agreeing content on same generation so merges & attempt-ID conflicts are common.
            base = seen_by_gen[gen_id]
            outcome = base["outcome"]
            cost_val = base.get("provider_cost_usd")
            provider = base["provider"]
            model = base["model"]
        else:
            outcome = rng.choices(
                ("PROVIDER_CONFIRMED_BILLED", "PROVIDER_CONFIRMED_NOT_BILLED"),
                weights=(0.68, 0.32),
                k=1,
            )[0]
            cost_val = (
                rng.choice(PROVIDER_COSTS) if outcome == "PROVIDER_CONFIRMED_BILLED" else None
            )
            provider = rng.choice(PROVIDERS)
            model = rng.choice(MODELS)

        # Explicit attempt ID: absent, from app pool, or occasional ghost ID outside app pool.
        r_att = rng.random()
        if r_att < 0.25:
            att_id = None
        elif r_att < 0.94:
            att_id = rng.choice(att_pool)
        else:
            att_id = f"ghost-{rng.randint(0, 1)}"

        row: dict[str, Any] = {
            "schema_version": "provider_records.v1",
            "source_receipt_id": rcpt_id,
            "provider_generation_id": gen_id,
            "provider": provider,
            "model": model,
            "observed_at": _format_ts(_sample_ts_near_period(p_start, p_end, rng), rng),
            "outcome": outcome,
        }
        if cost_val is not None:
            row["provider_cost_usd"] = cost_val
        if att_id is not None:
            row["provider_attempt_id"] = att_id
        if rng.random() < 0.50:
            row["currency"] = "USD"
        if rng.random() < 0.35:
            row["input_tokens"] = rng.randint(0, 1000)
            row["output_tokens"] = rng.randint(0, 500)

        if rng.random() < 0.005:
            defect = rng.choice(
                (
                    "version",
                    "missing_cost",
                    "not_billed_cost",
                    "bad_money",
                    "currency",
                    "bad_outcome",
                    "naive_ts",
                    "missing_gen",
                )
            )
            if defect == "version":
                row["schema_version"] = "provider_records.v2"
            elif defect == "missing_cost" and outcome == "PROVIDER_CONFIRMED_BILLED":
                row.pop("provider_cost_usd", None)
            elif defect == "not_billed_cost" and outcome == "PROVIDER_CONFIRMED_NOT_BILLED":
                row["provider_cost_usd"] = "0.00"
            elif defect == "bad_money" and outcome == "PROVIDER_CONFIRMED_BILLED":
                row["provider_cost_usd"] = _bad_money(rng)
            elif defect == "currency":
                row["currency"] = "GBP"
            elif defect == "bad_outcome":
                row["outcome"] = "MAYBE_BILLED"
            elif defect == "naive_ts":
                row["observed_at"] = _bad_timestamp(p_start, rng)
            elif defect == "missing_gen":
                row.pop("provider_generation_id", None)

        seen_by_rcpt.setdefault(rcpt_id, dict(row))
        seen_by_gen.setdefault(gen_id, dict(row))
        rows.append(row)

    return rows


def _build_invoice_rows(
    rng: random.Random,
    p_start: datetime,
    p_end: datetime,
    unit_price: Decimal,
    app_rows: list[dict[str, Any]],
    gen_pool: list[str],
    inv_pool: list[str],
    line_pool: list[str],
) -> list[dict[str, Any]] | None:
    if rng.random() < 0.16:
        return None

    n_rows = _sample_row_count(rng)
    if n_rows == 0:
        return []

    rows: list[dict[str, Any]] = []
    seen_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    meta_by_inv: dict[str, tuple[datetime, datetime, str, str, bool]] = {}

    # Estimate a plausible customer charge from distinct logical requests so
    # exact-match (VERIFIED_LOCAL_SCOPE) and off-by-1c (MISMATCH) occur organically.
    est_reqs = len(
        {
            r.get("logical_request_id")
            for r in app_rows
            if r.get("outcome") == "APP_OBSERVED_SUCCESS" and r.get("logical_request_id")
        }
    )
    est_charge = Decimal(_round_2_str(Decimal(est_reqs) * unit_price))

    for _ in range(n_rows):
        inv_id = rng.choice(inv_pool)
        line_id = rng.choice(line_pool)
        key = (inv_id, line_id)
        if key in seen_by_key and rng.random() < 0.97:
            rows.append(dict(seen_by_key[key]))
            continue

        if inv_id not in meta_by_inv:
            pr = rng.random()
            if pr < 0.72:
                i_start, i_end = p_start, p_end
            elif pr < 0.80:
                # Wholly before period (including touching start).
                delta = timedelta(hours=rng.choice((1, 24)))
                i_end = p_start - timedelta(seconds=rng.choice((0, 1)))
                i_start = i_end - delta
            elif pr < 0.88:
                # Wholly after period (including touching end).
                delta = timedelta(hours=rng.choice((1, 24)))
                i_start = p_end + timedelta(seconds=rng.choice((0, 1)))
                i_end = i_start + delta
            else:
                # Overlapping non-matching.
                i_start = p_start + rng.choice(
                    (timedelta(seconds=-60), timedelta(seconds=0), timedelta(seconds=60))
                )
                i_end = p_end + rng.choice((timedelta(seconds=-60), timedelta(seconds=60)))
                if i_start >= i_end or (i_start == p_start and i_end == p_end):
                    i_end = p_end + timedelta(seconds=60)

            i_tz = rng.choice(TIMEZONES)
            ar = rng.random()
            if ar < 0.45:
                i_amt = _round_2_str(est_charge)
            elif ar < 0.70:
                i_amt = _round_2_str(est_charge + Decimal("0.01"))
            elif ar < 0.85:
                i_amt = _round_2_str(Decimal(rng.randint(0, 3)) * unit_price)
            else:
                i_amt = f"{(est_charge + Decimal('0.000000000001')):.12f}"
            use_line_amounts = rng.random() < 0.45
            meta_by_inv[inv_id] = (i_start, i_end, i_tz, i_amt, use_line_amounts)

        i_start, i_end, i_tz, i_amt, use_line_amounts = meta_by_inv[inv_id]
        row: dict[str, Any] = {
            "schema_version": "invoice_export.v1",
            "invoice_id": inv_id,
            "invoice_line_id": line_id,
            "period_start": _format_ts(i_start, rng),
            "period_end": _format_ts(i_end, rng),
            "timezone": i_tz,
            "currency": "USD",
            "invoice_amount": i_amt,
        }
        if use_line_amounts:
            # Will be adjusted or corrupted below when finalizing lines per invoice.
            row["line_amount"] = "0.00"
        if rng.random() < 0.30:
            row["provider_generation_id"] = rng.choice(gen_pool)
        if rng.random() < 0.25:
            row["provider"] = rng.choice(PROVIDERS)
            row["model"] = rng.choice(MODELS)

        seen_by_key.setdefault(key, dict(row))
        rows.append(row)

    # Set line_amount values per invoice: mostly balanced sums, sometimes partial or mismatched.
    lines_by_inv: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        lines_by_inv.setdefault(row["invoice_id"], []).append(row)

    for inv_id, inv_rows in lines_by_inv.items():
        _s, _e, _tz, i_amt_str, use_line = meta_by_inv[inv_id]
        if not use_line:
            continue
        unique_keys: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for r in inv_rows:
            unique_keys.setdefault((r["invoice_id"], r["invoice_line_id"]), []).append(r)
        key_list = list(unique_keys.keys())
        mode = rng.choices(
            ("balanced", "bad_sum", "missing_some"), weights=(0.65, 0.20, 0.15), k=1
        )[0]
        total = Decimal(i_amt_str)
        if mode == "balanced":
            # Split cleanly with exact remainder on last line.
            share = (total / len(key_list)).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
            running = Decimal("0")
            for idx, k in enumerate(key_list):
                if idx == len(key_list) - 1:
                    amt = total - running
                    if amt < 0:
                        amt = Decimal("0")
                else:
                    amt = share if running + share <= total else Decimal("0")
                    running += amt
                amt_str = (
                    f"{amt:.12f}"
                    if "." in i_amt_str and len(i_amt_str.split(".")[1]) > 2
                    else f"{amt:.2f}"
                )
                for r in unique_keys[k]:
                    r["line_amount"] = amt_str
        elif mode == "bad_sum":
            for k in key_list:
                for r in unique_keys[k]:
                    r["line_amount"] = "0.01"
        else:
            drop_k = rng.choice(key_list)
            for k in key_list:
                for r in unique_keys[k]:
                    if k == drop_k:
                        r.pop("line_amount", None)
                    else:
                        r["line_amount"] = f"{total:.2f}"

    # Occasional invoice-level exit-4 defect.
    for row in rows:
        if rng.random() < 0.004:
            defect = rng.choice(
                ("version", "currency", "money", "bad_period", "bad_tz", "diff_inv_amt")
            )
            if defect == "version":
                row["schema_version"] = "invoice_export.v2"
            elif defect == "currency":
                row["currency"] = "EUR"
            elif defect == "money":
                row["invoice_amount"] = _bad_money(rng)
            elif defect == "bad_period":
                row["period_end"] = row["period_start"]
            elif defect == "bad_tz":
                row["timezone"] = "No/Such_Zone"
            elif defect == "diff_inv_amt":
                row["invoice_amount"] = "9.99"

    return rows


def generate_case(rng: random.Random) -> dict[str, Any]:
    """Generate one random audit case as a dict matching reference_audit's arguments."""
    policy, p_start, p_end, _tz, unit_price = _build_policy(rng)

    # Small ID pools cause organic collisions across attempts, generations, events, receipts, invoices.
    req_pool = [f"r{i}" for i in range(rng.randint(1, 3))]
    att_pool = [f"a{i}" for i in range(rng.randint(1, 3))]
    gen_pool = [f"g{i}" for i in range(rng.randint(1, 3))]
    evt_pool = [f"e{i}" for i in range(rng.randint(1, 4))]
    app_rcpt_pool = [f"ar{i}" for i in range(rng.randint(1, 3))]
    prov_rcpt_pool = [f"p{i}" for i in range(rng.randint(1, 4))]
    inv_pool = [f"i{i}" for i in range(rng.randint(1, 2))]
    line_pool = [f"l{i}" for i in range(rng.randint(1, 2))]

    app_rows = _build_app_rows(
        rng, p_start, p_end, req_pool, att_pool, gen_pool, evt_pool, app_rcpt_pool
    )
    provider_rows = _build_provider_rows(rng, p_start, p_end, att_pool, gen_pool, prov_rcpt_pool)
    invoice_rows = _build_invoice_rows(
        rng, p_start, p_end, unit_price, app_rows, gen_pool, inv_pool, line_pool
    )

    partial: list[str] = []
    if rng.random() < 0.04:
        partial.append("app-logs")
    if rng.random() < 0.04:
        partial.append("provider-records")
    if invoice_rows is not None:
        if rng.random() < 0.04:
            partial.append("invoice")
    elif rng.random() < 0.008:
        partial.append("invoice")

    return {
        "policy": policy,
        "app_rows": app_rows,
        "provider_rows": provider_rows,
        "invoice_rows": invoice_rows,
        "partial": tuple(partial),
    }


def generate_cases(n: int, seed: int = 20261225) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    return [generate_case(rng) for _ in range(n)]
