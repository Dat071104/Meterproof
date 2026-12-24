"""Scripted, reproducible P5.4 MP-004 incident runner on the real stack."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import psycopg

from core.comparator import canonical_sha256
from core.publication.publisher import (
    PublicationDenied,
    StalePublication,
    begin_execution,
    publish,
    read_report,
)
from core.replay.isolated import replay_bundle
from tests.integration.stub_openrouter import StubOpenRouterServer, StubReply
from tools.meterproof.p4_candidate_lab import DSN as DEFAULT_DSN
from tools.meterproof.p5_execute import run_one
from tools.meterproof.p5_mp004_support import (
    bootstrap_clean_stack,
    build_ephemeral_clients,
    capture_and_seal,
    ingest_invoice_scope,
    make_api_app,
    post_and_drain,
)
from tools.meterproof.p5_mutation_adapter import replay_mutation_bundle
from tools.meterproof.p5_mutation_support import classify_trial, materialize_mutant
from tools.meterproof.p5_prepare import write
from tools.meterproof.p5_verify import verify_execution

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_PATH = ROOT / "tests/fixtures/p5_mp004/mp004_incident.json"
MUTANTS_CATALOG = ROOT / "tests/mutation/mutants.json"
P5_MUTANTS_CATALOG = ROOT / "tests/mutation/p5_mutants.json"
DEFAULT_JAR = Path(
    "D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/java-postcut-after/meterproof-flink-candidate-0.1.0.jar"
)
DEFAULT_WAVE_ROOT = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b")


def load_fixture(path: Path = FIXTURE_PATH) -> dict[str, Any]:
    """Load the deterministic SYNTHETIC MP-004 fixture."""
    return json.loads(path.read_text(encoding="utf-8"))


def canonical_business_digest(facts: dict[str, Any]) -> str:
    """Hash canonical business facts only, excluding declared runtime/provenance fields."""
    return canonical_sha256(facts)


def canonical_report_business_view(report: dict[str, Any]) -> dict[str, Any]:
    """Extract canonical business fields from a published read report (R8)."""
    excluded = {"published_at", "report_version_id", "source_manifest_sha256", "source_refs"}
    return {k: v for k, v in sorted(report.items()) if k not in excluded}


def _simulate_stub_calls(fixture: dict[str, Any]) -> dict[str, Any]:
    """Use loopback StubOpenRouterServer for Attempt A dropped response and Scope B timeout."""
    with StubOpenRouterServer() as stub:
        stub.state.queue(
            StubReply(
                status=200,
                generation_id=fixture["covered_billed"]["stub_ignored_header_generation_id"],
            )
        )
        stub.state.queue(StubReply(status=200, delay_before_headers=0.35))
        with httpx.Client(base_url=stub.base_url, timeout=0.5) as cli:
            r_a = cli.post(
                "/chat/completions",
                json={
                    "model": "test/one:free",
                    "messages": [{"role": "user", "content": "mp004-a"}],
                },
            )
            stub_header_a = r_a.headers.get("X-Generation-Id")
        timeout_raised = False
        with httpx.Client(base_url=stub.base_url, timeout=0.05) as cli:
            try:
                cli.post(
                    "/chat/completions",
                    json={
                        "model": "test/one:free",
                        "messages": [{"role": "user", "content": "mp004-timeout"}],
                    },
                )
            except httpx.ReadTimeout:
                timeout_raised = True
        if not timeout_raised:
            raise RuntimeError("expected deterministic stub timeout for scope (b)")
        return {
            "stub_calls": stub.state.call_count("/chat/completions"),
            "attempt_a_ignored_header": stub_header_a,
            "scope_b_timeout_observed": timeout_raised,
        }


def _assert_covered_healthy(
    decision: dict[str, Any], expected_facts: dict[str, Any], label: str
) -> None:
    if decision["comparison_status"] != "EQUAL":
        raise RuntimeError(f"{label} comparison not EQUAL: {decision['comparison_status']}")
    if decision["business_verdict"] != "VERIFIED" or not decision["published_eligible"]:
        raise RuntimeError(f"{label} verdict not VERIFIED/eligible: {decision}")
    cov = decision["coverage"]
    if not cov["passed"] or cov["unresolved_items"] or cov["source_exclusions"]:
        raise RuntimeError(f"{label} coverage not clean: {cov}")
    actual_facts = decision["diff"]["aggregates"]["sql"]["totals"]
    if Decimal(actual_facts["invoice_delta"]) != Decimal(0):
        raise RuntimeError(f"{label} invoice_delta nonzero: {actual_facts}")
    row_facts = decision["oracle_rows"][0]["facts"]
    if row_facts != expected_facts:
        raise RuntimeError(f"{label} facts differ: {row_facts} != {expected_facts}")


def run_mp004_incident(
    *,
    output_dir: Path,
    wave_root: Path = DEFAULT_WAVE_ROOT,
    jar_path: Path = DEFAULT_JAR,
    dsn: str = DEFAULT_DSN,
    connector: str = "meterproof-wave07b-connector",
    slot: str = "meterproof_wave07b_slot",
    bootstrap_stack: bool = True,
    fixture_path: Path = FIXTURE_PATH,
) -> dict[str, Any]:
    """Execute full P5.4 MP-004 incident (Scope B timeout + Scope A V0/mutant/V1/CAS)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    wave_root.mkdir(parents=True, exist_ok=True)
    os.environ["METERPROOF_P5_ARTIFACTS"] = str(wave_root)
    os.environ["METERPROOF_MUTATION_SMOKE"] = "1"
    ledger_path = wave_root / "cut-ledger.sqlite3"
    os.environ["METERPROOF_P4_CUT_REGISTRY"] = str(ledger_path)
    os.environ["METERPROOF_P5_DATABASE_URL"] = dsn
    os.environ["METERPROOF_DATABASE_URL"] = dsn.replace("postgresql://", "postgresql+psycopg://", 1)
    os.environ["METERPROOF_P5_CONNECTOR"] = connector
    os.environ["METERPROOF_P5_SLOT"] = slot

    if bootstrap_stack:
        bootstrap_clean_stack(
            root=ROOT,
            wave_root=wave_root,
            dsn=dsn,
            connector=connector,
            slot=slot,
            ledger_path=ledger_path,
            logs_dir=output_dir / "stack-logs",
        )

    fixture = load_fixture(fixture_path)
    stub_evidence = _simulate_stub_calls(fixture)
    period = fixture["billing_period"]
    policy = fixture["price_policy"]
    jar_sha = hashlib.sha256(jar_path.read_bytes()).hexdigest()
    code_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()

    # --- Scope (b): GENUINE TIMEOUT ---
    sb = fixture["genuine_timeout"]
    sb_dir = output_dir / "scope-b-timeout"
    sb_dir.mkdir(parents=True, exist_ok=True)
    sb_tokens = build_ephemeral_clients(
        sb_dir / "api-clients.json", sb["tenant_id"], sb["provider_binding"]
    )
    app_b = make_api_app(sb_dir / "api-clients.json")
    with psycopg.connect(dsn) as db:
        db.execute(
            "INSERT INTO meterproof.price_policies(tenant_id,price_policy_version,currency,"
            "unit_price_usd,rounding_mode,effective_from) VALUES (%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT DO NOTHING",
            (
                sb["tenant_id"],
                policy["price_policy_version"],
                policy["currency"],
                policy["unit_price_usd"],
                policy["rounding_mode"],
                policy["effective_from"],
            ),
        )
    sb_ids = []
    for item in sb["receipts"]:
        post_and_drain(app_b, sb_tokens[item["token_role"]], item["body"])
        sb_ids.append(item["body"]["source_receipt_id"])
    sb_inv = ingest_invoice_scope(
        dsn=dsn, tenant_id=sb["tenant_id"], invoice_spec=sb["invoice"], work_dir=sb_dir
    )
    sb_ids.extend(r["source_receipt_id"] for r in sb_inv)
    sb_cut = capture_and_seal(
        dsn=dsn,
        root=ROOT,
        directory=sb_dir,
        tenant_id=sb["tenant_id"],
        case_id=sb["case_id"],
        billing_period=period,
        price_policy_version=policy["price_policy_version"],
        as_known_at=sb["as_known_at"],
        receipt_ids=sb_ids,
        jar=jar_path,
        connector=connector,
        run_label="mp004-scope-b",
    )
    with psycopg.connect(dsn) as db:
        sb_run_id = begin_execution(db, sb_cut["manifest"], sb["case_id"])
    sb_batch = replay_bundle(sb_dir / "sealed", ROOT, dsn, sb_dir / "sql-replay", run_id=sb_run_id)
    write(sb_dir / "batch.json", sb_batch)
    sb_flink = run_one(
        sb_dir,
        batch=sb_batch,
        jar_path=jar_path,
        artifact_root=wave_root,
        dsn=dsn,
        connector_name=connector,
        slot_name=slot,
    )
    with psycopg.connect(dsn) as db:
        sb_decision = verify_execution(
            directory=sb_dir,
            run=sb_dir / sb_flink["execution_id"],
            jar=jar_path,
            connection=db,
            candidate=sb_batch,
            run_id=sb_run_id,
            scope=sb["case_id"],
        )
        sb_publish_denied = False
        try:
            publish(db, tenant_id=sb["tenant_id"], run_id=sb_run_id, scope=sb["case_id"])
        except PublicationDenied:
            sb_publish_denied = True
        sb_counts = db.execute(
            "SELECT (SELECT count(*) FROM meterproof.report_versions WHERE tenant_id=%s),"
            "(SELECT pointer_version FROM meterproof.report_pointers WHERE tenant_id=%s)",
            (sb["tenant_id"], sb["tenant_id"]),
        ).fetchone()
    if (
        sb_decision["comparison_status"] != "EQUAL"
        or sb_decision["business_verdict"] != "UNDETERMINED"
        or sb_decision["published_eligible"]
        or not sb_publish_denied
        or sb_counts != (0, 0)
    ):
        raise RuntimeError(f"Scope (b) failed timeout abstention checks: {sb_decision}")
    if sb_decision["oracle_rows"][0]["facts"] != sb["expected_facts"]:
        raise RuntimeError("Scope (b) facts mismatch")

    # --- Scope (a): COVERED BILLED ---
    sa = fixture["covered_billed"]
    sa_dir = output_dir / "scope-a-covered"
    v0_dir = sa_dir / "v0"
    v0_dir.mkdir(parents=True, exist_ok=True)
    sa_tokens = build_ephemeral_clients(
        sa_dir / "api-clients.json", sa["tenant_id"], sa["provider_binding"]
    )
    app_a = make_api_app(sa_dir / "api-clients.json")
    with psycopg.connect(dsn) as db:
        db.execute(
            "INSERT INTO meterproof.price_policies(tenant_id,price_policy_version,currency,"
            "unit_price_usd,rounding_mode,effective_from) VALUES (%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT DO NOTHING",
            (
                sa["tenant_id"],
                policy["price_policy_version"],
                policy["currency"],
                policy["unit_price_usd"],
                policy["rounding_mode"],
                policy["effective_from"],
            ),
        )
    v0_ids = []
    dup_receipt: dict[str, Any] | None = None
    for item in sa["receipts_v0"]:
        post_and_drain(app_a, sa_tokens[item["token_role"]], item["body"])
        v0_ids.append(item["body"]["source_receipt_id"])
        if item["body"]["source_event_id"] == sa["duplicate_source_event_id"]:
            dup_receipt = item["body"]
            api_dup = post_and_drain(
                app_a, sa_tokens[item["token_role"]], item["body"], expect_duplicate=True
            )
    if dup_receipt is None:
        raise RuntimeError("duplicate target missing")
    sa_inv = ingest_invoice_scope(
        dsn=dsn, tenant_id=sa["tenant_id"], invoice_spec=sa["invoice"], work_dir=v0_dir
    )
    v0_ids.extend(r["source_receipt_id"] for r in sa_inv)
    v0_cut = capture_and_seal(
        dsn=dsn,
        root=ROOT,
        directory=v0_dir,
        tenant_id=sa["tenant_id"],
        case_id=sa["case_id"],
        billing_period=period,
        price_policy_version=policy["price_policy_version"],
        as_known_at=sa["v0_as_known_at"],
        receipt_ids=v0_ids,
        jar=jar_path,
        connector=connector,
        run_label="mp004-v0",
        duplicate_event_id=sa["duplicate_source_event_id"],
    )

    # R5 step 1 & 2: begin V0 at fence 0, finalize, publish V0, persist V0 bytes & pointer version 1
    with psycopg.connect(dsn) as db:
        v0_run_id = begin_execution(db, v0_cut["manifest"], sa["case_id"])
    v0_batch = replay_bundle(v0_dir / "sealed", ROOT, dsn, v0_dir / "sql-replay", run_id=v0_run_id)
    write(v0_dir / "batch.json", v0_batch)
    v0_flink = run_one(
        v0_dir,
        batch=v0_batch,
        jar_path=jar_path,
        artifact_root=wave_root,
        dsn=dsn,
        connector_name=connector,
        slot_name=slot,
    )
    with psycopg.connect(dsn) as db:
        v0_decision = verify_execution(
            directory=v0_dir,
            run=v0_dir / v0_flink["execution_id"],
            jar=jar_path,
            connection=db,
            candidate=v0_batch,
            run_id=v0_run_id,
            scope=sa["case_id"],
        )
        _assert_covered_healthy(v0_decision, sa["expected_v0_facts"], "V0")
        v0_report = publish(db, tenant_id=sa["tenant_id"], run_id=v0_run_id, scope=sa["case_id"])
        v0_bytes = json.dumps(
            read_report(db, sa["tenant_id"], v0_report["report_version_id"]), sort_keys=True
        )
        ptr_v1 = db.execute(
            "SELECT pointer_version FROM meterproof.report_pointers WHERE tenant_id=%s AND scope=%s",
            (sa["tenant_id"], sa["case_id"]),
        ).fetchone()
        dup_audit_rows = db.execute(
            "SELECT disposition, count(*) FROM meterproof_stream.raw_delivery_audit "
            "WHERE execution_id=%s GROUP BY disposition ORDER BY disposition",
            (v0_flink["execution_id"],),
        ).fetchall()
    if ptr_v1 != (1,):
        raise RuntimeError(f"expected pointer version 1 after V0 publish, got {ptr_v1}")

    # R5 step 3: append late correction and seal child V1 bundle, retaining V0's bundle untouched
    corr = sa["late_correction"]
    post_and_drain(app_a, sa_tokens[corr["token_role"]], corr["body"])
    v0_after_corr = replay_bundle(v0_dir / "sealed", ROOT, dsn, v0_dir / "sql-replay-after-corr")
    if v0_after_corr["candidate_digest"] != v0_batch["candidate_digest"]:
        raise RuntimeError("V0 sealed cut changed after appending late correction")

    v1_dir = sa_dir / "v1"
    v1_ids = [*v0_ids, corr["body"]["source_receipt_id"]]
    v1_cut = capture_and_seal(
        dsn=dsn,
        root=ROOT,
        directory=v1_dir,
        tenant_id=sa["tenant_id"],
        case_id=sa["case_id"],
        billing_period=period,
        price_policy_version=policy["price_policy_version"],
        as_known_at=sa["v1_as_known_at"],
        receipt_ids=v1_ids,
        jar=jar_path,
        connector=connector,
        run_label="mp004-v1",
        parent_bundle_digest=v0_cut["bundle_digest"],
    )

    # R5 step 4: capture fence 1 for BOTH mutant_run and healthy v1_run before computation
    with psycopg.connect(dsn) as db:
        mutant_run_id = begin_execution(db, v1_cut["manifest"], sa["case_id"])
        v1_run_id = begin_execution(db, v1_cut["manifest"], sa["case_id"])

    # R5 step 5: single-path SQL mutant through external materialized copy
    specs = [
        *json.loads(P5_MUTANTS_CATALOG.read_text(encoding="utf-8"))["mutants"],
        *json.loads(MUTANTS_CATALOG.read_text(encoding="utf-8"))["mutants"],
    ]
    mutant_spec = next(s for s in specs if s["name"] == sa["mutant_spec_name"])
    mut_trial = sa_dir / "mutant-trial"
    mat = materialize_mutant(repository=ROOT, trial=mut_trial, spec=mutant_spec)
    mut_cand = replay_mutation_bundle(
        v1_dir / "sealed",
        Path(mat["source_root"]),
        dsn,
        mut_trial / "sql-replay",
        source_root=ROOT,
        run_id=mutant_run_id,
    )
    write(v1_dir / "mutant-batch.json", mut_cand)
    mut_flink = run_one(
        v1_dir,
        batch=mut_cand,
        jar_path=jar_path,
        artifact_root=wave_root,
        dsn=dsn,
        connector_name=connector,
        slot_name=slot,
    )
    with psycopg.connect(dsn) as db:
        mut_decision = verify_execution(
            directory=v1_dir,
            run=v1_dir / mut_flink["execution_id"],
            jar=jar_path,
            connection=db,
            candidate=mut_cand,
            run_id=mutant_run_id,
            scope=sa["case_id"],
            mutation_parent_root=ROOT,
        )
        mut_publish_denied = False
        try:
            publish(db, tenant_id=sa["tenant_id"], run_id=mutant_run_id, scope=sa["case_id"])
        except PublicationDenied:
            mut_publish_denied = True
        mut_counts = db.execute(
            "SELECT (SELECT count(*) FROM meterproof.report_versions WHERE tenant_id=%s),"
            "(SELECT pointer_version FROM meterproof.report_pointers WHERE tenant_id=%s AND scope=%s)",
            (sa["tenant_id"], sa["tenant_id"], sa["case_id"]),
        ).fetchone()
    mut_status = classify_trial(
        execution_error=None,
        proof_status=mut_decision["proof"]["status"],
        comparison=mut_decision["comparison_status"],
        keys=mut_decision["affected_business_keys"],
        has_slice="failure_slice" in mut_decision,
    )
    if (
        mut_status != "KILLED"
        or mut_decision["business_verdict"] != "UNDETERMINED"
        or not mut_publish_denied
        or mut_counts != (1, 1)
    ):
        raise RuntimeError(f"Mutant trial failed expected denial/slice: {mut_decision}")

    # R5 step 6: healthy V1 computation and CAS publication under stored fence 1
    v1_batch = replay_bundle(v1_dir / "sealed", ROOT, dsn, v1_dir / "sql-replay", run_id=v1_run_id)
    write(v1_dir / "batch.json", v1_batch)
    v1_flink = run_one(
        v1_dir,
        batch=v1_batch,
        jar_path=jar_path,
        artifact_root=wave_root,
        dsn=dsn,
        connector_name=connector,
        slot_name=slot,
    )
    with psycopg.connect(dsn) as db:
        v1_decision = verify_execution(
            directory=v1_dir,
            run=v1_dir / v1_flink["execution_id"],
            jar=jar_path,
            connection=db,
            candidate=v1_batch,
            run_id=v1_run_id,
            scope=sa["case_id"],
        )
        _assert_covered_healthy(v1_decision, sa["expected_v1_facts"], "V1")
        v1_report = publish(db, tenant_id=sa["tenant_id"], run_id=v1_run_id, scope=sa["case_id"])

        # R5 step 7: stale-fence republish of same completed V1 execution must fail closed
        stale_refused = False
        try:
            publish(db, tenant_id=sa["tenant_id"], run_id=v1_run_id, scope=sa["case_id"])
        except StalePublication:
            stale_refused = True
        final_counts = db.execute(
            "SELECT (SELECT count(*) FROM meterproof.report_versions WHERE tenant_id=%s),"
            "(SELECT pointer_version FROM meterproof.report_pointers WHERE tenant_id=%s AND scope=%s)",
            (sa["tenant_id"], sa["tenant_id"], sa["case_id"]),
        ).fetchone()

        # R5 step 8: read V0 by original version ID and compare bytes identically
        v0_reread_bytes = json.dumps(
            read_report(db, sa["tenant_id"], v0_report["report_version_id"]), sort_keys=True
        )
        sb_final_counts = db.execute(
            "SELECT (SELECT count(*) FROM meterproof.report_versions WHERE tenant_id=%s),"
            "(SELECT pointer_version FROM meterproof.report_pointers WHERE tenant_id=%s)",
            (sb["tenant_id"], sb["tenant_id"]),
        ).fetchone()
    if not stale_refused or final_counts != (2, 2):
        raise RuntimeError(f"R5 step 7 failed: stale={stale_refused}, counts={final_counts}")
    if v0_reread_bytes != v0_bytes:
        raise RuntimeError("V0 report bytes mutated after V1 publish")
    if sb_final_counts != (0, 0):
        raise RuntimeError("Scope (b) state changed during Scope (a) execution")

    summary = {
        "schema": "meterproof.p5.mp004-summary.v1",
        "origin": "SYNTHETIC",
        "code_sha": code_sha,
        "jar_sha256": jar_sha,
        "stub_evidence": stub_evidence,
        "duplicate_delivery": {
            "api_duplicate": api_dup,
            "cdc_reconciliation_duplicates": v0_cut["reconciliation"]["duplicates"],
            "raw_delivery_audit_counts": [list(row) for row in dup_audit_rows],
        },
        "scope_a_covered": {
            "tenant_id": sa["tenant_id"],
            "case_id": sa["case_id"],
            "v0": {
                "run_id": v0_run_id,
                "execution_id": v0_flink["execution_id"],
                "manifest_sha256": v0_cut["manifest"]["manifest_sha256"],
                "bundle_digest": v0_cut["bundle_digest"],
                "descriptor_sha256": v0_cut["descriptor"]["descriptor_sha256"],
                "report_version_id": v0_report["report_version_id"],
                "business_facts": v0_decision["oracle_rows"][0]["facts"],
                "business_digest": canonical_business_digest(
                    v0_decision["oracle_rows"][0]["facts"]
                ),
                "report_business_view": canonical_report_business_view(v0_report),
                "report_business_digest": canonical_sha256(
                    canonical_report_business_view(v0_report)
                ),
                "comparison_status": v0_decision["comparison_status"],
                "business_verdict": v0_decision["business_verdict"],
                "runtime_metadata": {
                    "postgres_snapshot": v0_cut["descriptor"]["postgres_snapshot"],
                    "postgres_lsn": v0_cut["descriptor"]["postgres_lsn"],
                    "offsets": v0_cut["descriptor"]["offsets"],
                    "topics": v0_cut["descriptor"]["topics"],
                    "published_at": v0_report["published_at"],
                },
            },
            "mutant": {
                "name": mutant_spec["name"],
                "run_id": mutant_run_id,
                "execution_id": mut_flink["execution_id"],
                "patch_sha256": mat["patch_sha256"],
                "executed_file_sha256": mat["executed_file_sha256"],
                "executed_tree_sha256": mat["executed_tree_sha256"],
                "comparison_status": mut_decision["comparison_status"],
                "business_verdict": mut_decision["business_verdict"],
                "affected_business_keys": mut_decision["affected_business_keys"],
                "diff_business_digest": mut_decision["diff"]["business_diff_sha256"],
                "diff": mut_decision["diff"],
                "failure_slice": mut_decision["failure_slice"],
                "publication_blocked": mut_publish_denied,
                "status": mut_status,
            },
            "v1": {
                "run_id": v1_run_id,
                "execution_id": v1_flink["execution_id"],
                "manifest_sha256": v1_cut["manifest"]["manifest_sha256"],
                "bundle_digest": v1_cut["bundle_digest"],
                "parent_bundle_digest": v0_cut["bundle_digest"],
                "descriptor_sha256": v1_cut["descriptor"]["descriptor_sha256"],
                "report_version_id": v1_report["report_version_id"],
                "business_facts": v1_decision["oracle_rows"][0]["facts"],
                "business_digest": canonical_business_digest(
                    v1_decision["oracle_rows"][0]["facts"]
                ),
                "report_business_view": canonical_report_business_view(v1_report),
                "report_business_digest": canonical_sha256(
                    canonical_report_business_view(v1_report)
                ),
                "comparison_status": v1_decision["comparison_status"],
                "business_verdict": v1_decision["business_verdict"],
                "stale_republish_refused": stale_refused,
                "v0_bytes_unchanged": v0_reread_bytes == v0_bytes,
                "final_report_count": final_counts[0],
                "final_pointer_version": final_counts[1],
                "runtime_metadata": {
                    "postgres_snapshot": v1_cut["descriptor"]["postgres_snapshot"],
                    "postgres_lsn": v1_cut["descriptor"]["postgres_lsn"],
                    "offsets": v1_cut["descriptor"]["offsets"],
                    "topics": v1_cut["descriptor"]["topics"],
                    "published_at": v1_report["published_at"],
                },
            },
        },
        "scope_b_timeout": {
            "tenant_id": sb["tenant_id"],
            "case_id": sb["case_id"],
            "run_id": sb_run_id,
            "execution_id": sb_flink["execution_id"],
            "manifest_sha256": sb_cut["manifest"]["manifest_sha256"],
            "bundle_digest": sb_cut["bundle_digest"],
            "descriptor_sha256": sb_cut["descriptor"]["descriptor_sha256"],
            "business_facts": sb_decision["oracle_rows"][0]["facts"],
            "business_digest": canonical_business_digest(sb_decision["oracle_rows"][0]["facts"]),
            "comparison_status": sb_decision["comparison_status"],
            "business_verdict": sb_decision["business_verdict"],
            "published_eligible": sb_decision["published_eligible"],
            "publication_blocked": sb_publish_denied,
            "final_report_count": sb_final_counts[0],
            "final_pointer_version": sb_final_counts[1],
        },
    }
    write(output_dir / "mp004-summary.json", summary)
    return summary


def compare_clean_reproductions(first: dict[str, Any], second: dict[str, Any]) -> dict[str, Any]:
    """Compare canonical business facts and digests across two clean-stack runs (E4/R8)."""
    pairs = [
        (
            "v0_facts",
            first["scope_a_covered"]["v0"]["business_facts"],
            second["scope_a_covered"]["v0"]["business_facts"],
        ),
        (
            "v0_digest",
            first["scope_a_covered"]["v0"]["business_digest"],
            second["scope_a_covered"]["v0"]["business_digest"],
        ),
        (
            "v0_report_view",
            first["scope_a_covered"]["v0"]["report_business_view"],
            second["scope_a_covered"]["v0"]["report_business_view"],
        ),
        (
            "mutant_keys",
            first["scope_a_covered"]["mutant"]["affected_business_keys"],
            second["scope_a_covered"]["mutant"]["affected_business_keys"],
        ),
        (
            "mutant_diff_digest",
            first["scope_a_covered"]["mutant"]["diff_business_digest"],
            second["scope_a_covered"]["mutant"]["diff_business_digest"],
        ),
        (
            "v1_facts",
            first["scope_a_covered"]["v1"]["business_facts"],
            second["scope_a_covered"]["v1"]["business_facts"],
        ),
        (
            "v1_digest",
            first["scope_a_covered"]["v1"]["business_digest"],
            second["scope_a_covered"]["v1"]["business_digest"],
        ),
        (
            "v1_report_view",
            first["scope_a_covered"]["v1"]["report_business_view"],
            second["scope_a_covered"]["v1"]["report_business_view"],
        ),
        (
            "timeout_facts",
            first["scope_b_timeout"]["business_facts"],
            second["scope_b_timeout"]["business_facts"],
        ),
        (
            "timeout_digest",
            first["scope_b_timeout"]["business_digest"],
            second["scope_b_timeout"]["business_digest"],
        ),
    ]
    mismatches = [name for name, a, b in pairs if a != b]
    if mismatches:
        raise RuntimeError(f"Clean reproduction business mismatch: {mismatches}")
    return {
        "equal": True,
        "checked_fields": [name for name, _, _ in pairs],
        "v0_business_digest": first["scope_a_covered"]["v0"]["business_digest"],
        "mutant_diff_business_digest": first["scope_a_covered"]["mutant"]["diff_business_digest"],
        "v1_business_digest": first["scope_a_covered"]["v1"]["business_digest"],
        "timeout_business_digest": first["scope_b_timeout"]["business_digest"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--wave-root", type=Path, default=DEFAULT_WAVE_ROOT)
    parser.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    parser.add_argument("--dsn", default=DEFAULT_DSN)
    parser.add_argument("--connector", default="meterproof-wave07b-connector")
    parser.add_argument("--slot", default="meterproof_wave07b_slot")
    parser.add_argument("--no-bootstrap", action="store_true")
    args = parser.parse_args(argv)
    summary = run_mp004_incident(
        output_dir=args.output_dir,
        wave_root=args.wave_root,
        jar_path=args.jar,
        dsn=args.dsn,
        connector=args.connector,
        slot=args.slot,
        bootstrap_stack=not args.no_bootstrap,
    )
    print(
        "MP004 COMPLETE",
        summary["scope_a_covered"]["v0"]["business_digest"],
        summary["scope_a_covered"]["mutant"]["diff_business_digest"],
        summary["scope_a_covered"]["v1"]["business_digest"],
        summary["scope_b_timeout"]["business_digest"],
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
