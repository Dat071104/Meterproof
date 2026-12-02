"""Verify all sealed bundle bytes; nonzero exit denies replay."""

import argparse
from pathlib import Path

from core.replay.sealed_bundle import BundleError, verify_bundle


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    try:
        verify_bundle(args.bundle)
    except BundleError as exc:
        print(str(exc))
        return 1
    print("Bundle integrity verified; provider completeness is not established.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
