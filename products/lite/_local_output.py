"""Shared local output-path validation and atomic no-clobber writing."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from ._adapter_io import AuditError, _validate_local_path


def normalized_path(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


def check_outputs(outputs: list[tuple[str, str]], inputs: list[str]) -> None:
    """Validate local output paths before any write, refusing aliases/overwrites."""
    for label, path in outputs:
        _validate_local_path(path, label)
    input_paths = {normalized_path(path) for path in inputs}
    seen: set[str] = set()
    for label, path in outputs:
        normalized = normalized_path(path)
        if normalized in input_paths:
            raise AuditError(f"{label}: output path is an input file")
        if normalized in seen:
            raise AuditError(f"{label}: output paths must be distinct")
        seen.add(normalized)
        target = Path(path)
        if os.path.lexists(target):
            raise AuditError(f"{label}: refusing to overwrite an existing file")
        if not target.parent.is_dir():
            raise AuditError(f"{label}: output folder does not exist")


def write_outputs(outputs: list[tuple[str, str, bytes]]) -> None:
    """Write all outputs atomically with no-clobber semantics and cleanup on failure."""
    for label, path, _ in outputs:
        _validate_local_path(path, label)
    temps: list[tuple[Path, Path]] = []
    written: list[Path] = []
    try:
        try:
            for label, path, data in outputs:
                target = Path(path)
                if os.path.lexists(target):
                    raise AuditError(f"{label}: refusing to overwrite an existing file")
                fd, temp_name = tempfile.mkstemp(
                    prefix=".meterproof-lite-", suffix=".tmp", dir=str(target.parent)
                )
                temp_path = Path(temp_name)
                temps.append((temp_path, target))
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
        except OSError as exc:
            raise AuditError("output: failed to write output file") from exc
        try:
            for temp_path, target in temps:
                if os.path.lexists(target):
                    raise AuditError("output: refusing to overwrite an existing file")
                os.replace(temp_path, target)
                written.append(target)
        except OSError as exc:
            raise AuditError("output: failed to write output file") from exc
        temps = []
    except BaseException:
        for temp_path, _ in temps:
            try:
                temp_path.unlink()
            except OSError:
                pass
        for target in written:
            try:
                target.unlink()
            except OSError:
                pass
        raise
    finally:
        for temp_path, _ in temps:
            try:
                temp_path.unlink()
            except OSError:
                pass
