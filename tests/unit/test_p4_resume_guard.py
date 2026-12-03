"""FIX1 F1: resume guard belongs on public setup/deployment paths."""

from __future__ import annotations

import pytest

from tools.meterproof import p4_cdc, p4_setup


@pytest.fixture(autouse=True)
def declared_lab_ledger(monkeypatch, tmp_path):
    from tools.meterproof.p4_cut_registry import bootstrap

    monkeypatch.setenv("METERPROOF_P4_CUT_REGISTRY", str(tmp_path / "declared.sqlite3"))
    bootstrap(legacy_namespaces=["meterproof-outbox-connector"])


class Database:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def transaction(self):
        return self

    def execute(self, query, parameters=None):
        self.query = str(query)
        return self

    def fetchone(self):
        return None


def test_setup_cannot_recreate_lost_slot_with_retained_offsets(monkeypatch):
    monkeypatch.setattr(p4_setup.psycopg, "connect", lambda *a, **k: Database())
    monkeypatch.setattr(
        p4_cdc, "_http_json", lambda *a, **k: (200, {"offsets": [{"offset": {"lsn": 100}}]})
    )
    with pytest.raises(p4_cdc.SlotLostError):
        p4_setup.ensure_p4_database_setup(
            "postgresql://test:test@localhost/lab",
            cdc_password="synthetic",
            sink_password="synthetic",
        )


def test_public_deploy_refuses_lost_slot_before_put(monkeypatch):
    monkeypatch.setattr(p4_cdc.psycopg, "connect", lambda *a, **k: Database())
    calls = []

    def http(method, url, *args, **kwargs):
        calls.append(method)
        return (200, {"offsets": [{"offset": {"lsn": 100}}]}) if method == "GET" else (200, {})

    monkeypatch.setattr(p4_cdc, "_http_json", http)
    monkeypatch.setattr(p4_cdc, "_wait_connector_running", lambda *a, **k: {"ok": True})
    with pytest.raises(p4_cdc.SlotLostError):
        p4_cdc.deploy_outbox_connector(cdc_password="synthetic")
    assert "PUT" not in calls


@pytest.mark.parametrize("restart,confirmed", [("0/70", "0/50"), ("0/40", "0/70"), (None, "0/50")])
def test_resume_rejects_coordinates_that_cannot_cover_stored_offset(
    monkeypatch, restart, confirmed
):
    class SlotDatabase(Database):
        def fetchone(self):
            return ("slot", False, "reserved", restart, confirmed)

    monkeypatch.setattr(p4_cdc.psycopg, "connect", lambda *a, **k: SlotDatabase())
    with pytest.raises(p4_cdc.SlotLostError):
        p4_cdc.check_cdc_resume(
            "postgresql://test:test@localhost/lab",
            slot_name="slot",
            stored_offsets=[{"offset": {"lsn": 100}}],
        )


def test_deleted_connector_config_does_not_hide_retained_internal_offsets(monkeypatch):
    monkeypatch.setattr(p4_cdc.psycopg, "connect", lambda *a, **k: Database())
    monkeypatch.setattr(p4_cdc, "_http_json", lambda *a, **k: (404, {}))
    monkeypatch.setattr(
        p4_cdc,
        "read_internal_connect_offsets",
        lambda *a, **k: [{"offset": {"lsn": 100}}],
        raising=False,
    )
    with pytest.raises(p4_cdc.SlotLostError):
        p4_setup.ensure_p4_database_setup(
            "postgresql://test:test@localhost/lab",
            cdc_password="synthetic",
            sink_password="synthetic",
        )


def test_fresh_path_cannot_claim_invalidation_when_internal_offsets_remain(monkeypatch, tmp_path):
    monkeypatch.setenv("METERPROOF_P4_CUT_REGISTRY", str(tmp_path / "cuts.sqlite3"))
    from tools.meterproof.p4_cut_registry import bootstrap

    bootstrap(legacy_namespaces=["deleted"])
    monkeypatch.setattr(p4_cdc.psycopg, "connect", lambda *a, **k: Database())
    monkeypatch.setattr(p4_cdc, "_http_json", lambda *a, **k: (404, {}))
    monkeypatch.setattr(
        p4_cdc,
        "read_internal_connect_offsets",
        lambda *a, **k: [{"offset": {"lsn": 100}}],
        raising=False,
    )
    with pytest.raises(p4_cdc.SlotLostError):
        p4_cdc.initialize_fresh_cdc_cut(
            "postgresql://test:test@localhost/lab",
            connector_name="deleted",
            slot_name="missing",
            new_cut_id="new-cut",
            retired_connector_name="deleted",
            old_cut_id="old-cut",
            old_descriptor_sha256="a" * 64,
        )
