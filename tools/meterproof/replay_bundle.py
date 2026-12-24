"""Replay a sealed bundle under an isolated database role."""

import argparse
import json
import os
from pathlib import Path

from core.replay.isolated import replay_bundle
from tools.meterproof.manifest_support import _require_external_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--artifacts", required=True, type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    destination = _require_external_path(args.artifacts, root)
    result = replay_bundle(args.bundle, root, os.environ["METERPROOF_DATABASE_URL"], destination)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
