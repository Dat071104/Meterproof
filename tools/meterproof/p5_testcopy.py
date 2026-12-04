"""Copy existing test harnesses with artifact paths redirected into the target wave."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path


def copy_integration_tests(destination: Path, *, target_wave: str | None = None) -> list[Path]:
    wave_dir = target_wave or os.environ.get("METERPROOF_P5_REGRESSION_WAVE", "wave07")
    root = Path(__file__).resolve().parents[2]
    destination.mkdir(parents=True, exist_ok=False)
    records = []
    tests = []
    for source in sorted((root / "tests/integration").glob("*.py")):
        original = source.read_text(encoding="utf-8")
        text = original.replace("Path(__file__).resolve().parents[2]", repr(root.as_posix()))
        # Preserve Path type where the original expression yielded a Path.
        text = text.replace(repr(root.as_posix()), "Path(" + repr(root.as_posix()) + ")")
        waves = (
            ("wave04", "wave05", "wave06")
            if wave_dir == "wave07"
            else ("wave04", "wave05", "wave06", "wave07")
        )
        for wave in waves:
            text = text.replace(".meterproof/" + wave, f".meterproof/{wave_dir}/regression/" + wave)
        target = destination / source.name
        target.write_text(text, encoding="utf-8")
        records.append(
            {
                "source": str(source),
                "target": str(target),
                "source_sha256": hashlib.sha256(original.encode()).hexdigest(),
                "executed_sha256": hashlib.sha256(text.encode()).hexdigest(),
            }
        )
        if (
            source.name.startswith("test_")
            and not source.name.startswith("test_p4")
            and source.name != "test_p5_proof.py"
        ):
            tests.append(target)
    (destination / "path-redirection.json").write_text(
        json.dumps(records, indent=2), encoding="utf-8"
    )
    return tests
