"""Server-side Atlas auth scope and read-token registry (Atlas A1.4)."""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass, field
from typing import Any

from products.atlas.errors import AtlasAuthError
from products.atlas.mart import ALLOWED_ORIGINS


def _digest_token(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


def _validate_token_text(value: Any, field_name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string")
    if not value.strip() or "\n" in value or "\r" in value or " " in value.strip():
        raise ValueError(f"{field_name} must be a single-line non-blank token")
    return value


@dataclass(frozen=True)
class AuthScope:
    """Trusted server-side read context for exactly one tenant scope."""

    tenant_id: str
    bearer_token: str | None = field(default=None, repr=False)
    anonymous: bool = False
    origin_filter: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.tenant_id, str) or not self.tenant_id.strip():
            raise ValueError("tenant_id must be a non-blank string")
        if "\n" in self.tenant_id or "\r" in self.tenant_id:
            raise ValueError("tenant_id must not contain newlines")
        if self.origin_filter is not None and self.origin_filter not in ALLOWED_ORIGINS:
            raise ValueError("origin_filter must be a known origin")
        if self.anonymous:
            if self.bearer_token is not None:
                raise ValueError("anonymous scope must not carry a bearer token")
            if self.origin_filter != "SYNTHETIC":
                raise ValueError("anonymous scope is restricted to SYNTHETIC origin")
        else:
            if not isinstance(self.bearer_token, str) or not self.bearer_token.strip():
                raise ValueError("non-anonymous scope requires a readable bearer token")
            if "\n" in self.bearer_token or "\r" in self.bearer_token:
                raise ValueError("bearer_token must not contain newlines")


class AtlasAuthConfig:
    """Server-side bearer token registry and optional public demo configuration."""

    def __init__(self, *, public_demo_tenant: str | None = None) -> None:
        if public_demo_tenant is not None and (
            not isinstance(public_demo_tenant, str)
            or not public_demo_tenant.strip()
            or "\n" in public_demo_tenant
            or "\r" in public_demo_tenant
        ):
            raise ValueError("public_demo_tenant must be a non-blank single-line string")
        self._public_demo_tenant = public_demo_tenant
        self._token_scopes: dict[bytes, AuthScope] = {}

    @property
    def public_demo_tenant(self) -> str | None:
        return self._public_demo_tenant

    def register_token(
        self,
        token: str,
        *,
        tenant_id: str,
        origin_filter: str | None = None,
    ) -> AuthScope:
        cleaned = _validate_token_text(token, "token")
        scope = AuthScope(
            tenant_id=tenant_id,
            bearer_token=cleaned,
            anonymous=False,
            origin_filter=origin_filter,
        )
        digest = _digest_token(cleaned)
        if digest in self._token_scopes:
            raise ValueError("token is already registered")
        self._token_scopes[digest] = scope
        return scope

    def revoke_token(self, token: str) -> bool:
        digest = _digest_token(token)
        return self._token_scopes.pop(digest, None) is not None

    def _anonymous_scope(self) -> AuthScope:
        if self._public_demo_tenant is None:
            raise AtlasAuthError("unauthorized", status_code=401)
        return AuthScope(
            tenant_id=self._public_demo_tenant,
            bearer_token=None,
            anonymous=True,
            origin_filter="SYNTHETIC",
        )

    def resolve(self, authorization_header: str | None) -> AuthScope:
        """Resolve tenant identity strictly from server-side credentials; never headers."""
        if authorization_header is None:
            return self._anonymous_scope()
        parts = authorization_header.strip().split(None, 1)
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
            raise AtlasAuthError("unauthorized", status_code=401)
        token = parts[1].strip()
        digest = _digest_token(token)
        matched: AuthScope | None = None
        for registered_digest, scope in self._token_scopes.items():
            if hmac.compare_digest(registered_digest, digest):
                matched = scope
                break
        if matched is None:
            raise AtlasAuthError("unauthorized", status_code=401)
        return matched
