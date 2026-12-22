"""Pure route registration and input/provenance guards for P7.2 compositions.

The module deliberately imports no P4/P5 runners. The caller validates all
invocation paths before importing route executors or invoking a frozen setup API.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

_RUNNER_FAMILIES = {
    "p7_new_fullstack": "p7",
    "p7_new_fullstack_sql_mutant": "p7_sql_mutant",
    "p7_new_fullstack_flink_mutant": "p7_java_mutant",
    "p7_new_fullstack_not_comparable": "p7_not_comparable",
}

ROUTE_FAMILIES = frozenset(
    {
        "p7",
        "p7_sql_mutant",
        "p7_java_mutant",
        "p7_not_comparable",
        "p44_t01",
        "p44_t04",
        "t02",
        "t06_manual_sql",
        "t07_manual_java",
        "mp004_v0",
        "mp004_timeout",
        "mp004_v0_mutant",
    }
)
MUTANT_FAMILIES = frozenset(
    {
        "p7_sql_mutant",
        "p7_java_mutant",
        "t06_manual_sql",
        "t07_manual_java",
        "mp004_v0_mutant",
    }
)
JAVA_FAMILIES = frozenset({"p7_java_mutant", "t07_manual_java"})
MANUAL_FAMILIES = frozenset({"t06_manual_sql", "t07_manual_java"})
DUPLICATE_DELIVERY_FAMILIES = frozenset({"p44_t01", "mp004_v0", "mp004_v0_mutant"})
T01_DUPLICATE_TRANSPORT_FAMILIES = frozenset({"p44_t01"})
T04_WATERMARK_FAMILIES = frozenset({"p44_t04"})

FEASIBILITY_MAX_CASES = 2

R7_CASE_PAIRS: dict[str, tuple[str, str]] = {
    "r7a": ("p7-sv-01-single-success", "p7-mnv-02-sql-closed-end-covered"),
    "r7b": ("t01-duplicate-redelivery", "t04-app-first"),
    "r7c": ("t06-sql-round-half-up", "mp004-scope-a-v0"),
    "r7d": ("mp004-scope-b-timeout", "mp004-scope-a-mutant"),
    "r7e": ("p7-sd-01-flink-skip-supersede-covered", "t07-flink-skip-supersede"),
    "r7f": ("p7-sd-02-flink-reverse-anchor-covered", "t07-flink-reverse-anchor"),
    "r7g": ("p7-sd-03-flink-drop-late-admitted-covered", "t07-flink-drop-late-admitted"),
}

R7_EXT_CASE_GROUPS: dict[str, tuple[str, ...]] = {
    "r7x1": ("p7-ma-01-incomplete-invoice-segment", "p7-ma-02-unlinked-provider-spend"),
    "r7x1b": ("p7-ma-02-unlinked-provider-spend", "t06-sql-wrong-revision-key"),
    "r7x2": ("p7-mnv-01-reconciliation-mismatch", "p7-mnv-03-sql-round-half-up-covered"),
    "r7x3": ("p7-nc-01-cut-mismatch", "t02-two-attempts"),
    "r7x4": ("t06-sql-bill-attempt", "t06-sql-closed-end"),
    "r7x5": ("t06-sql-wrong-revision-key",),
}

ALL_R7_CASE_GROUPS: dict[str, tuple[str, ...]] = {
    **R7_CASE_PAIRS,
    **R7_EXT_CASE_GROUPS,
}

_ROUTE_LOCKED_RELPATHS = (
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
    "tests/mutation/sql-bill-attempt.patch",
    "tests/mutation/sql-round-half-up.patch",
    "tests/mutation/sql-closed-end.patch",
    "tests/mutation/sql-wrong-revision-key.patch",
    "tests/mutation/mp004-sql-pricing.patch",
    "tests/mutation/flink-skip-supersede.patch",
    "tests/mutation/flink-reverse-anchor.patch",
    "tests/mutation/flink-drop-late-admitted.patch",
    "tools/meterproof/p5_manual.py",
    "tools/meterproof/p5_prepare.py",
    "tools/meterproof/p5_tmatrix_live.py",
    "tools/meterproof/p5_mp004_support.py",
    "tools/meterproof/p5_execute.py",
    "tools/meterproof/p5_verify.py",
    "tools/meterproof/p4_cdc.py",
    "tools/meterproof/p4_recovery_lab.py",
    "tools/meterproof/p7_integrity.py",
    "tools/meterproof/p4_t04_verify.py",
)


def route_lock_inventory() -> tuple[str, ...]:
    """Return semantics-bearing files used by case routing and input setup."""
    return _ROUTE_LOCKED_RELPATHS


def current_environment_write_paths() -> dict[str, str]:
    """List path-valued runtime settings that can redirect nested writes."""
    names = (
        "UV_PROJECT_ENVIRONMENT",
        "UV_CACHE_DIR",
        "METERPROOF_P5_ARTIFACTS",
        "METERPROOF_P4_CUT_REGISTRY",
        "METERPROOF_WAVE06_ARTIFACTS",
        "METERPROOF_P6_ARTIFACT_ROOT",
        "METERPROOF_FLINK_CHECKPOINTS_DIR",
        "METERPROOF_CONNECT_PLUGINS_DIR",
        "METERPROOF_M2_DIR",
        "METERPROOF_API_CLIENTS_FILE",
        "MYPY_CACHE_DIR",
        "DBT_TARGET_PATH",
        "DBT_LOG_PATH",
        "TMP",
        "TEMP",
        "TMPDIR",
    )
    return {name: os.environ[name] for name in names if os.environ.get(name, "").strip()}


def resolve_compose_mounts(repo_root: Path) -> dict[str, Any]:
    """Resolve Compose bind/volume mounts from the checked-in YAML and current H16 paths."""
    compose_path = (repo_root / "infra/compose/compose.yaml").resolve()
    compose_text = compose_path.read_text(encoding="utf-8")
    in_services = False
    service: str | None = None
    section: str | None = None
    mounts: list[dict[str, Any]] = []
    env_pattern = re.compile(r"^\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-[^}]*)?\}:(/[^:]+)(?::(ro|rw))?$")
    static_pattern = re.compile(r"^([^:]+):(/[^:]+)(?::(ro|rw))?$")

    for line in compose_text.splitlines():
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        value = line.strip()
        if indent == 0:
            in_services = value == "services:"
            service = None
            section = None
            continue
        if not in_services:
            continue
        if indent == 2 and value.endswith(":"):
            service = value[:-1]
            section = None
            continue
        if indent == 4 and value.endswith(":"):
            section = value[:-1]
            continue
        if section != "volumes" or service is None or not value.startswith("- "):
            continue
        volume = value[2:].strip().strip("\"'")
        env_match = env_pattern.match(volume)
        if env_match:
            env_name, target, mode = env_match.groups()
            raw_source = os.environ.get(env_name)
            if not raw_source:
                raise ValueError(f"Compose mount requires H16 environment variable {env_name}")
            source_path = Path(raw_source).expanduser()
            if not source_path.is_absolute():
                source_path = compose_path.parent / source_path
            mounts.append(
                {
                    "service": service,
                    "kind": "environment_bind",
                    "environment_variable": env_name,
                    "source_expression": volume.split(":", 1)[0],
                    "source_resolved": str(source_path.resolve(strict=False)),
                    "target": target,
                    "mode": mode or "rw",
                    "reparse_resolved": True,
                }
            )
            continue
        static_match = static_pattern.match(volume)
        if static_match:
            raw_source, target, mode = static_match.groups()
            if raw_source.startswith((".", "/", "\\")) or re.match(r"^[A-Za-z]:[\\/]", raw_source):
                source_path = Path(raw_source)
                if not source_path.is_absolute():
                    source_path = compose_path.parent / source_path
                kind = "static_bind"
                source_resolved: str | None = str(source_path.resolve(strict=False))
            else:
                kind = "named_volume"
                source_resolved = None
            mounts.append(
                {
                    "service": service,
                    "kind": kind,
                    "source_expression": raw_source,
                    "source_resolved": source_resolved,
                    "target": target,
                    "mode": mode or "rw",
                    "reparse_resolved": source_resolved is not None,
                }
            )

    return {
        "compose_path": str(compose_path),
        "compose_sha256": hashlib.sha256(compose_path.read_bytes()).hexdigest(),
        "project_directory": str(repo_root.resolve()),
        "mounts": mounts,
    }


def _expected_catalogue(case_spec: dict[str, Any], family: str) -> str | None:
    name = str(case_spec.get("mutant_name") or "")
    if not name:
        return None
    if family in {"p7_sql_mutant", "t06_manual_sql"}:
        return "tests/mutation/mutants.json"
    if family in JAVA_FAMILIES or family == "mp004_v0_mutant":
        return "tests/mutation/p5_mutants.json"
    raise ValueError(f"Mutant {name!r} is not permitted for route family {family!r}")


def resolve_case_route(case_spec: dict[str, Any]) -> dict[str, Any] | None:
    """Resolve one manifest entry to its frozen input and execution composition."""
    trial = case_spec.get("trial_input")
    if not isinstance(trial, dict):
        return None
    runner = str(trial.get("runner") or "")
    family = _RUNNER_FAMILIES.get(runner)
    row = str(trial.get("row") or "")
    stage = str(trial.get("stage") or "")

    if runner == "p5_tmatrix":
        family = {
            "T01": "p44_t01",
            "T02": "t02",
            "T04": "p44_t04",
            "T07": "t07_manual_java",
        }.get(row)
    elif runner == "p5_tmatrix_with_b0_build":
        family = "t06_manual_sql" if row == "T06" else None
    elif runner == "p5_mp004":
        family = {
            "scope_a_v0": "mp004_v0",
            "scope_b_timeout": "mp004_timeout",
        }.get(stage)
    elif runner == "p5_mp004_with_b0_build":
        family = "mp004_v0_mutant" if str(trial.get("mutant") or "") else None

    if family is None:
        return None

    manual_price: str | None = None
    if family in MANUAL_FAMILIES:
        prefix = "p5_manual_reference population="
        population = str(case_spec.get("sealed_population") or "")
        if not population.startswith(prefix):
            raise ValueError(
                f"{case_spec.get('case_id')}: manual route lacks its declared population"
            )
        manual_price = population.removeprefix(prefix)
        if manual_price not in {"0.05", "0.025"}:
            raise ValueError(
                f"{case_spec.get('case_id')}: unsupported manual population {manual_price!r}"
            )
        if family == "t07_manual_java" and manual_price != "0.05":
            raise ValueError("T07 Java routes require their declared 0.05 manual population")

    expected_scope = case_spec.get("candidate_scope")
    if isinstance(expected_scope, list):
        scope_keys = [str(item.get("case_id")) for item in expected_scope if isinstance(item, dict)]
        if len(scope_keys) != len(expected_scope):
            raise ValueError(f"{case_spec.get('case_id')}: invalid candidate_scope")
    elif expected_scope:
        scope_keys = [str(expected_scope)]
    else:
        scope_keys = []

    route: dict[str, Any] = {
        "case_id": str(case_spec.get("case_id") or ""),
        "runner": runner,
        "family": family,
        "setup_mode": (
            "p7_trial_input"
            if family in {"p7", "p7_sql_mutant", "p7_java_mutant", "p7_not_comparable"}
            else "frozen_lower_level_composition"
        ),
        "scope_keys": scope_keys,
        "batch_population_keys": [
            str(item.get("case_id")) if isinstance(item, dict) else str(item)
            for item in case_spec.get("batch_population_keys", [])
        ],
        "manual_price": manual_price,
        "manual_scope": (scope_keys[0] if family in MANUAL_FAMILIES and scope_keys else None),
        "mp004_stage": stage or None,
        "stream_order": str(trial.get("order") or "") or None,
        "duplicate_delivery": family in DUPLICATE_DELIVERY_FAMILIES,
        "requires_t04_watermark_evidence": family in T04_WATERMARK_FAMILIES,
        "requires_real_b0": True,
        "requires_publication_attempt_log": True,
    }
    catalogue = _expected_catalogue(case_spec, family)
    if catalogue:
        route["mutant_catalogue"] = catalogue
        route["mutant_name"] = str(case_spec.get("mutant_name") or trial.get("mutant") or "")
    else:
        route["mutant_catalogue"] = None
        route["mutant_name"] = None
    if family == "p44_t04" and route["stream_order"] != "app-first":
        raise ValueError(
            f"{case_spec.get('case_id')}: only preregistered T04 app-first is authorized"
        )
    if family == "t06_manual_sql" and not route["batch_population_keys"]:
        raise ValueError(f"{case_spec.get('case_id')}: T06 has no declared batch population")
    if family == "t07_manual_java" and not route["batch_population_keys"]:
        raise ValueError(f"{case_spec.get('case_id')}: T07 has no declared batch population")
    return route


def preflight_primary_routes(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Prove manifest-order registration only; this is not live route evidence."""
    routes: list[dict[str, Any]] = []
    unsupported: list[str] = []
    for case in cases:
        route = resolve_case_route(case)
        if route is None:
            unsupported.append(str(case.get("case_id") or "<missing-case-id>"))
        else:
            routes.append(route)
    ids = [str(case.get("case_id") or "") for case in cases]
    return {
        "valid": not unsupported and len(routes) == len(ids) and len(ids) == len(set(ids)),
        "selected_case_ids": ids,
        "unsupported": unsupported,
        "routes": routes,
        "primary_count": len(ids),
        "registration_only": True,
    }


def _catalog_digest_matches(raw: bytes, expected: str) -> bool:
    variants = {raw, raw.replace(b"\r\n", b"\n"), raw.replace(b"\n", b"\r\n")}
    return any(hashlib.sha256(item).hexdigest() == expected for item in variants)


def resolve_mutant_identity(
    case_spec: dict[str, Any],
    *,
    repo_root: Path,
    parent_override: str | None = None,
) -> dict[str, Any]:
    """Resolve a mutant by route-selected catalogue, name, parent and patch bytes."""
    route = resolve_case_route(case_spec)
    if route is None or not route.get("mutant_name"):
        raise ValueError(f"{case_spec.get('case_id')}: no mutant identity is declared")
    catalogue_path = str(route["mutant_catalogue"])
    catalogue_bytes = (repo_root / catalogue_path).read_bytes()
    catalogue = json.loads(catalogue_bytes)
    matches = [
        entry for entry in catalogue.get("mutants", []) if entry.get("name") == route["mutant_name"]
    ]
    if len(matches) != 1:
        raise ValueError(
            f"{case_spec.get('case_id')}: expected one {route['mutant_name']!r} in {catalogue_path}"
        )
    entry = dict(matches[0])
    kind = "java" if route["family"] in JAVA_FAMILIES else "sql"
    if entry.get("kind") != kind:
        raise ValueError(f"{route['mutant_name']}: catalogue kind differs from route")
    target_rel = str(entry.get("target") or "")
    target = (repo_root / target_rel).resolve()
    if not target.is_relative_to(repo_root.resolve()) or not target.is_file():
        raise ValueError(f"{route['mutant_name']}: invalid mutant parent target {target_rel!r}")
    target_bytes = target.read_bytes()
    expected_parent = str(parent_override or entry.get("parent_file_sha256") or "")
    if not expected_parent or not _catalog_digest_matches(target_bytes, expected_parent):
        raise ValueError(
            f"{route['mutant_name']}: parent file SHA does not match current source ({target_rel})"
        )
    patch_rel = f"tests/mutation/{route['mutant_name']}.patch"
    patch_path = (repo_root / patch_rel).resolve()
    if not patch_path.is_relative_to(repo_root.resolve()) or not patch_path.is_file():
        raise ValueError(f"{route['mutant_name']}: invalid patch path {patch_rel!r}")
    patch_bytes = patch_path.read_bytes()
    expected_patch = str(entry.get("patch_sha256") or "")
    if not expected_patch or not _catalog_digest_matches(patch_bytes, expected_patch):
        raise ValueError(f"{route['mutant_name']}: patch file SHA does not match catalogue")
    entry_sha = hashlib.sha256(
        json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "catalogue_path": catalogue_path,
        "catalogue_sha256": hashlib.sha256(catalogue_bytes).hexdigest(),
        "name": str(entry["name"]),
        "kind": kind,
        "target": target_rel,
        "entry": entry,
        "entry_sha256": entry_sha,
        "parent_file_sha256": hashlib.sha256(target_bytes).hexdigest(),
        "patch_path": patch_rel,
        "patch_sha256": expected_patch,
        "patch_lf_sha256": hashlib.sha256(patch_bytes).hexdigest(),
    }


def validate_invocation_paths(
    *,
    allowed_root: Path,
    paths: Mapping[str, str | os.PathLike[str]],
    allow_existing_owned: bool,
) -> dict[str, str]:
    """Resolve every write destination and reject escapes, including junction targets."""
    root = allowed_root.expanduser().resolve(strict=False)
    resolved: dict[str, str] = {}
    for name, raw_path in sorted(paths.items()):
        candidate = Path(raw_path).expanduser().resolve(strict=False)
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise ValueError(f"{name} resolves outside invocation root: {candidate}") from exc
        if candidate.exists() and not allow_existing_owned:
            raise FileExistsError(f"{name} destination is not fresh: {candidate}")
        if candidate.exists() and candidate.is_file() and candidate.stat().st_nlink > 1:
            raise ValueError(f"{name} destination has an external hard-link alias: {candidate}")
        resolved[name] = str(candidate)
    return resolved


def feasibility_attempt_limit(mode: str) -> int:
    """Keep r7 at one execution per case; cohort retries retain the frozen default."""
    if mode == "feasibility_probe":
        return 1
    if mode == "cohort":
        return 2
    raise ValueError(f"Unsupported P7.2 mode {mode!r}")


def validate_r7_invocation(
    *,
    invocation_root: Path,
    out_dir: Path,
    mode: str,
    selected_case_ids: list[str],
    bootstrap: bool,
    teardown: bool,
) -> dict[str, Any]:
    """Admit only the committed r7 case groups with clean bootstrap/teardown."""
    invocation = invocation_root.resolve(strict=False)
    out = out_dir.resolve(strict=False)
    invocation_id = invocation.name.casefold()
    expected = ALL_R7_CASE_GROUPS.get(invocation_id)
    if mode != "feasibility_probe":
        raise ValueError("E4 r7 matrix permits FEASIBILITY_PROBE mode only")
    if expected is None:
        raise ValueError(f"E4 invocation is not in the committed r7 matrix: {invocation_id}")
    if tuple(selected_case_ids) != expected:
        raise ValueError(
            f"E4 case selection differs from the committed matrix for {invocation_id}: "
            f"expected={list(expected)}, observed={selected_case_ids}"
        )
    if not (1 <= len(selected_case_ids) <= FEASIBILITY_MAX_CASES):
        raise ValueError(f"E4 requires between 1 and {FEASIBILITY_MAX_CASES} cases per invocation")
    if not bootstrap or not teardown:
        raise ValueError("E4 requires clean project bootstrap and project-only teardown")
    if out.parent != invocation or out.name.casefold() != "runner":
        raise ValueError("E4 runner output must be the fresh runner child of its invocation root")
    return {
        "invocation_id": invocation_id,
        "invocation_root": str(invocation),
        "runner_output": str(out),
        "case_ids": list(selected_case_ids),
        "automatic_case_retry_limit": 1,
        "bootstrap_required": True,
        "teardown_required": True,
    }
