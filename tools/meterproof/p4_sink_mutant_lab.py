"""Causal replay-idempotency control: unstable durable effect identity, no corrupt facts.

The temporary variant bypasses the actual conditional effect upsert and keys
candidate effects by read attempt. Healthy terminal reapply uses the same key;
recovery reread creates a second persisted effect. Facts/hashes stay valid.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import psycopg

from core.comparator import canonical_sha256
from core.replay.sealed_bundle import verify_bundle
from tools.meterproof.p4_candidate_lab import ARTIFACTS, DSN
from tools.meterproof.p4_handshake import seal_descriptor
from tools.meterproof.p4_wave_lab import write


def disable_effect_idempotency(source: str) -> str:
    source = source.replace("\r\n", "\n")
    old = """      if (inserted > 0)
        for (var entry : results.entrySet()) upsert(entry.getKey(), entry.getValue());"""
    new = """      for (var entry : results.entrySet())
        upsert(entry.getKey() + "::attempt::" + readAttempt, entry.getValue());"""
    if old not in source:
        raise ValueError("actual effect dedup boundary missing")
    source = source.replace(old, new, 1)
    # Control-only output adapter strips transport attempt suffix, retaining any
    # duplicate business rows. Never changes a fact value or its digest.
    source = source.replace(
        "          cases.add(rs.getString(1));",
        """          String caseId=rs.getString(1);
          caseId=caseId.substring(0,caseId.indexOf("::attempt::"));
          cases.add(caseId);""",
    )
    source = source.replace('row.put("case_id", rs.getString(1));', 'row.put("case_id", caseId);')
    return source


def invoke_run(scope: Path, crash: bool, log: Path) -> subprocess.CompletedProcess:
    code = (
        "import json;from pathlib import Path;from tools.meterproof.p4_compare_lab import run_one;p=Path("
        + repr(scope.as_posix())
        + ");run_one(p,batch=json.loads((p/'batch.json').read_text()),crash="
        + str(crash)
        + ")"
    )
    # The no-crash variant normalizes ONLY case identifiers on JDBC export.
    # Production comparison code is unchanged and still rejects duplicate rows.
    adapter = """import psycopg
from psycopg.rows import dict_row
_real=psycopg.connect
class Cursor:
 def __init__(self,value):self.value=value
 def fetchall(self):
  rows=self.value.fetchall()
  for row in rows:
   if isinstance(row,dict) and 'case_id' in row:row['case_id']=row['case_id'].split('::attempt::')[0]
  return rows
 def __getattr__(self,name):return getattr(self.value,name)
class Connection:
 def __init__(self,value):self.value=value
 def __enter__(self):self.value.__enter__();return self
 def __exit__(self,*args):return self.value.__exit__(*args)
 def execute(self,*args,**kwargs):return Cursor(self.value.execute(*args,**kwargs))
 def __getattr__(self,name):return getattr(self.value,name)
def connect(*args,**kwargs):
 value=_real(*args,**kwargs)
 return Connection(value) if kwargs.get('row_factory') is dict_row else value
psycopg.connect=connect
"""
    with log.open("w") as output:
        return subprocess.run(
            [sys.executable, "-c", adapter + code],
            stdout=output,
            stderr=subprocess.STDOUT,
            check=False,
            timeout=300,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )


def inspect_effects(scope: Path) -> dict:
    runs = list(scope.glob("p44-run-*"))
    if len(runs) != 1:
        raise ValueError("expected one controlled execution")
    run = runs[0]
    with psycopg.connect(DSN) as db:
        rows = db.execute(
            "SELECT case_id,origin,facts,candidate_sha256 FROM meterproof_stream.stream_candidates WHERE execution_id=%s ORDER BY case_id",
            (run.name,),
        ).fetchall()
        inbox_row = db.execute(
            "SELECT count(*) FROM meterproof_stream.stream_inbox WHERE execution_id=%s", (run.name,)
        ).fetchone()
        if inbox_row is None:
            raise ValueError("inbox count unavailable")
        inbox = inbox_row[0]
    normalized = []
    for case, origin, facts, digest in rows:
        if canonical_sha256(facts) != digest:
            raise ValueError("control corrupted row hash")
        normalized.append(
            {"case_id": case.split("::attempt::")[0], "origin": origin, "facts": facts}
        )
    summary = {
        "execution_id": run.name,
        "persisted_row_count": len(rows),
        "normalized_business_keys": sorted({r["case_id"] for r in normalized}),
        "rows": normalized,
        "inbox_count": inbox,
        "valid_row_hashes": True,
        "crash_reached": (run / "kill-state.json").exists(),
    }
    write(scope / "independent-effects.json", summary)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    args = parser.parse_args()
    target = Path("pipelines/flink_java/src/main/java/io/meterproof/flink/JdbcCandidateSink.java")
    original = target.read_bytes()
    directory = ARTIFACTS / ("fix1-f3-control-" + uuid4().hex[:8])
    directory.mkdir()
    try:
        target.write_text(disable_effect_idempotency(original.decode()))
        build = subprocess.run(
            [
                sys.executable,
                "-m",
                "tools.meterproof.p4_maven_lab",
                "--label",
                directory.name + "-build",
                "--test",
                "SidecarAndReceiptValidationTest",
            ],
            check=False,
            timeout=240,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if build.returncode:
            raise RuntimeError("control build failed")
        jar = ARTIFACTS / "flink-jars/p43-business/meterproof-flink-candidate-0.1.0.jar"
        results = []
        for mode, crash in [("no-crash", False), ("crash", True)]:
            scope = directory / mode
            scope.mkdir()
            (scope / "sealed").mkdir()
            for name, data in verify_bundle(args.baseline / "sealed").items():
                (scope / "sealed" / name).write_bytes(data)
            for name in ["metadata.json", "captures.json", "batch.json"]:
                (scope / name).write_bytes((args.baseline / name).read_bytes())
            descriptor = json.loads((args.baseline / "descriptor.json").read_text())
            descriptor["jar_sha256"] = hashlib.sha256(jar.read_bytes()).hexdigest()
            write(scope / "descriptor.json", seal_descriptor(descriptor))
            result = invoke_run(scope, crash, scope / "run.log")
            write(scope / "process-exit.json", {"exit_code": result.returncode})
            effects = inspect_effects(scope)
            expected_cases = len(descriptor["case_ids"])
            if not crash:
                if result.returncode != 0 or effects["persisted_row_count"] != expected_cases:
                    raise ValueError("no-crash control failed; causal boundary not established")
            else:
                if (
                    result.returncode != 1
                    or not effects["crash_reached"]
                    or effects["persisted_row_count"] <= expected_cases
                ):
                    raise ValueError("crash failed without independent duplicate effect")
                if len(effects["normalized_business_keys"]) != expected_cases:
                    raise ValueError("unexpected business population")
            results.append({"mode": mode, "exit_code": result.returncode, "effects": effects})
            print(
                "CAUSAL CONTROL ACCEPTED",
                mode,
                result.returncode,
                effects["persisted_row_count"],
                flush=True,
            )
        write(directory / "results.json", results)
        return 0
    finally:
        target.write_bytes(original)
        write(
            directory / "source-restoration.json",
            {
                "restored": target.read_bytes() == original,
                "source_sha256": hashlib.sha256(original).hexdigest(),
                "canonical_rebuild_required": True,
            },
        )


if __name__ == "__main__":
    raise SystemExit(main())
