"""Real catalogue/patch controls for Amendment 8 (no runner or services)."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from tools.meterproof.p7_bench_routes import resolve_mutant_identity
from tools.meterproof.p7_bench_run import build_setup_conformance
from tools.meterproof.p7_bench_score import check_setup_conformance
from tools.meterproof.p7_bench_sql import materialize_p7_mutant

ROOT = Path(__file__).resolve().parents[2]
CASES = json.loads((ROOT / "docs/benchmark/labels.v2.json").read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize(
    "case_id",
    [
        "p7-mnv-02-sql-closed-end-covered",
        "p7-sd-01-flink-skip-supersede-covered",
        "mp004-scope-a-mutant",
    ],
)
def test_real_catalogue_and_lf_identities_survive_setup(case_id: str, tmp_path: Path) -> None:
    case = next(item for item in CASES if item["case_id"] == case_id)
    identity = resolve_mutant_identity(case, repo_root=ROOT)
    assert identity["patch_sha256"] == case["expected_patch_sha256"]
    assert identity["patch_lf_sha256"] == case["expected_patch_lf_sha256"]
    assert (
        identity["patch_lf_sha256"]
        == hashlib.sha256((ROOT / identity["patch_path"]).read_bytes()).hexdigest()
    )
    materialized = materialize_p7_mutant(
        repository=ROOT, trial=tmp_path / "trial", spec=identity["entry"]
    )
    # Same binding path as route execution; existing materialization must agree.
    from tools.meterproof.p7_bench_sql import bind_mutant_identity

    bind_mutant_identity(materialized, identity)
    jar = tmp_path / "jar"
    jar.write_bytes(b"unit-only JAR placeholder")
    jar_sha = hashlib.sha256(jar.read_bytes()).hexdigest()
    binding = {
        "source_git_sha": "a" * 40,
        "source_tree_sha": "b" * 40,
        "protocol_files_digest_sha256": "c" * 64,
        "protocol_file_hashes": {"unit": "d" * 64},
    }
    setup = build_setup_conformance(
        case_spec=case,
        source_binding=binding,
        jar_path=jar,
        healthy_jar_sha256=case["setup_expectations"].get("healthy_jar_sha256", jar_sha),
        protocol_hashes_matched=True,
        materialization=materialized,
        jar_build_provenance={
            "kind": "maven-image",
            "image_digest_sha256": "e" * 64,
            "build_command_sha256": "f" * 64,
        },
    )
    # JAR build is outside this identity unit: preserve the real label patch expectations.
    unit_case = {**case, "setup_expectations": {**case["setup_expectations"]}}
    unit_case["setup_expectations"]["expected_jar_sha256"] = jar_sha
    assert check_setup_conformance(
        unit_case, {"setup_conformance": setup, "source_binding": binding}
    ) == (True, "OK")
    setup["patch_sha256"] = "0" * 64
    ok, reason = check_setup_conformance(
        unit_case, {"setup_conformance": setup, "source_binding": binding}
    )
    assert not ok and reason.startswith("PATCH_SHA_MISMATCH")


@pytest.mark.parametrize("corrupt", ["patch", "catalogue"])
def test_wrong_patch_or_catalogue_still_refused(tmp_path: Path, corrupt: str) -> None:
    case = next(item for item in CASES if item["case_id"] == "p7-mnv-02-sql-closed-end-covered")
    identity = resolve_mutant_identity(case, repo_root=ROOT)
    repo = tmp_path / "repo"
    for rel in [identity["target"], identity["patch_path"], identity["catalogue_path"]]:
        dest = repo / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, dest)
    if corrupt == "patch":
        (repo / identity["patch_path"]).write_bytes(b"wrong patch")
    else:
        path = repo / identity["catalogue_path"]
        catalogue = json.loads(path.read_text(encoding="utf-8"))
        next(m for m in catalogue["mutants"] if m["name"] == identity["name"])["patch_sha256"] = (
            "0" * 64
        )
        path.write_text(json.dumps(catalogue), encoding="utf-8")
    with pytest.raises(ValueError, match="patch file SHA"):
        resolve_mutant_identity(case, repo_root=repo)


@pytest.mark.parametrize(
    "field", ["patch_sha256", "patch_lf_sha256", "catalogue_sha256", "parent_file_sha256"]
)
def test_binding_rejects_disagreement_without_overwriting(field: str) -> None:
    from tools.meterproof.p7_bench_sql import bind_mutant_identity

    case = next(item for item in CASES if item["case_id"] == "p7-mnv-02-sql-closed-end-covered")
    identity = resolve_mutant_identity(case, repo_root=ROOT)
    materialization = {field: "0" * 64}
    with pytest.raises(ValueError, match=field):
        bind_mutant_identity(materialization, identity)
    assert materialization == {field: "0" * 64}
