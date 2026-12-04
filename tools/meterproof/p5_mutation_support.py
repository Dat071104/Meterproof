"""Test-only external mutation materialization and conservative trial classification."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path


def classify_trial(
    *,
    execution_error: str | None,
    proof_status: str,
    comparison: str,
    keys: list[str],
    has_slice: bool,
) -> str:
    if execution_error or proof_status != "VALIDATED":
        return "INVALID"
    if comparison == "DIFFERENT":
        return "KILLED" if keys and has_slice else "INVALID"
    return "SURVIVED" if comparison == "EQUAL" else "INVALID"


def tree_digest(root: Path) -> str:
    entries = []
    for file in sorted(root.rglob("*")):
        if file.is_file() and not any(
            part in {"target", "logs", "__pycache__"} for part in file.relative_to(root).parts
        ):
            entries.append(
                (file.relative_to(root).as_posix(), hashlib.sha256(file.read_bytes()).hexdigest())
            )
    return hashlib.sha256(json.dumps(entries, separators=(",", ":")).encode()).hexdigest()


def materialize_mutant(*, repository: Path, trial: Path, spec: dict) -> dict:
    if trial.exists() or trial.resolve().is_relative_to(repository.resolve()):
        raise ValueError("a fresh external trial directory is required")
    target = repository / spec["target"]
    if not target.resolve().is_relative_to(repository.resolve()):
        raise ValueError("mutation target escapes repository")
    if hashlib.sha256(target.read_bytes()).hexdigest() != spec["parent_file_sha256"]:
        raise ValueError("mutation parent source differs")
    patch = repository / "tests/mutation" / (spec["name"] + ".patch")
    if hashlib.sha256(patch.read_bytes()).hexdigest() != spec["patch_sha256"]:
        raise ValueError("mutation patch integrity differs")
    source = trial / "source"
    source.mkdir(parents=True)
    folders = {
        "sql": ["pipelines/dbt"],
        "java": ["pipelines/flink_java", "contracts/jsonschema"],
        "oracle": ["independent_oracle"],
        "comparator": ["core"],
    }[spec["kind"]]
    for folder in folders:
        shutil.copytree(
            repository / folder,
            source / folder,
            ignore=shutil.ignore_patterns("target", "logs", "__pycache__", ".user.yml"),
        )
    for arguments in (
        ["git", "apply", "--ignore-space-change", "--ignore-whitespace", "--check", str(patch)],
        ["git", "apply", "--ignore-space-change", "--ignore-whitespace", str(patch)],
    ):
        process = subprocess.run(
            arguments,
            cwd=source,
            capture_output=True,
            text=True,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if process.returncode:
            raise ValueError("patch cannot be materialized: " + process.stderr)
    result = {
        "name": spec["name"],
        "source_root": str(source),
        "patch_sha256": spec["patch_sha256"],
        "executed_tree_sha256": tree_digest(source),
        "executed_file_sha256": hashlib.sha256((source / spec["target"]).read_bytes()).hexdigest(),
    }
    (trial / "materialization.json").write_text(
        json.dumps(result, sort_keys=True, indent=2), encoding="utf-8"
    )
    return result
