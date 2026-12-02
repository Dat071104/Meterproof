"""Write-once canonical bundle descriptors; hashes attest bytes, not completeness."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

from core.replay.atomic_directory import publish_directory


class BundleError(ValueError):
    """Bundle cannot be safely replayed."""


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def safe_path(name: str) -> None:
    path = PurePosixPath(name)
    if (
        not name
        or path.is_absolute()
        or any(p in {".", ".."} for p in path.parts)
        or "\\" in name
        or ":" in name
        or str(path) != name
    ):
        raise BundleError("unsafe bundle path")


def verify_bundle(root: Path) -> dict[str, bytes]:
    """Return the exact verified bytes so loaders cannot re-open unchecked files."""
    try:
        if root.is_symlink() or root.is_junction() or not root.is_dir():
            raise BundleError("bundle directory required")
        for path in root.rglob("*"):
            if path.is_symlink() or path.is_junction():
                raise BundleError("bundle links forbidden")
        raw = (root / "bundle.json").read_bytes()
        descriptor = json.loads(raw)
        if raw != canonical(descriptor):
            raise BundleError("bundle descriptor bytes are not canonical")
        if descriptor["schema"] != "meterproof.sealed-manifest-bundle.v1":
            raise BundleError("unsupported bundle schema")
        digest = descriptor["bundle_digest"]
        unsigned = {k: v for k, v in descriptor.items() if k != "bundle_digest"}
        if hashlib.sha256(canonical(unsigned)).hexdigest() != digest:
            raise BundleError("bundle digest differs")
        names = [item["path"] for item in descriptor["files"]]
        if names != sorted(set(names)) or "bundle.json" in names:
            raise BundleError("paths must be sorted and unique")
        for name in names:
            safe_path(name)
        actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
        if actual != {*names, "bundle.json"}:
            raise BundleError("missing or extra bundle file")
        result = {}
        for item in descriptor["files"]:
            payload = (root / item["path"]).read_bytes()
            if (
                len(payload) != item["size"]
                or hashlib.sha256(payload).hexdigest() != item["sha256"]
            ):
                raise BundleError("file digest or size differs")
            result[item["path"]] = payload
        result["bundle.json"] = raw
        return result
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise BundleError("invalid or incomplete bundle") from exc


def seal_files(
    destination: Path, files: dict[str, bytes], *, metadata: dict[str, Any] | None = None
) -> str:
    """Atomically publish a verified directory; never replace an existing path."""
    if destination.exists() or destination.is_symlink():
        raise BundleError("bundle destination already exists")
    for name in files:
        safe_path(name)
        if name == "bundle.json":
            raise BundleError("reserved bundle descriptor path")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".unsealed-", dir=destination.parent))
    try:
        descriptor: dict[str, Any] = {
            "schema": "meterproof.sealed-manifest-bundle.v1",
            "files": [
                {"path": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                for name, data in sorted(files.items())
            ],
        }
        if metadata is not None:
            descriptor["metadata"] = metadata
        digest = hashlib.sha256(canonical(descriptor)).hexdigest()
        descriptor["bundle_digest"] = digest
        for name, data in files.items():
            target = temporary / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
        (temporary / "bundle.json").write_bytes(canonical(descriptor))
        verify_bundle(temporary)
        try:
            publish_directory(temporary, destination)
        except OSError as exc:
            raise BundleError("atomic no-overwrite bundle publication failed") from exc
        return digest
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
