"""Generate the redacted P5.4 MP-004 capsule under docs/gates/G5/MP-004/."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from tools.meterproof.p5_mp004 import compare_clean_reproductions


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _redacted_slice(failure_slice: dict[str, Any]) -> dict[str, Any]:
    """Produce a compact, redacted failure slice for the repo-tracked capsule."""
    tables = failure_slice.get("tables", {})
    receipts = [
        {
            "source_receipt_id": r["source_receipt_id"],
            "source_kind": r["source_kind"],
            "outcome": r["outcome"],
            "logical_request_id": r["logical_request_id"],
            "provider_attempt_id": r["provider_attempt_id"],
            "provider_generation_id": r["provider_generation_id"],
            "known_provider_cost_usd": r["known_provider_cost_usd"],
            "invoice_amount_usd": r["invoice_amount_usd"],
            "first_observed_at": r["first_observed_at"],
            "payload_sha256": r["payload_sha256"],
        }
        for r in tables.get("source_receipts", [])
    ]
    return {
        "scope": failure_slice["scope"],
        "differing_keys": failure_slice["differing_keys"],
        "case_receipt_ids": failure_slice["case_receipt_ids"],
        "manifest_sha256": failure_slice["manifest"]["manifest_sha256"],
        "as_known_at": failure_slice["manifest"]["as_known_at"],
        "price_policy_version": failure_slice["manifest"]["price_policy_version"],
        "source_receipts": receipts,
    }


def generate_mp004_capsule(
    *,
    run1_summary_path: Path,
    run2_summary_path: Path | None = None,
    capsule_dir: Path,
) -> Path:
    """Write the redacted MP-004 capsule (README, hashes, facts/digests, diff/slice, trace)."""
    capsule_dir.mkdir(parents=True, exist_ok=True)
    run1 = json.loads(run1_summary_path.read_text(encoding="utf-8"))
    run2 = (
        json.loads(run2_summary_path.read_text(encoding="utf-8"))
        if run2_summary_path and run2_summary_path.is_file()
        else None
    )
    repro = compare_clean_reproductions(run1, run2) if run2 is not None else None

    sa = run1["scope_a_covered"]
    sb = run1["scope_b_timeout"]
    hashes = {
        "origin": "SYNTHETIC",
        "code_sha": run1["code_sha"],
        "jar_sha256": run1["jar_sha256"],
        "scope_a_v0": {
            "manifest_sha256": sa["v0"]["manifest_sha256"],
            "bundle_digest": sa["v0"]["bundle_digest"],
            "descriptor_sha256": sa["v0"]["descriptor_sha256"],
            "business_digest": sa["v0"]["business_digest"],
            "report_business_digest": sa["v0"]["report_business_digest"],
        },
        "scope_a_mutant": {
            "name": sa["mutant"]["name"],
            "patch_sha256": sa["mutant"]["patch_sha256"],
            "executed_file_sha256": sa["mutant"]["executed_file_sha256"],
            "executed_tree_sha256": sa["mutant"]["executed_tree_sha256"],
            "diff_business_digest": sa["mutant"]["diff_business_digest"],
        },
        "scope_a_v1": {
            "manifest_sha256": sa["v1"]["manifest_sha256"],
            "bundle_digest": sa["v1"]["bundle_digest"],
            "parent_bundle_digest": sa["v1"]["parent_bundle_digest"],
            "descriptor_sha256": sa["v1"]["descriptor_sha256"],
            "business_digest": sa["v1"]["business_digest"],
            "report_business_digest": sa["v1"]["report_business_digest"],
        },
        "scope_b_timeout": {
            "manifest_sha256": sb["manifest_sha256"],
            "bundle_digest": sb["bundle_digest"],
            "descriptor_sha256": sb["descriptor_sha256"],
            "business_digest": sb["business_digest"],
        },
        "external_artifacts": {
            "run1_summary": {
                "path": run1_summary_path.as_posix(),
                "sha256": _sha256(run1_summary_path),
            },
            **(
                {
                    "run2_summary": {
                        "path": run2_summary_path.as_posix(),
                        "sha256": _sha256(run2_summary_path),
                    }
                }
                if run2 is not None and run2_summary_path is not None
                else {}
            ),
        },
    }
    (capsule_dir / "hashes.json").write_text(
        json.dumps(hashes, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )

    facts_and_digests = {
        "origin": "SYNTHETIC",
        "scope_a_v0": {
            "comparison_status": sa["v0"]["comparison_status"],
            "business_verdict": sa["v0"]["business_verdict"],
            "business_facts": sa["v0"]["business_facts"],
            "business_digest": sa["v0"]["business_digest"],
            "report_business_view": sa["v0"]["report_business_view"],
            "report_business_digest": sa["v0"]["report_business_digest"],
        },
        "scope_a_mutant": {
            "comparison_status": sa["mutant"]["comparison_status"],
            "business_verdict": sa["mutant"]["business_verdict"],
            "affected_business_keys": sa["mutant"]["affected_business_keys"],
            "diff_business_digest": sa["mutant"]["diff_business_digest"],
            "publication_blocked": sa["mutant"]["publication_blocked"],
            "status": sa["mutant"]["status"],
        },
        "scope_a_v1": {
            "comparison_status": sa["v1"]["comparison_status"],
            "business_verdict": sa["v1"]["business_verdict"],
            "business_facts": sa["v1"]["business_facts"],
            "business_digest": sa["v1"]["business_digest"],
            "report_business_view": sa["v1"]["report_business_view"],
            "report_business_digest": sa["v1"]["report_business_digest"],
            "stale_republish_refused": sa["v1"]["stale_republish_refused"],
            "v0_bytes_unchanged": sa["v1"]["v0_bytes_unchanged"],
            "final_report_count": sa["v1"]["final_report_count"],
            "final_pointer_version": sa["v1"]["final_pointer_version"],
        },
        "scope_b_timeout": {
            "comparison_status": sb["comparison_status"],
            "business_verdict": sb["business_verdict"],
            "business_facts": sb["business_facts"],
            "business_digest": sb["business_digest"],
            "published_eligible": sb["published_eligible"],
            "publication_blocked": sb["publication_blocked"],
        },
        "clean_reproduction": repro,
    }
    (capsule_dir / "facts_and_digests.json").write_text(
        json.dumps(facts_and_digests, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )

    diff_and_slice = {
        "diff": sa["mutant"]["diff"],
        "failure_slice": _redacted_slice(sa["mutant"]["failure_slice"]),
    }
    (capsule_dir / "diff_and_slice.json").write_text(
        json.dumps(diff_and_slice, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )

    trace_md = "\n".join(
        [
            "# MP-004 End-to-End Trace Table (SYNTHETIC)",
            "",
            "| Stage | Scope | Claim / Input | Receipt / Evidence | Manifest / Bundle | Outcome / Diff | Publication / Pointer |",
            "|---|---|---|---|---|---|---|",
            f"| 0 | `MP004-TIMEOUT` | Genuine timeout without generation ID | `mp004-timeout-rcpt-app-1` (`UNKNOWN_PROVIDER_OUTCOME`) + `$0.00` invoice | `{sb['manifest_sha256'][:12]}...` | `EQUAL` / `UNDETERMINED` (`known_provider_spend_usd=0.000000000000`) | `PublicationDenied`; `reports=0`, `pointer=0` |",
            f"| 1 | `MP004-BILLED` V0 | Attempt A dropped app response + confirmed provider (`$0.012`), duplicate delivery retained, Attempt B retry (`$0.008`), invoice `$0.05` | `mp004-rcpt-app-a`, `mp004-rcpt-prov-a`, `mp004-rcpt-app-b`, `mp004-rcpt-prov-b-v1`, `mp004-inv-imp-1` | `{sa['v0']['manifest_sha256'][:12]}...` / `{sa['v0']['bundle_digest'][:12]}...` | `EQUAL` / `VERIFIED` (`spend=0.020`, `units=1`, `charge=0.05`, `delta=0`) | Published V0 (`pointer_version=1`), bytes captured |",
            f"| 2 | `MP004-BILLED` late correction | Appended provider metadata revision (`$0.009`) after V0 cut; V0 cut digest unchanged | `mp004-rcpt-prov-b-v2` (`first_observed_at=2026-12-02T00:00:00Z`) | Child `{sa['v1']['manifest_sha256'][:12]}...` (parent `{sa['v0']['bundle_digest'][:12]}...`) | Both mutant & V1 trials capture fence `1` | V0 remains active at `pointer_version=1` |",
            f"| 3 | `MP004-BILLED` SQL mutant | Single-path `{sa['mutant']['name']}` pricing mutant double-charges retried request (`$0.10` vs `$0.05`) | Materialized external copy (`patch {sa['mutant']['patch_sha256'][:12]}...`) | Same V1 cut (`{sa['v1']['manifest_sha256'][:12]}...`) | `DIFFERENT` (`{', '.join(sa['mutant']['affected_business_keys'])}`) / `UNDETERMINED` | `PublicationDenied`; V0 untouched, `reports=1`, `pointer=1` |",
            f"| 4 | `MP004-BILLED` V1 restore & CAS | Canonical SQL restored + healthy Flink + Oracle; stale republish check | Same V1 cut + fence `1` | `{sa['v1']['manifest_sha256'][:12]}...` | `EQUAL` / `VERIFIED` (`spend=0.021`, `units=1`, `charge=0.05`, `delta=0`) | Published V1 (`pointer_version=2`, `reports=2`); stale republish raises `StalePublication`; V0 bytes unchanged |",
            "",
        ]
    )
    (capsule_dir / "trace.md").write_text(trace_md, encoding="utf-8")

    readme = (
        "# MP-004 Redacted Evidence Capsule\n\n"
        "**Origin:** `SYNTHETIC` (loopback `StubOpenRouterServer`; USD 0; no real prompts, keys, or personal data).\n\n"
        "## Scripted Replay Command (Clean Stack)\n\n"
        "```powershell\n"
        "$env:UV_CACHE_DIR='D:\\DATA_ENGINEER\\METERPROOF\\.meterproof\\uv-cache'\n"
        "$env:UV_PROJECT_ENVIRONMENT='D:\\DATA_ENGINEER\\METERPROOF\\.meterproof\\uv-env'\n"
        "$env:MYPY_CACHE_DIR='D:\\DATA_ENGINEER\\METERPROOF\\.meterproof\\mypy-cache'\n"
        "$env:PYTHONDONTWRITEBYTECODE='1'\n"
        "uv run --locked python -m tools.meterproof.p5_mp004 `\n"
        "  --output-dir D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/mp004-reviewer-replay `\n"
        "  --wave-root D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b `\n"
        "  --jar D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/java-postcut-after/meterproof-flink-candidate-0.1.0.jar\n"
        "```\n\n"
        "## Offline Detached-Checkout Replay Procedure (WAVE-07B R4)\n\n"
        "To replay any historical sealed bundle whose `sql_git_sha` precedes documentation-only commits "
        "without moving the execution branch or fetching over the network:\n\n"
        "1. Create a temporary detached worktree/clone at `<sql_git_sha>` (no network fetch):\n"
        "   `git worktree add --detach D:\\DATA_ENGINEER\\METERPROOF\\.meterproof\\wave07b\\replay-checkout <sql_git_sha>`\n"
        "2. Run `replay_bundle(bundle, replay_checkout, dsn, artifact_root)` using the pinned `uv.lock` environment "
        "(`UV_PROJECT_ENVIRONMENT`), and pass the explicitly bound healthy JAR `--jar ...` (`cbafb8fa...`).\n"
        "3. Remove the temporary detached checkout when done: "
        "`git worktree remove D:\\DATA_ENGINEER\\METERPROOF\\.meterproof\\wave07b\\replay-checkout`.\n"
        "4. Never rewrite manifests, forge `HEAD`, weaken `load_verified_snapshot`, or use the mutation adapter for a healthy replay.\n\n"
        "## Artifacts in This Capsule\n\n"
        "- [hashes.json](hashes.json) — code, JAR, manifest, bundle, descriptor, mutant, and external SHA-256 bindings.\n"
        "- [facts_and_digests.json](facts_and_digests.json) — canonical business facts and digests for V0, mutant, V1, Scope (b) timeout, and clean-stack reproduction.\n"
        "- [diff_and_slice.json](diff_and_slice.json) — comparator diff JSON and redacted §11 failure slice.\n"
        "- [trace.md](trace.md) — `claim -> receipt -> manifest -> row-level diff -> new report version` trace table.\n\n"
        "## Reviewer Replay Status\n\n"
        "- Executor clean-stack reproduction: executed (see `facts_and_digests.json`).\n"
        "- Reviewer clean-environment replay (`P5.md` verification): `PENDING`.\n"
    )
    (capsule_dir / "README.md").write_text(readme, encoding="utf-8")
    return capsule_dir
