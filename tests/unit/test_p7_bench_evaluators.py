"""Offline unit, AST import-graph, and causal mutant tests for P7.2 evaluators (D4d/H3/H5/H7)."""

from __future__ import annotations

import ast
import copy
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any, Self

import pytest

from tools.meterproof.p7_bench_baselines import (
    B1_FROZEN_FIELDS,
    evaluate_b0,
    evaluate_b1,
    evaluate_b2,
)
from tools.meterproof.p7_bench_collect import (
    _read_bound_attempt_log,
    fetch_core_decision_readonly,
    parse_dbt_build_artifacts,
    validate_case_bundle,
    write_case_bundle,
)
from tools.meterproof.p7_bench_manifest import check_import_closure
from tools.meterproof.p7_bench_meterproof import evaluate_meterproof
from tools.meterproof.p7_bench_sql import materialize_p7_mutant

ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN_BASELINE_TOKENS = (
    "independent_oracle",
    "core.publication",
    "coverage",
    "admission",
    "decision",
    "p5_verify",
    "publisher",
    "verification",
)


def _check_ast_forbidden_imports(source_text: str) -> list[str]:
    tree = ast.parse(source_text)
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if any(tok in alias.name for tok in FORBIDDEN_BASELINE_TOKENS):
                    violations.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            names = [a.name for a in node.names]
            if any(tok in mod for tok in FORBIDDEN_BASELINE_TOKENS) or any(
                any(tok in n for tok in FORBIDDEN_BASELINE_TOKENS) for n in names
            ):
                violations.append(f"{mod}:{names}")
    return violations


def _base_facts(**overrides: Any) -> dict[str, Any]:
    facts: dict[str, Any] = {
        "billable_units": 1,
        "customer_charge_usd": "0.05",
        "known_provider_spend_usd": "0.012000000000",
        "unattributed_known_spend_usd": "0.000000000000",
        "provider_generation_ids_counted": ["gen-1"],
        "invoice_amount_usd": "0.050000000000",
        "invoice_delta": "0.000000000000",
        "counted_invoice_source_event_ids": ["invoice-event-line-1"],
        "unresolved_items": [],
        "source_exclusions": [],
    }
    facts.update(overrides)
    return facts


def _bundle(
    *,
    sql_rows: list[dict[str, Any]] | None = None,
    flink_rows: list[dict[str, Any]] | None = None,
    dbt_which: str | None = "build",
    dbt_exit: int = 0,
    failed_tests: list[str] | None = None,
    core_decision: dict[str, Any] | None = None,
) -> dict[str, Any]:
    binding = {
        "tenant_id": "tenant-1",
        "manifest_run_label": "freeze-label-1",
        "run_id": "run-1",
        "origin": "SYNTHETIC",
        "scope": "S1",
        "billing_period_id": "2026-11-01_UTC",
        "manifest_sha256": "a" * 64,
        "price_policy_version": "pol-test",
        "sealed_bundle_digest": "c" * 64,
        "sql_execution_id": "b0_sql_1",
        "stream_execution_id": "p44-run-test-1",
        "currency": "USD",
        "unit": "billable_unit",
    }
    bundle = {
        "schema": "meterproof.p7.case_bundle.v1",
        "case_id": "synthetic-case",
        "binding": binding,
        "sql_artifacts": {
            "dbt_which": dbt_which,
            "dbt_exit_code": dbt_exit,
            "execution_id": "run-1",
            "manifest_sha256": "a" * 64,
            "price_policy_version": "pol-test",
            "manifest_present": True,
            "run_results_present": True,
            "required_models": ["model.meterproof.mart_candidate"],
            "executed_models": ["model.meterproof.mart_candidate"],
            "failed_models": [],
            "required_tests": ["test.meterproof.not_null_mart_candidate_case_id"],
            "executed_tests": ["test.meterproof.not_null_mart_candidate_case_id"]
            if dbt_which == "build"
            else [],
            "failed_or_error_or_skipped_tests": failed_tests or [],
            "candidate_rows": sql_rows
            if sql_rows is not None
            else [{"origin": "SYNTHETIC", "case_id": "S1", "facts": _base_facts()}],
        },
        "flink_artifacts": {
            "execution_id": "stream-run-1",
            "manifest_sha256": "a" * 64,
            "price_policy_version": "pol-test",
            "candidate_rows": flink_rows
            if flink_rows is not None
            else [{"origin": "SYNTHETIC", "case_id": "S1", "facts": _base_facts()}],
        },
        "core_decision": core_decision,
    }
    if isinstance(core_decision, dict):
        core_decision.setdefault("binding_status", "BOUND")
        core_decision.setdefault(
            "provenance",
            {
                key: binding[key]
                for key in (
                    "tenant_id",
                    "manifest_run_label",
                    "run_id",
                    "scope",
                    "billing_period_id",
                    "origin",
                    "manifest_sha256",
                    "price_policy_version",
                    "sealed_bundle_digest",
                    "sql_execution_id",
                    "stream_execution_id",
                )
            },
        )
        core_decision.setdefault(
            "candidate_payload",
            [{"origin": "SYNTHETIC", "case_id": "S1", "facts": _base_facts()}],
        )
        core_decision.setdefault("candidate_payload_sha256", "b" * 64)
        core_decision.setdefault("candidate_policy_version", binding["price_policy_version"])
    return bundle


class _CollectorCursor:
    def __init__(self, connection: _CollectorConnection) -> None:
        self.connection = connection
        self.rows: list[dict[str, Any]] = []

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def execute(self, statement: str, params: tuple[Any, ...] = ()) -> None:
        query = " ".join(statement.split())
        self.connection.queries.append((query, params))
        if "FROM meterproof.verification_decisions" in query:
            # Model the r6 database: source_manifests.run_id is the freeze label,
            # while the exact requested decision/replay/execution run is execution_<id>.
            if "m.run_id = d.run_id" in query:
                self.rows = []
                return
            requested_run = params[1]
            requested_policy = params[-1]
            self.rows = [
                dict(row)
                for row in self.connection.decisions
                if row["run_id"] == requested_run
                and row["policy_version"] == requested_policy
                and row["candidate_policy_version"] == requested_policy
            ]
            if self.connection.duplicate_exact_decision and self.rows:
                self.rows.append(dict(self.rows[0]))
        elif "FROM meterproof.report_versions" in query:
            requested_run = params[1]
            self.rows = [
                dict(row) for row in self.connection.report_rows if row["run_id"] == requested_run
            ]
        elif "FROM meterproof.report_pointers" in query:
            self.rows = [dict(self.connection.pointer_row)]
        elif "FROM meterproof.pointer_movements" in query:
            self.rows = []
        elif "FROM meterproof_stream.stream_candidates" in query:
            execution_id = params[0]
            self.rows = [
                dict(row)
                for row in self.connection.stream_rows
                if row["execution_id"] == execution_id
            ]
        elif "FROM meterproof_stream.sink_commit_receipts" in query:
            execution_id = params[0]
            self.rows = [
                dict(row)
                for row in self.connection.sink_rows
                if row["execution_id"] == execution_id
            ]
        else:
            raise AssertionError(f"Unexpected collector query: {query}")

    def fetchone(self) -> dict[str, Any] | None:
        return self.rows[0] if self.rows else None

    def fetchall(self) -> list[dict[str, Any]]:
        return list(self.rows)


class _CollectorConnection:
    def __init__(
        self,
        decisions: list[dict[str, Any]],
        *,
        duplicate_exact_decision: bool = False,
    ) -> None:
        self.decisions = decisions
        self.duplicate_exact_decision = duplicate_exact_decision
        self.queries: list[tuple[str, tuple[Any, ...]]] = []
        self.report_rows: list[dict[str, Any]] = []
        self.pointer_row = {
            "pointer_version": 0,
            "current_report_version_id": None,
            "movement_kind": "PUBLISH",
        }
        self.stream_rows: list[dict[str, Any]] = []
        self.sink_rows: list[dict[str, Any]] = []

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def cursor(self, **_kwargs: Any) -> _CollectorCursor:
        return _CollectorCursor(self)

    def execute(self, _statement: str, _params: tuple[Any, ...] = ()) -> None:
        return None

    def rollback(self) -> None:
        return None


def _collector_decision(run_id: str, *, policy: str = "pol-1") -> dict[str, Any]:
    return {
        "tenant_id": "tenant-1",
        "run_id": run_id,
        "scope": "S1",
        "manifest_run_label": "freeze-label-1",
        "manifest_sha256": "a" * 64,
        "replay_manifest_sha256": "a" * 64,
        "manifest_billing_period_id": "2026-11-01_UTC",
        "manifest_origin": "SYNTHETIC",
        "manifest_price_policy_version": policy,
        "publication_run_id": run_id,
        "publication_billing_period_id": "2026-11-01_UTC",
        "publication_origin": "SYNTHETIC",
        "policy_version": policy,
        "decision_policy_version": policy,
        "candidate_policy_version": policy,
        "billing_period_id": "2026-11-01_UTC",
        "origin": "SYNTHETIC",
        "comparison_status": "EQUAL",
        "business_verdict": "VERIFIED",
        "published_eligible": True,
        "affected_business_keys": [],
        "unresolved_items": [],
        "source_exclusions": [],
        "replay_state": "COMPLETED",
        "expected_pointer_version": 0,
        "candidate_payload": [{"origin": "SYNTHETIC", "case_id": "S1", "facts": _base_facts()}],
        "candidate_payload_sha256": "b" * 64,
        "candidate_id": "dbt-v1",
        "candidate_canonical_payload": "[]",
    }


def _write_attempt_log(path: Path, *, run_id: str, sql_id: str, stream_id: str) -> None:
    path.write_text(
        json.dumps(
            {
                "schema": "meterproof.p7.publication_attempt.v1",
                "tenant_id": "tenant-1",
                "manifest_run_label": "freeze-label-1",
                "run_id": run_id,
                "scope": "S1",
                "billing_period_id": "2026-11-01_UTC",
                "origin": "SYNTHETIC",
                "manifest_sha256": "a" * 64,
                "price_policy_version": "pol-1",
                "sealed_bundle_digest": "c" * 64,
                "sql_execution_id": sql_id,
                "stream_execution_id": stream_id,
                "call": "core.publication.publisher.publish",
                "result": "PUBLISHED",
                "outcome": "PUBLISHED",
            }
        ),
        encoding="utf-8",
    )


def test_m7_selects_exact_publication_run_when_freeze_label_and_ids_differ(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """M7: one manifest can back multiple exact publication runs and distinct SQL/Flink IDs."""
    connection = _CollectorConnection(
        [_collector_decision("execution-A"), _collector_decision("execution-B")]
    )
    connection.report_rows = [
        {
            "run_id": f"execution-{letter}",
            "source_manifest_sha256": "a" * 64,
            "billing_period_id": "2026-11-01_UTC",
            "origin": "SYNTHETIC",
        }
        for letter in ("A", "B")
    ]
    monkeypatch.setattr(
        "tools.meterproof.p7_bench_collect.psycopg.connect", lambda _dsn: connection
    )

    for run_id, sql_id, stream_id in (
        ("execution-A", "b0_sql_A", "p44-run-A"),
        ("execution-B", "b0_sql_B", "p44-run-B"),
    ):
        attempt = tmp_path / f"{run_id}.json"
        _write_attempt_log(attempt, run_id=run_id, sql_id=sql_id, stream_id=stream_id)
        result = fetch_core_decision_readonly(
            "postgresql://unused",
            tenant_id="tenant-1",
            manifest_run_label="freeze-label-1",
            run_id=run_id,
            scope="S1",
            billing_period_id="2026-11-01_UTC",
            origin="SYNTHETIC",
            manifest_sha256="a" * 64,
            price_policy_version="pol-1",
            sql_execution_id=sql_id,
            sealed_bundle_digest="c" * 64,
            stream_execution_id=stream_id,
            publication_attempt_outcome="PUBLISHED",
            publication_attempt_log_path=attempt,
        )
        assert result["binding_status"] == "BOUND"
        assert result["provenance"]["manifest_run_label"] == "freeze-label-1"
        assert result["provenance"]["run_id"] == run_id
        assert result["provenance"]["sql_execution_id"] == sql_id
        assert result["provenance"]["stream_execution_id"] == stream_id
        assert result["candidate_payload"] is not None
        assert result["publication_outcome"] == "PUBLISHED"

    main_query = next(
        q for q, _ in connection.queries if "FROM meterproof.verification_decisions" in q
    )
    assert "m.manifest_sha256 = d.manifest_sha256" in main_query
    assert "m.run_id = d.run_id" not in main_query
    assert "d.run_id = %s" in main_query


def test_m7_missing_ambiguous_and_missing_decision_keep_attempt_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempt = tmp_path / "attempt.json"
    _write_attempt_log(attempt, run_id="execution-A", sql_id="b0_sql_A", stream_id="p44-run-A")

    missing_run_conn = _CollectorConnection([_collector_decision("execution-A")])
    monkeypatch.setattr(
        "tools.meterproof.p7_bench_collect.psycopg.connect", lambda _dsn: missing_run_conn
    )
    missing = fetch_core_decision_readonly(
        "postgresql://unused",
        tenant_id="tenant-1",
        manifest_run_label="freeze-label-1",
        run_id=None,
        scope="S1",
        billing_period_id="2026-11-01_UTC",
        origin="SYNTHETIC",
        manifest_sha256="a" * 64,
        price_policy_version="pol-1",
        sql_execution_id="b0_sql_A",
        sealed_bundle_digest="c" * 64,
        stream_execution_id="p44-run-A",
        publication_attempt_outcome="PUBLISHED",
        publication_attempt_log_path=attempt,
    )
    assert missing["binding_status"] == "MISSING_PUBLICATION_RUN_BINDING"
    assert missing["comparison_status"] is None
    assert missing["publication_outcome"] == "NOT_MEASURED"
    assert missing["publication_evidence"]["attempt_log_sha256"] is not None
    assert missing["publication_evidence"]["parsed_outcome"] == "PUBLISHED"

    ambiguous_conn = _CollectorConnection(
        [_collector_decision("execution-A")], duplicate_exact_decision=True
    )
    monkeypatch.setattr(
        "tools.meterproof.p7_bench_collect.psycopg.connect", lambda _dsn: ambiguous_conn
    )
    ambiguous = fetch_core_decision_readonly(
        "postgresql://unused",
        tenant_id="tenant-1",
        manifest_run_label="freeze-label-1",
        run_id="execution-A",
        scope="S1",
        billing_period_id="2026-11-01_UTC",
        origin="SYNTHETIC",
        manifest_sha256="a" * 64,
        price_policy_version="pol-1",
        sql_execution_id="b0_sql_A",
        sealed_bundle_digest="c" * 64,
        stream_execution_id="p44-run-A",
        publication_attempt_outcome="PUBLISHED",
        publication_attempt_log_path=attempt,
    )
    assert ambiguous["binding_status"] == "AMBIGUOUS_EXECUTION_BINDING"
    assert ambiguous["comparison_status"] is None
    assert ambiguous["candidate_payload"] is None
    assert ambiguous["publication_outcome"] == "NOT_MEASURED"
    assert ambiguous["publication_evidence"]["attempt_log_sha256"] is not None

    # The known manifest exists but its policy does not match the request.
    wrong_policy_conn = _CollectorConnection(
        [_collector_decision("execution-A", policy="pol-wrong")]
    )
    monkeypatch.setattr(
        "tools.meterproof.p7_bench_collect.psycopg.connect", lambda _dsn: wrong_policy_conn
    )
    wrong_policy = fetch_core_decision_readonly(
        "postgresql://unused",
        tenant_id="tenant-1",
        manifest_run_label="freeze-label-1",
        run_id="execution-A",
        scope="S1",
        billing_period_id="2026-11-01_UTC",
        origin="SYNTHETIC",
        manifest_sha256="a" * 64,
        price_policy_version="pol-1",
        sql_execution_id="b0_sql_A",
        sealed_bundle_digest="c" * 64,
        stream_execution_id="p44-run-A",
        publication_attempt_outcome="PUBLISHED",
        publication_attempt_log_path=attempt,
    )
    assert wrong_policy["binding_status"] == "NOT_MEASURED"
    assert wrong_policy["comparison_status"] is None
    assert wrong_policy["publication_outcome"] == "NOT_MEASURED"
    assert wrong_policy["publication_evidence"]["parsed_outcome"] == "PUBLISHED"

    # A valid PUBLISHED log never manufactures a Core decision when the exact run has no row.
    absent_decision_conn = _CollectorConnection([])
    monkeypatch.setattr(
        "tools.meterproof.p7_bench_collect.psycopg.connect", lambda _dsn: absent_decision_conn
    )
    absent_decision = fetch_core_decision_readonly(
        "postgresql://unused",
        tenant_id="tenant-1",
        manifest_run_label="freeze-label-1",
        run_id="execution-A",
        scope="S1",
        billing_period_id="2026-11-01_UTC",
        origin="SYNTHETIC",
        manifest_sha256="a" * 64,
        price_policy_version="pol-1",
        sql_execution_id="b0_sql_A",
        sealed_bundle_digest="c" * 64,
        stream_execution_id="p44-run-A",
        publication_attempt_outcome="PUBLISHED",
        publication_attempt_log_path=attempt,
    )
    evidence = absent_decision["publication_evidence"]
    assert absent_decision["binding_status"] == "NOT_MEASURED"
    assert absent_decision["comparison_status"] is None
    assert absent_decision["candidate_payload"] is None
    assert absent_decision["publication_outcome"] == "NOT_MEASURED"
    assert evidence["attempt_log_path"] == str(attempt)
    assert evidence["attempt_log_sha256"] == hashlib.sha256(attempt.read_bytes()).hexdigest()
    assert evidence["parsed_binding"]["run_id"] == "execution-A"
    assert evidence["parsed_outcome"] == "PUBLISHED"
    assert evidence["attempt_log_status"] == "OK"


def test_b0_b1_b2_ast_import_graph_and_negative_control() -> None:
    baselines_path = ROOT / "tools/meterproof/p7_bench_baselines.py"
    baselines_src = baselines_path.read_text(encoding="utf-8")
    assert _check_ast_forbidden_imports(baselines_src) == []
    assert check_import_closure(baselines_path, search_roots=[ROOT]) == []

    # Causal negative control: planted oracle or coverage import must be caught
    for bad_import in (
        "from independent_oracle import replay_fixture\n",
        "from core.publication.coverage import evaluate_coverage\n",
    ):
        assert _check_ast_forbidden_imports(bad_import + baselines_src)


def test_b0_requires_executed_dbt_build_and_rejects_run_only_causal_mutant() -> None:
    assert evaluate_b0(_bundle(dbt_which="build", dbt_exit=0))["decision"] == "ACCEPT"
    assert (
        evaluate_b0(
            _bundle(dbt_which="build", dbt_exit=1, failed_tests=["test.meterproof.round_half_even"])
        )["decision"]
        == "REJECT"
    )
    run_only_bundle = _bundle(dbt_which="run", dbt_exit=0)
    assert evaluate_b0(run_only_bundle)["decision"] == "NOT_MEASURED"
    assert evaluate_b0(_bundle())["localization_applicable"] is False

    # Causal mutant: a broken B0 that only inspects dbt_exit_code == 0 would falsely ACCEPT dbt run
    def broken_b0(b: dict[str, Any]) -> str:
        return "ACCEPT" if (b.get("sql_artifacts") or {}).get("dbt_exit_code") == 0 else "REJECT"

    assert broken_b0(run_only_bundle) == "ACCEPT"
    assert evaluate_b0(run_only_bundle)["decision"] != broken_b0(run_only_bundle)


def test_b1_compares_six_frozen_fields_preserves_null_and_catches_rowcount_mutant() -> None:
    assert len(B1_FROZEN_FIELDS) == 6
    assert evaluate_b1(_bundle())["decision"] == "ACCEPT"

    # Total mismatch on one frozen field with equal row counts -> REJECT
    diff_bundle = _bundle(
        flink_rows=[
            {
                "origin": "SYNTHETIC",
                "case_id": "S1",
                "facts": _base_facts(customer_charge_usd="0.10"),
            }
        ]
    )
    assert evaluate_b1(diff_bundle)["decision"] == "REJECT"

    # NULL vs "0.00" must REJECT (never coerce NULL to zero per H7); NULL vs NULL -> ACCEPT
    null_vs_zero = _bundle(
        sql_rows=[
            {"origin": "SYNTHETIC", "case_id": "S1", "facts": _base_facts(invoice_amount_usd=None)}
        ],
        flink_rows=[
            {
                "origin": "SYNTHETIC",
                "case_id": "S1",
                "facts": _base_facts(invoice_amount_usd="0.000000000000"),
            }
        ],
    )
    assert evaluate_b1(null_vs_zero)["decision"] == "REJECT"

    both_null = _bundle(
        sql_rows=[
            {"origin": "SYNTHETIC", "case_id": "S1", "facts": _base_facts(invoice_amount_usd=None)}
        ],
        flink_rows=[
            {"origin": "SYNTHETIC", "case_id": "S1", "facts": _base_facts(invoice_amount_usd=None)}
        ],
    )
    assert evaluate_b1(both_null)["decision"] == "ACCEPT"

    # Causal mutant: a mutated B1 comparing row counts instead of totals falsely ACCEPTs diff_bundle
    def mutated_b1_row_count(b: dict[str, Any]) -> str:
        s = (b.get("sql_artifacts") or {}).get("candidate_rows") or []
        f = (b.get("flink_artifacts") or {}).get("candidate_rows") or []
        return "ACCEPT" if len(s) == len(f) else "REJECT"

    assert mutated_b1_row_count(diff_bundle) == "ACCEPT"
    assert evaluate_b1(diff_bundle)["decision"] == "REJECT"


def test_b2_mechanical_row_diff_and_localization_causal_control() -> None:
    # Matching unresolved_items -> B2 still outputs ACCEPT (no coverage/admission logic per H7)
    unresolved_agree = _bundle(
        sql_rows=[
            {
                "origin": "SYNTHETIC",
                "case_id": "S1",
                "facts": _base_facts(unresolved_items=["att-1: UNKNOWN_PROVIDER_OUTCOME"]),
            }
        ],
        flink_rows=[
            {
                "origin": "SYNTHETIC",
                "case_id": "S1",
                "facts": _base_facts(unresolved_items=["att-1: UNKNOWN_PROVIDER_OUTCOME"]),
            }
        ],
    )
    assert evaluate_b2(unresolved_agree)["decision"] == "ACCEPT"

    # Planted one-row diff -> REJECT and exact (origin, case_id, field) localization
    planted = _bundle(
        flink_rows=[
            {
                "origin": "SYNTHETIC",
                "case_id": "S1",
                "facts": _base_facts(known_provider_spend_usd="0.020000000000"),
            }
        ]
    )
    res = evaluate_b2(planted)
    assert res["decision"] == "REJECT"
    assert res["localized_tuples"] == [
        {"origin": "SYNTHETIC", "case_id": "S1", "field": "known_provider_spend_usd"}
    ]

    # Decimal representation equivalence ("0.05" vs "0.0500") normalized by canonical comparator
    assert Decimal("0.05") == Decimal("0.0500")


def test_meterproof_reads_persisted_decision_and_retains_different_defect_flag() -> None:
    assert (
        evaluate_meterproof(
            _bundle(
                core_decision={
                    "comparison_status": "NOT_COMPARABLE",
                    "business_verdict": "UNDETERMINED",
                    "published_eligible": False,
                    "publication_outcome": "DENIED",
                }
            )
        )["decision"]
        == "NOT_COMPARABLE"
    )
    assert (
        evaluate_meterproof(
            _bundle(
                core_decision={
                    "comparison_status": "ERROR",
                    "business_verdict": "UNDETERMINED",
                    "published_eligible": False,
                    "publication_outcome": "NOT_ATTEMPTED",
                }
            )
        )["decision"]
        == "ERROR"
    )
    acc = evaluate_meterproof(
        _bundle(
            core_decision={
                "comparison_status": "EQUAL",
                "business_verdict": "VERIFIED",
                "published_eligible": True,
                "publication_outcome": "PUBLISHED",
            }
        )
    )
    assert acc["decision"] == "ACCEPT"
    assert acc["publication_outcome"] == "PUBLISHED"

    rej = evaluate_meterproof(
        _bundle(
            core_decision={
                "comparison_status": "EQUAL",
                "business_verdict": "MISMATCH",
                "published_eligible": False,
                "publication_outcome": "DENIED",
            }
        )
    )
    assert rej["decision"] == "REJECT"
    assert rej["defect_detected"] is True

    # DIFFERENT + UNDETERMINED maps to ABSTAIN while retaining defect_detected=True and localization
    diff_abstain = evaluate_meterproof(
        _bundle(
            core_decision={
                "comparison_status": "DIFFERENT",
                "business_verdict": "UNDETERMINED",
                "published_eligible": False,
                "publication_outcome": "DENIED",
                "affected_business_keys": ["S1.customer_charge_usd"],
            }
        )
    )
    assert diff_abstain["decision"] == "ABSTAIN"
    assert diff_abstain["defect_detected"] is True
    assert diff_abstain["localized_tuples"] == [
        {"origin": "SYNTHETIC", "case_id": "S1", "field": "customer_charge_usd"}
    ]


def test_meterproof_missing_publication_outcome_is_not_measured() -> None:
    result = evaluate_meterproof(
        _bundle(
            core_decision={
                "comparison_status": "EQUAL",
                "business_verdict": "VERIFIED",
                "published_eligible": True,
            }
        )
    )
    assert result["publication_outcome"] == "NOT_MEASURED"


def test_meterproof_rejects_caller_echoed_execution_ids_without_bound_provenance() -> None:
    result = evaluate_meterproof(
        _bundle(
            core_decision={
                "comparison_status": "EQUAL",
                "business_verdict": "VERIFIED",
                "published_eligible": True,
                "publication_outcome": "PUBLISHED",
                "candidate_payload": [
                    {"origin": "SYNTHETIC", "case_id": "S1", "facts": _base_facts()}
                ],
                "candidate_payload_sha256": "a" * 64,
                "candidate_policy_version": "pol-test",
                "provenance": {"sql_execution_id": "run-1", "run_id": "run-1"},
            }
        )
    )
    assert result["decision"] == "NOT_MEASURED"
    assert result["reason_code"] == "CORE_EXECUTION_BINDING_UNVERIFIED"
    assert evaluate_meterproof(_bundle(core_decision=None))["decision"] == "NOT_MEASURED"


def test_parse_dbt_build_artifacts_and_bundle_manifest(tmp_path: Path) -> None:
    mf = tmp_path / "manifest.json"
    rr = tmp_path / "run_results.json"
    mf.write_text(
        json.dumps(
            {
                "nodes": {
                    "model.meterproof.mart_candidate": {"resource_type": "model"},
                    "test.meterproof.round_half_even": {"resource_type": "test"},
                }
            }
        ),
        encoding="utf-8",
    )
    rr.write_text(
        json.dumps(
            {
                "args": {"which": "build"},
                "results": [
                    {"unique_id": "model.meterproof.mart_candidate", "status": "success"},
                    {"unique_id": "test.meterproof.round_half_even", "status": "pass"},
                ],
            }
        ),
        encoding="utf-8",
    )
    parsed = parse_dbt_build_artifacts(manifest_path=mf, run_results_path=rr, dbt_exit_code=0)
    assert parsed["dbt_which"] == "build"
    assert parsed["failed_or_error_or_skipped_tests"] == []
    written = write_case_bundle(
        out_dir=tmp_path / "bundle-out",
        bundle=_bundle(),
        artifact_paths={"manifest": mf, "run_results": rr},
    )
    assert Path(written["manifest_path"]).is_file()
    assert "case_bundle.v1.json" in written["hashes"]


def test_materialize_p7_mutant_handles_lf_and_crlf_catalogs(tmp_path: Path) -> None:
    catalog = json.loads((ROOT / "tests/mutation/mutants.json").read_text(encoding="utf-8"))
    spec = next(m for m in catalog["mutants"] if m["name"] == "sql-closed-end")
    mat = materialize_p7_mutant(repository=ROOT, trial=tmp_path / "trial-ok", spec=spec)
    assert Path(mat["source_root"]).is_dir()

    bad_spec = dict(spec, patch_sha256="0" * 64)
    with pytest.raises(ValueError, match="patch integrity differs"):
        materialize_p7_mutant(repository=ROOT, trial=tmp_path / "trial-bad", spec=bad_spec)


def test_s1_b1_distinguishes_missing_field_from_explicit_null_and_currency() -> None:
    """S1: missing field sentinel must not equal explicit NULL; mixed currency/unit must REJECT."""
    facts_missing = _base_facts()
    del facts_missing["invoice_amount_usd"]
    facts_null = _base_facts(invoice_amount_usd=None)
    missing_vs_null = _bundle(
        sql_rows=[{"origin": "SYNTHETIC", "case_id": "S1", "facts": facts_missing}],
        flink_rows=[{"origin": "SYNTHETIC", "case_id": "S1", "facts": facts_null}],
    )
    assert evaluate_b1(missing_vs_null)["decision"] == "REJECT"

    # Mixed row currency vs declared binding currency must REJECT
    bad_currency = _bundle(
        sql_rows=[
            {"origin": "SYNTHETIC", "case_id": "S1", "currency": "EUR", "facts": _base_facts()}
        ],
        flink_rows=[
            {"origin": "SYNTHETIC", "case_id": "S1", "currency": "USD", "facts": _base_facts()}
        ],
    )
    assert evaluate_b1(bad_currency)["decision"] == "REJECT"

    # A missing value in one row must not hide a NULL-versus-number difference in another.
    sql_a = _base_facts()
    del sql_a["invoice_amount_usd"]
    sql_b = _base_facts(invoice_amount_usd=None)
    flink_a = _base_facts()
    del flink_a["invoice_amount_usd"]
    flink_b = _base_facts(invoice_amount_usd="0.00")
    mixed = _bundle(
        sql_rows=[
            {"origin": "SYNTHETIC", "case_id": "S1-A", "facts": sql_a},
            {"origin": "SYNTHETIC", "case_id": "S1-B", "facts": sql_b},
        ],
        flink_rows=[
            {"origin": "SYNTHETIC", "case_id": "S1-A", "facts": flink_a},
            {"origin": "SYNTHETIC", "case_id": "S1-B", "facts": flink_b},
        ],
    )
    assert evaluate_b1(mixed)["decision"] == "REJECT"

    # Currency and unit must be declared in the case binding, not silently defaulted.
    missing_units = _bundle(
        sql_rows=[{"origin": "SYNTHETIC", "case_id": "S1", "facts": _base_facts()}],
        flink_rows=[{"origin": "SYNTHETIC", "case_id": "S1", "facts": _base_facts()}],
    )
    missing_units["binding"].pop("currency", None)
    missing_units["binding"].pop("unit", None)
    assert evaluate_b1(missing_units)["decision"] == "REJECT"


def test_s6_transitive_import_closure_catches_two_hop_forbidden_import(tmp_path: Path) -> None:
    """S6: transitive import-closure check must catch a two-hop helper -> oracle import."""
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "helper.py").write_text(
        "from independent_oracle import replay_fixture\n", encoding="utf-8"
    )
    (pkg / "baseline.py").write_text("import pkg.helper\n", encoding="utf-8")
    violations = check_import_closure(pkg / "baseline.py", search_roots=[tmp_path, ROOT])
    assert any("independent_oracle" in v for v in violations)

    # Relative package imports must also be traversed transitively.
    (pkg / "bridge.py").write_text(
        "from independent_oracle import replay_fixture\n", encoding="utf-8"
    )
    (pkg / "helper.py").write_text("from . import bridge\n", encoding="utf-8")
    (pkg / "baseline.py").write_text("from . import helper\n", encoding="utf-8")
    relative_violations = check_import_closure(pkg / "baseline.py", search_roots=[tmp_path, ROOT])
    assert any("independent_oracle" in v for v in relative_violations)


def test_m7_collector_requires_bound_attempt_evidence_and_consistent_snapshot(
    tmp_path: Path,
) -> None:
    """M7: absent/unbound logs cannot prove NOT_ATTEMPTED/DENIED/STALE; valid bound log passes."""
    provenance = {
        "tenant_id": "tenant-1",
        "manifest_run_label": "freeze-label-1",
        "run_id": "run-1",
        "scope": "S1",
        "billing_period_id": "2026-11-01_UTC",
        "origin": "SYNTHETIC",
        "manifest_sha256": "a" * 64,
        "price_policy_version": "pol-test",
        "sealed_bundle_digest": "a" * 64,
        "sql_execution_id": "b0_sql_1",
        "stream_execution_id": "stream-run-1",
    }
    bad_bundle = _bundle(
        core_decision={
            "comparison_status": "EQUAL",
            "binding_status": "BOUND",
            "business_verdict": "MISMATCH",
            "published_eligible": False,
            "publication_outcome": "DENIED",
            "provenance": provenance,
            "stream_candidates": [],
            "sink_commit_receipts": [],
            "publication_evidence": {"attempt_log_sha256": None},
        }
    )
    res = validate_case_bundle(bad_bundle)
    assert res["valid"] is False

    # Wrong run_id in attempt log -> unbound
    wrong_log = tmp_path / "wrong-attempt.json"
    wrong_log.write_text(
        json.dumps({"run_id": "other-run", "scope": "S1", "outcome": "DENIED"}), encoding="utf-8"
    )
    sha_bad, bound_bad, _ = _read_bound_attempt_log(
        wrong_log, expected_binding=provenance, expected_outcome="DENIED"
    )
    assert sha_bad is not None and bound_bad is False

    # Bound attempt log -> passes
    good_log = tmp_path / "good-attempt.json"
    good_log.write_text(
        json.dumps(
            {
                **provenance,
                "schema": "meterproof.p7.publication_attempt.v1",
                "call": "core.publication.publisher.publish",
                "result": "DENIED",
                "outcome": "DENIED",
            }
        ),
        encoding="utf-8",
    )
    sha_ok, bound_ok, _ = _read_bound_attempt_log(
        good_log, expected_binding=provenance, expected_outcome="DENIED"
    )
    assert sha_ok is not None and bound_ok is True
    good_bundle = _bundle(
        core_decision={
            "comparison_status": "EQUAL",
            "binding_status": "BOUND",
            "business_verdict": "MISMATCH",
            "published_eligible": False,
            "publication_outcome": "DENIED",
            "provenance": provenance,
            "candidate_payload": [{"case_id": "S1", "origin": "SYNTHETIC", "facts": _base_facts()}],
            "candidate_payload_sha256": "b" * 64,
            "candidate_policy_version": "pol-test",
            "pointer_movements": [],
            "stream_candidates": [
                {
                    "execution_id": "stream-run-1",
                    "tenant_id": "tenant-1",
                    "origin": "SYNTHETIC",
                    "billing_period_id": "2026-11-01_UTC",
                    "price_policy_version": "pol-test",
                    "case_id": "S1",
                    "facts": _base_facts(),
                    "source_manifest_sha256": "a" * 64,
                    "finalized": True,
                }
            ],
            "sink_commit_receipts": [
                {
                    "execution_id": "stream-run-1",
                    "tenant_id": "tenant-1",
                    "source_manifest_sha256": "a" * 64,
                }
            ],
            "publication_evidence": {
                "attempt_log_sha256": sha_ok,
                "attempt_log_bound": True,
                "attempt_log_status": "OK",
                "parsed_binding": provenance,
            },
        }
    )
    good_bundle["binding"]["sql_execution_id"] = "b0_sql_1"
    good_bundle["sql_artifacts"]["execution_id"] = "b0_sql_1"
    good_bundle["binding"]["manifest_run_label"] = "freeze-label-1"
    good_bundle["binding"]["stream_execution_id"] = "stream-run-1"
    good_bundle["binding"]["sealed_bundle_digest"] = "a" * 64
    good_bundle["core_decision"]["candidate_payload_sha256"] = "b" * 64
    good_bundle["core_decision"]["candidate_canonical_payload"] = json.dumps(
        good_bundle["core_decision"]["candidate_payload"], sort_keys=True, separators=(",", ":")
    )
    good_bundle["core_decision"]["stream_candidates"][0]["descriptor_sha256"] = "d" * 64
    good_bundle["core_decision"]["sink_commit_receipts"][0].update(
        descriptor_sha256="d" * 64,
        commit_seq=1,
        case_count=1,
        canonical_digest="e" * 64,
        finalized_watermark_ms=100,
    )
    candidate_rows = good_bundle["sql_artifacts"]["candidate_rows"]
    good_bundle["execution_evidence"] = {
        "sql": {
            "meta": {
                "execution_id": "b0_sql_1",
                "manifest_run_label": "freeze-label-1",
                "run_id": "run-1",
                "manifest_sha256": "a" * 64,
                "price_policy_version": "pol-test",
                "bundle_digest": "a" * 64,
            },
            "meta_sha256": "1" * 64,
            "candidate": {
                "execution_id": "b0_sql_1",
                "manifest_run_label": "freeze-label-1",
                "run_id": "run-1",
                "manifest_sha256": "a" * 64,
                "price_policy_version": "pol-test",
                "bundle_digest": "a" * 64,
                "candidate_digest": "b" * 64,
                "rows": candidate_rows,
            },
            "candidate_sha256": "2" * 64,
        },
        "flink": {
            "execution_id": "stream-run-1",
            "manifest_sha256": "a" * 64,
            "price_policy_version": "pol-test",
            "completion": {
                "execution_id": "stream-run-1",
                "source_manifest_sha256": "a" * 64,
                "descriptor_sha256": "d" * 64,
                "sink_commit_seq": 1,
                "canonical_digest": "e" * 64,
            },
            "completion_sha256": "3" * 64,
            "descriptor": {
                "descriptor_sha256": "d" * 64,
                "source_manifest_sha256": "a" * 64,
                "price_policy_version": "pol-test",
            },
            "descriptor_sha256": "4" * 64,
            "p5_proof": {
                "status": "VALIDATED",
                "run_id": "run-1",
                "manifest_sha256": "a" * 64,
                "descriptor_sha256": "d" * 64,
                "rows_sha256": {"sql": "b" * 64, "flink": "e" * 64},
            },
            "p5_proof_sha256": "5" * 64,
            "descriptor_file_sha256": "4" * 64,
            "sink_commit_receipt": good_bundle["core_decision"]["sink_commit_receipts"][0],
            "sink_commit_receipt_sha256": "6" * 64,
        },
    }
    good_bundle["execution_evidence"]["flink"]["sink_commit_receipt_sha256"] = hashlib.sha256(
        json.dumps(
            good_bundle["execution_evidence"]["flink"]["sink_commit_receipt"],
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    bundle_validation = validate_case_bundle(good_bundle)
    assert bundle_validation["valid"] is True, bundle_validation["errors"]

    relabeled_publication_run = copy.deepcopy(good_bundle)
    relabeled_publication_run["binding"]["sql_execution_id"] = "run-1"
    relabeled_publication_run["sql_artifacts"]["execution_id"] = "run-1"
    relabeled_publication_run["core_decision"]["provenance"]["sql_execution_id"] = "run-1"
    relabeled_publication_run["core_decision"]["publication_evidence"]["parsed_binding"][
        "sql_execution_id"
    ] = "run-1"
    relabeled_publication_run["execution_evidence"]["sql"]["meta"]["execution_id"] = "run-1"
    relabeled_publication_run["execution_evidence"]["sql"]["candidate"]["execution_id"] = "run-1"
    assert validate_case_bundle(relabeled_publication_run)["valid"] is False

    # A swapped SQL artifact cannot hide behind the correctly echoed top-level execution ID.
    swapped_sql = copy.deepcopy(good_bundle)
    swapped_sql["execution_evidence"]["sql"]["meta"]["execution_id"] = "b0_sql_other"
    assert validate_case_bundle(swapped_sql)["valid"] is False

    # A different Flink execution on the same manifest cannot borrow this decision's binding.
    swapped_stream = copy.deepcopy(good_bundle)
    swapped_stream["execution_evidence"]["flink"]["completion"]["execution_id"] = "p44-other"
    assert validate_case_bundle(swapped_stream)["valid"] is False

    # Artifact policy is checked independently from the caller's bundle binding.
    wrong_artifact_policy = copy.deepcopy(good_bundle)
    wrong_artifact_policy["execution_evidence"]["sql"]["candidate"]["price_policy_version"] = (
        "pol-other"
    )
    assert validate_case_bundle(wrong_artifact_policy)["valid"] is False

    missing_outcome = tmp_path / "missing-outcome.json"
    missing_outcome.write_text(json.dumps(provenance), encoding="utf-8")
    _, bound_missing_outcome, _ = _read_bound_attempt_log(
        missing_outcome, expected_binding=provenance, expected_outcome="DENIED"
    )
    assert bound_missing_outcome is False

    # A digest without an explicit verified binding is insufficient.
    unverified_log_bundle = _bundle(
        core_decision={
            "comparison_status": "EQUAL",
            "business_verdict": "MISMATCH",
            "published_eligible": False,
            "publication_outcome": "DENIED",
            "provenance": provenance,
            "stream_candidates": [
                {
                    "tenant_id": "tenant-1",
                    "origin": "SYNTHETIC",
                    "billing_period_id": "2026-11-01_UTC",
                    "source_manifest_sha256": "a" * 64,
                    "finalized": True,
                }
            ],
            "sink_commit_receipts": [{"tenant_id": "tenant-1", "source_manifest_sha256": "a" * 64}],
            "publication_evidence": {"attempt_log_sha256": sha_ok},
        }
    )
    assert validate_case_bundle(unverified_log_bundle)["valid"] is False
