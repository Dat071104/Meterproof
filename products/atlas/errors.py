"""Typed error hierarchy shared by the Atlas read-only product package."""

from __future__ import annotations


class AtlasError(Exception):
    """Base error for Atlas runtime components."""


class AtlasApiError(AtlasError):
    """Sanitized error raised by the read-only verification_api HTTP client."""

    status_code: int = 500
    error_code: str = "api_error"


class AtlasApiNotFoundError(AtlasApiError):
    status_code = 404
    error_code = "not_found"


class AtlasApiAuthError(AtlasApiError):
    status_code = 401
    error_code = "unauthorized"


class AtlasApiRateLimitedError(AtlasApiError):
    status_code = 429
    error_code = "rate_limited"


class AtlasApiTransientError(AtlasApiError):
    status_code = 503
    error_code = "upstream_unavailable"


class AtlasApiTimeoutError(AtlasApiTransientError):
    status_code = 504
    error_code = "timeout"


class AtlasApiRequestError(AtlasApiError):
    status_code = 400
    error_code = "bad_request"


class AtlasUnsafeRequestError(AtlasError):
    """Base URL, path segment, or argument failed fixed-route validation."""


class AtlasAuthError(AtlasError):
    """Bearer credentials are missing or invalid."""

    def __init__(self, message: str = "unauthorized", *, status_code: int = 401) -> None:
        super().__init__(message)
        self.status_code = status_code
