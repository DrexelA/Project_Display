#!/usr/bin/env python3
"""Publish performance-only tables from the completed 15-shard DGA MinSum rerun."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Mapping, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = (
    REPO_ROOT
    / "outputs/dga_minsum_rerun/DGA_MINSUM_SHARDS_20260907_15COMPUTERS_FINAL"
    / "combined_dga_minsum"
)
DEFAULT_DESTINATION = REPO_ROOT / "extended_results/dga_minsum_sharded_reruns"
COMPUTATION_FIELDS = {
    "allocator_calls_total",
    "allocator_time_ms_team_total",
    "allocator_time_ms_team_max",
    "allocator_solve_time_ms_team_total",
    "allocator_solve_time_ms_team_max",
    "candidate_filter_calls_total",
    "candidate_filter_time_ms_team_total",
    "candidate_filter_time_ms_team_max",
}
NONPORTABLE_FIELDS = {"scenario_file"}
EXTRA_FIELDS = ("experiment_suite", "campaign", "dga_team_plan_score")
SUITES = {
    "core": {
        "records": 12_500,
        "conditions": 25,
        "trials_per_condition": 500,
        "filename": "core_performance_results.csv",
        "campaign": "dga_minsum_authoritative_core_rerun",
    },
    "grid_density": {
        "records": 1_600,
        "conditions": 32,
        "trials_per_condition": 50,
        "filename": "grid_density_performance_results.csv",
        "campaign": "dga_minsum_authoritative_grid_density_rerun",
    },
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(
    path: Path, fieldnames: Sequence[str], rows: Iterable[Mapping[str, str]]
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=fieldnames, extrasaction="raise", lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)


def performance_rows(
    study: str, source_path: Path
) -> tuple[list[str], list[dict[str, str]], dict[str, object]]:
    specification = SUITES[study]
    source = read_csv(source_path)
    if len(source) != specification["records"]:
        raise RuntimeError(
            f"{study} expected {specification['records']} rows, found {len(source)}"
        )
    fields = [
        field
        for field in source[0]
        if field not in COMPUTATION_FIELDS | NONPORTABLE_FIELDS
    ] + list(EXTRA_FIELDS)
    rows: list[dict[str, str]] = []
    for original in source:
        row = {field: original.get(field, "") for field in fields}
        row.update(
            {
                "experiment_suite": study,
                "campaign": str(specification["campaign"]),
                "dga_team_plan_score": "J_sum + 0.05*J_max",
            }
        )
        rows.append(row)
    rows.sort(key=lambda row: (row["condition_id"], int(row["trial_id"])))

    keys = {(row["condition_id"], int(row["trial_id"])) for row in rows}
    counts = Counter(row["condition_id"] for row in rows)
    if len(keys) != len(rows):
        raise RuntimeError(f"{study} contains duplicate condition/trial keys")
    if len(counts) != specification["conditions"]:
        raise RuntimeError(
            f"{study} expected {specification['conditions']} conditions, found {len(counts)}"
        )
    if set(counts.values()) != {specification["trials_per_condition"]}:
        raise RuntimeError(f"{study} does not have the required trials per condition")
    if {(row["algorithm"], row["objective_configuration"], row["dga_team_objective"]) for row in rows} != {("DGA", "minsum", "minsum")}:
        raise RuntimeError(f"{study} contains a non-DGA or non-MinSum row")
    if COMPUTATION_FIELDS & set(fields):
        raise RuntimeError(f"{study} still contains computational timing fields")
    if any("/home/" in value or "\\Users\\" in value for row in rows for value in row.values()):
        raise RuntimeError(f"{study} contains a machine-specific path")

    failures = [
        {
            "condition_id": row["condition_id"],
            "trial_id": int(row["trial_id"]),
            "failure_type": row.get("failure_type", ""),
            "source_shard": row["source_shard"],
        }
        for row in rows
        if row.get("trial_status", "").lower() == "failed"
    ]
    report: dict[str, object] = {
        "records": len(rows),
        "conditions": len(counts),
        "trials_per_condition": specification["trials_per_condition"],
        "failed_records": len(failures),
        "failures": failures,
    }
    return fields, rows, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--destination", type=Path, default=DEFAULT_DESTINATION)
    args = parser.parse_args()
    source = args.source.resolve()
    destination = args.destination.resolve()
    outputs: dict[str, Path] = {}
    reports: dict[str, dict[str, object]] = {}
    source_hashes: dict[str, str] = {}
    for study, specification in SUITES.items():
        source_path = source / study / "system_performance.csv"
        fields, rows, report = performance_rows(study, source_path)
        output_path = destination / str(specification["filename"])
        write_csv(output_path, fields, rows)
        report.update({"path": output_path.relative_to(REPO_ROOT).as_posix(), "sha256": sha256(output_path)})
        outputs[study] = output_path
        reports[study] = report
        source_hashes[study] = sha256(source_path)

    package_manifest = {
        "schema_version": 1,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "algorithm": "DGA",
        "objective_configuration": "minsum",
        "dga_team_plan_score": "J_sum + 0.05*J_max",
        "scope": "Full authoritative core and grid-density matrices rerun across 15 shards.",
        "tables": reports,
        "source_system_performance_sha256": source_hashes,
        "checks": {
            "exact_matrix_coverage": "passed",
            "unique_condition_trial_keys": "passed",
            "uniform_dga_minsum_metadata": "passed",
            "computational_timing_fields_removed": "passed",
            "machine_specific_paths_removed": "passed",
            "terminal_failures_preserved": "passed",
        },
    }
    manifest_path = destination / "manifest.json"
    manifest_path.write_text(
        json.dumps(package_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    global_manifest_path = REPO_ROOT / "extended_results/manifest.json"
    global_manifest = json.loads(global_manifest_path.read_text(encoding="utf-8"))
    global_manifest["generated_utc"] = package_manifest["generated_utc"]
    for study, report in reports.items():
        name = f"dga_minsum_sharded_{study}_performance"
        global_manifest["experiments"][name] = {
            "path": report["path"],
            "records": report["records"],
            "sha256": report["sha256"],
            "failed_records": report["failed_records"],
        }
        global_manifest["source_sha256"][f"dga_minsum_sharded_{study}"] = source_hashes[study]
    global_manifest["checks"].update(
        {
            "sharded_exact_matrix_coverage": "passed",
            "sharded_performance_only_schema": "passed",
            "sharded_terminal_failures_preserved": "passed",
        }
    )
    global_manifest_path.write_text(
        json.dumps(global_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(package_manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
