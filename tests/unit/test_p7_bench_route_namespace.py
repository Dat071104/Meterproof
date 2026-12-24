"""D-19: shared-DB cross-case namespace isolation for P7.2 cohort routes.

The cohort runs all 29 primary cases against one Postgres database. Every
route family must therefore mint a fresh per-preparation tenant namespace
(and rename every DB identity under it) so no two preparations collide on
tenant-scoped PK/UNIQUE keys or on the global provider-generation triple
``(provider_id, provider_account_ref, provider_generation_id)``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tools.meterproof.p7_bench_route_inputs import (
    build_t02_input,
    select_mp004_stage,
)
from tools.meterproof.p7_bench_routes import resolve_case_route
from tools.meterproof.p7_bench_score import normalize_fact_tokens

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/p5_mp004/mp004_incident.json"
LABELS = ROOT / "docs/benchmark/labels.v2.json"
MANUAL_REFERENCE = ROOT / "tests/fault/p5_manual_reference.json"


def _primary_cases() -> list[dict[str, Any]]:
    doc = json.loads(LABELS.read_text(encoding="utf-8"))
    return [
        case
        for case in doc["cases"]
        if case.get("primary_cohort_eligible") and case.get("independent_accuracy_unit")
    ]


def _mp004_preparations() -> dict[str, dict[str, Any]]:
    """Simulate the three mp004 preparations (v0, mutant=reused v0, timeout)."""
    from tools.meterproof.p7_bench_route_inputs import namespace_mp004_stage

    preparations: dict[str, dict[str, Any]] = {}
    for label, stage_name, tenant_id in (
        ("mp004-scope-a-v0", "scope_a_v0", "mp004-covered-synthetic-aaaa000001"),
        ("mp004-scope-a-mutant", "scope_a_v0", "mp004-covered-synthetic-bbbb000002"),
        ("mp004-scope-b-timeout", "scope_b_timeout", "mp004-timeout-synthetic-cccc000003"),
        # A cohort retry re-prepares the same case in the same shared DB.
        ("mp004-scope-a-v0-retry", "scope_a_v0", "mp004-covered-synthetic-dddd000004"),
    ):
        raw = select_mp004_stage(FIXTURE, stage_name)
        preparations[label] = namespace_mp004_stage(raw, tenant_id=tenant_id)
    return preparations


def _db_keys(stage: dict[str, Any]) -> set[tuple[Any, ...]]:
    tenant = stage["tenant_id"]
    keys = {
        ("tenant", tenant),
        ("policy", tenant, stage["policy"]["price_policy_version"]),
        ("invimp", tenant, stage["invoice"]["invoice_import_id"]),
    }
    binding = stage["provider_binding"]
    for item in stage["receipts"]:
        body = item["body"]
        keys.add(("rcpt", tenant, body["source_receipt_id"]))
        keys.add(("evt", tenant, body["source_kind"], body["source_event_id"]))
        if body.get("provider_generation_id"):
            keys.add(
                (
                    "gentriple",
                    binding["provider_id"],
                    binding["provider_account_ref"],
                    body["provider_generation_id"],
                )
            )
    return keys


def test_mp004_namespacing_isolates_db_keys_across_v0_mutant_timeout_and_retry() -> None:
    # Control: the raw fixture stages really do collide (the D-19 bug).
    raw_v0 = select_mp004_stage(FIXTURE, "scope_a_v0")
    assert raw_v0["tenant_id"] == "mp004-covered-synthetic"
    assert _db_keys(raw_v0) == _db_keys(select_mp004_stage(FIXTURE, "scope_a_v0"))

    preparations = _mp004_preparations()
    seen: dict[tuple[Any, ...], str] = {}
    for label, stage in preparations.items():
        for key in _db_keys(stage):
            assert key not in seen, f"{key} from {label} collides with {seen[key]}"
            seen[key] = label

    v0 = preparations["mp004-scope-a-v0"]
    tenant = v0["tenant_id"]
    assert tenant != raw_v0["tenant_id"]
    assert all(item["body"]["tenant_id"] == tenant for item in v0["receipts"])
    assert v0["provider_binding"]["provider_account_ref"] == (
        f"{tenant}-{raw_v0['provider_binding']['provider_account_ref']}"
    )
    # Duplicate-delivery replay semantics survive renaming: the namespaced
    # duplicate event id still matches exactly one receipt body.
    duplicate = v0["duplicate_event_id"]
    assert duplicate == f"{tenant}-{raw_v0['duplicate_event_id']}"
    assert sum(1 for item in v0["receipts"] if item["body"]["source_event_id"] == duplicate) == 1
    # The raw stage object is not mutated by namespacing (preparations reuse it).
    assert raw_v0["tenant_id"] == "mp004-covered-synthetic"


def test_mp004_namespaced_expected_facts_normalize_back_to_canonical_gold() -> None:
    preparations = _mp004_preparations()
    gold_by_case = {
        case["case_id"]: case["gold_rows"][0]["facts"]
        for case in _primary_cases()
        if case["case_id"] in {"mp004-scope-a-v0", "mp004-scope-a-mutant", "mp004-scope-b-timeout"}
    }
    assert set(gold_by_case) == {
        "mp004-scope-a-v0",
        "mp004-scope-a-mutant",
        "mp004-scope-b-timeout",
    }
    for label in ("mp004-scope-a-v0", "mp004-scope-a-mutant", "mp004-scope-b-timeout"):
        stage = preparations[label]
        tenant = stage["tenant_id"]
        normalized = normalize_fact_tokens(stage["expected_facts"], [tenant])
        assert normalized == gold_by_case[label], label
        # Oracle-facing expectations stay namespaced (they must equal the
        # oracle rows produced from the namespaced DB identities exactly).
        if label.endswith("timeout"):
            assert stage["expected_facts"]["unresolved_items"] == [
                (
                    f"{tenant}-mp004-timeout-att-1: UNKNOWN_PROVIDER_OUTCOME "
                    "with no linked provider receipt"
                )
            ]
            assert stage["expected_facts"]["counted_invoice_source_event_ids"] == [
                f"invoice-event-{tenant}-mp004-timeout-line-1"
            ]
        else:
            assert stage["expected_facts"]["provider_generation_ids_counted"] == [
                f"{tenant}-mp004-gen-a",
                f"{tenant}-mp004-gen-b",
            ]
            assert stage["expected_facts"]["counted_invoice_source_event_ids"] == [
                f"invoice-event-{tenant}-mp004-line-1"
            ]


def test_all_29_primary_cases_have_zero_shared_db_key_collisions() -> None:
    from tools.meterproof.p5_manual import namespace_cases
    from tools.meterproof.p7_bench_route_inputs import namespace_mp004_stage

    cases = _primary_cases()
    assert len(cases) == 29
    manual_reference = json.loads(MANUAL_REFERENCE.read_text(encoding="utf-8"))
    seen: dict[tuple[Any, ...], str] = {}

    def claim(case_id: str, keys: set[tuple[Any, ...]]) -> None:
        for key in keys:
            assert key not in seen, f"{key} from {case_id} collides with {seen[key]}"
            seen[key] = case_id

    for case in cases:
        case_id = case["case_id"]
        route = resolve_case_route(case)
        assert route is not None
        family = route["family"]
        trial = case["trial_input"]
        # Fresh per-preparation tenant placeholder: p7/t02 mint token_hex,
        # p44/manual mint a uuid4 label, mp004 mints token_hex (D-19 fix).
        tenant = f"fresh-{case_id}"
        keys: set[tuple[Any, ...]] = {("tenant", tenant)}

        if family == "t02":
            setup = build_t02_input(tenant_id=tenant)
            acct = setup["invoice"]["invoice_import_id"]
            assert acct.startswith(tenant)
            for body in setup["receipts"]:
                keys.add(("rcpt", tenant, body["source_receipt_id"]))
                keys.add(("evt", tenant, body["source_kind"], body["source_event_id"]))
                if body.get("provider_generation_id"):
                    keys.add(
                        (
                            "gentriple",
                            "openrouter",
                            f"{tenant}-account",
                            body["provider_generation_id"],
                        )
                    )
            keys.add(("invimp", tenant, setup["invoice"]["invoice_import_id"]))
            keys.add(("policy", tenant, setup["policy_version"]))
            keys.add(("run", tenant, tenant))
        elif family in {"mp004_v0", "mp004_v0_mutant", "mp004_timeout"}:
            stage_name = "scope_b_timeout" if family == "mp004_timeout" else "scope_a_v0"
            stage = namespace_mp004_stage(select_mp004_stage(FIXTURE, stage_name), tenant_id=tenant)
            keys |= _db_keys(stage)
            keys.add(("run", tenant, f"mp004-{stage_name}-fresh"))
        elif family in {"t06_manual_sql", "t07_manual_java"}:
            # Frozen prepare_manual mints label="manual-"+uuid4().hex[:10]
            # per call and renames identities via namespace_cases.
            selected = [
                row
                for row in manual_reference["cases"]
                if row["unit_price_usd"] == route["manual_price"]
            ]
            for namespaced in namespace_cases(selected, tenant):
                for item in namespaced["receipts"]:
                    body = item["body"]
                    keys.add(("rcpt", tenant, body["source_receipt_id"]))
                    keys.add(("evt", tenant, body["source_kind"], body["source_event_id"]))
                    if body.get("provider_generation_id"):
                        keys.add(
                            (
                                "gentriple",
                                "openrouter",
                                f"{tenant}-manual-account",
                                body["provider_generation_id"],
                            )
                        )
            keys.add(("policy", tenant, "p5-manual-v1"))
            keys.add(("run", tenant, tenant))
        elif family in {"p44_t01", "p44_t04"}:
            # Frozen prepare() mints label="p44-"+uuid4().hex[:10] per call;
            # every identity below is label-prefixed in p5_prepare.py.
            keys.add(("rcpt", tenant, f"{tenant}-app-receipt"))
            keys.add(("rcpt", tenant, f"{tenant}-provider-receipt"))
            keys.add(("evt", tenant, "APP", f"{tenant}-app"))
            keys.add(("evt", tenant, "PROVIDER", f"{tenant}-provider"))
            keys.add(("gentriple", "openrouter", f"{tenant}-account", f"{tenant}-generation"))
            keys.add(("invimp", tenant, f"{tenant}-import"))
            keys.add(("policy", tenant, "demo-v1"))
            keys.add(("run", tenant, tenant))
        else:  # p7 families: receipts/invoice come verbatim from labels.v2
            acct_ref = f"{tenant}-acct-1"
            for item in trial.get("receipts", []):
                body = item["body"]
                keys.add(("rcpt", tenant, body["source_receipt_id"]))
                keys.add(("evt", tenant, body["source_kind"], body["source_event_id"]))
                if body.get("provider_generation_id"):
                    keys.add(
                        (
                            "gentriple",
                            "openrouter",
                            acct_ref,
                            body["provider_generation_id"],
                        )
                    )
            invoice = trial.get("invoice") or {}
            if invoice:
                keys.add(("invimp", tenant, invoice["invoice_import_id"]))
            keys.add(("run", tenant, f"p7-{case_id[:10]}-fresh"))

        claim(case_id, keys)
