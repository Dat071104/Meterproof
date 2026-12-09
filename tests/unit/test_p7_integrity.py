"""Offline unit and causal/failing-first controls for p7_integrity C4 supervisor (H17/H18)."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tools.meterproof.p7_integrity import (
    IntegrityError,
    capture_protected_manifest,
    check_disk_reserves,
    compare_integrity_manifests,
    run_with_integrity_bracket,
    sample_docker_stats,
)


def _seed_protected_tree(root: Path) -> Path:
    for wave in ("wave06", "wave07", "wave07b", "wave08"):
        d = root / wave
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{wave}-sample.txt").write_text(f"data-{wave}\n", encoding="utf-8")
    ledger = root / "wave06" / "cdc-cut-registry.sqlite3"
    ledger.write_bytes(b"sqlite-ledger-stub")
    return ledger


def test_c4_manifest_covers_wave08_and_detects_add_delete_modify(tmp_path: Path) -> None:
    _seed_protected_tree(tmp_path)
    before = capture_protected_manifest(tmp_path)
    assert set(before["roots"].keys()) == {"wave06", "wave07", "wave07b", "wave08"}
    assert compare_integrity_manifests(before, before)["integrity_match"] is True

    # Added file in wave08
    (tmp_path / "wave08" / "extra.txt").write_text("added", encoding="utf-8")
    after_add = capture_protected_manifest(tmp_path)
    diff_add = compare_integrity_manifests(before, after_add)
    assert diff_add["integrity_match"] is False
    assert any("wave08: added extra.txt" in d for d in diff_add["diffs"])

    # Removed file in wave07b
    (tmp_path / "wave08" / "extra.txt").unlink()
    (tmp_path / "wave07b" / "wave07b-sample.txt").unlink()
    after_del = capture_protected_manifest(tmp_path)
    diff_del = compare_integrity_manifests(before, after_del)
    assert diff_del["integrity_match"] is False
    assert any("wave07b: removed wave07b-sample.txt" in d for d in diff_del["diffs"])

    # Modified ledger
    (tmp_path / "wave07b" / "wave07b-sample.txt").write_text("data-wave07b\n", encoding="utf-8")
    (tmp_path / "wave06" / "cdc-cut-registry.sqlite3").write_bytes(b"tampered")
    after_mod = capture_protected_manifest(tmp_path)
    diff_mod = compare_integrity_manifests(before, after_mod)
    assert diff_mod["integrity_match"] is False
    assert any("cdc_cut_registry_sha256" in d for d in diff_mod["diffs"])


def test_c4_manifest_excludes_secrets_without_reading_and_fails_on_missing_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_protected_tree(tmp_path)
    secret_env = tmp_path / "openrouter.env"
    secret_env.write_text("OPENROUTER_API_KEY=DO_NOT_READ_ME\n", encoding="utf-8")
    nested_key = tmp_path / "wave08" / "private.key"
    nested_key.write_text("SECRET_KEY_MATERIAL\n", encoding="utf-8")

    # Ensure open() is never called on secret paths
    real_open = Path.open

    def guarded_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        if self.name in ("openrouter.env", "private.key"):
            raise AssertionError(f"Secret file must never be read: {self}")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    manifest = capture_protected_manifest(tmp_path)
    assert manifest["excluded_secret_count"] == 2
    assert manifest["excluded_secret_paths"] == ["openrouter.env", "wave08/private.key"]
    assert "excluded" in manifest["integrity_scope"].lower()

    # Missing protected root must fail closed, never return empty manifest
    (tmp_path / "wave08" / "private.key").unlink()
    (tmp_path / "wave08" / "wave08-sample.txt").unlink()
    (tmp_path / "wave08").rmdir()
    with pytest.raises(IntegrityError):
        capture_protected_manifest(tmp_path)


def test_c4_bracket_runs_finally_teardown_and_after_manifest_on_failure(tmp_path: Path) -> None:
    _seed_protected_tree(tmp_path)
    events: list[str] = []

    def failing_work() -> None:
        events.append("work")
        raise RuntimeError("boom")

    def teardown() -> None:
        events.append("teardown")

    with pytest.raises(RuntimeError, match="boom"):
        run_with_integrity_bracket(
            external_root=tmp_path,
            out_dir=tmp_path / "out",
            label="unit-fail",
            work_fn=failing_work,
            teardown_fn=teardown,
        )
    assert events == ["work", "teardown"]
    assert (tmp_path / "out" / "unit-fail-before-c4.json").is_file()
    assert (tmp_path / "out" / "unit-fail-after-c4.json").is_file()
    assert (tmp_path / "out" / "unit-fail-c4-diff.json").is_file()

    # If C4 is violated during work, IntegrityError is raised even when work succeeds
    def mutating_work() -> str:
        (tmp_path / "wave08" / "wave08-sample.txt").write_text("mutated\n", encoding="utf-8")
        return "ok"

    with pytest.raises(IntegrityError, match="C4 integrity diff"):
        run_with_integrity_bracket(
            external_root=tmp_path,
            out_dir=tmp_path / "out2",
            label="unit-mut",
            work_fn=mutating_work,
            teardown_fn=teardown,
        )
    diff_text = (tmp_path / "out2" / "unit-mut-c4-diff.json").read_text(encoding="utf-8")
    assert hashlib.sha256(b"mutated\n").hexdigest() not in diff_text or "modified" in diff_text


def test_c4_manifest_records_wsl_reparse_link_without_opening(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os
    from types import SimpleNamespace

    _seed_protected_tree(tmp_path)
    target_path = tmp_path / "wave08" / "wave08-sample.txt"
    real_lstat = os.lstat

    def fake_lstat(path: object, *args: Any, **kwargs: Any) -> Any:
        if Path(str(path)) == target_path:
            return SimpleNamespace(st_reparse_tag=0xA000001D, st_size=0, st_mtime_ns=123456789)
        return real_lstat(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "lstat", fake_lstat)
    manifest = capture_protected_manifest(tmp_path)
    entry = manifest["roots"]["wave08"]["files"]["wave08-sample.txt"]
    assert entry == {
        "kind": "reparse_link",
        "reparse_tag": "0xa000001d",
        "bytes": 0,
        "mtime_ns": 123456789,
    }


def test_h18_resource_sample_includes_shared_dataforge_container(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commands: list[list[str]] = []

    def fake_run(args: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        commands.append(args)
        if args[1] == "ps":
            return subprocess.CompletedProcess(args, 0, "meterproof-db\ndataforge-postgres\n", "")
        if args[1] == "stats":
            return subprocess.CompletedProcess(
                args,
                0,
                "meterproof-db\t128MiB / 7GiB\t2%\ndataforge-postgres\t256MiB / 7GiB\t3%\n",
                "",
            )
        return subprocess.CompletedProcess(
            args, 0, "/meterproof-db\tfalse\t0\n/dataforge-postgres\tfalse\t0\n", ""
        )

    monkeypatch.setattr("tools.meterproof.p7_integrity.subprocess.run", fake_run)
    sample = sample_docker_stats()
    assert [item["name"] for item in sample["containers"]] == [
        "meterproof-db",
        "dataforge-postgres",
    ]
    assert not sample["oom_killed_any"]
    assert "--filter" not in commands[0]


def test_h18_docker_disk_probe_never_pulls_an_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[list[str]] = []

    def fake_run(args: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        captured.append(args)
        return subprocess.CompletedProcess(
            args,
            0,
            "Filesystem 1B-blocks Used Available Use% Mounted on\n/dev/root 1000 1 999999999999 1% /\n",
            "",
        )

    monkeypatch.setattr("tools.meterproof.p7_integrity.subprocess.run", fake_run)
    reserves = check_disk_reserves(tmp_path)
    assert reserves["docker_free_bytes"] >= reserves["min_free_bytes"]
    assert "--pull=never" in captured[0]
