"""Mutation and meta-suite runners for T06 (SQL), T07 (Java), and T11 (Python meta)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import psycopg

from core.publication.publisher import PublicationDenied, begin_execution, publish
from core.replay.isolated import replay_bundle
from tools.meterproof.p4_handshake import seal_descriptor
from tools.meterproof.p5_execute import run_one
from tools.meterproof.p5_manual import prepare_manual
from tools.meterproof.p5_mp004_support import run_step_cmd
from tools.meterproof.p5_mutation_adapter import load_mutation_snapshot, replay_mutation_bundle
from tools.meterproof.p5_mutation_support import classify_trial, materialize_mutant
from tools.meterproof.p5_prepare import write
from tools.meterproof.p5_tmatrix_live import COMPOSE, MAVEN_IMAGE, ROOT
from tools.meterproof.p5_verify import verify_execution

MUTANTS_PATH = ROOT / "tests/mutation/mutants.json"
P5_MUTANTS_PATH = ROOT / "tests/mutation/p5_mutants.json"
MANUAL_REF = ROOT / "tests/fault/p5_manual_reference.json"


def _ensure_manual_parents(
    *,
    parents_dir: Path,
    wave_root: Path,
    jar_path: Path,
    dsn: str,
    connector: str,
    slot: str,
) -> dict[str, Path]:
    parents_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}
    for price in ("0.05", "0.025"):
        marker = parents_dir / f"parent-{price}.json"
        if marker.is_file():
            data = json.loads(marker.read_text(encoding="utf-8"))
            pdir = Path(data["directory"])
            if (pdir / "manual-threeway.json").is_file():
                out[price] = pdir
                continue
        pdir, _ = prepare_manual(
            reference=MANUAL_REF,
            price=price,
            jar=jar_path,
            artifact_root=wave_root,
            dsn=dsn,
            connector_name=connector,
            slot_name=slot,
        )
        batch = replay_bundle(pdir / "sealed", ROOT, dsn, pdir / "sql-replay")
        write(pdir / "batch.json", batch)
        ex = run_one(
            pdir,
            batch=batch,
            jar_path=jar_path,
            artifact_root=wave_root,
            dsn=dsn,
            connector_name=connector,
            slot_name=slot,
        )
        write(pdir / "manual-threeway.json", {"execution": ex})
        write(marker, {"directory": str(pdir)})
        out[price] = pdir
    return out


def _run_engine_mutants(
    *,
    kind: str,
    row_id: str,
    output_dir: Path,
    wave_root: Path,
    jar_path: Path,
    dsn: str,
    connector: str,
    slot: str,
) -> dict[str, Any]:
    os.environ["METERPROOF_MUTATION_SMOKE"] = "1"
    output_dir.mkdir(parents=True, exist_ok=True)
    parents = _ensure_manual_parents(
        parents_dir=output_dir / "parents",
        wave_root=wave_root,
        jar_path=jar_path,
        dsn=dsn,
        connector=connector,
        slot=slot,
    )
    catalog_path = P5_MUTANTS_PATH if kind == "java" else MUTANTS_PATH
    specs = [
        s
        for s in json.loads(catalog_path.read_text(encoding="utf-8"))["mutants"]
        if s["kind"] == kind
    ]
    code_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    results = []
    for spec in specs:
        trial = output_dir / spec["name"]
        if trial.exists():
            shutil.rmtree(trial)
        started = time.monotonic()
        mat = materialize_mutant(repository=ROOT, trial=trial, spec=spec)
        parent = parents[spec["population"]]
        snapshot = load_mutation_snapshot(parent / "sealed", ROOT)
        manifest = snapshot["source_manifest"]
        m_scope = spec["expected_detection"].split(".")[0]
        p_batch = json.loads((parent / "batch.json").read_text(encoding="utf-8"))
        parent_run = json.loads((parent / "manual-threeway.json").read_text(encoding="utf-8"))[
            "execution"
        ]["execution_id"]
        directory = parent
        transport = parent / parent_run
        selected_jar = jar_path

        if kind == "java":
            run_step_cmd(
                [
                    "docker",
                    "compose",
                    "-f",
                    COMPOSE,
                    "--profile",
                    "full",
                    "stop",
                    "flink-taskmanager",
                    "flink-jobmanager",
                    "connect",
                    "kafka",
                ],
                cwd=ROOT,
                log_path=trial / "stop-heavy.log",
                timeout=180,
            )
            build = trial / "build"
            build.mkdir()
            run_step_cmd(
                [
                    "docker",
                    "run",
                    "--rm",
                    "--network",
                    "none",
                    "--memory=1g",
                    "--memory-swap=1g",
                    "-v",
                    f"{mat['source_root']}:/repo:ro",
                    "-v",
                    "D:/DATA_ENGINEER/METERPROOF/.meterproof/m2:/root/.m2",
                    "-v",
                    f"{build}:/build",
                    "-w",
                    "/repo/pipelines/flink_java",
                    MAVEN_IMAGE,
                    "mvn",
                    "-B",
                    "-o",
                    "-Dflink.build.dir=/build",
                    "-Dmaven.test.skip=true",
                    "package",
                ],
                cwd=ROOT,
                log_path=trial / "maven-build.log",
                timeout=240,
            )
            selected_jar = build / "meterproof-flink-candidate-0.1.0.jar"
            directory = trial / "execution"
            directory.mkdir()
            shutil.copytree(parent / "sealed", directory / "sealed")
            for name in ("metadata.json", "captures.json", "batch.json"):
                shutil.copyfile(parent / name, directory / name)
            desc = json.loads((parent / "descriptor.json").read_text(encoding="utf-8"))
            desc["jar_sha256"] = hashlib.sha256(selected_jar.read_bytes()).hexdigest()
            desc["flink_code_sha"] = code_sha
            write(directory / "descriptor.json", seal_descriptor(desc))
            run_step_cmd(
                [
                    "docker",
                    "compose",
                    "-f",
                    COMPOSE,
                    "--profile",
                    "cdc",
                    "up",
                    "-d",
                    "--wait",
                    "--pull",
                    "never",
                ],
                cwd=ROOT,
                log_path=trial / "resume-cdc.log",
                timeout=240,
            )

        with psycopg.connect(dsn) as db:
            rid = begin_execution(db, manifest, m_scope)
        if kind == "sql":
            cand = replay_mutation_bundle(
                parent / "sealed",
                Path(mat["source_root"]),
                dsn,
                trial / "first",
                source_root=ROOT,
                run_id=rid,
            )
            rep = replay_mutation_bundle(
                parent / "sealed", Path(mat["source_root"]), dsn, trial / "repeat", source_root=ROOT
            )
            assert cand["candidate_digest"] == rep["candidate_digest"]
        else:
            ex = run_one(
                directory,
                batch=p_batch,
                jar_path=selected_jar,
                artifact_root=wave_root,
                dsn=dsn,
                connector_name=connector,
                slot_name=slot,
            )
            transport = directory / ex["execution_id"]
            cand = dict(p_batch, run_id=rid)

        with psycopg.connect(dsn) as db:
            dec = verify_execution(
                directory=directory,
                run=transport,
                jar=selected_jar,
                connection=db,
                candidate=cand,
                run_id=rid,
                scope=m_scope,
                mutation_parent_root=ROOT,
            )
            write(trial / "decision.json", dec)
            before_row = db.execute(
                "SELECT pointer_version FROM meterproof.report_pointers WHERE tenant_id=%s AND scope=%s",
                (manifest["tenant_id"], m_scope),
            ).fetchone()
            assert before_row is not None
            before = before_row[0]
            blocked = False
            try:
                publish(db, tenant_id=manifest["tenant_id"], run_id=rid, scope=m_scope)
            except PublicationDenied:
                blocked = True
            after_row = db.execute(
                "SELECT pointer_version FROM meterproof.report_pointers WHERE tenant_id=%s AND scope=%s",
                (manifest["tenant_id"], m_scope),
            ).fetchone()
            assert after_row is not None
            after = after_row[0]

        status = classify_trial(
            execution_error=None,
            proof_status=dec["proof"]["status"],
            comparison=dec["comparison_status"],
            keys=dec["affected_business_keys"],
            has_slice="failure_slice" in dec,
        )
        assert status == "KILLED"
        assert spec["expected_detection"] in dec["affected_business_keys"]
        assert blocked and before == after
        results.append(
            {
                "name": spec["name"],
                "status": status,
                "patch_sha256": mat["patch_sha256"],
                "executed_file_sha256": mat["executed_file_sha256"],
                "executed_tree_sha256": mat["executed_tree_sha256"],
                "jar_sha256": hashlib.sha256(selected_jar.read_bytes()).hexdigest(),
                "comparison_status": dec["comparison_status"],
                "proof_status": dec["proof"]["status"],
                "affected_business_keys": dec["affected_business_keys"],
                "publication_blocked": blocked,
                "pointer_before": before,
                "pointer_after": after,
                "seconds": round(time.monotonic() - started, 3),
            }
        )
    summary = {"row": row_id, "code_sha": code_sha, "killed": len(results), "trials": results}
    write(output_dir / f"{row_id}-result.json", summary)
    return summary


def run_t06(
    *,
    output_dir: Path,
    wave_root: Path,
    jar_path: Path,
    dsn: str,
    connector: str,
    slot: str,
) -> dict[str, Any]:
    """T06: Real SQL mutants vs independent oracle and publisher denial."""
    return _run_engine_mutants(
        kind="sql",
        row_id="T06",
        output_dir=output_dir,
        wave_root=wave_root,
        jar_path=jar_path,
        dsn=dsn,
        connector=connector,
        slot=slot,
    )


def run_t07(
    *,
    output_dir: Path,
    wave_root: Path,
    jar_path: Path,
    dsn: str,
    connector: str,
    slot: str,
) -> dict[str, Any]:
    """T07: Mutant-JAR Flink state divergence vs batch + exact slice + denial."""
    return _run_engine_mutants(
        kind="java",
        row_id="T07",
        output_dir=output_dir,
        wave_root=wave_root,
        jar_path=jar_path,
        dsn=dsn,
        connector=connector,
        slot=slot,
    )


def run_t11(*, output_dir: Path) -> dict[str, Any]:
    """T11: Isolated comparator and oracle mutants fail intended assertion, pass restored."""
    output_dir.mkdir(parents=True, exist_ok=True)
    specs = [
        s
        for s in json.loads(MUTANTS_PATH.read_text(encoding="utf-8"))["mutants"]
        if s["kind"] in ("comparator", "oracle")
    ]
    code_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    trials = []
    for spec in specs:
        trial = output_dir / spec["name"]
        if trial.exists():
            shutil.rmtree(trial)
        mat = materialize_mutant(repository=ROOT, trial=trial, spec=spec)

        def _exec(source: Path, label: str, *, _spec: dict = spec, _trial: Path = trial) -> int:
            script = _trial / f"{label}.py"
            mod_name = _spec["target"].replace("/", ".").removesuffix(".py")
            expected_sha = hashlib.sha256((source / _spec["target"]).read_bytes()).hexdigest()
            check_body = (
                f" t=runpy.run_path(str(Path({str(ROOT)!r})/'tests/unit/test_p5_verifier_meta.py'));"
                "t['test_provider_money_disagreement_is_localized']();"
                "t['test_three_way_disagreement_cannot_be_equal']()\n"
                if _spec["kind"] == "comparator"
                else f" t=runpy.run_path(str(Path({str(ROOT)!r})/'tests/unit/test_p5_oracle_manual.py'));\n"
                " for c in [*t['REFERENCE']['cases'],t['NOT_BILLED']]: t['test_oracle_matches_manual_reference'](c)\n"
            )
            script.write_text(
                (
                    "import importlib, hashlib, runpy, sys\nfrom pathlib import Path\n"
                    f"sys.path.insert(0, {str(source)!r})\n"
                    f"mod=importlib.import_module({mod_name!r})\n"
                    f"p=Path(mod.__file__).resolve()\n"
                    f"assert p==Path({str(source)!r}).joinpath({_spec['target']!r}).resolve()\n"
                    f"assert hashlib.sha256(p.read_bytes()).hexdigest()=={expected_sha!r}\n"
                    "try:\n"
                    + check_body
                    + "except AssertionError:\n import traceback; traceback.print_exc(); sys.exit(23)\n"
                ),
                encoding="utf-8",
            )
            with (_trial / f"{label}.log").open("w", encoding="utf-8") as log:
                proc = subprocess.run(
                    [sys.executable, str(script)],
                    cwd=ROOT,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    timeout=60,
                    check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            return proc.returncode

        mut_rc = _exec(Path(mat["source_root"]), "mutant")
        res_rc = _exec(ROOT, "restored")
        assert mut_rc == 23 and res_rc == 0, f"{spec['name']}: mut={mut_rc}, res={res_rc}"
        trials.append(
            {
                "name": spec["name"],
                "kind": spec["kind"],
                "patch_sha256": mat["patch_sha256"],
                "executed_file_sha256": mat["executed_file_sha256"],
                "mutant_exit": mut_rc,
                "restored_exit": res_rc,
                "status": "KILLED",
            }
        )
    summary = {"row": "T11", "code_sha": code_sha, "killed": len(trials), "trials": trials}
    write(output_dir / "T11-result.json", summary)
    return summary
