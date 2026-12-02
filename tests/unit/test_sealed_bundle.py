"""Sealed bundles reject every single-file integrity mutation."""

import hashlib
import json
import os
import subprocess

import pytest

from core.replay.sealed_bundle import BundleError, canonical, seal_files, verify_bundle


@pytest.mark.parametrize(
    "mutation", ["byte", "descriptor_byte", "missing", "extra", "digest", "traversal", "symlink"]
)
def test_sealed_bundle_detects_mutation(tmp_path, mutation):
    bundle = tmp_path / "sealed"
    seal_files(bundle, {"source.json": b'{"origin":"SYNTHETIC"}'})
    assert verify_bundle(bundle)
    if mutation == "byte":
        payload = bytearray((bundle / "source.json").read_bytes())
        payload[-2] ^= 1
        (bundle / "source.json").write_bytes(payload)
    elif mutation == "descriptor_byte":
        descriptor = bundle / "bundle.json"
        descriptor.write_bytes(descriptor.read_bytes() + b"\n")
    elif mutation == "missing":
        (bundle / "source.json").unlink()
    elif mutation == "extra":
        (bundle / "extra").write_bytes(b"x")
    elif mutation == "digest":
        descriptor = json.loads((bundle / "bundle.json").read_bytes())
        descriptor["bundle_digest"] = "0" * 64
        (bundle / "bundle.json").write_bytes(canonical(descriptor))
    elif mutation == "traversal":
        descriptor = json.loads((bundle / "bundle.json").read_bytes())
        descriptor["files"][0]["path"] = "../escape"
        descriptor["bundle_digest"] = hashlib.sha256(
            canonical({k: v for k, v in descriptor.items() if k != "bundle_digest"})
        ).hexdigest()
        (bundle / "bundle.json").write_bytes(canonical(descriptor))
    else:
        outside = tmp_path / "outside"
        outside.mkdir()
        try:
            (bundle / "linked").symlink_to(outside, target_is_directory=True)
        except OSError:
            result = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(bundle / "linked"), str(outside)],
                capture_output=True,
                text=True,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            assert result.returncode == 0, result.stderr
    reasons = {
        "byte": "file digest or size differs",
        "digest": "bundle digest differs",
        "traversal": "unsafe bundle path",
        "descriptor_byte": "not canonical",
        "missing": "missing or extra bundle file",
        "extra": "missing or extra bundle file",
        "symlink": "bundle links forbidden",
    }
    with pytest.raises(BundleError, match=reasons[mutation]):
        verify_bundle(bundle)


def test_sealing_refuses_overwrite_and_unsafe_paths(tmp_path):
    bundle = tmp_path / "sealed"
    seal_files(bundle, {"source.json": b"{}"})
    with pytest.raises(BundleError):
        seal_files(bundle, {"source.json": b"changed"})
    with pytest.raises(BundleError):
        seal_files(tmp_path / "other", {"../escape": b"x"})


def test_bundle_root_cannot_be_a_link(tmp_path):
    bundle = tmp_path / "sealed"
    seal_files(bundle, {"source.json": b"{}"})
    alias = tmp_path / "alias"
    if os.name == "nt":
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(alias), str(bundle)],
            capture_output=True,
            text=True,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        assert result.returncode == 0, result.stderr
    else:
        alias.symlink_to(bundle, target_is_directory=True)
    with pytest.raises(BundleError, match="directory required"):
        verify_bundle(alias)


def test_atomic_publication_refuses_an_existing_empty_directory(tmp_path):
    from core.replay.atomic_directory import publish_directory

    source, destination = tmp_path / "source", tmp_path / "existing-empty"
    source.mkdir()
    destination.mkdir()
    with pytest.raises(OSError):
        publish_directory(source, destination)
    assert source.is_dir() and destination.is_dir()
    assert list(destination.iterdir()) == []
