#!/usr/bin/env python3
"""Create reproducible gzip copies of CSV result files.

The gzip timestamp and embedded filename are deliberately omitted so the same
input bytes always produce the same archive bytes on every platform.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import shutil
from pathlib import Path


def compress(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as input_handle, destination.open("wb") as raw_output:
        with gzip.GzipFile(
            filename="", fileobj=raw_output, mode="wb", compresslevel=9, mtime=0
        ) as output_handle:
            shutil.copyfileobj(input_handle, output_handle, length=1024 * 1024)


def sha256_stream(handle) -> str:
    digest = hashlib.sha256()
    while chunk := handle.read(1024 * 1024):
        digest.update(chunk)
    return digest.hexdigest()


def verify(source: Path, destination: Path) -> str:
    with source.open("rb") as source_handle:
        source_hash = sha256_stream(source_handle)
    with gzip.open(destination, "rb") as compressed_handle:
        restored_hash = sha256_stream(compressed_handle)
    if restored_hash != source_hash:
        raise RuntimeError(f"gzip verification failed for {destination}")
    return source_hash


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if not args.source.is_file():
        parser.error(f"source is not a file: {args.source}")
    compress(args.source, args.destination)
    digest = verify(args.source, args.destination)
    print(f"{digest}  {args.destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
