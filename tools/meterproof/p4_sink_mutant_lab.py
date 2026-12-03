"""Bounded real crash negative: duplicate sink application must block completion.

Temporarily mutates only the Java sink, restores original bytes in finally, and
never commits. Run only with no other writer and rebuild canonical JAR afterward.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from core.replay.sealed_bundle import verify_bundle
from tools.meterproof.p4_candidate_lab import ARTIFACTS
from tools.meterproof.p4_handshake import seal_descriptor
from tools.meterproof.p4_wave_lab import write


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    args = parser.parse_args()
    target = Path("pipelines/flink_java/src/main/java/io/meterproof/flink/JdbcCandidateSink.java")
    original = target.read_bytes()
    label = "p44-idempotency-control-" + uuid4().hex[:8]
    directory = ARTIFACTS / label
    directory.mkdir()
    needle = "      int inserted = insertInbox(rebuilt);"
    replacement = (
        needle
        + "\n"
        + "      if (inserted == 0) execute(\"UPDATE meterproof_stream.stream_candidates SET facts=jsonb_set(facts,'{billable_units}',to_jsonb((facts->>'billable_units')::int+1)) WHERE execution_id=? AND NOT finalized\", execution());"
    )
    try:
        source = original.decode()
        assert needle in source
        target.write_text(source.replace(needle, replacement, 1))
        build = subprocess.run(
            [
                sys.executable,
                "-m",
                "tools.meterproof.p4_maven_lab",
                "--label",
                label + "-build",
                "--test",
                "SidecarAndReceiptValidationTest",
            ],
            check=False,
            timeout=210,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if build.returncode:
            raise RuntimeError("negative-control build failed")
        (directory / "sealed").mkdir()
        for name, data in verify_bundle(args.baseline / "sealed").items():
            (directory / "sealed" / name).write_bytes(data)
        for name in ("metadata.json", "captures.json", "batch.json"):
            (directory / name).write_bytes((args.baseline / name).read_bytes())
        descriptor = json.loads((args.baseline / "descriptor.json").read_text())
        descriptor["jar_sha256"] = hashlib.sha256(
            (
                ARTIFACTS / "flink-jars/p43-business/meterproof-flink-candidate-0.1.0.jar"
            ).read_bytes()
        ).hexdigest()
        write(directory / "descriptor.json", seal_descriptor(descriptor))
        code = (
            "import json;from pathlib import Path;from tools.meterproof.p4_compare_lab import run_one;p=Path("
            + repr(directory.as_posix())
            + ");run_one(p,batch=json.loads((p/'batch.json').read_text()),crash=True)"
        )
        with (directory / "run.log").open("w") as log:
            process = subprocess.run(
                [sys.executable, "-c", code],
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
                timeout=240,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        write(directory / "process-exit.json", {"exit_code": process.returncode})
        if process.returncode != 1:
            raise RuntimeError("idempotency-disabled job unexpectedly succeeded")
        runs = list(directory.glob("p44-run-*"))
        if len(runs) != 1:
            raise RuntimeError("mutant execution missing")
        exceptions = json.loads((runs[0] / "exceptions.json").read_text())
        if "persisted fact digest differs" not in json.dumps(exceptions):
            raise RuntimeError("negative failed for unrelated reason")
        if not (runs[0] / "kill-state.json").is_file():
            raise RuntimeError("negative did not reach actual crash window")
        print("EXPECTED_DOUBLE_APPLY_DETECTED", directory, flush=True)
        return 0
    finally:
        target.write_bytes(original)
        write(
            directory / "source-restoration.json",
            {
                "source_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                "restored": target.read_bytes() == original,
                "canonical_rebuild_required": True,
            },
        )


if __name__ == "__main__":
    raise SystemExit(main())
