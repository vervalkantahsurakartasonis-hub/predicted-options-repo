"""Sandbox entrypoint: copy the bind receipt to the output directory.

The live bot is bot.py and runs on the entrant's own machine; this file
runs offline in the make.fun sandbox and does nothing else.
"""
import os
import shutil
import sys
from pathlib import Path


def main() -> int:
    src_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    out_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copyfile(src_dir / "PREDICTED.json", out_dir / "PREDICTED.json")
    except OSError as exc:
        print(f"cannot copy PREDICTED.json: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
