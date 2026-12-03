"""Failing-first public recovery/preflight retirement boundary."""

import inspect
from copy import deepcopy
from unittest.mock import MagicMock

import pytest

from tests.unit.test_p4_handshake import fixture
from tools.meterproof import p4_cdc, p4_handshake, p4_setup


@pytest.fixture
def recovery(monkeypatch, tmp_path):
    monkeypatch.setenv("METERPROOF_P4_CUT_REGISTRY", str(tmp_path / "cuts.sqlite3"))
    database = MagicMock()
    database.__enter__.return_value = database
    database.execute.return_value.fetchone.return_value = None
    monkeypatch.setattr(p4_cdc.psycopg, "connect", lambda *a, **k: database)
    monkeypatch.setattr(p4_cdc, "delete_connector_if_exists", lambda *a, **k: None)
    monkeypatch.setattr(p4_cdc, "retained_offsets", lambda *a, **k: [])
    return database


def fresh(values, **extra):
    descriptor = values[0]
    kwargs = dict(
        connector_name=descriptor["cdc_handoff"]["connector"],
        slot_name="fresh_slot",
        new_cut_id="new-cut",
        retired_connector_name=descriptor["cdc_handoff"]["connector"],
        old_cut_id=descriptor["source_manifest_sha256"],
        old_descriptor_sha256=descriptor["descriptor_sha256"],
        **extra,
    )
    # Exercise the original public implementation on the base, not a missing-symbol failure.
    accepted = inspect.signature(p4_cdc.initialize_fresh_cdc_cut).parameters
    return p4_cdc.initialize_fresh_cdc_cut(
        "postgresql://synthetic/lab", **{k: v for k, v in kwargs.items() if k in accepted}
    )


def test_fresh_recovery_retires_old_descriptor_on_actual_preflight(recovery):
    values = fixture()
    assert p4_handshake.compare_completed(*values) == ("EQUAL", [])
    fresh(values)
    with pytest.raises(p4_handshake.CutBlocked, match="retired|generation"):
        p4_handshake.compare_completed(*values)


def test_fresh_recovery_cannot_reuse_old_descriptor_as_new_cut(recovery):
    values = fixture()
    kwargs = {
        "connector_name": "test-connector",
        "slot_name": "fresh_slot",
        "new_cut_id": values[0]["descriptor_sha256"],
    }
    extra = {
        "retired_connector_name": "test-connector",
        "old_cut_id": values[0]["source_manifest_sha256"],
        "old_descriptor_sha256": values[0]["descriptor_sha256"],
    }
    accepted = inspect.signature(p4_cdc.initialize_fresh_cdc_cut).parameters
    kwargs.update({k: v for k, v in extra.items() if k in accepted})
    with pytest.raises(ValueError, match="identity|retired"):
        p4_cdc.initialize_fresh_cdc_cut("postgresql://synthetic/lab", **kwargs)


def new_values(values, recovered):
    new = list(deepcopy(values))
    data = dict(new[0], source_manifest_sha256="9" * 64)
    new[0] = p4_handshake.seal_recovery_descriptor(
        data, generation=recovered["recovery_generation"], new_cut_id="new-cut"
    )
    new[1]["manifest_sha256"] = new[0]["source_manifest_sha256"]
    for target in (new[2], new[5]):
        target["source_manifest_sha256"] = new[0]["source_manifest_sha256"]
        target["descriptor_sha256"] = new[0]["descriptor_sha256"]
    return new


def test_public_setup_and_deploy_reject_old_and_accept_registered_generation(recovery, monkeypatch):
    from tools.meterproof.p4_cut_registry import RetiredCutError

    values = fixture()
    recovered = fresh(values)
    new = new_values(values, recovered)
    monkeypatch.setattr(p4_cdc, "_http_json", lambda *a, **k: (200, {}))
    monkeypatch.setattr(p4_cdc, "_wait_connector_running", lambda *a, **k: {"running": True})
    config = {
        "connector.class": "io.debezium.connector.postgresql.PostgresConnector",
        "database.dbname": "lab",
        "slot.name": "fresh_slot",
    }
    for binding in [values[0], None]:
        with pytest.raises(RetiredCutError):
            p4_setup.ensure_p4_database_setup(
                "postgresql://synthetic/lab",
                cdc_password="test",
                sink_password="test",
                connector_name="test-connector",
                cut_binding=binding,
            )
        with pytest.raises(RetiredCutError):
            p4_cdc.deploy_connector_config("test-connector", config, cut_binding=binding)
    p4_setup.ensure_p4_database_setup(
        "postgresql://synthetic/lab",
        cdc_password="test",
        sink_password="test",
        connector_name="test-connector",
        cut_binding=new[0],
    )
    p4_cdc.deploy_connector_config("test-connector", config, cut_binding=new[0])
    assert p4_handshake.compare_completed(*new) == ("EQUAL", [])


def test_pending_recovery_and_ledger_failure_refuse_without_side_effects(
    recovery, monkeypatch, tmp_path
):
    from tools.meterproof.p4_cut_registry import RetiredCutError

    monkeypatch.setattr(
        p4_cdc,
        "delete_connector_if_exists",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("crash")),
    )
    values = fixture()
    with pytest.raises(RuntimeError, match="crash"):
        fresh(values)
    with pytest.raises(p4_handshake.CutBlocked):
        p4_handshake.verify_descriptor(values[0])
    (tmp_path / "corrupt").write_bytes(b"not a sqlite database")
    monkeypatch.setenv("METERPROOF_P4_CUT_REGISTRY", str(tmp_path / "corrupt"))
    with pytest.raises(RetiredCutError, match="unavailable"):
        p4_cdc.guard_connector_resume(
            "postgresql://synthetic/lab", connector_name="test-connector", slot_name="fresh_slot"
        )


def test_later_recovery_rejects_previous_generation_and_identity_reuse(recovery):
    from tools.meterproof.p4_cut_registry import RetiredCutError

    values = fixture()
    first = fresh(values)
    new = new_values(values, first)
    p4_cdc.initialize_fresh_cdc_cut(
        "postgresql://synthetic/lab",
        connector_name="test-connector",
        slot_name="later",
        new_cut_id="later-cut",
        retired_connector_name="test-connector",
        old_cut_id=new[0]["source_manifest_sha256"],
        old_descriptor_sha256=new[0]["descriptor_sha256"],
    )
    with pytest.raises(p4_handshake.CutBlocked):
        p4_handshake.verify_descriptor(new[0])
    with pytest.raises(RetiredCutError):
        p4_handshake.seal_recovery_descriptor(
            dict(values[0], source_manifest_sha256="8" * 64),
            generation=first["recovery_generation"],
            new_cut_id="new-cut",
        )
