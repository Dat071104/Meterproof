"""Hand-worked November/December cuts; raw history reaches the independent oracle."""

import json
from datetime import datetime
from decimal import Decimal
from uuid import uuid4

import psycopg

from core.replay.temporal import capture_cut, select_provider_evidence
from independent_oracle import replay_fixture
from tests.integration.conftest import DATABASE_URL

NOV = ("2026-11-01T00:00:00Z", "2026-12-01T00:00:00Z")
DEC = (NOV[1], "2027-01-01T00:00:00Z")


def pin(h, at="2026-12-02T00:00:00Z"):
    with psycopg.connect(DATABASE_URL) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        return capture_cut(db, tenant_id=h.tenant_id, origin="SYNTHETIC", as_known_at=at)


def select(cut, period=NOV):
    with psycopg.connect(DATABASE_URL) as db:
        return select_provider_evidence(db, cut, start=period[0], end=period[1])


def canonical(rows):
    return json.dumps(rows, sort_keys=True, default=str)


def app(h, *, observed="2026-12-01T00:00:01Z", occurred="2026-11-30T23:59:59Z"):
    receipt = h.receipt(provider_attempt_id=uuid4().hex, origin="SYNTHETIC")
    receipt.update(first_observed_at=observed, occurred_at=occurred)
    assert h.post("app", receipt).status_code == 201
    return receipt


def provider(h, anchor=None):
    receipt = h.receipt(
        source_kind="PROVIDER",
        origin="SYNTHETIC",
        logical_request_id=None if anchor is None else anchor["logical_request_id"],
        provider_attempt_id=None if anchor is None else anchor["provider_attempt_id"],
    )
    receipt.update(occurred_at="2026-12-01T00:00:01Z")
    assert h.post("provider", receipt).status_code == 201
    return receipt


def oracle(h, cut, period=NOV):
    with psycopg.connect(DATABASE_URL) as db:
        raw = [
            r[0]
            for r in db.execute(
                "SELECT payload FROM meterproof.outbox_events WHERE tenant_id=%s", (h.tenant_id,)
            )
        ]
    return replay_fixture(
        {
            "fixture_id": "P3-CROSS-PERIOD",
            "origin": "SYNTHETIC",
            "provider_scope": {},
            "price_policy": {"unit_price_usd": "0.05", "rounding_mode": "ROUND_HALF_EVEN"},
            "billing_period": {
                "billing_period_id": "nov" if period == NOV else "dec",
                "start": period[0],
                "end": period[1],
                "time_zone": "UTC",
            },
            "source_cut": {
                "rule": "include source receipts with first_observed_at <= as_known_at",
                "as_known_at": cut["as_known_at"],
            },
            "pinned_cut": cut,
            "receipts": raw,
        }
    )[0]["facts"]


def test_latest_equal_timestamp_revision_before_outcome_filter_and_old_cut_unchanged(api_harness):
    h = api_harness
    anchor = app(h)
    a = provider(h, anchor)
    before = pin(h)
    old_bytes = canonical(select(before))
    assert select(before)[0]["anchor_receipt_id"] == anchor["source_receipt_id"]
    assert select(before)[0]["known_provider_cost_usd"] == Decimal("0.001")
    b = dict(
        a,
        source_receipt_id=uuid4().hex,
        source_event_id=uuid4().hex,
        outcome="PROVIDER_CONFIRMED_NOT_BILLED",
        known_provider_cost_usd=None,
        provider_amount_evidence_id=None,
    )
    assert h.post("provider", b).status_code == 201
    after = pin(h)
    assert select(after)[0]["revision_number"] == 2
    assert select(after)[0]["outcome"] == "PROVIDER_CONFIRMED_NOT_BILLED"
    assert canonical(select(before)) == old_bytes
    assert oracle(h, before)["known_provider_spend_usd"] == "0.001000000000"
    assert oracle(h, after)["known_provider_spend_usd"] == "0.000000000000"


def test_unlinked_december_correction_moves_to_november_with_older_candidates_intact(api_harness):
    h = api_harness
    anchor = app(h)
    a = provider(h)
    old = pin(h)
    november, december = canonical(select(old)), canonical(select(old, DEC))
    assert select(old) == []
    assert oracle(h, old, DEC)["unresolved_items"]
    b = dict(
        a,
        source_receipt_id=uuid4().hex,
        source_event_id=uuid4().hex,
        provider_attempt_id=anchor["provider_attempt_id"],
        logical_request_id=anchor["logical_request_id"],
        known_provider_cost_usd="0.0002",
    )
    assert h.post("provider", b).status_code == 201
    new = pin(h)
    assert select(new)[0]["known_provider_cost_usd"] == Decimal("0.0002")
    assert select(new, DEC) == []
    assert oracle(h, new)["known_provider_spend_usd"] == "0.000200000000"
    assert oracle(h, new, DEC)["unresolved_items"] == []
    assert (canonical(select(old)), canonical(select(old, DEC))) == (november, december)


def test_anchor_learned_after_cut_does_not_resolve_earlier_knowledge(api_harness):
    h = api_harness
    anchor = app(h, observed="2026-12-03T00:00:00Z")
    provider(h, anchor)
    old = pin(h)
    assert select(old)[0]["period_effective_at"] is None
    assert select(old)[0]["attribution_unresolved"] == "MISSING_ADMITTED_APP_ANCHOR"
    assert oracle(h, old)["known_provider_spend_usd"] is None
    assert oracle(h, old)["unresolved_items"]
    assert (
        select(pin(h, "2026-12-04T00:00:00Z"))[0]["anchor_receipt_id"]
        == anchor["source_receipt_id"]
    )


def test_snapshot_membership_blocks_backdated_admission_and_commit_after_cut(api_harness):
    h = api_harness
    with psycopg.connect(DATABASE_URL) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        old = capture_cut(db, tenant_id=h.tenant_id, origin="SYNTHETIC", as_known_at=DEC[0])
        anchor = app(h, observed="2026-11-01T00:00:00Z")
        provider(h, anchor)
        same_snapshot = capture_cut(
            db, tenant_id=h.tenant_id, origin="SYNTHETIC", as_known_at=DEC[0]
        )
        assert same_snapshot == old
    assert old["receipt_ids"] == []
    assert select(old) == []
    assert len(pin(h)["receipt_ids"]) == 2


def test_anchor_uses_earliest_intent_and_half_open_exact_boundaries(api_harness):
    h = api_harness
    intent = app(h, occurred=NOV[0])
    outcome = dict(
        intent,
        source_receipt_id=uuid4().hex,
        source_event_id=uuid4().hex,
        outcome="APP_OBSERVED_SUCCESS",
        occurred_at=NOV[1],
    )
    assert h.post("app", outcome).status_code == 201
    provider(h, intent)
    cut = pin(h)
    assert select(cut)[0]["period_effective_at"] == datetime.fromisoformat(NOV[0])
    assert select(cut, DEC) == []
    assert oracle(h, cut)["billable_units"] == 0
    assert oracle(h, cut, DEC)["billable_units"] == 1
