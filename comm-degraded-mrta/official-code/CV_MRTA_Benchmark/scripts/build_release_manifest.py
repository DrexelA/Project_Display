#!/usr/bin/env python3
"""Create a deterministic SHA-256 manifest for public data and paper artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "results" / "provenance" / "release_files.json"
INCLUDED_ROOTS = ("results", "figures", "scenarios", "extended_results")
EXCLUDED_NAMES = {"release_files.json", ".DS_Store"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def files(output: Path = DEFAULT_OUTPUT) -> list[Path]:
    selected: list[Path] = []
    for root_name in INCLUDED_ROOTS:
        root = ROOT / root_name
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if not path.is_file() or path.name in EXCLUDED_NAMES or path.resolve() == output.resolve():
                continue
            if path.suffix.lower() in EXCLUDED_SUFFIXES or "__pycache__" in path.parts:
                continue
            selected.append(path)
    return sorted(selected, key=lambda item: item.relative_to(ROOT).as_posix())


def payload(output: Path = DEFAULT_OUTPUT) -> dict[str, object]:
    records = [
        {
            "path": path.relative_to(ROOT).as_posix(),
            "bytes": path.stat().st_size,
            "sha256": sha256(path),
        }
        for path in files(output)
    ]
    return {
        "schema_version": 1,
        "hash_algorithm": "sha256",
        "path_base": "repository_root",
        "files": records,
        "file_count": len(records),
        "total_bytes": sum(int(record["bytes"]) for record in records),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="compare the current release files with the stored manifest")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    output = (args.output if args.output.is_absolute() else ROOT / args.output).resolve()
    if not output.is_relative_to(ROOT.resolve()) or output.suffix.lower() != ".json":
        parser.error("--output must be a JSON manifest inside this repository")
    if output != DEFAULT_OUTPUT.resolve() and not output.is_relative_to((ROOT / "outputs").resolve()):
        parser.error("custom manifests must be written beneath outputs/; the default release inventory is reserved")
    current = payload(output)
    if args.check:
        if not output.is_file():
            raise SystemExit(f"missing manifest: {output}")
        stored = json.loads(output.read_text(encoding="utf-8"))
        if stored != current:
            raise SystemExit("release file manifest does not match the current release artifacts")
        print(f"PASS: {current['file_count']} release files match {output.relative_to(ROOT)}")
        return 0
    output.parent.mkdir(parents=True, exist_ok=True)
    # Keep the established manifest bytes stable across platforms.
    with output.open("w", encoding="utf-8", newline="\r\n") as handle:
        handle.write(json.dumps(current, indent=2) + "\n")
    print(f"Wrote {output.relative_to(ROOT)} with {current['file_count']} files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
