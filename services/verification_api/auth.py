"""Isolated read-client bearer authentication and public-demo context derivation."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from pathlib import Path

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class AuthenticationError(ValueError):
    """The request supplied missing or invalid bearer credentials."""


class ReadClientRegistryError(ValueError):
    """The verification API read-client registry is missing or invalid."""


class PublicDemoAccessDenied(ValueError):
    """Anonymous access is disabled or the configured demo tenant is not public_demo."""


@dataclass(frozen=True)
class ReadClient:
    tenant_id: str
    scope: str = "read"


@dataclass(frozen=True)
class ReadContext:
    tenant_id: str
    anonymous: bool
    origin_filter: str | None
    client_key: str


def _load_read_registry(path_value: str | None) -> list[tuple[str, ReadClient]]:
    if not path_value:
        raise ReadClientRegistryError
    path = Path(path_value)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise ReadClientRegistryError from None
    if not isinstance(raw, dict) or set(raw) != {"clients"}:
        raise ReadClientRegistryError
    entries = raw["clients"]
    if not isinstance(entries, list):
        raise ReadClientRegistryError

    registry: list[tuple[str, ReadClient]] = []
    seen_hashes: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ReadClientRegistryError
        if set(entry) != {"token_sha256", "tenant_id", "scope"}:
            raise ReadClientRegistryError
        digest = entry.get("token_sha256")
        tenant_id = entry.get("tenant_id")
        scope = entry.get("scope")
        if (
            not isinstance(digest, str)
            or _SHA256_RE.fullmatch(digest) is None
            or digest in seen_hashes
            or not isinstance(tenant_id, str)
            or not tenant_id.strip()
            or scope != "read"
        ):
            raise ReadClientRegistryError
        seen_hashes.add(digest)
        registry.append((digest, ReadClient(tenant_id=tenant_id, scope="read")))
    return registry


def authenticate_read_bearer(
    authorization: str | None,
    clients_file: str | None,
) -> tuple[ReadClient, str]:
    """Authenticate a bearer token against the read-only verification client registry."""
    if not isinstance(authorization, str):
        raise AuthenticationError
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1]:
        raise AuthenticationError
    token_digest = hashlib.sha256(parts[1].encode("utf-8")).hexdigest()
    for configured_digest, client in _load_read_registry(clients_file):
        if hmac.compare_digest(token_digest, configured_digest):
            return client, token_digest[:16]
    raise AuthenticationError
