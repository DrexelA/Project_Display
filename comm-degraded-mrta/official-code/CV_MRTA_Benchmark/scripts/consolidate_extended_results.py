#!/usr/bin/env python3
"""Build the paper-facing extended experiment tables from completed campaigns."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import fmean, median
from typing import Any, Iterable, Mapping, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DEVELOPMENT_REPO = REPO_ROOT.parent / "dcta_benchmark_sim"
DEFAULT_LOCAL_OUTPUT = REPO_ROOT / "outputs" / "dga_minsum_local"
DEFAULT_DESTINATION = REPO_ROOT / "extended_results"

PREALLOCATION_FIELDS = (
    "runner_schema_version", "job_id", "scenario_id", "scenario_index",
    "layout_sha256", "algorithm", "target_count", "communication_condition",
    "communication_model", "communication_level", "objective",
    "dga_team_plan_objective", "terminal_status", "terminal_reason", "converged",
    "right_censored", "complete_allocation", "conflict_free", "internally_valid",
    "allocation_valid", "all_robots_agree", "missing_targets", "duplicate_targets",
    "invalid_targets", "rounds_executed", "rounds_to_convergence",
    "confirmed_convergence_round", "first_feasible_round", "ordered_stability_round",
    "ownership_stability_round", "dga_first_complete_plan_discovery_round",
    "dga_first_complete_plan_adoption_round", "dga_first_all_hold_same_complete_plan_round",
    "dga_first_executable_feasible_round", "predicted_minmax_route_cost",
    "predicted_minsum_route_cost", "route_cost_by_robot", "workload_by_robot",
    "workload_task_counts", "workload_gini", "total_allocator_calls",
    "allocator_calls_to_first_feasible", "allocator_calls_to_confirmed_convergence",
    "allocator_calls_to_terminal", "allocator_wall_computation_to_first_feasible_s",
    "allocator_wall_computation_to_confirmed_convergence_s",
    "allocator_wall_computation_to_terminal_s", "total_allocator_wall_computation_s",
    "allocator_cpu_computation_to_first_feasible_s",
    "allocator_cpu_computation_to_confirmed_convergence_s",
    "allocator_cpu_computation_to_terminal_s", "total_allocator_cpu_computation_s",
    "max_robot_cumulative_allocator_wall_s", "max_robot_cumulative_allocator_cpu_s",
    "communication_messages_sent", "communication_receiver_attempts",
    "communication_delivered_copies", "communication_dropped_copies",
    "communication_realized_drop_fraction", "communication_attempted_by_category",
    "communication_delivered_by_category", "communication_dropped_by_category",
    "communication_simulated_delay_sum_s", "communication_simulated_delay_max_s",
    "trial_seed", "allocator_seed", "communication_seed", "communication_delay_seed",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, fieldnames: Sequence[str], rows: Iterable[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="raise", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def json_object(value: str) -> dict[str, Any]:
    if not value:
        return {}
    parsed = json.loads(value)
    return parsed if isinstance(parsed, dict) else {}


def portable_sensitivity(rows: Sequence[Mapping[str, str]]) -> tuple[list[str], list[dict[str, str]]]:
    if len(rows) != 3200:
        raise RuntimeError(f"target/robot sensitivity expected 3200 rows, found {len(rows)}")
    fields = [field for field in rows[0] if field != "scenario_file"] + [
        "dga_team_plan_objective", "paper_objective_use"
    ]
    output: list[dict[str, str]] = []
    for source in rows:
        row = {field: source.get(field, "") for field in fields}
        configuration = source.get("objective_configuration", "")
        if source.get("algorithm") == "DGA":
            row["dga_team_plan_objective"] = "minmax"
            row["paper_objective_use"] = "minmax"
        elif "minmax" in configuration and "minsum" not in configuration:
            row["paper_objective_use"] = "minmax"
        elif "minsum" in configuration and "minmax" not in configuration:
            row["paper_objective_use"] = "minsum"
        else:
            row["paper_objective_use"] = "minmax|minsum"
        if row.get("campaign") != "cv_target_load_robot_count_sensitivity":
            raise RuntimeError("unexpected sensitivity campaign label")
        output.append(row)
    keys = {(row["configuration_key"], row["target_count"], row["robot_count"], row["trial_id"]) for row in output}
    if len(keys) != len(output):
        raise RuntimeError("duplicate logical trial in target/robot sensitivity results")
    return fields, output


def compact_preallocation(rows: Sequence[Mapping[str, str]]) -> list[dict[str, Any]]:
    if len(rows) != 750:
        raise RuntimeError(f"DGA MinSum pre-allocation expected 750 rows, found {len(rows)}")
    output: list[dict[str, Any]] = []
    for source in rows:
        communication = json_object(source.get("communication", ""))
        row: dict[str, Any] = {field: source.get(field, "") for field in PREALLOCATION_FIELDS}
        row.update(
            {
                "objective": source.get("objective") or "minsum",
                "dga_team_plan_objective": source.get("dga_team_plan_objective") or "minsum",
                "communication_messages_sent": communication.get("messages_sent", ""),
                "communication_receiver_attempts": communication.get("receiver_attempts", ""),
                "communication_delivered_copies": communication.get("delivered_copies", ""),
                "communication_dropped_copies": communication.get("dropped_copies", ""),
                "communication_realized_drop_fraction": communication.get("realized_drop_fraction", ""),
                "communication_attempted_by_category": json.dumps(communication.get("attempted_by_category", {}), sort_keys=True, separators=(",", ":")),
                "communication_delivered_by_category": json.dumps(communication.get("delivered_by_category", {}), sort_keys=True, separators=(",", ":")),
                "communication_dropped_by_category": json.dumps(communication.get("dropped_by_category", {}), sort_keys=True, separators=(",", ":")),
                "communication_simulated_delay_sum_s": communication.get("simulated_communication_delay_sum_s", ""),
                "communication_simulated_delay_max_s": communication.get("simulated_communication_delay_max_s", ""),
            }
        )
        output.append(row)
    keys = {(row["communication_condition"], row["target_count"], row["scenario_id"]) for row in output}
    if len(keys) != len(output):
        raise RuntimeError("duplicate logical trial in DGA MinSum pre-allocation results")
    if {row["objective"] for row in output} != {"minsum"}:
        raise RuntimeError("pre-allocation objective metadata is not uniformly MinSum")
    return output


def number(row: Mapping[str, str], field: str) -> float:
    return float(row[field])


def merge_async(
    trials: Sequence[Mapping[str, str]], robots: Sequence[Mapping[str, str]]
) -> tuple[list[str], list[dict[str, Any]]]:
    if len(trials) != 225 or len(robots) != 900:
        raise RuntimeError(
            f"DGA MinSum asynchronous timing expected 225 trials/900 robots, found {len(trials)}/{len(robots)}"
        )
    grouped: dict[str, list[Mapping[str, str]]] = defaultdict(list)
    for row in robots:
        grouped[row["job_id"]].append(row)
    extra_fields = (
        "objective", "dga_team_plan_score", "robot_record_count",
        "maximum_robot_call_max_ms", "maximum_robot_call_p95_ms",
        "median_robot_call_median_ms", "maximum_robot_allocator_calls",
        "mean_robot_allocator_calls", "maximum_robot_steps_from_robot_records",
        "total_team_steps_from_robot_records",
    )
    fields = list(trials[0]) + list(extra_fields)
    output: list[dict[str, Any]] = []
    for source in trials:
        members = grouped.get(source["job_id"], [])
        if len(members) != 4:
            raise RuntimeError(f"{source['job_id']} has {len(members)} robot records; expected 4")
        row: dict[str, Any] = dict(source)
        row.update(
            {
                "objective": "minsum",
                "dga_team_plan_score": "J_sum + 0.05*J_max",
                "robot_record_count": len(members),
                "maximum_robot_call_max_ms": max(number(item, "allocator_time_max_ms") for item in members),
                "maximum_robot_call_p95_ms": max(number(item, "allocator_time_p95_ms") for item in members),
                "median_robot_call_median_ms": median(number(item, "allocator_time_median_ms") for item in members),
                "maximum_robot_allocator_calls": max(int(item["allocator_calls"]) for item in members),
                "mean_robot_allocator_calls": fmean(int(item["allocator_calls"]) for item in members),
                "maximum_robot_steps_from_robot_records": max(int(item["total_steps"]) for item in members),
                "total_team_steps_from_robot_records": sum(int(item["total_steps"]) for item in members),
            }
        )
        if int(float(row["maximum_robot_steps"])) != row["maximum_robot_steps_from_robot_records"]:
            raise RuntimeError(f"maximum-step reconciliation failed for {source['job_id']}")
        if int(float(row["total_team_steps"])) != row["total_team_steps_from_robot_records"]:
            raise RuntimeError(f"team-step reconciliation failed for {source['job_id']}")
        output.append(row)
    if len({row["job_id"] for row in output}) != len(output):
        raise RuntimeError("duplicate asynchronous timing job ID")
    if {row["status"] for row in output} != {"completed"}:
        raise RuntimeError("asynchronous timing contains noncompleted trials")
    return fields, output


def build(development_repo: Path, local_output: Path, destination: Path) -> dict[str, Any]:
    sources = {
        "target_robot_sensitivity": development_repo / "results" / "cv_target_load_robot_count_sensitivity" / "combined" / "system_performance.csv",
        "dga_minsum_preallocation": local_output / "preallocation" / "combined" / "trials.csv",
        "dga_minsum_async_trials": local_output / "asynchronous_timing" / "combined" / "dga_minsum_async_trial_metrics.csv",
        "dga_minsum_async_robots": local_output / "asynchronous_timing" / "combined" / "dga_minsum_async_robot_metrics.csv",
    }
    missing = [str(path) for path in sources.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"missing completed campaign sources: {missing}")

    sensitivity_fields, sensitivity = portable_sensitivity(read_csv(sources["target_robot_sensitivity"]))
    preallocation = compact_preallocation(read_csv(sources["dga_minsum_preallocation"]))
    async_fields, asynchronous = merge_async(
        read_csv(sources["dga_minsum_async_trials"]),
        read_csv(sources["dga_minsum_async_robots"]),
    )
    outputs = {
        "target_robot_sensitivity": destination / "target_robot_sensitivity" / "combined_results.csv",
        "dga_minsum_preallocation": destination / "dga_minsum_preallocation" / "combined_results.csv",
        "dga_minsum_asynchronous_timing": destination / "dga_minsum_asynchronous_timing" / "combined_results.csv",
    }
    write_csv(outputs["target_robot_sensitivity"], sensitivity_fields, sensitivity)
    write_csv(outputs["dga_minsum_preallocation"], PREALLOCATION_FIELDS, preallocation)
    write_csv(outputs["dga_minsum_asynchronous_timing"], async_fields, asynchronous)

    manifest = {
        "schema_version": 1,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "purpose": "Paper-facing extended CV benchmark results; one statistical-replicate table per experiment.",
        "objective_policy": {
            "algorithm_identity": "DGA remains one algorithm",
            "minmax_score": "J_max + 0.05*J_sum",
            "minsum_score": "J_sum + 0.05*J_max",
            "target_robot_sensitivity_dga": "The completed sensitivity campaign predates the DGA switch; its DGA rows use MinMax scoring and are labeled for MinMax paper use.",
        },
        "experiments": {
            name: {
                "path": path.relative_to(REPO_ROOT).as_posix(),
                "records": len({
                    "target_robot_sensitivity": sensitivity,
                    "dga_minsum_preallocation": preallocation,
                    "dga_minsum_asynchronous_timing": asynchronous,
                }[name]),
                "sha256": sha256(path),
            }
            for name, path in outputs.items()
        },
        "source_sha256": {name: sha256(path) for name, path in sources.items()},
        "checks": {
            "record_counts": "passed",
            "unique_trial_keys": "passed",
            "asynchronous_trial_robot_reconciliation": "passed",
            "portable_no_source_path_column": "passed",
            "existing_results_modified": False,
        },
    }
    manifest_path = destination / "manifest.json"
    with manifest_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development-repo", type=Path, default=DEFAULT_DEVELOPMENT_REPO)
    parser.add_argument("--local-output", type=Path, default=DEFAULT_LOCAL_OUTPUT)
    parser.add_argument("--destination", type=Path, default=DEFAULT_DESTINATION)
    args = parser.parse_args()
    manifest = build(
        args.development_repo.resolve(), args.local_output.resolve(), args.destination.resolve()
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
