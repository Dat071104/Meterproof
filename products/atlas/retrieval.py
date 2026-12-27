"""Deterministic SQLite FTS5 versioned evidence retrieval index (Atlas A2.2).

Offline stdlib SQLite only; no Core database DSN, no network, no vectors.
All tenant/origin predicates are server-side SQL bound parameters.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from products.atlas.auth import AuthScope
from products.atlas.mart import ALLOWED_ORIGINS
from products.atlas.security import contains_secret_pattern, frame_untrusted_evidence

REQUIRED_CHUNK_FIELDS: tuple[str, ...] = (
    "tenant_id",
    "source_type",
    "version_id",
    "source_manifest_sha256",
    "chunk_id",
    "stable_source_ref",
    "content_sha256",
    "origin",
    "text",
)
ALLOWED_SOURCE_TYPES: tuple[str, ...] = (
    "RUNBOOK",
    "APPROVED_INCIDENT",
    "KPI_DOC",
    "EVIDENCE_CAPSULE",
)
_STATIC_SOURCE_TYPES = frozenset({"RUNBOOK", "KPI_DOC"})
_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
_SAFE_REF_RE = re.compile(r"^[A-Za-z0-9_.:/-]{1,256}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_INVISIBLE_CHARS = frozenset(
    {
        "\u200b",
        "\u200c",
        "\u200d",
        "\u200e",
        "\u200f",
        "\u202a",
        "\u202b",
        "\u202c",
        "\u202d",
        "\u202e",
        "\u2066",
        "\u2067",
        "\u2068",
        "\u2069",
        "\ufeff",
        "\u00ad",
    }
)


def _normalize_secret_scan_text(text: str) -> str:
    cleaned: list[str] = []
    for char in text:
        if char in _INVISIBLE_CHARS:
            continue
        code = ord(char)
        if char in "\n\t":
            cleaned.append(char)
            continue
        if code < 32 or code == 127 or 0x80 <= code <= 0x9F:
            continue
        cleaned.append(char)
    return "".join(cleaned)


class RetrievalBoundsError(ValueError):
    """A retrieval query or bound violates the fixed safety limits."""


class UnsanitizedChunkError(ValueError):
    """An evidence chunk failed sanitization or content-digest validation."""


def _require_text(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-blank string")
    return value


class VersionedEvidenceIndex:
    """Tenant/version isolated deterministic lexical evidence index."""

    def __init__(
        self,
        database_path: str | Path = ":memory:",
        *,
        max_context_bytes: int = 16384,
        max_query_chars: int = 1000,
        max_top_k: int = 10,
    ) -> None:
        if max_context_bytes <= 0 or max_query_chars <= 0 or max_top_k <= 0:
            raise ValueError("retrieval limits must be positive")
        self._max_context_bytes = max_context_bytes
        self._max_query_chars = max_query_chars
        self._max_top_k = max_top_k
        self._conn = sqlite3.connect(str(database_path))
        self._conn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5("
            "tenant_id UNINDEXED, source_type UNINDEXED, version_id UNINDEXED, "
            "source_manifest_sha256 UNINDEXED, chunk_id UNINDEXED, "
            "stable_source_ref UNINDEXED, content_sha256 UNINDEXED, origin UNINDEXED, "
            "text, tokenize='unicode61')"
        )
        self._conn.commit()

    @property
    def max_context_bytes(self) -> int:
        return self._max_context_bytes

    def close(self) -> None:
        self._conn.close()

    def _validate_chunk(self, chunk: Mapping[str, Any]) -> tuple[str, ...]:
        if not isinstance(chunk, Mapping):
            raise TypeError("chunk must be a mapping")
        if set(chunk) != set(REQUIRED_CHUNK_FIELDS):
            raise ValueError("chunk fields must exactly match the sanitized allowlist")
        values: dict[str, str] = {}
        for field in REQUIRED_CHUNK_FIELDS:
            values[field] = _require_text(chunk.get(field), field)
        if values["source_type"] not in ALLOWED_SOURCE_TYPES:
            raise ValueError("unsupported chunk source_type")
        if values["origin"] not in ALLOWED_ORIGINS:
            raise ValueError("unsupported chunk origin")
        if _SAFE_TOKEN_RE.fullmatch(values["tenant_id"]) is None:
            raise ValueError("invalid tenant_id")
        if _SAFE_TOKEN_RE.fullmatch(values["version_id"]) is None:
            raise ValueError("invalid version_id")
        if _SAFE_TOKEN_RE.fullmatch(values["chunk_id"]) is None:
            raise ValueError("invalid chunk_id")
        if _SAFE_REF_RE.fullmatch(values["stable_source_ref"]) is None:
            raise ValueError("invalid stable_source_ref")
        if _SHA256_RE.fullmatch(values["source_manifest_sha256"]) is None:
            raise ValueError("invalid source_manifest_sha256")
        if _SHA256_RE.fullmatch(values["content_sha256"]) is None:
            raise ValueError("invalid content_sha256")
        text = values["text"]
        if len(text.encode("utf-8")) > self._max_context_bytes:
            raise ValueError("chunk text exceeds the context budget")
        for char in text:
            if char in _INVISIBLE_CHARS:
                raise ValueError("chunk text contains invisible or bidi control characters")
            code = ord(char)
            if code < 32 and char not in {"\n", "\t"}:
                raise ValueError("chunk text contains control characters")
            if code == 127 or 0x80 <= code <= 0x9F:
                raise ValueError("chunk text contains control characters")
        actual_digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if actual_digest != values["content_sha256"]:
            raise UnsanitizedChunkError("content_sha256 does not match sanitized text")
        secret_label = contains_secret_pattern(_normalize_secret_scan_text(text))
        if secret_label is not None:
            raise UnsanitizedChunkError(
                f"chunk text rejected at ingest for secret-like pattern {secret_label}"
            )
        return tuple(values[field] for field in REQUIRED_CHUNK_FIELDS)

    def add_chunk(self, chunk: Mapping[str, Any]) -> None:
        values = self._validate_chunk(chunk)
        (
            tenant_id,
            source_type,
            version_id,
            source_manifest_sha256,
            chunk_id,
            stable_source_ref,
            content_sha256,
            origin,
            text,
        ) = values
        existing = self._conn.execute(
            "SELECT content_sha256 FROM chunks_fts WHERE tenant_id = ? AND version_id = ? "
            "AND source_manifest_sha256 = ? AND chunk_id = ? AND origin = ? LIMIT 1",
            (tenant_id, version_id, source_manifest_sha256, chunk_id, origin),
        ).fetchone()
        if existing is not None:
            if existing[0] == content_sha256:
                return
            raise UnsanitizedChunkError("conflicting duplicate chunk_id content")
        self._conn.execute(
            "INSERT INTO chunks_fts (tenant_id, source_type, version_id, "
            "source_manifest_sha256, chunk_id, stable_source_ref, content_sha256, "
            "origin, text) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                tenant_id,
                source_type,
                version_id,
                source_manifest_sha256,
                chunk_id,
                stable_source_ref,
                content_sha256,
                origin,
                text,
            ),
        )
        self._conn.commit()

    @staticmethod
    def _query_tokens(query: str) -> list[str]:
        seen: set[str] = set()
        tokens: list[str] = []
        for match in re.findall(r"\w+", query.lower()):
            if match in seen:
                continue
            seen.add(match)
            tokens.append(match)
            if len(tokens) >= 16:
                break
        return tokens

    def _pointer_status(
        self,
        *,
        source_type: str,
        version_id: str,
        tenant_id: str,
        resolver: Callable[[str, str], Any] | None,
    ) -> str:
        if source_type in _STATIC_SOURCE_TYPES:
            return "STATIC_DOC"
        if resolver is None:
            return "UNKNOWN_POINTER_STATUS"
        try:
            current = resolver(tenant_id, version_id)
        except Exception:  # noqa: BLE001 - resolver failure fails closed to unknown
            return "UNKNOWN_POINTER_STATUS"
        if current is True:
            return "CURRENT"
        if current is False:
            return "NOT_CURRENT_VERSION"
        if current is None:
            return "UNKNOWN_POINTER_STATUS"
        if str(current) == version_id:
            return "CURRENT"
        return "NOT_CURRENT_VERSION"

    def search(
        self,
        query: str,
        *,
        auth_scope: Any,
        version_id: str | None = None,
        source_types: Sequence[str] | None = None,
        top_k: int = 5,
        current_pointer_resolver: Callable[[str, str], Any] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(query, str):
            raise RetrievalBoundsError("query must be a string")
        if len(query) > self._max_query_chars:
            raise RetrievalBoundsError("query exceeds maximum character length")
        if not isinstance(auth_scope, AuthScope):
            raise RetrievalBoundsError("auth_scope must be an AuthScope")
        if (
            isinstance(top_k, bool)
            or not isinstance(top_k, int)
            or not 1 <= top_k <= self._max_top_k
        ):
            raise RetrievalBoundsError("top_k must be an integer within the configured bounds")
        if current_pointer_resolver is not None and not callable(current_pointer_resolver):
            raise RetrievalBoundsError("current_pointer_resolver must be callable or None")
        selected_types: list[str] | None = None
        if source_types is not None:
            if isinstance(source_types, (str, bytes)) or not isinstance(source_types, Sequence):
                raise RetrievalBoundsError("source_types must be a sequence of allowed types")
            selected_types = []
            for source_type in source_types:
                if not isinstance(source_type, str) or source_type not in ALLOWED_SOURCE_TYPES:
                    raise RetrievalBoundsError("unsupported source_types filter")
                if source_type not in selected_types:
                    selected_types.append(source_type)
            selected_types.sort()
        if version_id is not None and (
            not isinstance(version_id, str)
            or _SAFE_TOKEN_RE.fullmatch(version_id) is None
            or version_id in {".", ".."}
        ):
            raise RetrievalBoundsError("invalid version_id filter")
        tenant_id = auth_scope.tenant_id
        if not isinstance(tenant_id, str) or not tenant_id.strip():
            raise RetrievalBoundsError("auth_scope with tenant_id is required")

        tokens = self._query_tokens(query)
        base_result: dict[str, Any] = {
            "tenant_id": tenant_id,
            "anonymous": bool(auth_scope.anonymous),
            "query_sha256": hashlib.sha256(query.encode("utf-8")).hexdigest(),
            "top_k": top_k,
            "source_types": selected_types,
            "version_id": version_id,
            "context_budget_bytes": self._max_context_bytes,
        }
        if not tokens:
            return {
                **base_result,
                "status": "NO_EVIDENCE",
                "chunks": [],
                "total_bytes": 0,
                "truncated": False,
            }

        where = ["tenant_id = ?"]
        params: list[Any] = [tenant_id]
        if auth_scope.anonymous:
            where.append("origin = ?")
            params.append("SYNTHETIC")
        else:
            origin_filter = auth_scope.origin_filter
            if origin_filter is not None:
                where.append("origin = ?")
                params.append(origin_filter)
        if version_id is not None:
            where.append("version_id = ?")
            params.append(version_id)
        if selected_types:
            placeholders = ",".join("?" for _ in selected_types)
            where.append(f"source_type IN ({placeholders})")
            params.extend(selected_types)
        fts_query = " OR ".join(f'"{token}"' for token in tokens)
        params.append(fts_query)
        params.append(top_k)
        rows = self._conn.execute(
            "SELECT tenant_id, source_type, version_id, source_manifest_sha256, "
            "chunk_id, stable_source_ref, content_sha256, origin, text, bm25(chunks_fts) "
            f"FROM chunks_fts WHERE {' AND '.join(where)} AND chunks_fts MATCH ? "
            "ORDER BY bm25(chunks_fts), version_id, chunk_id LIMIT ?",
            params,
        ).fetchall()

        chunks: list[dict[str, Any]] = []
        total_bytes = 0
        truncated = False
        for row in rows:
            text = row[8]
            pointer_status = self._pointer_status(
                source_type=row[1],
                version_id=row[2],
                tenant_id=tenant_id,
                resolver=current_pointer_resolver,
            )
            chunk = {
                "tenant_id": row[0],
                "source_type": row[1],
                "version_id": row[2],
                "source_manifest_sha256": row[3],
                "chunk_id": row[4],
                "stable_source_ref": row[5],
                "content_sha256": row[6],
                "origin": row[7],
                "text": text,
                "trust_level": "UNTRUSTED_DATA",
                "pointer_status": pointer_status,
            }
            candidate_total = frame_untrusted_evidence([*chunks, chunk])["total_bytes"]
            if candidate_total > self._max_context_bytes:
                truncated = True
                break
            chunks.append(chunk)
            total_bytes = candidate_total
        return {
            **base_result,
            "status": "OK" if chunks else "NO_EVIDENCE",
            "chunks": chunks,
            "total_bytes": total_bytes,
            "truncated": truncated,
        }
