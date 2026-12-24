"""FIX1 F1 internal store completeness/tombstone controls."""

import pytest

from tools.meterproof import p4_cdc, p4_identities
from tools.meterproof.p4_offset_store import read_internal_connect_offsets


def test_deleted_configuration_retains_offset_namespace(monkeypatch):
    monkeypatch.setattr(
        p4_identities,
        "capture_kafka_offset_bounds",
        lambda *a: {("meterproof_connect_offsets", 0): (0, 1)},
    )
    monkeypatch.setattr(
        p4_cdc,
        "consume_topic_records",
        lambda *a, **k: [
            {
                "topic": "meterproof_connect_offsets",
                "partition": 0,
                "offset": 0,
                "key": ["deleted", {"server": "lab"}],
                "value": {"lsn": 100},
                "tombstone": False,
            }
        ],
    )
    assert read_internal_connect_offsets("deleted") == [
        {"partition": {"server": "lab"}, "offset": {"lsn": 100}}
    ]


def test_durable_offset_tombstone_proves_cleared_namespace(monkeypatch):
    monkeypatch.setattr(
        p4_identities,
        "capture_kafka_offset_bounds",
        lambda *a: {("meterproof_connect_offsets", 0): (0, 2)},
    )
    monkeypatch.setattr(
        p4_cdc,
        "consume_topic_records",
        lambda *a, **k: [
            {
                "topic": "meterproof_connect_offsets",
                "partition": 0,
                "offset": 0,
                "key": ["deleted", {"server": "lab"}],
                "value": {"lsn": 100},
                "tombstone": False,
            },
            {
                "topic": "meterproof_connect_offsets",
                "partition": 0,
                "offset": 1,
                "key": ["deleted", {"server": "lab"}],
                "value": None,
                "tombstone": True,
            },
        ],
    )
    assert read_internal_connect_offsets("deleted") == []


def test_partial_scan_never_means_fresh(monkeypatch):
    monkeypatch.setattr(
        p4_identities,
        "capture_kafka_offset_bounds",
        lambda *a: {("meterproof_connect_offsets", 0): (0, 2)},
    )
    monkeypatch.setattr(p4_cdc, "consume_topic_records", lambda *a, **k: [])
    with pytest.raises(RuntimeError, match="cannot prove"):
        read_internal_connect_offsets("deleted")
