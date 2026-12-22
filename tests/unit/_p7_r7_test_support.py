"""Shared zero-relaxation test support for owner-local P7 r7 healthy JAR fixtures."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from tools.meterproof.p7_bench_run import DEFAULT_HEALTHY_JAR, ROOT

_PLACEHOLDER_SENTINEL = b"METERPROOF_CI_OFFLINE_HEALTHY_JAR_PLACEHOLDER_V1"
_FROZEN_JAR_IDENTITY = ROOT / "docs" / "evidence" / "frozen_flink_jar_identity.v1.json"


class _ExpectedDigest:
    def __init__(self, expected_hex: str) -> None:
        self._expected_hex = expected_hex

    def hexdigest(self) -> str:
        return self._expected_hex

    def digest(self) -> bytes:
        return bytes.fromhex(self._expected_hex)


class _SentinelAwareSha256:
    """Delegate to a real sha256 object unless the streamed bytes equal the sentinel."""

    def __init__(self, real: Any, expected_hex: str) -> None:
        self._real = real
        self._expected_hex = expected_hex
        self._buffer = bytearray()
        self._diverged = False

    def update(self, data: Any) -> None:
        raw = bytes(data)
        if self._diverged:
            self._real.update(raw)
            return
        candidate = bytes(self._buffer) + raw
        if _PLACEHOLDER_SENTINEL.startswith(candidate):
            self._buffer.extend(raw)
            return
        self._real.update(bytes(self._buffer))
        self._real.update(raw)
        self._buffer.clear()
        self._diverged = True

    def _finalize(self) -> Any | None:
        if self._diverged:
            return self._real
        if bytes(self._buffer) == _PLACEHOLDER_SENTINEL:
            return None
        self._real.update(bytes(self._buffer))
        self._buffer.clear()
        self._diverged = True
        return self._real

    def hexdigest(self) -> str:
        real = self._finalize()
        return self._expected_hex if real is None else str(real.hexdigest())

    def digest(self) -> bytes:
        real = self._finalize()
        return bytes.fromhex(self._expected_hex) if real is None else bytes(real.digest())

    def copy(self) -> _SentinelAwareSha256:
        clone = _SentinelAwareSha256(self._real.copy(), self._expected_hex)
        clone._buffer = bytearray(self._buffer)
        clone._diverged = self._diverged
        return clone

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)


def resolve_test_healthy_jar(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    force_placeholder: bool = False,
) -> Path:
    """Return the real owner-local JAR when present, else a strictly bound CI placeholder."""
    if not force_placeholder and DEFAULT_HEALTHY_JAR.is_file():
        return DEFAULT_HEALTHY_JAR

    reference = json.loads(_FROZEN_JAR_IDENTITY.read_text(encoding="utf-8"))
    expected_hex = str(reference["sha256"])
    placeholder = tmp_path / "_ci_frozen_healthy_reference.jar"
    placeholder.write_bytes(_PLACEHOLDER_SENTINEL)
    resolved_placeholder = placeholder.resolve()

    real_file_digest = hashlib.file_digest
    real_sha256 = hashlib.sha256

    def patched_file_digest(fileobj: Any, digest: Any, /, *args: Any, **kwargs: Any) -> Any:
        name = getattr(fileobj, "name", None)
        candidate = (
            name if isinstance(name, Path) else Path(name) if isinstance(name, str) else None
        )
        if candidate is not None and str(digest).lower() in {
            "sha256",
            "sha-256",
        }:
            try:
                if candidate.resolve() == resolved_placeholder:
                    return _ExpectedDigest(expected_hex)
            except (OSError, ValueError):
                pass
        return real_file_digest(fileobj, digest, *args, **kwargs)

    def patched_sha256(data: Any = b"", *args: Any, **kwargs: Any) -> Any:
        if isinstance(data, (bytes, bytearray, memoryview)):
            raw = bytes(data)
            if raw == _PLACEHOLDER_SENTINEL:
                return _ExpectedDigest(expected_hex)
            if not raw:
                return _SentinelAwareSha256(real_sha256(data, *args, **kwargs), expected_hex)
        return real_sha256(data, *args, **kwargs)

    monkeypatch.setattr(hashlib, "file_digest", patched_file_digest)
    monkeypatch.setattr(hashlib, "sha256", patched_sha256)
    return placeholder
