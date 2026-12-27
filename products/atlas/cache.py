"""Version-keyed, tenant-isolated Atlas answer cache (Atlas A3.2 / A0.4)."""

from __future__ import annotations

import copy
import hashlib
import json
import threading
from collections import OrderedDict
from collections.abc import Callable, Mapping
from typing import Any

CACHE_KEY_FIELDS: tuple[str, ...] = (
    "schema_version",
    "tenant_id",
    "report_version_id",
    "source_manifest_sha256",
    "scope",
    "billing_period_id",
    "origin",
    "normalized_question_text",
    "query_sha256",
    "prompt_version",
    "claim_policy_version",
    "tool_registry_version",
    "pinned_model_id",
    "evidence_capsule_sha256",
    "contract_version",
)

_REQUIRED_NONBLANK_FIELDS = frozenset(
    {
        "schema_version",
        "tenant_id",
        "normalized_question_text",
        "query_sha256",
        "prompt_version",
        "claim_policy_version",
        "tool_registry_version",
        "pinned_model_id",
        "contract_version",
    }
)
_TRANSIENT_ABSTENTION_REASONS = frozenset(
    {
        "TOOL_ERROR",
        "MODEL_UNAVAILABLE",
        "BUDGET_EXCEEDED",
    }
)


def normalize_question_text(text: str) -> str:
    """Normalize question whitespace and casing for deterministic cache keys."""
    return " ".join(str(text).split()).casefold()


def build_cache_key(fields: Mapping[str, Any] | None = None, **overrides: Any) -> str:
    """Compute the canonical SHA-256 key over all 15 required immutable fields."""
    if fields is None:
        merged: dict[str, Any] = {}
    elif isinstance(fields, Mapping):
        merged = dict(fields)
    else:
        raise ValueError("cache key fields must be a mapping")
    if overrides:
        merged.update(overrides)
    required = set(CACHE_KEY_FIELDS)
    present = set(merged)
    if present != required:
        missing = sorted(required - present)
        unexpected = sorted(present - required)
        raise ValueError(f"cache key fields mismatch; missing={missing} unexpected={unexpected}")
    normalized: dict[str, str] = {}
    for field in CACHE_KEY_FIELDS:
        value = merged[field]
        if not isinstance(value, str):
            raise TypeError(f"cache key field {field} must be a string")
        if "\n" in value or "\r" in value:
            raise ValueError(f"cache key field {field} must be single-line")
        if field in _REQUIRED_NONBLANK_FIELDS and not value.strip():
            raise ValueError(f"cache key field {field} must be non-blank")
        if field != "normalized_question_text" and value.strip() == "*":
            raise ValueError(f"cache key field {field} must not be a wildcard")
        normalized[field] = value
    if "*" in normalized["tenant_id"]:
        raise ValueError("cache key tenant_id must not contain wildcards")
    canonical = json.dumps(
        {field: normalized[field] for field in CACHE_KEY_FIELDS},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


class VersionedAnswerCache:
    """Thread-safe bounded LRU cache that never stores transient failures."""

    def __init__(
        self,
        *,
        max_entries: int = 256,
        ttl_seconds: float | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if isinstance(max_entries, bool) or not isinstance(max_entries, int) or max_entries < 1:
            raise ValueError("max_entries must be an integer >= 1")
        if ttl_seconds is not None and (
            isinstance(ttl_seconds, bool)
            or not isinstance(ttl_seconds, (int, float))
            or ttl_seconds <= 0
        ):
            raise ValueError("ttl_seconds must be positive or None")
        if clock is not None and not callable(clock):
            raise ValueError("clock must be callable")
        self._max_entries = max_entries
        self._ttl_seconds = None if ttl_seconds is None else float(ttl_seconds)
        self._clock = clock
        self._lock = threading.RLock()
        self._entries: OrderedDict[str, tuple[str, float | None, dict[str, Any]]] = OrderedDict()

    @property
    def max_entries(self) -> int:
        return self._max_entries

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "entries": len(self._entries),
                "max_entries": self._max_entries,
                "ttl_seconds": self._ttl_seconds,
            }

    def _entry_expired(self, expires_at: float | None) -> bool:
        if self._ttl_seconds is None or self._clock is None or expires_at is None:
            return False
        return self._clock() >= expires_at

    def set(self, key: str, answer: Mapping[str, Any]) -> bool:
        if not isinstance(key, str) or len(key) != 64:
            raise ValueError("cache key must be a 64-character SHA-256 hex string")
        if not isinstance(answer, Mapping):
            raise TypeError("answer must be a mapping")
        if (
            answer.get("status") != "ANSWERED"
            or answer.get("abstention_reason") is not None
            or answer.get("abstention_reason") in _TRANSIENT_ABSTENTION_REASONS
        ):
            return False
        stored = copy.deepcopy(dict(answer))
        cache_block = stored.get("cache")
        if not isinstance(cache_block, dict):
            cache_block = {}
            stored["cache"] = cache_block
        cache_block["hit"] = False
        tenant_id = str(stored.get("tenant_id", ""))
        now = self._clock() if self._clock is not None else None
        expires_at = (
            now + self._ttl_seconds if now is not None and self._ttl_seconds is not None else None
        )
        with self._lock:
            if key in self._entries:
                del self._entries[key]
            while len(self._entries) >= self._max_entries:
                self._entries.popitem(last=False)
            self._entries[key] = (tenant_id, expires_at, stored)
        return True

    def refresh_pointer_status(
        self,
        answer: Mapping[str, Any],
        *,
        live_pointer_lookup: Callable[[Mapping[str, Any]], Any],
    ) -> dict[str, Any]:
        """Return a hit copy with live citation pointer status while preserving claims/numbers."""
        if not isinstance(answer, Mapping):
            raise TypeError("answer must be a mapping")
        if not callable(live_pointer_lookup):
            raise TypeError("live_pointer_lookup must be callable")
        refreshed = copy.deepcopy(dict(answer))
        cache_block = refreshed.get("cache")
        if not isinstance(cache_block, dict):
            cache_block = {}
            refreshed["cache"] = cache_block
        cache_block["hit"] = True
        citations = refreshed.get("citations", [])
        if isinstance(citations, list):
            for citation in citations:
                if not isinstance(citation, dict):
                    continue
                try:
                    resolved = live_pointer_lookup(copy.deepcopy(citation))
                except Exception:  # noqa: BLE001 - live lookup failure fails closed
                    citation["pointer_status"] = "UNKNOWN"
                    continue
                if resolved in {"CURRENT", "NOT_CURRENT_VERSION"}:
                    citation["pointer_status"] = resolved
                elif resolved == citation.get("report_version_id") and resolved is not None:
                    citation["pointer_status"] = "CURRENT"
                elif isinstance(resolved, str) and resolved:
                    citation["pointer_status"] = "NOT_CURRENT_VERSION"
                else:
                    citation["pointer_status"] = "UNKNOWN"
        return refreshed

    def get(
        self,
        key: str,
        *,
        live_pointer_lookup: Callable[[Mapping[str, Any]], Any] | None = None,
    ) -> dict[str, Any] | None:
        if not isinstance(key, str) or len(key) != 64:
            raise ValueError("cache key must be a 64-character SHA-256 hex string")
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            _tenant_id, expires_at, stored = entry
            if self._entry_expired(expires_at):
                del self._entries[key]
                return None
            self._entries.move_to_end(key)
            copied = copy.deepcopy(stored)
        if live_pointer_lookup is not None:
            return self.refresh_pointer_status(copied, live_pointer_lookup=live_pointer_lookup)
        cache_block = copied.get("cache")
        if not isinstance(cache_block, dict):
            cache_block = {}
            copied["cache"] = cache_block
        cache_block["hit"] = True
        return copied

    def wipe_tenant(self, tenant_id: str) -> int:
        if not isinstance(tenant_id, str) or not tenant_id.strip():
            raise ValueError("tenant_id must be a non-blank string")
        removed = 0
        with self._lock:
            for key in list(self._entries):
                if self._entries[key][0] == tenant_id:
                    del self._entries[key]
                    removed += 1
        return removed

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
