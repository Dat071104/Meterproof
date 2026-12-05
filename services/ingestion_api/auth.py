"""Hashed API-client authentication and server-derived provider identity."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_PROVIDER_SLUG_RE = re.compile(r"^[a-z0-9]+(?:[-_][a-z0-9]+)*$")


class AuthenticationError(ValueError):
    """The request has no valid bearer token."""


class ClientRegistryError(ValueError):
    """The external API-client registry is missing or invalid."""


@dataclass(frozen=True)
class ProviderBinding:
    provider_id: str
    provider_account_ref: str


@dataclass(frozen=True)
class APIClient:
    tenant_id: str
    provider_binding: ProviderBinding | None


def _parse_binding(value: Any) -> ProviderBinding | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"provider_id", "provider_account_ref"}:
        raise ClientRegistryError
    provider_id = value["provider_id"]
    account_ref = value["provider_account_ref"]
    if (
        not isinstance(provider_id, str)
        or _PROVIDER_SLUG_RE.fullmatch(provider_id) is None
        or not isinstance(account_ref, str)
        or not account_ref.strip()
        or len(account_ref) > 256
    ):
        raise ClientRegistryError
    return ProviderBinding(provider_id, account_ref)


def _load_registry(path_value: str | None) -> list[tuple[str, APIClient]]:
    if not path_value:
        raise ClientRegistryError
    path = Path(path_value)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise ClientRegistryError from None
    if not isinstance(raw, dict) or set(raw) != {"clients"}:
        raise ClientRegistryError
    entries = raw["clients"]
    if not isinstance(entries, list):
        raise ClientRegistryError

    registry: list[tuple[str, APIClient]] = []
    seen_hashes: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ClientRegistryError
        if set(entry) - {"token_sha256", "tenant_id", "provider_binding"}:
            raise ClientRegistryError
        digest = entry.get("token_sha256")
        tenant_id = entry.get("tenant_id")
        if (
            not isinstance(digest, str)
            or _SHA256_RE.fullmatch(digest) is None
            or digest in seen_hashes
            or not isinstance(tenant_id, str)
            or not tenant_id.strip()
        ):
            raise ClientRegistryError
        seen_hashes.add(digest)
        registry.append(
            (digest, APIClient(tenant_id, _parse_binding(entry.get("provider_binding"))))
        )
    return registry


def authenticate_with_digest(
    authorization: str | None, clients_file: str | None
) -> tuple[APIClient, str]:
    if not isinstance(authorization, str):
        raise AuthenticationError
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1]:
        raise AuthenticationError
    token_digest = hashlib.sha256(parts[1].encode("utf-8")).hexdigest()
    for configured_digest, client in _load_registry(clients_file):
        if hmac.compare_digest(token_digest, configured_digest):
            return client, token_digest[:16]
    raise AuthenticationError


def authenticate(authorization: str | None, clients_file: str | None) -> APIClient:
    client, _ = authenticate_with_digest(authorization, clients_file)
    return client
