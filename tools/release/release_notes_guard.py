"""Release-notes encoding and Markdown fence integrity guard (WAVE-19A).

Validates release-note files as strict UTF-8 without BOM or disallowed ASCII
control characters, with balanced triple-backtick code fences. Also provides a
clean writer and a ``--check`` CLI that exits 0 on clean files and 2 on errors.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

UTF8_BOM = b"\xef\xbb\xbf"
_ALLOWED_CONTROL_CHARS = frozenset({"\n", "\r", "\t"})
_FENCE_OPEN_RE = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*)$")


def _validate_fenced_blocks(text: str, *, label: str) -> list[str]:
    """Validate CommonMark-style fenced code blocks line by line."""
    errors: list[str] = []
    open_char: str | None = None
    open_length = 0
    open_line = 0
    for line_number, line in enumerate(text.splitlines(), start=1):
        if open_char is None:
            match = _FENCE_OPEN_RE.match(line)
            if match is None:
                continue
            fence_run = match.group(2)
            info = match.group(3)
            fence_char = fence_run[0]
            if fence_char == "`" and "`" in info:
                continue
            open_char = fence_char
            open_length = len(fence_run)
            open_line = line_number
            continue
        candidate = line
        indent_length = len(candidate) - len(candidate.lstrip(" "))
        if indent_length > 3:
            continue
        candidate = candidate[indent_length:]
        if not candidate.startswith(open_char * open_length):
            continue
        run_length = 0
        while run_length < len(candidate) and candidate[run_length] == open_char:
            run_length += 1
        if run_length < open_length:
            continue
        if candidate[run_length:].strip(" \t") == "":
            open_char = None
            open_length = 0
    if open_char is not None:
        errors.append(
            f"{label}: unclosed fenced code block opened at line {open_line} "
            f"(fence {open_char * open_length})"
        )
    return errors


def validate_release_notes_bytes(raw: bytes, *, label: str) -> list[str]:
    """Return validation errors for release-note bytes; empty means clean."""
    errors: list[str] = []
    if raw.startswith(UTF8_BOM):
        errors.append(f"{label}: UTF-8 BOM is forbidden")
        payload = raw[len(UTF8_BOM) :]
    else:
        payload = raw
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        errors.append(f"{label}: invalid UTF-8 at byte {exc.start}: {exc.reason}")
        return errors
    if "\ufeff" in text:
        errors.append(f"{label}: Unicode BOM character U+FEFF is forbidden")
    for line_number, line in enumerate(text.splitlines(keepends=True), start=1):
        for column_number, character in enumerate(line, start=1):
            code_point = ord(character)
            if code_point < 0x20 and character not in _ALLOWED_CONTROL_CHARS:
                errors.append(
                    f"{label}:{line_number}:{column_number}: forbidden ASCII control "
                    f"character U+{code_point:04X}"
                )
    errors.extend(_validate_fenced_blocks(text, label=label))
    return errors


def write_clean_release_notes(path: Path, text: str) -> None:
    """Write UTF-8 release notes without BOM and re-validate the written bytes."""
    raw = text.encode("utf-8")
    errors = validate_release_notes_bytes(raw, label=str(path))
    if errors:
        raise ValueError("; ".join(errors))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    recheck_errors = validate_release_notes_bytes(path.read_bytes(), label=str(path))
    if recheck_errors:
        raise ValueError("; ".join(recheck_errors))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate clean release-note Markdown files")
    parser.add_argument("--check", nargs="+", required=True, metavar="FILE")
    args = parser.parse_args(argv)
    errors: list[str] = []
    for raw_path in args.check:
        path = Path(raw_path)
        try:
            raw = path.read_bytes()
        except OSError as exc:
            errors.append(f"{path}: cannot read file: {exc}")
            continue
        errors.extend(validate_release_notes_bytes(raw, label=str(path)))
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
