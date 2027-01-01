"""Copy the ThesisLoom Python package into the DSH plugin bundle."""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "thesisloom"
DST = ROOT / "packages" / "harness" / "python" / "thesisloom"


def main() -> None:
    if DST.exists():
        shutil.rmtree(DST)
    shutil.copytree(
        SRC,
        DST,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    print(f"synced {SRC} -> {DST}")


if __name__ == "__main__":
    main()
