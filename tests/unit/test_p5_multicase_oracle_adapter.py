"""Oracle transport adapter keeps each case's pinned receipt membership scoped."""

from tools.meterproof.p5_verify import oracle_rows_for_snapshot


def test_all_cases_receive_only_their_own_members(monkeypatch):
    calls = []

    def replay(fixture, *, case_id):
        assert fixture["pinned_cut"]["receipt_ids"] == [case_id]
        assert fixture["receipts"] == [{"source_receipt_id": case_id}]
        calls.append(case_id)
        return [{"case_id": case_id}]

    monkeypatch.setattr("tools.meterproof.p5_verify.replay_fixture", replay)
    snapshot = {
        "source_manifest": {
            "candidate_receipt_ids": {"b": ["b"], "a": ["a"]},
            "origin": "SYNTHETIC",
            "billing_period": {},
            "price_policy": {},
            "as_known_at": "cut",
            "external_provider_scope": {},
        },
        "oracle_export": {
            "pinned_cut": {"receipt_ids": ["a", "b"]},
            "receipts_by_id": {x: {"source_receipt_id": x} for x in ["a", "b"]},
        },
    }
    assert oracle_rows_for_snapshot(snapshot) == [{"case_id": "a"}, {"case_id": "b"}]
    assert calls == ["a", "b"]
