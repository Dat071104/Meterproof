"""Offline unit and causal controls for p7_reproduce helpers (H11/H12/H13/H16)."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

from tools.meterproof.p7_reproduce import (
    build_isolated_env,
    compare_jar_artifacts,
    install_smt_plugin,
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
