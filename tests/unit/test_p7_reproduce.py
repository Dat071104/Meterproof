"""Offline unit and causal controls for p7_reproduce helpers (H11/H12/H13/H16)."""

from __future__ import annotations

import hashlib
import json
import subprocess
import zipfile
from pathlib import Path
from typing import Any

import pytest

from tools.meterproof.p7_reproduce import (
    build_isolated_env,
    compare_jar_artifacts,
    install_smt_plugin,
    run_offline_tier_a,
    run_online_bootstrap,
    run_tier_b,
    run_tier_c,
    verify_mp004_against_capsule,
)

ROOT = Path(__file__).resolve().parents[2]


def _make_jar(
    path: Path, entries: dict[str, tuple[bytes, tuple[int, int, int, int, int, int]]]
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, (data, dt) in sorted(entries.items()):
            zi = zipfile.ZipInfo(filename=name, date_time=dt)
            zf.writestr(zi, data)


def test_compare_jar_artifacts_distinguishes_bit_reproducible_metadata_and_class_diff(
    tmp_path: Path,
) -> None:
    jar_a = tmp_path / "a.jar"
    jar_b = tmp_path / "b.jar"
    jar_c = tmp_path / "c.jar"
    jar_d = tmp_path / "d.jar"

    base_dt = (2026, 12, 3, 0, 0, 0)
    later_dt = (2026, 12, 8, 12, 0, 0)
    base_entries = {
        "META-INF/MANIFEST.MF": (b"Manifest-Version: 1.0\n", base_dt),
        "io/meterproof/CandidateEvaluator.class": (b"\xca\xfe\xba\xbe\x00\x00\x00\x3d", base_dt),
    }
    _make_jar(jar_a, base_entries)
    _make_jar(jar_b, base_entries)

    # Identical bytes -> BIT_REPRODUCIBLE
    res_same = compare_jar_artifacts(jar_a, jar_b)
    assert res_same["status"] == "BIT_REPRODUCIBLE"
    assert res_same["class_or_resource_diffs"] == []

    # Different ZIP timestamp only -> NOT_BIT_REPRODUCIBLE with explained metadata difference
    meta_entries = {
        "META-INF/MANIFEST.MF": (b"Manifest-Version: 1.0\n", later_dt),
        "io/meterproof/CandidateEvaluator.class": (b"\xca\xfe\xba\xbe\x00\x00\x00\x3d", later_dt),
    }
    _make_jar(jar_c, meta_entries)
    res_meta = compare_jar_artifacts(jar_c, jar_a)
    assert res_meta["status"] == "NOT_BIT_REPRODUCIBLE"
    assert res_meta["class_or_resource_diffs"] == []
    assert len(res_meta["zip_header_diffs"]) >= 1

    # Different .class payload -> UNEXPLAINED (must STOP per H13)
    bad_entries = {
        "META-INF/MANIFEST.MF": (b"Manifest-Version: 1.0\n", base_dt),
        "io/meterproof/CandidateEvaluator.class": (b"\xca\xfe\xba\xbe\x00\x00\x00\x3e", base_dt),
    }
    _make_jar(jar_d, bad_entries)
    res_bad = compare_jar_artifacts(jar_d, jar_a)
    assert res_bad["status"] == "UNEXPLAINED"
    assert "io/meterproof/CandidateEvaluator.class" in res_bad["class_or_resource_diffs"]


def test_verify_mp004_against_capsule_passes_on_committed_capsule_and_fails_on_mutation() -> None:
    facts = json.loads(
        (ROOT / "docs/gates/G5/MP-004/facts_and_digests.json").read_text(encoding="utf-8")
    )
    diff = json.loads(
        (ROOT / "docs/gates/G5/MP-004/diff_and_slice.json").read_text(encoding="utf-8")
    )

    # Construct synthetic summary mirroring committed capsule business fields with fresh runtime IDs
    summary = {
        "scope_a_covered": {
            "v0": {
                "business_facts": facts["scope_a_v0"]["business_facts"],
                "business_digest": facts["scope_a_v0"]["business_digest"],
                "report_business_view": facts["scope_a_v0"]["report_business_view"],
                "report_business_digest": facts["scope_a_v0"]["report_business_digest"],
                "comparison_status": facts["scope_a_v0"]["comparison_status"],
                "business_verdict": facts["scope_a_v0"]["business_verdict"],
                "manifest_sha256": "f" * 64,  # fresh cut differs across runs (H13)
            },
            "mutant": {
                "affected_business_keys": facts["scope_a_mutant"]["affected_business_keys"],
                "diff_business_digest": facts["scope_a_mutant"]["diff_business_digest"],
                "comparison_status": facts["scope_a_mutant"]["comparison_status"],
                "business_verdict": facts["scope_a_mutant"]["business_verdict"],
                "publication_blocked": facts["scope_a_mutant"]["publication_blocked"],
                "status": facts["scope_a_mutant"]["status"],
            },
            "v1": {
                "business_facts": facts["scope_a_v1"]["business_facts"],
                "business_digest": facts["scope_a_v1"]["business_digest"],
                "report_business_view": facts["scope_a_v1"]["report_business_view"],
                "report_business_digest": facts["scope_a_v1"]["report_business_digest"],
                "comparison_status": facts["scope_a_v1"]["comparison_status"],
                "business_verdict": facts["scope_a_v1"]["business_verdict"],
                "stale_republish_refused": True,
                "v0_bytes_unchanged": True,
                "final_report_count": facts["scope_a_v1"]["final_report_count"],
                "final_pointer_version": facts["scope_a_v1"]["final_pointer_version"],
            },
        },
        "scope_b_timeout": {
            "business_facts": facts["scope_b_timeout"]["business_facts"],
            "business_digest": facts["scope_b_timeout"]["business_digest"],
            "comparison_status": facts["scope_b_timeout"]["comparison_status"],
            "business_verdict": facts["scope_b_timeout"]["business_verdict"],
            "published_eligible": facts["scope_b_timeout"]["published_eligible"],
            "publication_blocked": facts["scope_b_timeout"]["publication_blocked"],
            "final_report_count": 0,
            "final_pointer_version": 0,
        },
    }
    res_ok = verify_mp004_against_capsule(summary, facts_doc=facts, diff_doc=diff)
    assert res_ok["equal"] is True
    assert res_ok["mismatches"] == []

    # Causal negative control: mutant digest mismatch fails verification
    bad = json.loads(json.dumps(summary))
    bad["scope_a_covered"]["mutant"]["diff_business_digest"] = "0" * 64
    res_bad = verify_mp004_against_capsule(bad, facts_doc=facts, diff_doc=diff)
    assert res_bad["equal"] is False
    assert any("mutant_diff_digest" in m for m in res_bad["mismatches"])


def test_isolated_env_and_smt_plugin_install(tmp_path: Path) -> None:
    wave_root = tmp_path / "wave09" / "09a"
    env = build_isolated_env(
        wave_root=wave_root,
        uv_cache_dir=wave_root / "uv-cache",
        uv_env_dir=wave_root / "uv-env",
        mypy_cache_dir=wave_root / "mypy-cache",
    )
    for var in (
        "UV_PROJECT_ENVIRONMENT",
        "UV_CACHE_DIR",
        "METERPROOF_P5_ARTIFACTS",
        "METERPROOF_P4_CUT_REGISTRY",
        "METERPROOF_WAVE06_ARTIFACTS",
        "METERPROOF_P6_ARTIFACT_ROOT",
    ):
        assert str(wave_root) in env[var]
    assert env["METERPROOF_P6_REDIRECT_WRITES"] == "1"
    assert env["PYTHONDONTWRITEBYTECODE"] == "1"
    assert env["UV_PYTHON_DOWNLOADS"] == "never"

    smt_jar = tmp_path / "built" / "meterproof-outbox-smt-0.1.0.jar"
    smt_jar.parent.mkdir(parents=True)
    smt_jar.write_bytes(b"clean-smt-jar")
    plugin_dir = install_smt_plugin(smt_jar, wave_root / "mp004-wave")
    installed = plugin_dir / "meterproof-outbox-smt" / "meterproof-outbox-smt-0.1.0.jar"
    assert installed.is_file()
    assert (
        hashlib.sha256(installed.read_bytes()).hexdigest()
        == hashlib.sha256(b"clean-smt-jar").hexdigest()
    )


def test_tier_outputs_use_per_sha_directory_and_refuse_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clone_a = tmp_path / "clone-a"
    clone_b = tmp_path / "clone-b"
    for idx, clone in enumerate((clone_a, clone_b), start=1):
        clone.mkdir(parents=True)
        subprocess.run(["git", "init"], cwd=clone, check=True, capture_output=True)
        subprocess.run(
            ["git", "config", "user.email", "test@example.com"],
            cwd=clone,
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Test"],
            cwd=clone,
            check=True,
            capture_output=True,
        )
        (clone / "README.md").write_text(f"clone {idx}\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.md"], cwd=clone, check=True, capture_output=True)
        subprocess.run(
            ["git", "commit", "-m", f"init {idx}"],
            cwd=clone,
            check=True,
            capture_output=True,
        )

    sha_a = subprocess.check_output(
        ["git", "rev-parse", "--short=7", "HEAD"], cwd=clone_a, text=True
    ).strip()
    sha_b = subprocess.check_output(
        ["git", "rev-parse", "--short=7", "HEAD"], cwd=clone_b, text=True
    ).strip()
    assert sha_a != sha_b

    def fake_run_cmd(
        args: list[str],
        *,
        cwd: Path,
        env: dict[str, str] | None = None,
        log_path: Path,
        timeout: int = 600,
        check: bool = True,
    ) -> dict[str, Any]:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text("ok\n", encoding="utf-8")
        return {
            "command": args,
            "exit_code": 0,
            "wall_seconds": 0.01,
            "log": str(log_path),
        }

    monkeypatch.setattr("tools.meterproof.p7_reproduce._run_cmd", fake_run_cmd)
    work_root = tmp_path / "work"
    py_exe = tmp_path / "python.exe"

    res_a = run_offline_tier_a(clone_root=clone_a, work_root=work_root, python_exe=py_exe)
    summary_a = work_root / "tier-a" / sha_a / "tier-a-summary.json"
    assert summary_a.is_file()
    assert res_a["short_sha"] == sha_a
    original_bytes = summary_a.read_bytes()

    # Re-running Tier A at the same SHA must refuse to overwrite the retained summary
    with pytest.raises(FileExistsError):
        run_offline_tier_a(clone_root=clone_a, work_root=work_root, python_exe=py_exe)
    assert summary_a.read_bytes() == original_bytes

    # Running Tier A at a different SHA writes to its own per-SHA directory without clobbering A
    res_b = run_offline_tier_a(clone_root=clone_b, work_root=work_root, python_exe=py_exe)
    summary_b = work_root / "tier-a" / sha_b / "tier-a-summary.json"
    assert summary_b.is_file()
    assert res_b["short_sha"] == sha_b
    assert summary_a.read_bytes() == original_bytes

    # Pre-existing summaries for online-bootstrap, tier-b, and tier-c also refuse overwrite
    for tier_name, fname in (
        ("online-bootstrap", "bootstrap-summary.json"),
        ("tier-b", "tier-b-summary.json"),
        ("tier-c", "tier-c-summary.json"),
    ):
        existing = work_root / tier_name / sha_a / fname
        existing.parent.mkdir(parents=True, exist_ok=True)
        existing.write_text('{"keep": true}\n', encoding="utf-8")

    with pytest.raises(FileExistsError):
        run_online_bootstrap(clone_root=clone_a, work_root=work_root, python_exe=py_exe)
    with pytest.raises(FileExistsError):
        run_tier_b(clone_root=clone_a, work_root=work_root)
    with pytest.raises(FileExistsError):
        run_tier_c(
            clone_root=clone_a,
            work_root=work_root,
            smt_jar=tmp_path / "smt.jar",
            flink_jar=tmp_path / "flink.jar",
        )


def test_timeout_persists_partial_output_and_failed_attempts_keep_unique_dirs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S7: subprocess timeouts persist partial logs; failed attempts stay in unique attempt dirs."""
    from tools.meterproof.p7_reproduce import _run_cmd

    def fake_timeout(*args: Any, **kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(
            cmd=args[0],
            timeout=kwargs.get("timeout", 5),
            output=b"partial-stdout-line\n",
            stderr=b"partial-stderr-line\n",
        )

    with monkeypatch.context() as mp:
        mp.setattr("tools.meterproof.p7_reproduce.subprocess.run", fake_timeout)
        log_file = tmp_path / "timeout.log"
        with pytest.raises(TimeoutError):
            _run_cmd(["echo", "hi"], cwd=tmp_path, log_path=log_file, timeout=5)
        assert log_file.is_file()
        txt = log_file.read_text(encoding="utf-8")
        assert "partial-stdout-line" in txt
        assert "partial-stderr-line" in txt
        assert "TIMEOUT" in txt

    # Failed Tier A attempt leaves its own unique attempt directory untouched by subsequent retry
    clone = tmp_path / "clone"
    clone.mkdir()
    subprocess.run(["git", "init"], cwd=clone, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "t@e.com"], cwd=clone, check=True, capture_output=True
    )
    subprocess.run(["git", "config", "user.name", "T"], cwd=clone, check=True, capture_output=True)
    (clone / "README.md").write_text("hi\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=clone, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=clone, check=True, capture_output=True)
    short_sha = subprocess.check_output(
        ["git", "rev-parse", "--short=7", "HEAD"], cwd=clone, text=True
    ).strip()

    call_count = {"n": 0}

    def flaky_run_cmd(
        args: list[str],
        *,
        cwd: Path,
        env: dict[str, str] | None = None,
        log_path: Path,
        timeout: int = 600,
        check: bool = True,
    ) -> dict[str, Any]:
        call_count["n"] += 1
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(f"call-{call_count['n']}\n", encoding="utf-8")
        if call_count["n"] == 2:
            raise RuntimeError("planted step 2 failure")
        return {"command": args, "exit_code": 0, "wall_seconds": 0.01, "log": str(log_path)}

    monkeypatch.setattr("tools.meterproof.p7_reproduce._run_cmd", flaky_run_cmd)
    work_root = tmp_path / "work"
    py_exe = tmp_path / "python.exe"

    with pytest.raises(RuntimeError, match="planted step 2 failure"):
        run_offline_tier_a(clone_root=clone, work_root=work_root, python_exe=py_exe)

    attempts_dir = work_root / "tier-a" / short_sha / "attempts"
    attempt_dirs_after_fail = sorted(p for p in attempts_dir.iterdir() if p.is_dir())
    assert len(attempt_dirs_after_fail) == 1
    failed_meta = json.loads(
        (attempt_dirs_after_fail[0] / "attempt-metadata.json").read_text("utf-8")
    )
    assert failed_meta["status"] == "FAILED"

    res_ok = run_offline_tier_a(clone_root=clone, work_root=work_root, python_exe=py_exe)
    attempt_dirs_after_retry = sorted(p for p in attempts_dir.iterdir() if p.is_dir())
    assert len(attempt_dirs_after_retry) == 2
    assert (attempt_dirs_after_fail[0] / "01-uv-sync-offline.log").read_text("utf-8") == "call-1\n"
    assert res_ok["attempt_dir"] != str(attempt_dirs_after_fail[0])


def test_tier_b_c_supervision_step_exits_and_public_jar_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """M10 + A2 + A3: C4 finally bracket, periodic resource samples, step exits, public JAR check."""
    from tools.meterproof.p7_integrity import IntegrityError
    from tools.meterproof.p7_reproduce import compare_jar_against_manifest

    # 1. Public JAR identity manifest check without private binary (A3)
    jar_ok = tmp_path / "flink-ok.jar"
    jar_meta = tmp_path / "flink-meta.jar"
    jar_bad = tmp_path / "flink-bad.jar"
    base_dt = (2026, 12, 3, 0, 0, 0)
    later_dt = (2026, 12, 8, 12, 0, 0)
    _make_jar(
        jar_ok,
        {
            "META-INF/MANIFEST.MF": (b"Manifest-Version: 1.0\n", base_dt),
            "io/meterproof/Candidate.class": (b"\xca\xfe\xba\xbe\x00\x01", base_dt),
        },
    )
    _make_jar(
        jar_meta,
        {
            "META-INF/MANIFEST.MF": (b"Manifest-Version: 1.0\n", later_dt),
            "io/meterproof/Candidate.class": (b"\xca\xfe\xba\xbe\x00\x01", later_dt),
        },
    )
    _make_jar(
        jar_bad,
        {
            "META-INF/MANIFEST.MF": (b"Manifest-Version: 1.0\n", base_dt),
            "io/meterproof/Candidate.class": (b"\xca\xfe\xba\xbe\x00\x02", base_dt),
        },
    )
    ok_sha = hashlib.sha256(jar_ok.read_bytes()).hexdigest()
    cls_hash = hashlib.sha256(b"\xca\xfe\xba\xbe\x00\x01").hexdigest()
    entries_digest = hashlib.sha256(
        json.dumps(
            [
                [
                    "META-INF/MANIFEST.MF",
                    hashlib.sha256(b"Manifest-Version: 1.0\n").hexdigest(),
                    22,
                ],
                ["io/meterproof/Candidate.class", cls_hash, 6],
            ]
        ).encode("utf-8")
    ).hexdigest()
    non_maven_digest = hashlib.sha256(
        json.dumps([["io/meterproof/Candidate.class", cls_hash, 6]]).encode("utf-8")
    ).hexdigest()
    manifest_path = tmp_path / "jar-identity.json"
    manifest_path.write_text(
        json.dumps(
            {
                "schema": "meterproof.jar_identity.v1",
                "sha256": ok_sha,
                "entry_count": 2,
                "entries_digest_sha256": entries_digest,
                "non_maven_entries_digest_sha256": non_maven_digest,
                "app_entries": {"io/meterproof/Candidate.class": {"sha256": cls_hash, "size": 6}},
            }
        ),
        encoding="utf-8",
    )
    assert compare_jar_against_manifest(jar_ok, manifest_path)["status"] == "BIT_REPRODUCIBLE"
    assert compare_jar_against_manifest(jar_meta, manifest_path)["status"] == "NOT_BIT_REPRODUCIBLE"
    assert compare_jar_against_manifest(jar_bad, manifest_path)["status"] == "UNEXPLAINED"

    # 2. Protected root + Tier B supervision + A2 step exit codes & probe assertions
    protected_root = tmp_path / "protected"
    for w in ("wave06", "wave07", "wave07b", "wave08"):
        (protected_root / w).mkdir(parents=True)
        (protected_root / w / "keep.txt").write_text("immutable\n", encoding="utf-8")
    (protected_root / "wave06" / "cdc-cut-registry.sqlite3").write_bytes(b"sqlite")

    clone = tmp_path / "clone_b"
    clone.mkdir()
    subprocess.run(["git", "init"], cwd=clone, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "t@e.com"], cwd=clone, check=True, capture_output=True
    )
    subprocess.run(["git", "config", "user.name", "T"], cwd=clone, check=True, capture_output=True)
    (clone / "README.md").write_text("b\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=clone, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=clone, check=True, capture_output=True)

    tamper_during_run = {"active": False}

    def fake_tier_b_cmd(
        args: list[str],
        *,
        cwd: Path,
        env: dict[str, str] | None = None,
        log_path: Path,
        timeout: int = 600,
        check: bool = True,
    ) -> dict[str, Any]:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text("ok\n", encoding="utf-8")
        if log_path.name == "04-seed-sql-dbt.log":
            seeded_path = log_path.parent / "seeded.json"
            seeded_path.write_text(
                json.dumps(
                    {
                        "tenant_id": "t1",
                        "v1": {"published": {"report_version_id": "rv1"}},
                        "v2": {"published": {"report_version_id": "rv2"}},
                    }
                ),
                encoding="utf-8",
            )
        elif log_path.name == "07-probe-n.log":
            if tamper_during_run["active"]:
                (protected_root / "wave07" / "keep.txt").write_text("TAMPERED\n", encoding="utf-8")
            (log_path.parent / "probe-n.json").write_text(
                json.dumps(
                    {
                        "n": {
                            "/healthz": {"status": 200, "body": {"release_version": "0.1.1"}},
                            "/readyz": {"status": 200, "body": {"release_version": "0.1.1"}},
                            "list": {"status": 200},
                            "ui": {"status": 200, "has_synthetic": True},
                        },
                        "obs": {"prometheus_target_up": True, "grafana_health": {"database": "ok"}},
                    }
                ),
                encoding="utf-8",
            )
        elif log_path.name == "09-probe-rollback.log":
            (log_path.parent / "probe-n-minus-1.json").write_text(
                json.dumps(
                    {
                        "/healthz": {"status": 200, "body": {"release_version": "0.1.0"}},
                        "/readyz": {"status": 200, "body": {"release_version": "0.1.0"}},
                        "list": {"status": 200},
                    }
                ),
                encoding="utf-8",
            )
        return {"command": args, "exit_code": 0, "wall_seconds": 0.01, "log": str(log_path)}

    monkeypatch.setattr("tools.meterproof.p7_reproduce._run_cmd", fake_tier_b_cmd)
    monkeypatch.setattr(
        "tools.meterproof.p7_reproduce.check_disk_reserves",
        lambda *a, **k: {
            "host_free_bytes": 10**11,
            "docker_free_bytes": 10**11,
            "min_free_bytes": 2**31,
        },
    )
    monkeypatch.setattr(
        "tools.meterproof.p7_reproduce.inspect_docker_ownership",
        lambda: {"meterproof_containers": [], "meterproof_volumes": [], "dataforge_containers": []},
    )
    monkeypatch.setattr(
        "tools.meterproof.p7_reproduce.sample_docker_stats",
        lambda: {
            "containers": [{"name": "c", "mem_usage": "10MiB / 1GiB", "oom_killed": False}],
            "oom_killed_any": False,
        },
    )

    work_root = tmp_path / "work_b"
    res = run_tier_b(clone_root=clone, work_root=work_root, protected_root=protected_root)
    assert len(res["steps"]) == 10
    assert all(s["exit_code"] == 0 for s in res["steps"])
    assert res["probe_assertions"]["n_healthz_status"] == 200
    assert res["probe_assertions"]["rollback_release_version"] == "0.1.0"
    assert res["c4_integrity"]["integrity_match"] is True
    assert len(res["resource_samples"]) >= 1

    # Tampered protected file inside compose interval must fail C4 bracket
    tamper_during_run["active"] = True
    work_root2 = tmp_path / "work_b2"
    with pytest.raises(IntegrityError):
        run_tier_b(clone_root=clone, work_root=work_root2, protected_root=protected_root)
