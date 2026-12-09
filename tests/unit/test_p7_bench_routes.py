"""Offline controls for the P7.2 frozen-route registry and isolation guards."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tools.meterproof.p7_bench_route_inputs import build_t02_input, select_mp004_stage
from tools.meterproof.p7_bench_route_setup import (
    validate_declared_population,
    validate_manual_gold,
)
from tools.meterproof.p7_bench_route_stream import (
    build_java_maven_command,
    build_project_services_command,
    create_stream_input,
    prepare_t01_transport,
)
from tools.meterproof.p7_bench_routes import (
    feasibility_attempt_limit,
    preflight_primary_routes,
    resolve_case_route,
    resolve_compose_mounts,
    resolve_mutant_identity,
    route_lock_inventory,
    validate_invocation_paths,
    validate_r7_invocation,
)

ROOT = Path(__file__).resolve().parents[2]


def _primary_cases() -> list[dict]:
    manifest = json.loads((ROOT / "docs/benchmark/labels.v2.json").read_text(encoding="utf-8"))
    return [
        case
        for case in manifest["cases"]
        if case.get("primary_cohort_eligible") and case.get("independent_accuracy_unit")
    ]


def test_all_primary_cases_have_registered_frozen_route_in_manifest_order() -> None:
    cases = _primary_cases()
    result = preflight_primary_routes(cases)
    assert result["valid"] is True
    assert result["unsupported"] == []
    assert result["selected_case_ids"] == [case["case_id"] for case in cases]
    assert len(result["selected_case_ids"]) == 30
    assert {route["family"] for route in result["routes"]} >= {
        "p7",
        "p44_t01",
        "p44_t04",
        "t02",
        "t06_manual_sql",
        "t07_manual_java",
        "mp004_v0",
        "mp004_timeout",
        "p7_java_mutant",
        "p7_not_comparable",
    }


def test_r7_invocation_gate_accepts_only_the_committed_two_case_pairs(tmp_path: Path) -> None:
    expected_pairs = {
        "r7a": ["p7-sv-01-single-success", "p7-mnv-02-sql-closed-end-covered"],
        "r7b": ["t01-duplicate-redelivery", "t04-app-first"],
        "r7c": ["t06-sql-round-half-up", "mp004-scope-a-v0"],
        "r7d": ["mp004-scope-b-timeout", "mp004-scope-a-mutant"],
        "r7e": ["p7-sd-01-flink-skip-supersede-covered", "t07-flink-skip-supersede"],
        "r7f": ["p7-sd-02-flink-reverse-anchor-covered", "t07-flink-reverse-anchor"],
        "r7g": ["p7-sd-03-flink-drop-late-admitted-covered", "t07-flink-drop-late-admitted"],
    }
    for name, case_ids in expected_pairs.items():
        invocation = tmp_path / name
        runner_output = invocation / "runner"
        assert (
            validate_r7_invocation(
                invocation_root=invocation,
                out_dir=runner_output,
                mode="feasibility_probe",
                selected_case_ids=case_ids,
                bootstrap=True,
                teardown=True,
            )["case_ids"]
            == case_ids
        )
    with pytest.raises(ValueError, match="matrix"):
        validate_r7_invocation(
            invocation_root=tmp_path / "r7a",
            out_dir=tmp_path / "r7a" / "runner",
            mode="feasibility_probe",
            selected_case_ids=["p7-sv-01-single-success"],
            bootstrap=True,
            teardown=True,
        )
    with pytest.raises(ValueError, match="project-only teardown"):
        validate_r7_invocation(
            invocation_root=tmp_path / "r7a",
            out_dir=tmp_path / "r7a" / "runner",
            mode="feasibility_probe",
            selected_case_ids=expected_pairs["r7a"],
            bootstrap=True,
            teardown=False,
        )


def test_compose_mount_receipt_resolves_h16_paths_and_read_only_bind_mounts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkpoints = tmp_path / "checkpoints"
    plugins = tmp_path / "plugins"
    monkeypatch.setenv("METERPROOF_FLINK_CHECKPOINTS_DIR", str(checkpoints))
    monkeypatch.setenv("METERPROOF_CONNECT_PLUGINS_DIR", str(plugins))
    compose_routing = resolve_compose_mounts(ROOT)
    mounts = compose_routing["mounts"]
    assert compose_routing["project_directory"] == str(ROOT.resolve())
    assert len(compose_routing["compose_sha256"]) == 64
    checkpoint_mounts = [
        mount for mount in mounts if mount["target"] == "/opt/meterproof/checkpoints"
    ]
    assert checkpoint_mounts
    assert all(
        mount["source_resolved"] == str(checkpoints.resolve()) for mount in checkpoint_mounts
    )
    plugin_mounts = [
        mount for mount in mounts if mount["target"] == "/kafka/connect/meterproof-plugins"
    ]
    assert len(plugin_mounts) == 1
    assert plugin_mounts[0]["source_resolved"] == str(plugins.resolve())
    dashboard_mounts = [mount for mount in mounts if mount["target"].startswith("/etc/grafana")]
    assert dashboard_mounts and all(mount["mode"] == "ro" for mount in dashboard_mounts)


@pytest.mark.parametrize(
    ("case_id", "catalogue"),
    [
        ("t06-sql-bill-attempt", "tests/mutation/mutants.json"),
        ("t06-sql-round-half-up", "tests/mutation/mutants.json"),
        ("t06-sql-closed-end", "tests/mutation/mutants.json"),
        ("t06-sql-wrong-revision-key", "tests/mutation/mutants.json"),
        ("p7-mnv-02-sql-closed-end-covered", "tests/mutation/mutants.json"),
        ("mp004-scope-a-mutant", "tests/mutation/p5_mutants.json"),
        ("t07-flink-skip-supersede", "tests/mutation/p5_mutants.json"),
        ("t07-flink-reverse-anchor", "tests/mutation/p5_mutants.json"),
        ("t07-flink-drop-late-admitted", "tests/mutation/p5_mutants.json"),
        ("p7-sd-01-flink-skip-supersede-covered", "tests/mutation/p5_mutants.json"),
        ("p7-sd-02-flink-reverse-anchor-covered", "tests/mutation/p5_mutants.json"),
        ("p7-sd-03-flink-drop-late-admitted-covered", "tests/mutation/p5_mutants.json"),
    ],
)
def test_mutant_identity_uses_explicit_catalogue_and_current_parent(
    case_id: str, catalogue: str
) -> None:
    case = next(item for item in _primary_cases() if item["case_id"] == case_id)
    identity = resolve_mutant_identity(case, repo_root=ROOT)
    assert identity["catalogue_path"] == catalogue
    assert identity["name"] == case["mutant_name"]
    assert identity["catalogue_sha256"]
    assert identity["entry_sha256"]
    assert identity["parent_file_sha256"]
    assert identity["patch_sha256"]


def test_java_identity_rejects_the_obsolete_parent_even_with_line_ending_tolerance() -> None:
    case = next(item for item in _primary_cases() if item["case_id"] == "t07-flink-skip-supersede")
    with pytest.raises(ValueError, match="parent"):
        resolve_mutant_identity(
            case,
            repo_root=ROOT,
            parent_override="f7005ab42610ef6dc69d6e6d990ec368b79a6c7db10146e57b446798bb45a1d3",
        )


def test_java_parent_allows_line_ending_changes_but_rejects_content_changes(
    tmp_path: Path,
) -> None:
    import shutil

    case = next(item for item in _primary_cases() if item["case_id"] == "t07-flink-skip-supersede")
    copied_repo = tmp_path / "repo"
    target_rel = "pipelines/flink_java/src/main/java/io/meterproof/flink/CandidateEvaluator.java"
    patch_rel = "tests/mutation/flink-skip-supersede.patch"
    for rel in ("tests/mutation/p5_mutants.json", patch_rel, target_rel):
        destination = copied_repo / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, destination)
    source_path = copied_repo / target_rel
    source = source_path.read_bytes()
    crlf = source.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    source_path.write_bytes(crlf)
    identity = resolve_mutant_identity(case, repo_root=copied_repo)
    assert identity["name"] == "flink-skip-supersede"

    non_line_ending_change = crlf.replace(b"CandidateEvaluator", b"CandidateEvaluatorX", 1)
    source_path.write_bytes(non_line_ending_change)
    with pytest.raises(ValueError, match="parent"):
        resolve_mutant_identity(case, repo_root=copied_repo)


def test_invocation_path_guard_rejects_escape_before_creating_any_destination(
    tmp_path: Path,
) -> None:
    allowed = tmp_path / "invocation"
    outside = tmp_path / "outside" / "cache"
    with pytest.raises(ValueError, match="outside"):
        validate_invocation_paths(
            allowed_root=allowed,
            paths={"MAVEN_USER_HOME": outside},
            allow_existing_owned=False,
        )
    assert not allowed.exists()
    assert not outside.parent.exists()


def test_invocation_path_guard_rejects_initializer_path_drift(tmp_path: Path) -> None:
    allowed = tmp_path / "invocation"
    allowed.mkdir()
    owned = allowed / "artifacts"
    owned.mkdir()
    with pytest.raises(ValueError, match="outside"):
        validate_invocation_paths(
            allowed_root=allowed,
            paths={"METERPROOF_P5_ARTIFACTS": tmp_path / "protected-wave07"},
            allow_existing_owned=True,
        )


def test_route_lock_inventory_covers_executors_catalogues_and_patch_inputs() -> None:
    locked = set(route_lock_inventory())
    assert {
        "tools/meterproof/p7_bench_routes.py",
        "tools/meterproof/p7_bench_route_inputs.py",
        "tools/meterproof/p7_bench_route_setup.py",
        "tools/meterproof/p7_bench_route_stream.py",
        "tools/meterproof/p7_bench_route_exec.py",
        "tools/meterproof/p7_bench_route_evidence.py",
        "tools/meterproof/p7_bench_route_contract.py",
        "tests/fault/p5_manual_reference.json",
        "tests/fixtures/p5_mp004/mp004_incident.json",
        "tests/mutation/mutants.json",
        "tests/mutation/p5_mutants.json",
        "tests/mutation/flink-skip-supersede.patch",
        "tests/mutation/flink-reverse-anchor.patch",
        "tests/mutation/flink-drop-late-admitted.patch",
    } <= locked


def test_runtime_hash_inventory_covers_frozen_route_dependencies() -> None:
    from tools.meterproof.p7_bench_run import locked_protocol_paths

    relative = {
        path.relative_to(ROOT).as_posix()
        for path in locked_protocol_paths(ROOT, route_lock_inventory())
    }
    assert {
        "tools/meterproof/p7_bench_route_exec.py",
        "tools/meterproof/p7_bench_route_evidence.py",
        "tools/meterproof/p5_tmatrix_live.py",
        "tools/meterproof/p4_recovery_lab.py",
        "tools/meterproof/p7_integrity.py",
        "docs/benchmark/PROTOCOL.md",
        "docs/benchmark/P7.2_ROUTE_CAPABILITY_TABLE.md",
        "docs/benchmark/P7.2_R7_COVERAGE_MATRIX.md",
        "docs/evidence/frozen_flink_jar_identity.v1.json",
        "independent_oracle/oracle.py",
        "core/publication/publisher.py",
        "contracts/jsonschema/replay_manifest.v1.schema.json",
        "pipelines/flink_java/contracts/input_descriptor.v1.schema.json",
        "infra/compose/compose.yaml",
        "infra/db/alembic.ini",
        "pipelines/dbt/models/marts/mart_candidate.sql",
        "pipelines/flink_java/pom.xml",
    } <= relative


def test_runtime_route_file_hash_control_detects_a_byte_change(tmp_path: Path) -> None:
    from tools.meterproof.p7_bench_run import capture_locked_hashes, verify_locked_hashes

    route_file = tmp_path / "p7_bench_route_exec.py"
    route_file.write_text("route=1\n", encoding="utf-8")
    locked = capture_locked_hashes([route_file])
    route_file.write_text("route=2\n", encoding="utf-8")
    control = verify_locked_hashes([route_file], locked)
    assert control["matched"] is False
    assert "p7_bench_route_exec.py" in control["mismatches"][0]


def test_feasibility_probe_has_no_automatic_second_attempt() -> None:
    assert feasibility_attempt_limit("feasibility_probe") == 1
    assert feasibility_attempt_limit("cohort") == 2


def test_t02_composition_keeps_two_real_provider_generations_and_one_invoice() -> None:
    setup = build_t02_input(tenant_id="t02-test")
    providers = [row for row in setup["receipts"] if row["source_kind"] == "PROVIDER"]
    assert [row["known_provider_cost_usd"] for row in providers] == [
        "0.012000000000",
        "0.008000000000",
    ]
    assert len({row["logical_request_id"] for row in providers}) == 1
    assert len({row["provider_generation_id"] for row in providers}) == 2
    assert setup["invoice"]["rows"][0]["invoice_amount_usd"] == "0.05"
    assert setup["scope"] == "T02-TWO-ATTEMPTS"


def test_mp004_route_selects_only_the_declared_v0_or_genuine_timeout_stage() -> None:
    fixture_path = ROOT / "tests/fixtures/p5_mp004/mp004_incident.json"
    v0 = select_mp004_stage(fixture_path, "scope_a_v0")
    assert v0["case_id"] == "MP004-BILLED"
    assert v0["as_known_at"] == "2026-12-01T00:00:00Z"
    assert len(v0["receipts"]) == 5
    assert v0["duplicate_event_id"] == "mp004-evt-app-a"
    assert v0["expected_facts"]["known_provider_spend_usd"] == "0.020000000000"
    assert "late_correction" not in v0

    timeout = select_mp004_stage(fixture_path, "scope_b_timeout")
    assert timeout["case_id"] == "MP004-TIMEOUT"
    assert not any(row["body"]["source_kind"] == "PROVIDER" for row in timeout["receipts"])
    assert timeout["expected_facts"]["known_provider_spend_usd"] == "0.000000000000"
    assert timeout["expected_facts"]["unresolved_items"]


def test_manual_population_validator_checks_exact_set_and_selected_scope() -> None:
    case = next(item for item in _primary_cases() if item["case_id"] == "t06-sql-round-half-up")
    route = resolve_case_route(case)
    assert route is not None
    manifest = {"candidate_receipt_ids": {"half-even": ["one"]}}
    validate_declared_population(route, manifest)
    with pytest.raises(ValueError, match="population"):
        validate_declared_population(
            route, {"candidate_receipt_ids": {"half-even": ["one"], "extra": ["two"]}}
        )


def test_manual_route_reconciles_namespaced_frozen_oracle_with_all_declared_gold_rows() -> None:
    from tools.meterproof.p5_manual import namespace_cases

    reference = json.loads((ROOT / "tests/fault/p5_manual_reference.json").read_text())
    case_spec = next(item for item in _primary_cases() if item["case_id"] == "t06-sql-bill-attempt")
    namespace = "manual-test-abc"
    selected = [row for row in reference["cases"] if row["unit_price_usd"] == "0.05"]
    namespaced = namespace_cases(selected, namespace)
    expected = [
        {
            "case_id": row["case_id"],
            "origin": "SYNTHETIC",
            "facts": row["expected_facts"],
        }
        for row in namespaced
    ]
    receipt = validate_manual_gold(expected, case_spec, namespace=namespace)
    assert receipt["valid"] is True
    assert receipt["row_count"] == 12

    expected[0]["facts"]["billable_units"] += 1
    with pytest.raises(ValueError, match="manual oracle differs from frozen gold"):
        validate_manual_gold(expected, case_spec, namespace=namespace)


def test_java_maven_command_is_offline_and_uses_invocation_owned_m2(tmp_path: Path) -> None:
    invocation = tmp_path / "invocation"
    command = build_java_maven_command(
        source_root=invocation / "mutant" / "source",
        build_dir=invocation / "build",
        m2_dir=invocation / "m2-cache",
        image="maven:3.10-eclipse-temurin-17",
    )
    assert "--network" in command and "none" in command
    assert "--pull=never" in command
    assert "-o" in command
    assert f"{invocation / 'm2-cache'}:/root/.m2" in command
    assert not any(".meterproof/m2" in item.replace("\\", "/") for item in command)


def test_java_build_service_commands_are_project_scoped_and_allowlisted(tmp_path: Path) -> None:
    compose = tmp_path / "repo" / "infra" / "compose" / "compose.yaml"
    compose.parent.mkdir(parents=True)
    compose.write_text("services: {}\n", encoding="utf-8")
    stop = build_project_services_command(compose_file=compose, action="stop")
    resume = build_project_services_command(compose_file=compose, action="resume")
    expected_root = str(tmp_path / "repo")
    assert stop[stop.index("--project-directory") + 1] == expected_root
    assert resume[resume.index("--project-directory") + 1] == expected_root
    assert stop[stop.index("stop") + 1 :] == [
        "flink-taskmanager",
        "flink-jobmanager",
        "connect",
        "kafka",
    ]
    assert resume[-5:] == ["up", "-d", "--wait", "--pull", "never"]
    assert "dataforge-postgres" not in stop and "dataforge-postgres" not in resume


def test_t01_transport_receipt_is_json_serializable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import tools.meterproof.p7_bench_route_stream as route_stream

    attempt = tmp_path / "attempt"
    attempt.mkdir()

    def duplicate_input(**kwargs: Any) -> dict[str, Any]:
        return {
            "directory": kwargs["target_dir"],
            "duplicate_event_id": "provider-event-1",
            "original_topic_records": 1,
            "observed_topic_records": 2,
            "capture_count": 2,
        }

    monkeypatch.setattr(route_stream, "create_t01_duplicate_input", duplicate_input)
    _stream, evidence, _path = prepare_t01_transport(
        case_dir=tmp_path / "source",
        attempt_dir=attempt,
        invocation_root=tmp_path,
        effective_paths={},
        deadline_monotonic=float("inf"),
    )
    serialized = json.dumps(evidence)
    assert '"directory": "' in serialized


def test_java_stream_input_uses_a_fresh_descriptor_copy(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "sealed").mkdir()
    (source / "sealed" / "bundle.json").write_text("{}", encoding="utf-8")
    (source / "metadata.json").write_text("{}", encoding="utf-8")
    (source / "captures.json").write_text("[]", encoding="utf-8")
    (source / "descriptor.json").write_text(
        json.dumps(
            {
                "schema": "meterproof.p4.input.v1",
                "source_manifest_sha256": "manifest",
                "bundle_digest": "bundle",
                "tenant_id": "tenant",
                "origin": "SYNTHETIC",
                "case_ids": ["P7-SD-01"],
                "policy_sha256": "policy",
                "flink_code_sha": "healthy-code",
                "jar_sha256": "healthy-jar",
                "metadata_sha256": "metadata",
                "postgres_snapshot": "snapshot",
                "postgres_lsn": "lsn",
                "cdc_handoff": {"connector": "connector", "identity_sha256": "identity"},
                "offsets": [],
                "topics": [],
            }
        ),
        encoding="utf-8",
    )
    target = tmp_path / "fresh-stream-input"
    result = create_stream_input(
        source_dir=source,
        target_dir=target,
        invocation_root=tmp_path,
        effective_paths={},
        jar_sha256="mutant-jar",
        flink_code_sha="source-code",
    )
    assert result["descriptor"]["jar_sha256"] == "mutant-jar"
    assert result["descriptor"]["flink_code_sha"] == "source-code"
    original = json.loads((source / "descriptor.json").read_text(encoding="utf-8"))
    assert original["jar_sha256"] == "healthy-jar"
    assert (target / "sealed" / "bundle.json").is_file()
    with pytest.raises(FileExistsError):
        create_stream_input(
            source_dir=source,
            target_dir=target,
            invocation_root=tmp_path,
            effective_paths={},
            jar_sha256="mutant-jar-2",
            flink_code_sha="source-code",
        )
