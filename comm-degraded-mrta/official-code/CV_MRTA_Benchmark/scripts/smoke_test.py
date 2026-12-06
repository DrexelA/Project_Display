#!/usr/bin/env python3
"""Run small end-to-end checks for every executable benchmark path."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def run(arguments: list[str]) -> None:
    display = " ".join(arguments)
    print(f"\n>>> {display}", flush=True)
    environment = os.environ.copy()
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    subprocess.run(arguments, cwd=ROOT, check=True, env=environment)


def safe_remove(path: Path) -> None:
    resolved_root = ROOT.resolve()
    resolved = path.resolve()
    if resolved_root not in resolved.parents or resolved.parts[-2:] != ("outputs", "smoke"):
        raise RuntimeError(f"refusing to remove unexpected path: {resolved}")
    if resolved.exists():
        shutil.rmtree(resolved)


def async_case(output: str, objective: str, study: str, algorithm: str,
               extra: list[str]) -> None:
    common = [
        sys.executable, "experiments/run_async_campaign.py",
        "--objective", objective, "--study", study,
        "--output-root", output, "--algorithm", algorithm,
        "--max-trials", "1", *extra,
    ]
    run([*common[:2], "run", *common[2:]])
    run([*common[:2], "verify", *common[2:]])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep-output", action="store_true",
                        help="retain ignored outputs/smoke files for inspection")
    args = parser.parse_args()

    smoke_root = ROOT / "outputs" / "smoke"
    safe_remove(smoke_root)
    try:
        run([sys.executable, "scripts/verify_release.py", "--skip-figures"])

        async_case(
            "outputs/smoke/async", "minmax", "core", "HIPC",
            ["--comm-model", "ideal"],
        )
        async_case(
            "outputs/smoke/async", "minsum", "core", "HIPC",
            ["--comm-model", "bernoulli", "--comm-level", "0.3"],
        )
        async_case(
            "outputs/smoke/async", "minsum", "grid-density", "PI",
            ["--comm-model", "ideal", "--grid-size", "14", "--density", "220"],
        )

        run([
            sys.executable, "experiments/run_preallocation.py", "--smoke",
            "--output", "outputs/smoke/preallocation",
        ])

        for objective in ("minmax", "minsum"):
            run([
                sys.executable, "analysis/python/cv_computational_timing.py",
                "--objective", objective,
                "--study-root", f"outputs/smoke/computation/{objective}",
                "smoke-test",
            ])
    finally:
        if not args.keep_output:
            safe_remove(smoke_root)

    print("\nPASS: asynchronous MinMax/MinSum, scale, preallocation, timing, and release smoke checks completed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
