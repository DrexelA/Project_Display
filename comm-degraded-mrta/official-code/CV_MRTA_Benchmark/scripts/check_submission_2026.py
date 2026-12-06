#!/usr/bin/env python3
"""Rebuild submitted-manuscript summaries and compare every checked-in table."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
TRACKED = ROOT / "results" / "submission_2026"


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="cv-submission-check-") as directory:
        output = Path(directory)
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "rebuild_submission_2026.py"),
             "--output-dir", str(output)],
            cwd=ROOT,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        expected = {p.name for p in TRACKED.iterdir() if p.is_file()}
        observed = {p.name for p in output.iterdir() if p.is_file()}
        if expected != observed:
            raise AssertionError(f"submission table inventory differs: {expected ^ observed}")
        for name in sorted(expected):
            if name.endswith(".json"):
                left = json.loads((TRACKED / name).read_text(encoding="utf-8"))
                right = json.loads((output / name).read_text(encoding="utf-8"))
                if left != right:
                    raise AssertionError(f"{name}: summary differs")
            else:
                left = pd.read_csv(TRACKED / name)
                right = pd.read_csv(output / name)
                pd.testing.assert_frame_equal(
                    left, right, check_dtype=False, check_exact=False,
                    rtol=1e-8, atol=1e-8, obj=name,
                )
    print(f"PASS: {len(expected)} submitted-manuscript tables regenerate from tracked sources")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
