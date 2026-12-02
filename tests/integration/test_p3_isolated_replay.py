"""T10 batch: five isolated executions, concurrent pair and live mutation control."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest

from core.replay.isolated import ReplayError, load_verified_snapshot, replay_bundle
from core.replay.row_diff import policy_comparability, row_diff
from core.replay.sealed_bundle import seal_files, verify_bundle
from tests.integration.conftest import DATABASE_URL
from tests.integration.p3_support import ROOT, freeze, seed

ARTIFACTS = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/p33")


def test_five_replays_concurrency_live_mutation_and_policy(api_harness):
    artifacts = ARTIFACTS / uuid4().hex
    artifacts.mkdir(parents=True)
    population = seed(api_harness, artifacts)
    bundle = artifacts / "bundle-v1"
    frozen, digest = freeze(population, bundle)
    with ThreadPoolExecutor(max_workers=2) as pool:
        candidates = list(
            pool.map(lambda _: replay_bundle(bundle, ROOT, DATABASE_URL, artifacts), range(2))
        )
    for _ in range(3):
        candidates.append(replay_bundle(bundle, ROOT, DATABASE_URL, artifacts))
    assert len({c["candidate_digest"] for c in candidates}) == 1
    assert all(c["live_read_denied"] for c in candidates)
    assert len({c["execution_id"] for c in candidates}) == 5
    expected = {
        "billable_units": 1,
        "customer_charge_usd": "0.05",
        "known_provider_spend_usd": "0.020000000000",
        "invoice_amount_usd": "0.050000000000",
        "invoice_delta": "0.000000000000",
    }
    for key, value in expected.items():
        assert candidates[0]["rows"][0]["facts"][key] == value
    app = api_harness.receipt(
        origin="SYNTHETIC", outcome="APP_OBSERVED_SUCCESS", provider_attempt_id=uuid4().hex
    )
    assert api_harness.post("app", app).status_code == 201
    after = replay_bundle(bundle, ROOT, DATABASE_URL, artifacts)
    assert after["candidate_digest"] == candidates[0]["candidate_digest"]
    bundle2 = artifacts / "bundle-v2"
    frozen2, digest2 = freeze(population, bundle2, policy="p3-v2", parent=digest)
    v2 = replay_bundle(bundle2, ROOT, DATABASE_URL, artifacts)
    difference = row_diff(candidates[0]["rows"], v2["rows"])
    assert difference[0]["changed_fields"] == ["customer_charge_usd", "invoice_delta"]
    assert v2["rows"][0]["facts"]["customer_charge_usd"] == "0.06"
    assert v2["rows"][0]["facts"]["invoice_delta"] == "-0.010000000000"
    assert policy_comparability(frozen.manifest, frozen2.manifest) == "NOT_COMPARABLE"
    original = json.loads(verify_bundle(bundle)["snapshot.json"])
    for label in ("code", "lock", "vars"):
        payload = json.loads(json.dumps(original))
        if label == "code":
            from tools.meterproof.freeze_manifest import canonical_manifest_sha256

            payload["source_manifest"]["sql_git_sha"] = "0" * 40
            payload["source_manifest"]["manifest_sha256"] = canonical_manifest_sha256(
                payload["source_manifest"]
            )
        elif label == "lock":
            payload["environment"]["lock_sha256"] = "0" * 64
        else:
            payload["dbt_vars"]["unexpected_business_override"] = True
        control = artifacts / ("wrong-" + label)
        seal_files(control, {"snapshot.json": json.dumps(payload).encode()})
        with pytest.raises(
            ReplayError,
            match={"code": "code version", "lock": "lock version", "vars": "variables"}[label],
        ):
            load_verified_snapshot(control, ROOT)
    (artifacts / "receipt.json").write_text(
        json.dumps(
            {
                "bundle_digest": digest,
                "policy2_bundle_digest": digest2,
                "five_digests": [c["candidate_digest"] for c in candidates],
                "post_live_mutation_digest": after["candidate_digest"],
                "policy_comparison": "NOT_COMPARABLE",
                "analytical_row_diff": difference,
            },
            indent=2,
        )
    )
