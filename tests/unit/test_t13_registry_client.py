"""Offline unit tests for the stdlib Apicurio v3 schema registry client."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tools.meterproof import schema_registry
from tools.meterproof.schema_registry import (
    SchemaRegistryClient,
    _parse_rejection,
)

BREAKING_BODY: dict[str, Any] = {
    "causes": [
        {"description": "A property was made 'required'.", "context": "/required/9"},
        {
            "description": "The 'properties' constraints were narrowed to accept fewer objects.",
            "context": "/properties",
        },
    ],
    "detail": "Incompatible artifact: source_receipt.v1 [JSON], num of incompatible diffs: {2}",
    "title": "Incompatible artifact: source_receipt.v1 [JSON]",
    "status": 400,
    "name": "RuleViolationException",
    "ruleViolation": {
        "causes": [
            {"description": "A property was made 'required'.", "context": "/required/9"},
            {
                "description": "The 'properties' constraints were narrowed to accept fewer objects.",
                "context": "/properties",
            },
        ],
        "ruleType": "COMPATIBILITY",
    },
}


def test_register_artifact_rules_and_compatible_version_requests() -> None:
    calls: list[tuple[str, str, Any]] = []

    def fake_http(
        method: str,
        url: str,
        payload: Any,
        headers: dict[str, str],
        timeout: float,
    ) -> tuple[int, Any]:
        del headers, timeout
        calls.append((method, url, payload))
        if url.endswith("/groups/meterproof/artifacts"):
            return 200, {
                "artifact": {"artifactId": "source_receipt.v1", "groupId": "meterproof"},
                "version": {"version": "1"},
            }
        if url.endswith("/artifacts/source_receipt.v1/rules"):
            return 204, None
        if url.endswith("/artifacts/source_receipt.v1/rules/COMPATIBILITY"):
            return 200, {"ruleType": "COMPATIBILITY", "config": "BACKWARD"}
        if url.endswith("/artifacts/source_receipt.v1/versions?dryRun=true"):
            return 200, {"version": "2", "state": "ENABLED"}
        if url.endswith("/artifacts/source_receipt.v1/versions"):
            return 200, {"version": "2", "state": "ENABLED"}
        raise AssertionError(f"unexpected call {method} {url}")

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(schema_registry, "_http_json", fake_http)
    try:
        client = SchemaRegistryClient("http://127.0.0.1:8086")
        registered = client.register_artifact("source_receipt.v1", '{"type":"object"}')
        assert registered["ok"] is True
        assert registered["status"] == 200
        assert calls[0][0] == "POST"
        assert calls[0][2]["artifactType"] == "JSON"
        assert calls[0][2]["firstVersion"]["content"]["contentType"] == "application/json"

        configured = client.configure_rule("source_receipt.v1", "COMPATIBILITY", "BACKWARD")
        assert configured["ok"] is True
        assert calls[1][2] == {"ruleType": "COMPATIBILITY", "config": "BACKWARD"}
        readback = client.get_rule("source_receipt.v1", "COMPATIBILITY")
        assert readback["ok"] is True
        assert readback["config"] == "BACKWARD"

        dry_run = client.register_version(
            "source_receipt.v1", '{"type":"object"}', version="2", dry_run=True
        )
        assert dry_run["ok"] is True
        assert dry_run["dry_run"] is True
        assert calls[3][1].endswith("/versions?dryRun=true")
        assert dry_run["rejection"] is None

        committed = client.register_version("source_receipt.v1", '{"type":"object"}', version="2")
        assert committed["ok"] is True
        assert calls[4][1].endswith("/versions")
    finally:
        monkeypatch.undo()


def test_breaking_version_maps_rule_violation_and_never_raises() -> None:
    def fake_http(
        method: str,
        url: str,
        payload: Any,
        headers: dict[str, str],
        timeout: float,
    ) -> tuple[int, Any]:
        del method, url, payload, headers, timeout
        return 400, BREAKING_BODY

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(schema_registry, "_http_json", fake_http)
    try:
        client = SchemaRegistryClient()
        result = client.register_version(
            "source_receipt.v1", '{"type":"object"}', version="3", dry_run=True
        )
        assert result["ok"] is False
        assert result["status"] == 400
        assert result["dry_run"] is True
        rejection = result["rejection"]
        assert rejection is not None
        assert rejection["http_status"] == 400
        assert rejection["name"] == "RuleViolationException"
        assert rejection["rule_type"] == "COMPATIBILITY"
        assert rejection["detail"].startswith("Incompatible artifact")
        assert rejection["causes"] == [
            {"description": "A property was made 'required'.", "context": "/required/9"},
            {
                "description": "The 'properties' constraints were narrowed to accept fewer objects.",
                "context": "/properties",
            },
        ]
    finally:
        monkeypatch.undo()


def test_version_listing_and_latest_selection_are_deterministic() -> None:
    def fake_http(
        method: str,
        url: str,
        payload: Any,
        headers: dict[str, str],
        timeout: float,
    ) -> tuple[int, Any]:
        del method, url, payload, headers, timeout
        return 200, {
            "count": 2,
            "versions": [
                {"version": "1", "createdOn": "2026-12-24T14:00:00Z"},
                {"version": "2", "createdOn": "2026-12-24T14:00:01Z"},
            ],
        }

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(schema_registry, "_http_json", fake_http)
    try:
        client = SchemaRegistryClient()
        listed = client.list_versions("source_receipt.v1")
        assert listed["ok"] is True
        assert listed["count"] == 2
        assert listed["versions"][0]["version"] == "1"
        assert client.latest_version("source_receipt.v1") == "2"
    finally:
        monkeypatch.undo()


def test_rejection_parse_handles_non_json_error_and_success_has_none() -> None:
    assert _parse_rejection(200, {"version": "2"}) is None
    parsed = _parse_rejection(500, "gateway text")
    assert parsed is not None
    assert parsed["http_status"] == 500
    assert parsed["detail"] == "gateway text"
    assert parsed["causes"] == []
    assert json.dumps(parsed)


def test_transport_failure_raises_fail_closed() -> None:
    def fake_http(
        method: str,
        url: str,
        payload: Any,
        headers: dict[str, str],
        timeout: float,
    ) -> tuple[int, Any]:
        del method, url, payload, headers, timeout
        raise schema_registry.RegistryUnavailableError("registry request failed")

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(schema_registry, "_http_json", fake_http)
    try:
        client = SchemaRegistryClient()
        with pytest.raises(schema_registry.RegistryUnavailableError):
            client.system_info()
    finally:
        monkeypatch.undo()
