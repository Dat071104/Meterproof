"""Fixed-path, GET-only verification_api HTTP client for Atlas (A2.1)."""

from __future__ import annotations

import json
import re
from typing import Any, Self
from urllib.parse import urlsplit

import httpx

from products.atlas.errors import (
    AtlasApiAuthError,
    AtlasApiError,
    AtlasApiNotFoundError,
    AtlasApiRateLimitedError,
    AtlasApiRequestError,
    AtlasApiTimeoutError,
    AtlasApiTransientError,
    AtlasUnsafeRequestError,
)

_PATH_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_ALLOWED_SCHEMES = frozenset({"http", "https"})


def validate_path_segment(value: Any, *, field_name: str = "identifier") -> str:
    """Validate a single bounded URL path segment; rejects traversal and separators."""
    if not isinstance(value, str) or not value:
        raise AtlasUnsafeRequestError(f"{field_name} must be a non-empty path segment")
    if value in {".", ".."} or ".." in value:
        raise AtlasUnsafeRequestError(f"{field_name} must not contain path traversal")
    if _PATH_SEGMENT_RE.fullmatch(value) is None:
        raise AtlasUnsafeRequestError(
            f"{field_name} contains characters outside the fixed-route allowlist"
        )
    return value


def validate_base_url(base_url: Any, *, allowed_hosts: tuple[str, ...] | None = None) -> str:
    """Validate the fixed read broker base URL (http/https, no credentials, no query)."""
    if not isinstance(base_url, str) or not base_url.strip():
        raise AtlasUnsafeRequestError("base_url must be a non-empty http(s) URL")
    if any(ch.isspace() for ch in base_url):
        raise AtlasUnsafeRequestError("base_url must not contain whitespace")
    parsed = urlsplit(base_url)
    if parsed.scheme not in _ALLOWED_SCHEMES:
        raise AtlasUnsafeRequestError("base_url scheme must be http or https")
    if parsed.username is not None or parsed.password is not None:
        raise AtlasUnsafeRequestError("base_url must not contain credentials")
    if parsed.query or parsed.fragment:
        raise AtlasUnsafeRequestError("base_url must not contain query or fragment")
    if parsed.path not in {"", "/"}:
        raise AtlasUnsafeRequestError("base_url must not include an arbitrary path prefix")
    if not parsed.hostname:
        raise AtlasUnsafeRequestError("base_url must include a hostname")
    if allowed_hosts is not None and (not allowed_hosts or parsed.hostname not in allowed_hosts):
        raise AtlasUnsafeRequestError("base_url host is not in the pinned host allowlist")
    host = parsed.hostname
    if ":" in host:
        host = f"[{host}]"
    if parsed.port is not None:
        host = f"{host}:{parsed.port}"
    return f"{parsed.scheme}://{host}"


class VerificationApiClient:
    """Read-only GET wrapper over the frozen `/v1/*` verification_api routes."""

    def __init__(
        self,
        base_url: str,
        *,
        bearer_token: str,
        timeout: float = 5.0,
        transport: httpx.BaseTransport | None = None,
        allowed_hosts: tuple[str, ...] | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self._base_url = validate_base_url(base_url, allowed_hosts=allowed_hosts)
        if (
            not isinstance(bearer_token, str)
            or not bearer_token.strip()
            or any(char.isspace() for char in bearer_token)
        ):
            raise AtlasUnsafeRequestError("bearer_token must be a non-blank single-line value")
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self._bearer_token = bearer_token
        self._owns_client = client is None
        if client is not None:
            self._client = client
        else:
            self._client = httpx.Client(
                base_url=self._base_url,
                timeout=httpx.Timeout(timeout),
                transport=transport,
                follow_redirects=False,
            )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _get(
        self,
        path: str,
        *,
        params: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self._bearer_token}", "Accept": "application/json"}
        try:
            response = self._client.get(path, params=params, headers=headers)
        except httpx.TimeoutException:
            raise AtlasApiTimeoutError("upstream read timeout") from None
        except httpx.TransportError:
            raise AtlasApiTransientError("upstream transport error") from None
        except httpx.HTTPError:
            raise AtlasApiTransientError("upstream request failed") from None
        status = response.status_code
        if status == 404:
            raise AtlasApiNotFoundError("resource not found")
        if status in (401, 403):
            raise AtlasApiAuthError("upstream authorization rejected")
        if status == 429:
            raise AtlasApiRateLimitedError("upstream rate limit")
        if status >= 500:
            raise AtlasApiTransientError("upstream unavailable")
        if status >= 400:
            raise AtlasApiRequestError("upstream rejected request")
        if 300 <= status < 400 or status != 200:
            raise AtlasApiRequestError("upstream returned an unexpected redirect or status")
        try:
            payload = response.json()
        except (ValueError, json.JSONDecodeError):
            raise AtlasApiTransientError("upstream returned invalid JSON") from None
        if not isinstance(payload, dict):
            raise AtlasApiTransientError("upstream returned a non-object payload")
        return payload

    def list_reports(
        self,
        *,
        scope: str | None = None,
        billing_period_id: str | None = None,
        origin: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, str] = {}
        if scope is not None:
            params["scope"] = scope
        if billing_period_id is not None:
            params["billing_period_id"] = billing_period_id
        if origin is not None:
            params["origin"] = origin
        return self._get("/v1/reports", params=params or None)

    def get_current_report(
        self, *, scope: str, billing_period_id: str, origin: str
    ) -> dict[str, Any]:
        return self._get(
            "/v1/reports/current",
            params={
                "scope": scope,
                "billing_period_id": billing_period_id,
                "origin": origin,
            },
        )

    def get_published_report(self, report_version_id: str) -> dict[str, Any]:
        segment = validate_path_segment(report_version_id, field_name="report_version_id")
        return self._get(f"/v1/reports/{segment}")

    def get_report_detail(self, report_version_id: str) -> dict[str, Any]:
        segment = validate_path_segment(report_version_id, field_name="report_version_id")
        return self._get(f"/v1/reports/{segment}/detail")

    def get_report_coverage(self, report_version_id: str) -> dict[str, Any]:
        segment = validate_path_segment(report_version_id, field_name="report_version_id")
        return self._get(f"/v1/reports/{segment}/coverage")

    def list_incidents(self) -> dict[str, Any]:
        return self._get("/v1/incidents")

    def get_incident(self, incident_id: str) -> dict[str, Any]:
        segment = validate_path_segment(incident_id, field_name="incident_id")
        return self._get(f"/v1/incidents/{segment}")

    def coverage_and_limits(self) -> dict[str, Any]:
        return self._get("/v1/coverage-and-limits")


__all__ = [
    "AtlasApiError",
    "VerificationApiClient",
    "validate_base_url",
    "validate_path_segment",
]
