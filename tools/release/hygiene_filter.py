"""Deterministic Surface-B repository hygiene output filter (WAVE-18A FIX1 B2).

``ai-agent-workspace-pack/scripts/check_repo_hygiene.py`` reports its findings
as ``FAIL:`` headers followed by ``- <detail>`` bullet lines.  CI may tolerate
exactly one pre-existing baseline finding (the frozen tracked
``infra/compose/.env.example``) and must fail closed on anything else.
"""

from __future__ import annotations

import sys
from pathlib import Path

ALLOWED_FAIL_HEADER = "Forbidden tracked files found:"
BASELINE_BULLET = "- infra/compose/.env.example matches .env.*"


def evaluate_hygiene_output(text: str, hygiene_rc: int) -> tuple[bool, list[str]]:
    """Return ``(accepted, unexpected_lines)`` for hygiene tool output and exit code."""
    if hygiene_rc == 0:
        return True, []

    sections: list[tuple[str, list[str]]] = []
    current_header: str | None = None
    current_bullets: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        if line.startswith("FAIL:"):
            if current_header is not None:
                sections.append((current_header, current_bullets))
            current_header = line[len("FAIL:") :].strip()
            current_bullets = []
        elif current_header is not None and line.startswith("- "):
            current_bullets.append(line)
        elif current_header is not None:
            sections.append((current_header, current_bullets))
            current_header = None
            current_bullets = []
    if current_header is not None:
        sections.append((current_header, current_bullets))

    unexpected: list[str] = []
    if not sections:
        unexpected.append(f"hygiene exit {hygiene_rc} without a recognized FAIL section")

    total_bullets = 0
    for header, bullets in sections:
        total_bullets += len(bullets)
        if header != ALLOWED_FAIL_HEADER:
            unexpected.append(f"FAIL: {header}")
            unexpected.extend(bullets)
            continue
        for bullet in bullets:
            if bullet != BASELINE_BULLET:
                unexpected.append(bullet)

    if sections:
        headers = [header for header, _bullets in sections]
        if headers != [ALLOWED_FAIL_HEADER] and len(headers) > 1:
            unexpected.append("multiple FAIL sections present")
        if total_bullets != 1:
            unexpected.append(f"expected exactly 1 finding bullet, observed {total_bullets}")
        if total_bullets == 1 and BASELINE_BULLET not in text.splitlines():
            unexpected.append("baseline bullet not present as its own line")

    return (not unexpected), unexpected


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: hygiene_filter.py <hygiene-output-file> <hygiene-exit-code>", file=sys.stderr)
        return 2
    text = Path(args[0]).read_text(encoding="utf-8", errors="replace")
    try:
        hygiene_rc = int(args[1])
    except ValueError:
        print("hygiene_filter: hygiene exit code must be an integer", file=sys.stderr)
        return 1
    accepted, unexpected = evaluate_hygiene_output(text, hygiene_rc)
    if accepted:
        if hygiene_rc == 0:
            print("Repository hygiene passed with no findings.")
        else:
            print("Known baseline only: pre-existing frozen tracked infra/compose/.env.example")
        return 0
    print("Repository hygiene failed with unexpected findings:")
    for item in unexpected:
        print(item)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
