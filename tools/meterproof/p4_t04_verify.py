"""Require actual finite-watermark evidence for bounded T04 within/beyond behavior."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

MIN_WATERMARK = -(2**63)
MAX_WATERMARK = 2**63 - 1


def verify(directory: Path) -> dict:
    rows = [json.loads(path.read_text()) for path in directory.rglob("*.json")]
    finite = [row for row in rows if MIN_WATERMARK < row["watermark_before_ms"] < MAX_WATERMARK]
    within = [
        row for row in finite if 0 <= row["occurred_at_ms"] - row["watermark_before_ms"] <= 5000
    ]
    beyond = [row for row in finite if row["occurred_at_ms"] < row["watermark_before_ms"]]
    if not within or not beyond:
        raise ValueError(
            f"T04 evidence incomplete: finite={len(finite)} within={len(within)} beyond={len(beyond)}"
        )
    return {
        "finite_observations": finite,
        "within_five_second_frontier": within,
        "beyond_observed_watermark": beyond,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = verify(args.directory)
    except (ValueError, KeyError, OSError) as error:
        print(str(error))
        return 1
    args.output.write_text(json.dumps(result, indent=2))
    print(
        f"T04 finite watermark evidence accepted: {len(result['finite_observations'])} actual observations"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
