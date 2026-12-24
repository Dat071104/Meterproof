"""Atomic no-overwrite directory publication on the supported host platforms."""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path


def publish_directory(source: Path, destination: Path) -> None:
    if os.name == "nt":
        source.rename(destination)  # Windows refuses even an existing empty directory.
        return
    if not sys.platform.startswith("linux"):
        raise OSError("atomic no-overwrite directory publication is unsupported on this platform")
    # Linux renameat2(RENAME_NOREPLACE): https://man7.org/linux/man-pages/man2/rename.2.html
    library = ctypes.CDLL(None, use_errno=True)
    try:
        rename = library.renameat2
    except AttributeError as exc:
        raise OSError("libc renameat2 is unavailable") from exc
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    # Both paths are absolute, so the directory descriptors are ignored.
    status = rename(0, os.fsencode(source.absolute()), 0, os.fsencode(destination.absolute()), 1)
    if status:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(destination))
