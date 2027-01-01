"""Build a pure-Python wheel and source archive using only the standard library.

This avoids requiring setuptools in minimal Python environments.
"""

from __future__ import annotations

import base64
import hashlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.1.2"
NAME = "thesisloom"


def _record_line(path: str, data: bytes) -> str:
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
    return f"{path},sha256={digest},{len(data)}"


def build_wheel() -> Path:
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    wheel_name = f"{NAME}-{VERSION}-py3-none-any.whl"
    target = dist / wheel_name
    dist_info = f"{NAME}-{VERSION}.dist-info"
    files: dict[str, bytes] = {}

    for path in sorted((ROOT / "thesisloom").rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        files[str(path.relative_to(ROOT)).replace("\\", "/")] = path.read_bytes()

    metadata = (
        "Metadata-Version: 2.1\n"
        "Name: thesisloom\n"
        f"Version: {VERSION}\n"
        "Summary: Open-source, local-first thesis formatting for Word templates.\n"
        "License: MIT\n"
        "Requires-Python: >=3.10\n"
        "Requires-Dist: python-docx>=1.1\n"
        "Requires-Dist: lxml>=5.0\n"
        "Description-Content-Type: text/markdown\n"
        "\n"
        + (ROOT / "README.md").read_text(encoding="utf-8")
    )
    files[f"{dist_info}/METADATA"] = metadata.encode("utf-8")
    files[f"{dist_info}/WHEEL"] = (
        "Wheel-Version: 1.0\n"
        "Generator: thesisloom-build\n"
        "Root-Is-Purelib: true\n"
        "Tag: py3-none-any\n"
    ).encode("utf-8")
    files[f"{dist_info}/entry_points.txt"] = b"[console_scripts]\nthesisloom = thesisloom.cli:main\n"
    files[f"{dist_info}/LICENSE"] = (ROOT / "LICENSE").read_bytes()
    records = [_record_line(path, data) for path, data in files.items()]
    records.append(f"{dist_info}/RECORD,,")
    files[f"{dist_info}/RECORD"] = ("\n".join(records) + "\n").encode("utf-8")

    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path, data in files.items():
            z.writestr(path, data)
    print(f"wheel: {target} ({target.stat().st_size} bytes)")
    return target


def build_sdist() -> Path:
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    target = dist / f"{NAME}-{VERSION}.zip"
    include = ["README.md", "ANALYSIS.md", "CHANGELOG.md", "LICENSE", "pyproject.toml", "requirements.txt"]
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in include:
            path = ROOT / name
            if path.exists():
                z.write(path, f"{NAME}-{VERSION}/{name}")
        for folder in ("thesisloom", "tests", "scripts", "packages", "docs"):
            for path in sorted((ROOT / folder).rglob("*")):
                if not path.is_file() or "__pycache__" in path.parts:
                    continue
                z.write(path, f"{NAME}-{VERSION}/{path.relative_to(ROOT).as_posix()}")
    print(f"sdist: {target} ({target.stat().st_size} bytes)")
    return target


if __name__ == "__main__":
    build_wheel()
    build_sdist()
