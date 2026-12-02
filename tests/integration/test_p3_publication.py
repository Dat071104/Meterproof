"""Publication must fail closed before any candidate can move a pointer."""

import pytest
from conftest import DATABASE_URL

from core.publication.publisher import PublicationDenied, publish


def test_missing_execution_cannot_publish():
    import psycopg

    with psycopg.connect(DATABASE_URL) as db, pytest.raises(PublicationDenied):
        publish(db, tenant_id="missing-synthetic", run_id="missing", scope="P3-F1")


def test_t05_t06_real_replay_publication_and_history(api_harness):
    import json
    from pathlib import Path
    from uuid import uuid4

    import jsonschema  # type: ignore[import-untyped]
    import psycopg
    from p3_support import ROOT, freeze, oracle_for, seed

    from core.publication.publisher import (
        StalePublication,
        begin_execution,
        read_report,
        rollback_report,
    )
    from core.publication.verification import finalize_execution
    from core.replay.isolated import load_verified_snapshot, replay_bundle

    artifacts = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/p34") / uuid4().hex
    artifacts.mkdir(parents=True)
    population = seed(api_harness, artifacts)
    bundle = artifacts / "v1"
    frozen, digest = freeze(population, bundle)
    snapshot = load_verified_snapshot(bundle, ROOT)
    with psycopg.connect(DATABASE_URL) as db:
        run1 = begin_execution(db, frozen.manifest, "P3-F1")
        older = begin_execution(db, frozen.manifest, "P3-F1")
    candidate = replay_bundle(bundle, ROOT, DATABASE_URL, artifacts, run_id=run1)
    with psycopg.connect(DATABASE_URL) as db:
        decision = finalize_execution(db, snapshot, candidate, run1, "P3-F1", oracle_for(snapshot))
        assert decision["published_eligible"]
        first = publish(db, tenant_id=population["tenant"], run_id=run1, scope="P3-F1")
    jsonschema.Draft202012Validator(
        json.loads(
            (ROOT / "contracts/jsonschema/published_read_report.v1.schema.json").read_bytes()
        ),
        format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER,
    ).validate(first)
    first_bytes = json.dumps(first, sort_keys=True)
    # The older computation already captured fence0; it finishes after publication.
    older_candidate = replay_bundle(bundle, ROOT, DATABASE_URL, artifacts, run_id=older)
    with psycopg.connect(DATABASE_URL) as db:
        finalize_execution(db, snapshot, older_candidate, older, "P3-F1", oracle_for(snapshot))
        with pytest.raises(StalePublication):
            publish(db, tenant_id=population["tenant"], run_id=older, scope="P3-F1")
        assert db.execute(
            "SELECT count(*) FROM meterproof.report_versions WHERE tenant_id=%s",
            (population["tenant"],),
        ).fetchone() == (1,)
    a = next(r for r in population["receipts"] if r["source_kind"] == "PROVIDER")
    correction = dict(
        a,
        source_receipt_id=uuid4().hex,
        source_event_id=uuid4().hex,
        first_observed_at="2026-11-30T23:00:00Z",
        known_provider_cost_usd="0.002",
    )
    assert api_harness.post("provider", correction).status_code == 201
    from services.durable_worker.worker import process_event_once

    assert process_event_once(
        tenant_id=population["tenant"],
        source_kind="PROVIDER",
        source_event_id=correction["source_event_id"],
    )
    population["ids"].append(correction["source_receipt_id"])
    old_cut_after_correction = replay_bundle(bundle, ROOT, DATABASE_URL, artifacts)
    assert old_cut_after_correction["candidate_digest"] == candidate["candidate_digest"]
    bundle2 = artifacts / "v2"
    frozen2, _ = freeze(population, bundle2, parent=digest)
    snapshot2 = load_verified_snapshot(bundle2, ROOT)
    with psycopg.connect(DATABASE_URL) as db:
        run2 = begin_execution(db, frozen2.manifest, "P3-F1")
    candidate2 = replay_bundle(bundle2, ROOT, DATABASE_URL, artifacts, run_id=run2)
    with psycopg.connect(DATABASE_URL) as db:
        assert finalize_execution(db, snapshot2, candidate2, run2, "P3-F1", oracle_for(snapshot2))[
            "published_eligible"
        ]
        second = publish(db, tenant_id=population["tenant"], run_id=run2, scope="P3-F1")
        assert second["known_provider_spend_usd"] == "0.012000000000"
        assert (
            json.dumps(
                read_report(db, population["tenant"], first["report_version_id"]), sort_keys=True
            )
            == first_bytes
        )
    # Test-only SQL mutant is sealed under the same policy; integrity remains enabled.
    mutant_bundle = artifacts / "sql-mutant"
    mutant_manifest, _ = freeze(population, mutant_bundle, mutant=True)
    mutant_snapshot = load_verified_snapshot(mutant_bundle, ROOT)
    with psycopg.connect(DATABASE_URL) as db:
        mutant_run = begin_execution(db, mutant_manifest.manifest, "P3-F1")
    mutant = replay_bundle(mutant_bundle, ROOT, DATABASE_URL, artifacts, run_id=mutant_run)
    with psycopg.connect(DATABASE_URL) as db:
        failure = finalize_execution(
            db, mutant_snapshot, mutant, mutant_run, "P3-F1", oracle_for(mutant_snapshot)
        )
        assert failure["comparison_status"] == "DIFFERENT"
        assert failure["affected_business_keys"] == [
            "billable_units",
            "customer_charge_usd",
            "invoice_delta",
        ]
        with pytest.raises(PublicationDenied):
            publish(db, tenant_id=population["tenant"], run_id=mutant_run, scope="P3-F1")
        assert db.execute(
            "SELECT count(*) FROM meterproof.report_versions WHERE tenant_id=%s",
            (population["tenant"],),
        ).fetchone() == (2,)
        with pytest.raises(PublicationDenied, match="older"):
            rollback_report(
                db,
                tenant_id=population["tenant"],
                scope="P3-F1",
                billing_period_id=frozen.manifest["billing_period_id"],
                origin="SYNTHETIC",
                target_version=second["report_version_id"],
                expected_version=2,
            )
        assert (
            rollback_report(
                db,
                tenant_id=population["tenant"],
                scope="P3-F1",
                billing_period_id=frozen.manifest["billing_period_id"],
                origin="SYNTHETIC",
                target_version=first["report_version_id"],
                expected_version=2,
            )
            == 3
        )
        with pytest.raises(PublicationDenied, match="older"):
            rollback_report(
                db,
                tenant_id=population["tenant"],
                scope="P3-F1",
                billing_period_id=frozen.manifest["billing_period_id"],
                origin="SYNTHETIC",
                target_version=second["report_version_id"],
                expected_version=3,
            )
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState), db.transaction():
            db.execute(
                "UPDATE meterproof.report_pointers SET current_report_version_id=%s, "
                "pointer_version=pointer_version+1,movement_kind='ROLLBACK' WHERE tenant_id=%s",
                (second["report_version_id"], population["tenant"]),
            )
        with pytest.raises(StalePublication):
            publish(db, tenant_id=population["tenant"], run_id=run2, scope="P3-F1")
        assert db.execute(
            "SELECT count(*) FROM meterproof.pointer_movements WHERE tenant_id=%s",
            (population["tenant"],),
        ).fetchone() == (3,)
    (artifacts / "receipt.json").write_text(
        json.dumps(
            {
                "v1": first,
                "v2": second,
                "mutant_failure": failure,
                "initial_bundle_digest": digest,
                "old_cut_after_correction_digest": old_cut_after_correction["candidate_digest"],
            },
            indent=2,
        )
    )


@pytest.mark.parametrize("abort_winner", [False, True])
def test_t09_two_connections_block_then_commit_or_abort(api_harness, abort_winner):
    import json
    import time
    from concurrent.futures import ThreadPoolExecutor
    from pathlib import Path
    from threading import Event
    from uuid import uuid4

    import psycopg
    from p3_support import ROOT, freeze, oracle_for, seed

    from core.publication.publisher import StalePublication, begin_execution
    from core.publication.verification import finalize_execution
    from core.replay.isolated import load_verified_snapshot, replay_bundle

    artifacts = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/p34-races") / uuid4().hex
    artifacts.mkdir(parents=True)
    population = seed(api_harness, artifacts)
    bundle = artifacts / "bundle"
    frozen, _ = freeze(population, bundle)
    snapshot = load_verified_snapshot(bundle, ROOT)
    with psycopg.connect(DATABASE_URL) as db:
        runs = [begin_execution(db, frozen.manifest, "P3-F1") for _ in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        candidates = list(
            pool.map(
                lambda run: replay_bundle(bundle, ROOT, DATABASE_URL, artifacts, run_id=run), runs
            )
        )
    with psycopg.connect(DATABASE_URL) as db:
        for run, candidate in zip(runs, candidates, strict=True):
            assert finalize_execution(db, snapshot, candidate, run, "P3-F1", oracle_for(snapshot))[
                "published_eligible"
            ]
    held, release, waiting = Event(), Event(), Event()
    pid = []

    class WinnerAbort(Exception):
        pass

    def winner():
        try:
            with psycopg.connect(DATABASE_URL) as db, db.transaction():
                assert db.execute("SHOW transaction_isolation").fetchone() == ("read committed",)
                result = publish(db, tenant_id=population["tenant"], run_id=runs[0], scope="P3-F1")
                held.set()
                assert release.wait(10)
                if abort_winner:
                    raise WinnerAbort
                return result
        except WinnerAbort:
            return "aborted"

    def waiter():
        assert held.wait(10)
        try:
            with psycopg.connect(DATABASE_URL) as db:
                pid.append(db.info.backend_pid)
                waiting.set()
                return publish(db, tenant_id=population["tenant"], run_id=runs[1], scope="P3-F1")
        except StalePublication:
            return "stale"

    with ThreadPoolExecutor(max_workers=2) as pool:
        w = pool.submit(winner)
        l = pool.submit(waiter)
        try:
            assert waiting.wait(10)
            locked = False
            deadline = time.monotonic() + 5
            with psycopg.connect(DATABASE_URL, autocommit=True) as monitor:
                while time.monotonic() < deadline:
                    state = monitor.execute(
                        "SELECT wait_event_type FROM pg_stat_activity WHERE pid=%s", (pid[0],)
                    ).fetchone()
                    if state == ("Lock",):
                        locked = True
                        break
                    time.sleep(0.02)
            assert locked, "second real connection never blocked on CAS"
        finally:
            release.set()
        win, lose = w.result(), l.result()
    assert (
        (win == "aborted" and isinstance(lose, dict))
        if abort_winner
        else (isinstance(win, dict) and lose == "stale")
    )
    with psycopg.connect(DATABASE_URL) as db:
        counts = db.execute(
            "SELECT (SELECT count(*) FROM meterproof.report_versions WHERE tenant_id=%s),(SELECT pointer_version FROM meterproof.report_pointers WHERE tenant_id=%s)",
            (population["tenant"], population["tenant"]),
        ).fetchone()
        assert counts == (1, 1)
    (artifacts / "receipt.json").write_text(
        json.dumps(
            {
                "winner_abort": abort_winner,
                "waiter_blocked_on_db_lock": locked,
                "report_count": counts[0],
                "pointer_version": counts[1],
            },
            indent=2,
        )
    )


def test_independent_scopes_and_raw_sql_admission(api_harness):
    from concurrent.futures import ThreadPoolExecutor
    from pathlib import Path
    from uuid import uuid4

    import psycopg
    from p3_support import ROOT, freeze, oracle_for, seed

    from core.publication.publisher import begin_execution
    from core.publication.verification import finalize_execution
    from core.replay.isolated import load_verified_snapshot, replay_bundle

    artifacts = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/p34-scopes") / uuid4().hex
    artifacts.mkdir(parents=True)
    population = seed(api_harness, artifacts)
    reports = []
    for scope in ("P3-F1", "P3-F2"):
        bundle = artifacts / scope
        frozen, _ = freeze(population, bundle, scope=scope)
        snapshot = load_verified_snapshot(bundle, ROOT)
        with psycopg.connect(DATABASE_URL) as db:
            run = begin_execution(db, frozen.manifest, scope)
        candidate = replay_bundle(bundle, ROOT, DATABASE_URL, artifacts, run_id=run)
        with psycopg.connect(DATABASE_URL) as db:
            assert finalize_execution(
                db, snapshot, candidate, run, scope, oracle_for(snapshot, scope)
            )["published_eligible"]
        if scope == "P3-F1":
            with psycopg.connect(DATABASE_URL) as db:
                reports.append(publish(db, tenant_id=population["tenant"], run_id=run, scope=scope))
        else:
            # Holding F1's row lock must not block publication in F2.
            with psycopg.connect(DATABASE_URL) as held, held.transaction():
                held.execute(
                    "SELECT 1 FROM meterproof.report_pointers WHERE tenant_id=%s AND scope='P3-F1' FOR UPDATE",
                    (population["tenant"],),
                )

                def other_scope(run=run, scope=scope):
                    with psycopg.connect(DATABASE_URL) as db:
                        db.execute("SET statement_timeout='5s'")
                        return publish(db, tenant_id=population["tenant"], run_id=run, scope=scope)

                with ThreadPoolExecutor(max_workers=1) as pool:
                    reports.append(pool.submit(other_scope).result(timeout=10))
    with psycopg.connect(DATABASE_URL) as db:
        # A wrong-scope pointer target cannot leak through raw SQL.
        with pytest.raises(psycopg.errors.ForeignKeyViolation), db.transaction():
            db.execute(
                "UPDATE meterproof.report_pointers SET current_report_version_id=%s,pointer_version=pointer_version+1,movement_kind='ROLLBACK' WHERE tenant_id=%s AND scope='P3-F2'",
                (reports[0]["report_version_id"], population["tenant"]),
            )
        # A caller cannot invent report money, even on a verified candidate.
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState), db.transaction():
            db.execute(
                "INSERT INTO meterproof.report_versions SELECT tenant_id,'invented-money',run_id,scope,source_manifest_sha256,schema_version,origin,business_verdict,published_at,billing_period_id,coverage_note,source_refs,known_provider_spend_usd,99,invoice_amount_usd FROM meterproof.report_versions WHERE tenant_id=%s AND report_version_id=%s",
                (population["tenant"], reports[0]["report_version_id"]),
            )
        # Republishing a historical execution with a refreshed SQL counter is denied.
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState), db.transaction():
            db.execute(
                "UPDATE meterproof.report_pointers SET current_report_version_id=current_report_version_id,pointer_version=pointer_version+1,movement_kind='PUBLISH' WHERE tenant_id=%s AND scope='P3-F1'",
                (population["tenant"],),
            )
        assert db.execute(
            "SELECT count(*) FROM meterproof.report_versions WHERE tenant_id=%s",
            (population["tenant"],),
        ).fetchone() == (2,)
