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
