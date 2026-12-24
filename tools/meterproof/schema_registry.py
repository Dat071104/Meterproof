"""Stdlib HTTP client for Apicurio Registry v3 JSON-Schema governance.

The registry is a deploy-time governance service for the local lab: callers register immutable
schema versions, configure compatibility/validity rules, and dry-run candidate schema updates.
Rejected versions return a structured rule-violation context instead of raising, so a caller can
record exact causes; transport/server failures raise fail-closed.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from pathlib import Path
from typing import Any

REGISTRY_IMAGE = (
    "apicurio/apicurio-registry:3.4.1"
    "@sha256:b60915d376d026340cb677286017e4f1df9351a3e4f95acbe63e0d43ab7dd962"
)
REGISTRY_GROUP = "meterproof"
APICURIO_JOURNAL_TOPIC = "meterproof_apicurio_journal"
APICURIO_SNAPSHOTS_TOPIC = "meterproof_apicurio_snapshots"
APICURIO_EVENTS_TOPIC = "meterproof_apicurio_events"
DLQ_TOPIC = "meterproof.dlq.schema_violations"
JSON_CONTENT_TYPE = "application/json"


class RegistryUnavailableError(RuntimeError):
    """The registry endpoint could not be reached or returned an unexpected failure."""


def _http_json(
    method: str,
    url: str,
    payload: Any,
    headers: Mapping[str, str],
    timeout: float,
) -> tuple[int, Any]:
    """Execute one HTTP request and return (status, parsed JSON or text)."""
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request_headers = {"Accept": "application/json", **headers}
    if data is not None:
        request_headers.setdefault("Content-Type", JSON_CONTENT_TYPE)
    request = urllib.request.Request(url, data=data, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = int(response.status)
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        status = int(error.code)
        raw = error.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, OSError, TimeoutError) as error:
        raise RegistryUnavailableError(f"registry request failed: {method} {url}") from error
    if not raw.strip():
        return status, None
    try:
        return status, json.loads(raw)
    except json.JSONDecodeError:
        return status, raw


def _parse_rejection(status: int, body: Any) -> dict[str, Any] | None:
    if 200 <= status < 300:
        return None
    if not isinstance(body, Mapping):
        return {
            "http_status": status,
            "name": None,
            "title": None,
            "detail": str(body),
            "rule_type": None,
            "causes": [],
        }
    violation = body.get("ruleViolation")
    violation_map = violation if isinstance(violation, Mapping) else {}
    raw_causes = violation_map.get("causes")
    causes: list[dict[str, str]] = []
    if isinstance(raw_causes, list):
        for item in raw_causes:
            if isinstance(item, Mapping):
                causes.append(
                    {
                        "description": str(item.get("description", "")),
                        "context": str(item.get("context", "")),
                    }
                )
    return {
        "http_status": status,
        "name": body.get("name"),
        "title": body.get("title"),
        "detail": body.get("detail"),
        "rule_type": violation_map.get("ruleType"),
        "causes": causes,
    }


def _natural_version_key(version: str) -> tuple[tuple[int, object], ...]:
    parts: list[tuple[int, object]] = []
    current = ""
    digits = False
    for char in version:
        if char.isdigit():
            if not digits and current:
                parts.append((0, current))
                current = ""
            current += char
            digits = True
        else:
            if digits and current:
                parts.append((1, int(current)))
                current = ""
            current += char
            digits = False
    if current:
        parts.append((1, int(current)) if digits else (0, current))
    return tuple(parts)


class SchemaRegistryClient:
    """Small typed client over the registry v3 group/artifact/rule/version endpoints."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8086",
        *,
        group_id: str = REGISTRY_GROUP,
        timeout: float = 10.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.group_id = group_id
        self.timeout = timeout

    @property
    def api_base(self) -> str:
        return f"{self.base_url}/apis/registry/v3"

    def _url(self, *segments: str, query: Mapping[str, str] | None = None) -> str:
        encoded = [urllib.parse.quote(segment, safe="") for segment in segments]
        url = "/".join([self.api_base, *encoded])
        if query:
            url += "?" + urllib.parse.urlencode(dict(query))
        return url

    def _request(
        self,
        method: str,
        url: str,
        payload: Any = None,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> tuple[int, Any]:
        return _http_json(method, url, payload, headers or {}, self.timeout)

    def system_info(self) -> dict[str, Any]:
        status, body = self._request("GET", self._url("system", "info"))
        if status != 200 or not isinstance(body, Mapping):
            raise RegistryUnavailableError(f"registry system info failed (HTTP {status})")
        return dict(body)

    def ensure_group(self, *, description: str = "METERPROOF schema governance") -> dict[str, Any]:
        group_url = self._url("groups", self.group_id)
        status, body = self._request("GET", group_url)
        if status == 200:
            return {"ok": True, "status": status, "created": False, "body": body}
        if status != 404:
            return {"ok": False, "status": status, "created": False, "body": body}
        status, body = self._request(
            "POST",
            self._url("groups"),
            {"groupId": self.group_id, "description": description},
        )
        return {
            "ok": status in (200, 201, 204, 409),
            "status": status,
            "created": status in (200, 201),
            "body": body,
        }

    def get_artifact(self, artifact_id: str) -> dict[str, Any]:
        status, body = self._request(
            "GET", self._url("groups", self.group_id, "artifacts", artifact_id)
        )
        return {"ok": status == 200, "status": status, "body": body}

    def register_artifact(
        self,
        artifact_id: str,
        schema_text: str,
        *,
        version: str = "1",
        name: str | None = None,
        artifact_type: str = "JSON",
        content_type: str = JSON_CONTENT_TYPE,
    ) -> dict[str, Any]:
        payload = {
            "artifactId": artifact_id,
            "artifactType": artifact_type,
            "name": name or artifact_id,
            "firstVersion": {
                "version": version,
                "content": {"content": schema_text, "contentType": content_type},
            },
        }
        status, body = self._request(
            "POST", self._url("groups", self.group_id, "artifacts"), payload
        )
        return {
            "ok": status in (200, 201),
            "status": status,
            "artifact_id": artifact_id,
            "version": version,
            "body": body,
            "rejection": _parse_rejection(status, body),
        }

    def configure_rule(self, artifact_id: str, rule_type: str, config: str) -> dict[str, Any]:
        payload = {"ruleType": rule_type, "config": config}
        status, body = self._request(
            "POST",
            self._url("groups", self.group_id, "artifacts", artifact_id, "rules"),
            payload,
        )
        return {
            "ok": status in (200, 201, 204),
            "status": status,
            "rule_type": rule_type,
            "config": config,
            "body": body,
        }

    def get_rule(self, artifact_id: str, rule_type: str) -> dict[str, Any]:
        status, body = self._request(
            "GET",
            self._url("groups", self.group_id, "artifacts", artifact_id, "rules", rule_type),
        )
        observed = body.get("config") if isinstance(body, Mapping) else None
        return {
            "ok": status == 200,
            "status": status,
            "rule_type": rule_type,
            "config": observed,
            "body": body,
        }

    def register_version(
        self,
        artifact_id: str,
        schema_text: str,
        *,
        version: str,
        dry_run: bool = False,
        content_type: str = JSON_CONTENT_TYPE,
    ) -> dict[str, Any]:
        payload = {
            "version": version,
            "content": {"content": schema_text, "contentType": content_type},
        }
        query = {"dryRun": "true"} if dry_run else None
        status, body = self._request(
            "POST",
            self._url(
                "groups",
                self.group_id,
                "artifacts",
                artifact_id,
                "versions",
                query=query,
            ),
            payload,
        )
        ok = status in (200, 201)
        return {
            "ok": ok,
            "status": status,
            "artifact_id": artifact_id,
            "version": version,
            "dry_run": dry_run,
            "body": body,
            "rejection": None if ok else _parse_rejection(status, body),
        }

    def list_versions(self, artifact_id: str) -> dict[str, Any]:
        status, body = self._request(
            "GET", self._url("groups", self.group_id, "artifacts", artifact_id, "versions")
        )
        versions: list[dict[str, Any]] = []
        if isinstance(body, Mapping) and isinstance(body.get("versions"), list):
            versions = [dict(item) for item in body["versions"] if isinstance(item, Mapping)]
        return {
            "ok": status == 200,
            "status": status,
            "count": len(versions),
            "versions": versions,
            "body": body,
        }

    def latest_version(self, artifact_id: str) -> str | None:
        listed = self.list_versions(artifact_id)
        if not listed["ok"] or not listed["versions"]:
            return None
        labels = [str(item.get("version", "")) for item in listed["versions"]]
        labels = [label for label in labels if label]
        if not labels:
            return None
        return max(labels, key=_natural_version_key)


def ensure_schema_registry_topics(compose_file: str | Path) -> list[str]:
    """Pre-create the Apicurio journal/snapshots/events topics and the DLQ topic."""
    from tools.meterproof.p4_setup import DEFAULT_RETENTION_MS, ensure_p4_kafka_topics

    ensure_p4_kafka_topics(
        compose_file,
        topics=[APICURIO_JOURNAL_TOPIC],
        partitions=1,
        retention_ms=-1,
        retention_bytes=-1,
    )
    ensure_p4_kafka_topics(
        compose_file,
        topics=[APICURIO_SNAPSHOTS_TOPIC],
        partitions=1,
        retention_ms=-1,
        retention_bytes=-1,
    )
    ensure_p4_kafka_topics(
        compose_file,
        topics=[APICURIO_EVENTS_TOPIC],
        partitions=1,
        retention_ms=-1,
        retention_bytes=-1,
    )
    ensure_p4_kafka_topics(
        compose_file,
        topics=[DLQ_TOPIC],
        partitions=1,
        retention_ms=DEFAULT_RETENTION_MS,
    )
    return [APICURIO_JOURNAL_TOPIC, APICURIO_SNAPSHOTS_TOPIC, APICURIO_EVENTS_TOPIC, DLQ_TOPIC]
