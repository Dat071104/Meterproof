"""L2.4 MP-004 local failure playground tests (failing-first)."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest

from products.lite import playground
from products.lite.cli import main

ROOT = Path(__file__).resolve().parents[2]
PLAYGROUND_DIR = ROOT / "docs" / "lite" / "examples" / "mp004_playground"
SCENARIOS = (
    "mp004-covered-billed",
    "mp004-timeout-unlinked",
    "mp004-pricing-mismatch",
    "mp004-partial-coverage",
)
PAYLOAD_FILES = ("app_logs.jsonl", "provider_records.json", "policy.json", "invoice.csv")
SENTINEL = "SECRET-PLAYGROUND-SENTINEL-11223"


def test_embedded_payloads_match_checked_in_fixture_files_byte_for_byte() -> None:
    assert PLAYGROUND_DIR.is_dir()
    for name in SCENARIOS:
        scenario = playground.SCENARIOS[name]
        assert scenario["origin"] == "SYNTHETIC"
        assert scenario["guarantee_tier"] == "LITE_LOCAL_EXPORT_ONLY"
        assert scenario["core_streaming_replay_executed"] is False
        payloads = scenario["files"]
        assert set(payloads) == set(PAYLOAD_FILES)
        for filename, data in payloads.items():
            path = PLAYGROUND_DIR / name / filename
            assert path.is_file(), path
            assert isinstance(data, bytes)
            assert path.read_bytes() == data, f"{name}/{filename}"
    assert playground.PLAYGROUND_ORIGIN == "SYNTHETIC"
    assert playground.PLAYGROUND_GUARANTEE_TIER == "LITE_LOCAL_EXPORT_ONLY"
    assert playground.PLAYGROUND_CORE_STREAMING_REPLAY_EXECUTED is False


def test_manifest_sha256_matches_all_fixture_files_and_readme_provenance() -> None:
    manifest = PLAYGROUND_DIR / "MANIFEST.sha256"
    assert manifest.is_file()
    entries: dict[str, str] = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, relpath = line.split("  ", 1)
        assert len(digest) == 64
        assert relpath not in entries
        entries[relpath] = digest
    for name in SCENARIOS:
        for filename in PAYLOAD_FILES:
            rel = f"{name}/{filename}"
            assert rel in entries
    for rel, digest in entries.items():
        path = PLAYGROUND_DIR / rel
        assert path.is_file(), rel
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    readme = (PLAYGROUND_DIR / "README.md").read_text(encoding="utf-8")
    assert "SYNTHETIC" in readme
    assert "tests/fixtures/p5_mp004/mp004_incident.json" in readme
    assert "Kafka" in readme and "Flink" in readme
    assert "not" in readme.lower()


def test_playground_list_is_honest_and_lists_all_scenarios(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["playground", "list"]) == 0
    out = capsys.readouterr().out
    assert SENTINEL not in out
    for name in SCENARIOS:
        assert name in out
    assert out.count("origin=SYNTHETIC") == 4
    assert "guarantee_tier=LITE_LOCAL_EXPORT_ONLY" in out
    assert "VERIFIED_LOCAL_SCOPE" in out
    assert "UNDETERMINED" in out
    assert "MISMATCH" in out
    assert "INCOMPLETE" in out
    assert "core_streaming_replay_executed=false" in out


@pytest.mark.parametrize(
    ("name", "verdict", "exit_code"),
    [
        ("mp004-covered-billed", "VERIFIED_LOCAL_SCOPE", 0),
        ("mp004-timeout-unlinked", "UNDETERMINED", 3),
        ("mp004-pricing-mismatch", "MISMATCH", 2),
        ("mp004-partial-coverage", "INCOMPLETE", 3),
    ],
)
def test_playground_run_single_scenarios_materialize_and_match_expected(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    verdict: str,
    exit_code: int,
) -> None:
    out_dir = tmp_path / "run"
    code = main(["playground", "run", "--scenario", name, "--output-dir", str(out_dir)])
    captured = capsys.readouterr()
    assert code == 0
    assert SENTINEL not in captured.out + captured.err
    assert str(tmp_path) not in captured.out + captured.err
    assert f"scenario={name}" in captured.out
    assert f"expected_verdict={verdict}" in captured.out
    assert f"observed_verdict={verdict}" in captured.out
    assert f"expected_exit={exit_code}" in captured.out
    assert f"observed_exit={exit_code}" in captured.out
    assert "match=true" in captured.out
    scenario_dir = out_dir / name
    for filename in PAYLOAD_FILES:
        assert (scenario_dir / filename).read_bytes() == (
            PLAYGROUND_DIR / name / filename
        ).read_bytes()
    report_path = scenario_dir / "report.json"
    html_path = scenario_dir / "report.html"
    assert report_path.is_file() and html_path.is_file()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["business_verdict"] == verdict
    assert report["origin"] == "SYNTHETIC"
    assert report["guarantee_tier"] == "LITE_LOCAL_EXPORT_ONLY"
    assert report["core_streaming_replay_executed"] is False
    assert "Content-Security-Policy" in html_path.read_text(encoding="utf-8")
    summary_path = out_dir / "playground_summary.json"
    assert summary_path.is_file()
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["origin"] == "SYNTHETIC"
    assert summary["guarantee_tier"] == "LITE_LOCAL_EXPORT_ONLY"
    assert summary["core_streaming_replay_executed"] is False
    matching = [item for item in summary["scenarios"] if item["scenario"] == name]
    assert len(matching) == 1
    assert matching[0]["observed_verdict"] == verdict
    assert matching[0]["observed_exit_code"] == exit_code
    assert matching[0]["expected_verdict"] == verdict
    assert matching[0]["expected_exit_code"] == exit_code
    assert matching[0]["match"] is True
    # Do not overwrite an existing populated output folder.
    before = report_path.read_bytes()
    assert main(["playground", "run", "--scenario", name, "--output-dir", str(out_dir)]) == 4
    assert report_path.read_bytes() == before
    assert "overwrite" in capsys.readouterr().err.lower()


def test_playground_run_all_scenarios_and_numeric_assertions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out_dir = tmp_path / "all"
    assert main(["playground", "run", "--scenario", "all", "--output-dir", str(out_dir)]) == 0
    captured = capsys.readouterr()
    assert SENTINEL not in captured.out + captured.err
    assert str(tmp_path) not in captured.out + captured.err
    assert captured.out.count("match=true") == 4
    summary = json.loads((out_dir / "playground_summary.json").read_text(encoding="utf-8"))
    assert [item["scenario"] for item in summary["scenarios"]] == list(SCENARIOS)
    assert all(item["match"] is True for item in summary["scenarios"])

    covered = json.loads(
        (out_dir / "mp004-covered-billed" / "report.json").read_text(encoding="utf-8")
    )
    assert covered["business_verdict"] == "VERIFIED_LOCAL_SCOPE"
    assert covered["coverage"]["app_logs_covered"] is True
    assert covered["coverage"]["provider_records_covered"] is True
    assert covered["coverage"]["invoice_supplied"] is True
    assert covered["coverage"]["invoice_covered"] is True
    assert covered["coverage"]["unlinked_timeouts_count"] == 0
    assert covered["findings"] == []
    assert covered["totals"]["known_provider_spend"] == "0.021000000000"
    assert covered["totals"]["unattributed_provider_spend"] == "0.000000000000"
    assert covered["totals"]["billable_units"] == 1
    assert covered["totals"]["customer_charge"] == "0.05"
    assert covered["totals"]["invoice_amount"] == "0.050000000000"

    timeout = json.loads(
        (out_dir / "mp004-timeout-unlinked" / "report.json").read_text(encoding="utf-8")
    )
    assert timeout["business_verdict"] == "UNDETERMINED"
    assert timeout["coverage"]["unlinked_timeouts_count"] >= 1
    timeout_categories = [finding["category"] for finding in timeout["findings"]]
    assert "unlinked_timeout" in timeout_categories
    assert timeout["totals"]["known_provider_spend"] == "0.000000000000"
    assert timeout["totals"]["billable_units"] == 0
    assert timeout["totals"]["customer_charge"] == "0.00"
    assert timeout["totals"]["invoice_amount"] == "0.000000000000"
    raw_app = (out_dir / "mp004-timeout-unlinked" / "app_logs.jsonl").read_text(encoding="utf-8")
    raw_rows = [json.loads(line) for line in raw_app.splitlines() if line]
    assert any(
        row["outcome"] == "UNKNOWN_PROVIDER_OUTCOME" and not row.get("provider_generation_id")
        for row in raw_rows
    )

    mismatch = json.loads(
        (out_dir / "mp004-pricing-mismatch" / "report.json").read_text(encoding="utf-8")
    )
    assert mismatch["business_verdict"] == "MISMATCH"
    assert mismatch["totals"]["customer_charge"] == "0.05"
    assert mismatch["totals"]["invoice_amount"] == "0.060000000000"
    mismatch_categories = [finding["category"] for finding in mismatch["findings"]]
    assert mismatch_categories == ["invoice_difference"]

    partial = json.loads(
        (out_dir / "mp004-partial-coverage" / "report.json").read_text(encoding="utf-8")
    )
    assert partial["business_verdict"] == "INCOMPLETE"
    assert partial["coverage"]["provider_records_covered"] is False
    partial_categories = [finding["category"] for finding in partial["findings"]]
    assert "coverage_gap" in partial_categories
    assert any("partial" in entry.lower() for entry in partial["coverage"]["exclusions"])


def test_playground_run_invalid_scenario_and_bad_output_exit_four(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["playground", "run", "--scenario", SENTINEL, "--output-dir", str(tmp_path)]) == 4
    captured = capsys.readouterr()
    assert SENTINEL not in captured.err
    assert SENTINEL not in captured.out
    assert len(captured.err.strip().splitlines()) == 1

    bad_out = str(tmp_path / ("bad\n" + SENTINEL))
    assert (
        main(
            [
                "playground",
                "run",
                "--scenario",
                "mp004-covered-billed",
                "--output-dir",
                bad_out,
            ]
        )
        == 4
    )
    captured = capsys.readouterr()
    assert SENTINEL not in captured.err
    assert "internal error" not in captured.err.lower()

    existing_file = tmp_path / "occupied.txt"
    existing_file.write_text("keep", encoding="utf-8")
    assert (
        main(
            [
                "playground",
                "run",
                "--scenario",
                "mp004-covered-billed",
                "--output-dir",
                str(existing_file),
            ]
        )
        == 4
    )
    assert existing_file.read_text(encoding="utf-8") == "keep"
    assert "overwrite" in capsys.readouterr().err.lower()


def test_playground_duckdb_sqlite_parity_and_no_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import socket

    original_socket = socket.socket

    def blocked(*_: Any, **__: Any) -> Any:
        raise AssertionError("network socket use is forbidden in playground")

    monkeypatch.setattr(socket, "socket", blocked)
    try:
        out_ddg = tmp_path / "duck"
        assert (
            main(
                [
                    "playground",
                    "run",
                    "--scenario",
                    "mp004-covered-billed",
                    "--output-dir",
                    str(out_ddg),
                ]
            )
            == 0
        )
        capsys.readouterr()
    finally:
        monkeypatch.setattr(socket, "socket", original_socket)

    import sys

    saved: Any = sys.modules.get("duckdb", "absent")
    sys.modules["duckdb"] = None  # type: ignore[assignment]
    try:
        out_sql = tmp_path / "sqlite"
        assert (
            main(
                [
                    "playground",
                    "run",
                    "--scenario",
                    "mp004-covered-billed",
                    "--output-dir",
                    str(out_sql),
                ]
            )
            == 0
        )
        capsys.readouterr()
    finally:
        if saved == "absent":
            sys.modules.pop("duckdb", None)
        else:
            sys.modules["duckdb"] = saved
    assert (out_ddg / "mp004-covered-billed" / "report.json").read_bytes() == (
        out_sql / "mp004-covered-billed" / "report.json"
    ).read_bytes()
    assert (out_ddg / "mp004-covered-billed" / "report.html").read_bytes() == (
        out_sql / "mp004-covered-billed" / "report.html"
    ).read_bytes()


def test_playground_docs_exist_with_boundaries() -> None:
    docs = ROOT / "docs" / "lite" / "L2_4_FAILURE_PLAYGROUND.md"
    assert docs.is_file()
    text = docs.read_text(encoding="utf-8")
    for needle in (
        "SYNTHETIC",
        "Guarantee Boundaries",
        "no Kafka",
        "no Debezium",
        "no Flink",
        "CAS",
        "mp004-covered-billed",
        "mp004-timeout-unlinked",
        "mp004-pricing-mismatch",
        "mp004-partial-coverage",
        "unknown != 0",
    ):
        assert needle.lower() in text.lower()


@pytest.mark.parametrize(
    ("bad_name", "expected_error"),
    [
        ("CON .json", "device paths are not supported"),
        ("NUL .txt", "device paths are not supported"),
        ("CON .dir", "device paths are not supported"),
        ("trail.json.", "trailing dots and spaces are not supported"),
        ("ads.json:hidden", "alternate data streams and invalid drive paths are not supported"),
        ("C:relative.json", "alternate data streams and invalid drive paths are not supported"),
    ],
)
def test_playground_rejects_windows_path_bypass_variants_without_touching(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    bad_name: str,
    expected_error: str,
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    bad_arg = bad_name if bad_name == "C:relative.json" else str(work / bad_name)
    monkeypatch.chdir(work)
    code = main(
        [
            "playground",
            "run",
            "--scenario",
            "mp004-covered-billed",
            "--output-dir",
            bad_arg,
        ]
    )
    assert code == 4
    captured = capsys.readouterr()
    err = captured.err.strip()
    assert len(err.splitlines()) == 1
    assert all(ch.isprintable() for ch in err)
    assert "internal error" not in err.lower()
    assert expected_error in err
    assert list(work.iterdir()) == []


@pytest.mark.parametrize("target_arg", [".", ".."])
def test_playground_rejects_current_and_parent_output_dirs(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    target_arg: str,
) -> None:
    case = tmp_path / "case"
    work = case / "work"
    work.mkdir(parents=True)
    monkeypatch.chdir(work)
    code = main(
        [
            "playground",
            "run",
            "--scenario",
            "mp004-covered-billed",
            "--output-dir",
            target_arg,
        ]
    )
    assert code == 4
    captured = capsys.readouterr()
    err = captured.err.strip()
    assert len(err.splitlines()) == 1
    assert all(ch.isprintable() for ch in err)
    assert "internal error" not in err.lower()
    assert "refusing to overwrite current, parent, or root directory" in err
    assert list(work.iterdir()) == []
    assert sorted(path.name for path in case.iterdir()) == ["work"]


def test_playground_publish_failure_is_clean_and_cleans_staging(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    target = work / "published"
    original_replace = os.replace

    def failing_replace(src: Any, dst: Any) -> None:
        if Path(src).name.startswith(".meterproof-playground-") and Path(dst) == target:
            raise PermissionError("publish boom")
        original_replace(src, dst)

    monkeypatch.setattr(os, "replace", failing_replace)
    code = main(
        [
            "playground",
            "run",
            "--scenario",
            "mp004-covered-billed",
            "--output-dir",
            str(target),
        ]
    )
    assert code == 4
    captured = capsys.readouterr()
    err = captured.err.strip()
    assert len(err.splitlines()) == 1
    assert all(ch.isprintable() for ch in err)
    assert "playground: failed to publish output directory" in err
    assert "publish boom" not in err
    assert "internal error" not in err.lower()
    assert not target.exists()
    assert list(work.iterdir()) == []
