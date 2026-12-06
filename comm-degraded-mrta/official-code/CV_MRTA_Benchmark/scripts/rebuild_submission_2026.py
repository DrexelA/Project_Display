"""Rebuild the submitted-manuscript DGA MinSum summary tables.

The source tables remain unchanged. Pass --output-dir to check regeneration in
an untracked directory before replacing the checked-in submission tables.
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats


ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output-dir", type=Path,
                    default=ROOT / "results" / "submission_2026")
args = parser.parse_args()
OUT = args.output_dir.resolve()
OUT.mkdir(parents=True, exist_ok=True)
ALGORITHMS = ["CBAA", "ACBBA", "PI", "HIPC", "DMCHBA", "DGA"]
PREALLOC_ALGORITHMS = ["ACBBA", "PI", "HIPC", "DMCHBA", "DGA"]


def bool_series(series: pd.Series) -> pd.Series:
    return series.astype(str).str.lower().isin({"true", "1", "yes"})


def holm(p_values: list[float]) -> list[float]:
    values = np.asarray(p_values, dtype=float)
    order = np.argsort(values)
    adjusted = np.empty_like(values)
    running = 0.0
    m = len(values)
    for rank, index in enumerate(order):
        running = max(running, (m - rank) * values[index])
        adjusted[index] = min(1.0, running)
    return adjusted.tolist()


def wilcoxon_p(a: np.ndarray, b: np.ndarray) -> float:
    delta = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    if np.all(delta == 0):
        return 1.0
    return float(stats.wilcoxon(delta, zero_method="wilcox", alternative="two-sided").pvalue)


def core_key(value: str) -> str:
    return re.sub(r"^(cbaa|acbba|pi|hipc|dmchba|dga)_", "", value.lower())


def grid_key(value: str) -> str:
    return re.sub(r"_(cbaa|acbba|pi|hipc|dmchba|dga)$", "", value.lower())


def communication_model_from_key(value: str) -> str:
    if value.startswith("bernoulli"):
        return "bernoulli"
    if value.startswith("gilbert_elliott"):
        return "gilbert_elliott"
    if value.startswith("rayleigh_style"):
        return "rayleigh_style"
    if value.startswith("ideal"):
        return "ideal"
    raise ValueError(f"unknown communication condition: {value}")


def summarize_conditions(frame: pd.DataFrame, metric: str, condition_col: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    means = (
        frame.groupby([condition_col, "algorithm"], as_index=False)[metric]
        .mean()
        .rename(columns={metric: "condition_mean"})
    )
    means["condition_rank"] = means.groupby(condition_col)["condition_mean"].rank(method="average")
    means["condition_best"] = means.groupby(condition_col)["condition_mean"].transform("min")
    means["percent_above_best"] = 100 * (means["condition_mean"] / means["condition_best"] - 1)
    summary = means.groupby("algorithm", as_index=False).agg(
        condition_count=(condition_col, "nunique"),
        unweighted_condition_mean=("condition_mean", "mean"),
        mean_condition_rank=("condition_rank", "mean"),
        leader_count=("condition_rank", lambda x: int((x == 1).sum())),
        top_two_count=("condition_rank", lambda x: int((x <= 2).sum())),
        mean_percent_above_best=("percent_above_best", "mean"),
    )
    summary["overall_rank"] = summary["unweighted_condition_mean"].rank(method="average").astype(int)
    summary["algorithm"] = pd.Categorical(summary["algorithm"], ALGORITHMS, ordered=True)
    summary = summary.sort_values("algorithm").reset_index(drop=True)
    return means, summary


def core_analysis() -> dict[str, object]:
    archived = pd.read_csv(ROOT / "results/core/minsum/system_performance.csv.gz", low_memory=False)
    new_dga = pd.read_csv(ROOT / "extended_results/dga_minsum_sharded_reruns/core_performance_results.csv", low_memory=False)
    old_dga = archived[archived.algorithm == "DGA"].copy()
    combined = pd.concat([archived[archived.algorithm != "DGA"], new_dga], ignore_index=True, sort=False)
    for frame in (archived, old_dga, new_dga, combined):
        frame["condition_key"] = frame.condition_id.map(core_key)
        frame["comm_model"] = frame.condition_key.map(communication_model_from_key)
    assert len(new_dga) == 12_500 and len(combined) == 75_000
    assert combined.groupby(["condition_key", "trial_id"]).algorithm.nunique().eq(6).all()

    paired = old_dga.merge(new_dga, on=["condition_id", "trial_id"], suffixes=("_old", "_new"), validate="one_to_one")
    assert len(paired) == 12_500
    paired["scope"] = np.where(paired["comm_model_old"] == "ideal", "ideal", "impaired")
    compare_rows = []
    for scope, group in list(paired.groupby("scope")) + [("all", paired)]:
        for metric in ["total_team_steps", "max_robot_steps", "duplicate_target_visits", "messages_sent_total", "workload_gini_targets_found", "workload_gini_unique_cells_contributed"]:
            old = group[f"{metric}_old"].astype(float)
            new = group[f"{metric}_new"].astype(float)
            compare_rows.append({
                "scope": scope,
                "metric": metric,
                "n": len(group),
                "old_mean": old.mean(),
                "new_mean": new.mean(),
                "absolute_change": (new - old).mean(),
                "percent_change_in_mean": 100 * (new.mean() / old.mean() - 1) if old.mean() else np.nan,
                "median_paired_change": (new - old).median(),
                "improved_n": int((new < old).sum()),
                "tied_n": int((new == old).sum()),
                "worsened_n": int((new > old).sum()),
                "wilcoxon_p": wilcoxon_p(new.to_numpy(), old.to_numpy()),
            })
    comparison = pd.DataFrame(compare_rows)
    comparison.to_csv(OUT / "core_dga_old_vs_new.csv", index=False)

    valid = combined[bool_series(combined.all_targets_visited) & (combined.trial_status.str.lower() == "completed")].copy()
    ideal = valid[valid.comm_model == "ideal"]
    impaired = valid[valid.comm_model != "ideal"]
    ideal_means, ideal_summary = summarize_conditions(ideal, "total_team_steps", "condition_key")
    impaired_means, impaired_summary = summarize_conditions(impaired, "total_team_steps", "condition_key")
    ideal_summary.insert(1, "scope", "ideal")
    impaired_summary.insert(1, "scope", "impaired")
    core_summary = pd.concat([ideal_summary, impaired_summary], ignore_index=True)
    core_summary.to_csv(OUT / "core_minsum_algorithm_summary.csv", index=False)

    condition_metadata = valid[["condition_key", "comm_model"]].drop_duplicates()
    all_means = pd.concat([ideal_means, impaired_means], ignore_index=True).merge(condition_metadata, on="condition_key", how="left")
    all_means.to_csv(OUT / "core_minsum_condition_means.csv", index=False)

    coordination_metrics = {
        "total_team_steps": "mean_total_team_steps",
        "max_robot_steps": "mean_max_robot_steps",
        "duplicate_target_visits": "mean_duplicate_target_visits",
        "workload_gini_targets_found": "mean_target_completion_gini",
        "workload_gini_unique_cells_contributed": "mean_executed_path_gini",
        "messages_sent_total": "mean_team_publications_per_mission",
        "allocation_messages_sent_total": "mean_allocation_publications_per_mission",
        "final_target_completion_sim_time_s": "mean_simulated_completion_time_s",
    }
    coord = impaired.copy()
    coord["team_publications_per_team_step"] = coord.messages_sent_total / coord.total_team_steps
    coordination_metrics["team_publications_per_team_step"] = "mean_team_publications_per_team_step"
    grouped = coord.groupby(["condition_key", "algorithm"], as_index=False)[list(coordination_metrics)].mean()
    coord_summary = grouped.groupby("algorithm", as_index=False)[list(coordination_metrics)].mean().rename(columns=coordination_metrics)
    coord_summary["minsum_rank"] = coord_summary.mean_total_team_steps.rank(method="average").astype(int)
    coord_summary["algorithm"] = pd.Categorical(coord_summary.algorithm, ALGORITHMS, ordered=True)
    coord_summary.sort_values("algorithm").to_csv(OUT / "core_minsum_coordination_summary.csv", index=False)

    # Holm correction across all 15 pairwise tests separately within each condition.
    pairwise_rows = []
    for condition, group in valid.groupby("condition_key"):
        pvals = []
        pairs = []
        by_algorithm = {a: group[group.algorithm == a].sort_values("trial_id") for a in ALGORITHMS}
        for a, b in itertools.combinations(ALGORITHMS, 2):
            left, right = by_algorithm[a], by_algorithm[b]
            assert left.trial_id.tolist() == right.trial_id.tolist()
            pvals.append(wilcoxon_p(left.total_team_steps.to_numpy(), right.total_team_steps.to_numpy()))
            pairs.append((a, b, left.total_team_steps.mean(), right.total_team_steps.mean()))
        adjusted = holm(pvals)
        for (a, b, mean_a, mean_b), raw, adj in zip(pairs, pvals, adjusted):
            pairwise_rows.append({"condition_key": condition, "algorithm_a": a, "algorithm_b": b, "mean_a": mean_a, "mean_b": mean_b, "raw_p": raw, "holm_p": adj, "lower_mean": a if mean_a < mean_b else b if mean_b < mean_a else "tie"})
    pairwise = pd.DataFrame(pairwise_rows)
    pairwise.to_csv(OUT / "core_minsum_pairwise_wilcoxon_holm.csv", index=False)
    hipc = pairwise[((pairwise.algorithm_a == "HIPC") & (pairwise.algorithm_b == "DGA")) | ((pairwise.algorithm_a == "DGA") & (pairwise.algorithm_b == "HIPC"))]

    family = all_means[all_means.comm_model != "ideal"].groupby(["comm_model", "algorithm"], as_index=False).condition_mean.mean()
    family["rank"] = family.groupby("comm_model").condition_mean.rank(method="average")
    family.to_csv(OUT / "core_minsum_family_summary.csv", index=False)
    return {
        "records": len(combined),
        "new_dga_records": len(new_dga),
        "failures": int((new_dga.trial_status.str.lower() != "completed").sum()),
        "hipc_dga_significant_conditions": int((hipc.holm_p < 0.05).sum()),
        "hipc_lower_than_dga_conditions": int((hipc.lower_mean == "HIPC").sum()),
        "dga_lower_than_hipc_conditions": int((hipc.lower_mean == "DGA").sum()),
    }


def grid_analysis() -> dict[str, object]:
    archived = pd.read_csv(ROOT / "results/grid_density/minsum/system_performance.csv.gz", low_memory=False)
    new_dga = pd.read_csv(ROOT / "extended_results/dga_minsum_sharded_reruns/grid_density_performance_results.csv", low_memory=False)
    old_dga = archived[archived.algorithm == "DGA"].copy()
    combined = pd.concat([archived[archived.algorithm != "DGA"], new_dga], ignore_index=True, sort=False)
    for frame in (archived, old_dga, new_dga, combined):
        frame["condition_key"] = frame.condition_id.map(grid_key)
    assert len(combined) == 9_600

    combined["valid"] = bool_series(combined.all_targets_visited) & combined.trial_status.str.lower().eq("completed") & pd.to_numeric(combined.total_team_steps, errors="coerce").notna()
    eligibility = combined.groupby(["condition_key", "trial_id"]).valid.agg(["sum", "size"]).reset_index()
    eligible_keys = eligibility[(eligibility["sum"] == 6) & (eligibility["size"] == 6)][["condition_key", "trial_id"]]
    valid = combined.merge(eligible_keys, on=["condition_key", "trial_id"], how="inner")
    assert valid.groupby(["condition_key", "trial_id"]).algorithm.nunique().eq(6).all()
    means, summary = summarize_conditions(valid, "total_team_steps", "condition_key")
    summary.to_csv(OUT / "grid_minsum_algorithm_summary.csv", index=False)
    metadata = combined[["condition_key", "grid_size", "robot_count", "comm_model"]].drop_duplicates()
    means = means.merge(metadata, on="condition_key", how="left")
    means.to_csv(OUT / "grid_minsum_condition_means.csv", index=False)

    paired = old_dga.merge(new_dga, on=["condition_id", "trial_id"], suffixes=("_old", "_new"), validate="one_to_one")
    paired_valid = paired[(paired.trial_status_old.str.lower() == "completed") & (paired.trial_status_new.str.lower() == "completed") & bool_series(paired.all_targets_visited_old) & bool_series(paired.all_targets_visited_new)].copy()
    compare_rows = []
    for scope, group in [("all", paired_valid)] + list(paired_valid.groupby("comm_model_old")):
        for metric in ["total_team_steps", "max_robot_steps", "duplicate_target_visits", "messages_sent_total"]:
            old, new = group[f"{metric}_old"].astype(float), group[f"{metric}_new"].astype(float)
            compare_rows.append({"scope": scope, "metric": metric, "n": len(group), "old_mean": old.mean(), "new_mean": new.mean(), "absolute_change": (new-old).mean(), "percent_change_in_mean": 100*(new.mean()/old.mean()-1), "median_paired_change": (new-old).median(), "improved_n": int((new<old).sum()), "tied_n": int((new==old).sum()), "worsened_n": int((new>old).sum()), "wilcoxon_p": wilcoxon_p(new.to_numpy(), old.to_numpy())})
    pd.DataFrame(compare_rows).to_csv(OUT / "grid_dga_old_vs_new.csv", index=False)
    failures = new_dga[new_dga.trial_status.str.lower() != "completed"][["condition_id", "trial_id", "failure_type"]]
    failures.to_csv(OUT / "grid_dga_failures.csv", index=False)
    return {
        "records": len(combined),
        "eligible_common_blocks": len(eligible_keys),
        "excluded_blocks": 1600 - len(eligible_keys),
        "new_dga_failures": len(failures),
    }


def preallocation_analysis() -> dict[str, object]:
    archived = pd.read_csv(ROOT / "results/preallocation/combined/trials.csv.gz", low_memory=False)
    new_dga = pd.read_csv(ROOT / "extended_results/dga_minsum_preallocation/combined_results.csv", low_memory=False)
    old_dga = archived[archived.algorithm == "DGA"].copy()
    combined = pd.concat([archived[archived.algorithm != "DGA"], new_dga], ignore_index=True, sort=False)
    for frame in (old_dga, new_dga, combined):
        frame["viable"] = pd.to_numeric(frame.first_feasible_round, errors="coerce").notna()
        frame["stable"] = pd.to_numeric(frame.confirmed_convergence_round, errors="coerce").notna()

    conditions = ["ideal", "bernoulli_025", "bernoulli_050", "rayleigh_sensitivity_m50_66_dbm", "gilbert_elliott_nominal_025"]
    reliability = combined[(combined.target_count == 10) & combined.communication_condition.isin(conditions)].groupby(["algorithm", "communication_condition"], as_index=False).agg(planned_n=("scenario_id", "size"), viable_n=("viable", "sum"), stable_n=("stable", "sum"))
    reliability["condition_order"] = reliability.communication_condition.map({v: i+1 for i,v in enumerate(conditions)})
    reliability["algorithm_order"] = reliability.algorithm.map({v: i+1 for i,v in enumerate(PREALLOC_ALGORITHMS)})
    reliability.sort_values(["algorithm_order", "condition_order"]).to_csv(OUT / "preallocation_minsum_reliability.csv", index=False)

    scale_rows = []
    for algorithm in PREALLOC_ALGORITHMS:
        for load in [5, 10, 25, 50]:
            group = combined[(combined.algorithm == algorithm) & (combined.target_count == load) & (combined.communication_condition == "ideal")]
            stable = group[group.stable]
            scale_rows.append({"algorithm": algorithm, "target_count": load, "planned_n": len(group), "viable_n": int(group.viable.sum()), "stable_n": int(group.stable.sum()), "median_minsum_on_own_stable": stable.predicted_minsum_route_cost.median(), "median_minmax_on_own_stable": stable.predicted_minmax_route_cost.median(), "median_cterm_ms_all_attempts": 1000*group.allocator_wall_computation_to_terminal_s.median()})
    scale = pd.DataFrame(scale_rows)
    scale.to_csv(OUT / "preallocation_minsum_ideal_scaling.csv", index=False)

    # Objective-specific common-confirmed sets for the ten-target ideal table.
    old_combined = archived.copy()
    old_combined["stable"] = pd.to_numeric(old_combined.confirmed_convergence_round, errors="coerce").notna()
    table_rows = []
    omnibus = []
    for label, source in [("old_shared_dga", old_combined), ("new_dga_minsum", combined)]:
        group = source[(source.target_count == 10) & (source.communication_condition == "ideal")]
        common = set(group.scenario_id.unique())
        for algorithm in PREALLOC_ALGORITHMS:
            ids = set(group[(group.algorithm == algorithm) & group.stable & pd.to_numeric(group.predicted_minsum_route_cost, errors="coerce").notna()].scenario_id)
            common &= ids
        common = sorted(common)
        matrix = []
        for algorithm in PREALLOC_ALGORITHMS:
            alg = group[(group.algorithm == algorithm) & group.scenario_id.isin(common)].sort_values("scenario_id")
            assert alg.scenario_id.tolist() == common
            values = alg.predicted_minsum_route_cost.astype(float).to_numpy()
            matrix.append(values)
            table_rows.append({"view": label, "algorithm": algorithm, "common_stable_n": len(common), "median_minsum_route_cost": np.median(values), "mean_minsum_route_cost": np.mean(values)})
        statistic, pvalue = stats.friedmanchisquare(*matrix)
        omnibus.append({"view": label, "common_stable_n": len(common), "friedman_chi_square": statistic, "p_value": pvalue, "kendall_w": statistic/(len(common)*(len(PREALLOC_ALGORITHMS)-1))})
    pd.DataFrame(table_rows).to_csv(OUT / "preallocation_minsum_common_stable_table.csv", index=False)
    pd.DataFrame(omnibus).to_csv(OUT / "preallocation_minsum_friedman.csv", index=False)

    # Pairwise-stable MinSum comparisons in the new objective-specific view.
    group = combined[(combined.target_count == 10) & (combined.communication_condition == "ideal")]
    pair_rows = []
    raw = []
    for a, b in itertools.combinations(PREALLOC_ALGORITHMS, 2):
        left = group[(group.algorithm == a) & group.stable][["scenario_id", "predicted_minsum_route_cost"]]
        right = group[(group.algorithm == b) & group.stable][["scenario_id", "predicted_minsum_route_cost"]]
        pair = left.merge(right, on="scenario_id", suffixes=("_a", "_b"), validate="one_to_one")
        p = wilcoxon_p(pair.predicted_minsum_route_cost_a.to_numpy(), pair.predicted_minsum_route_cost_b.to_numpy())
        raw.append(p)
        pair_rows.append({"algorithm_a": a, "algorithm_b": b, "paired_stable_n": len(pair), "median_a": pair.predicted_minsum_route_cost_a.median(), "median_b": pair.predicted_minsum_route_cost_b.median(), "mean_paired_difference_a_minus_b": (pair.predicted_minsum_route_cost_a-pair.predicted_minsum_route_cost_b).mean(), "raw_p": p})
    adjusted = holm(raw)
    for row, value in zip(pair_rows, adjusted):
        row["holm_p"] = value
    pd.DataFrame(pair_rows).to_csv(OUT / "preallocation_minsum_pairwise_wilcoxon_holm.csv", index=False)

    paired = old_dga.merge(new_dga, on=["target_count", "communication_condition", "scenario_id"], suffixes=("_old", "_new"), validate="one_to_one")
    compare = paired.groupby(["target_count", "communication_condition"], as_index=False).agg(old_viable_n=("viable_old", "sum"), new_viable_n=("viable_new", "sum"), old_stable_n=("stable_old", "sum"), new_stable_n=("stable_new", "sum"), old_median_cterm_s=("allocator_wall_computation_to_terminal_s_old", "median"), new_median_cterm_s=("allocator_wall_computation_to_terminal_s_new", "median"))
    compare["cterm_ratio_new_over_old"] = compare.new_median_cterm_s / compare.old_median_cterm_s
    compare.to_csv(OUT / "preallocation_dga_old_vs_new.csv", index=False)
    return {"records_in_minsum_view": len(combined), "new_dga_records": len(new_dga), "new_dga_stable_total": int(new_dga.stable.sum()), "new_dga_viable_total": int(new_dga.viable.sum())}


def timing_analysis() -> dict[str, object]:
    minmax = pd.read_csv(ROOT / "results/computation/minmax/combined/timing_mission_trial_level.csv.gz", low_memory=False)
    archived_minsum = pd.read_csv(ROOT / "results/computation/minsum_sensitivity/combined/timing_mission_trial_level.csv.gz", low_memory=False)
    new_dga = pd.read_csv(ROOT / "extended_results/dga_minsum_asynchronous_timing/combined_results.csv", low_memory=False)
    old_dga = minmax[minmax.algorithm == "DGA"].copy()
    combined = pd.concat([archived_minsum[archived_minsum.algorithm != "DGA"], new_dga], ignore_index=True, sort=False)
    assert len(combined) == 1350
    summary_rows = []
    for (algorithm, load), group in combined.groupby(["algorithm", "task_load"]):
        summary_rows.append({"algorithm": algorithm, "task_load": load, "n": len(group), "mean_cumulative_allocator_ms": group.cumulative_team_allocator_time_ms.mean(), "median_cumulative_allocator_ms": group.cumulative_team_allocator_time_ms.median(), "mean_allocator_calls": group.allocator_calls_total.mean(), "median_allocator_calls": group.allocator_calls_total.median(), "mean_total_team_steps": group.total_team_steps.mean(), "mean_max_robot_steps": group.maximum_robot_steps.mean()})
    summary = pd.DataFrame(summary_rows)
    summary["timing_rank"] = summary.groupby("task_load").mean_cumulative_allocator_ms.rank(method="average").astype(int)
    summary["call_rank"] = summary.groupby("task_load").mean_allocator_calls.rank(method="average").astype(int)
    summary["algorithm_order"] = summary.algorithm.map({v: i+1 for i,v in enumerate(ALGORITHMS)})
    summary.sort_values(["task_load", "algorithm_order"]).to_csv(OUT / "timing_minsum_full_view.csv", index=False)

    paired = old_dga.merge(new_dga, on=["task_load", "scenario_id", "layout_sha256"], suffixes=("_old", "_new"), validate="one_to_one")
    compare_rows = []
    for load, group in paired.groupby("task_load"):
        row = {"task_load": load, "n": len(group)}
        for metric in ["cumulative_team_allocator_time_ms", "allocator_calls_total", "total_team_steps", "maximum_robot_steps"]:
            old, new = group[f"{metric}_old"].astype(float), group[f"{metric}_new"].astype(float)
            row.update({f"old_mean_{metric}": old.mean(), f"new_mean_{metric}": new.mean(), f"ratio_new_over_old_{metric}": new.mean()/old.mean(), f"mean_paired_change_{metric}": (new-old).mean(), f"wilcoxon_p_{metric}": wilcoxon_p(new.to_numpy(), old.to_numpy())})
        compare_rows.append(row)
    pd.DataFrame(compare_rows).to_csv(OUT / "timing_dga_old_vs_new.csv", index=False)
    return {"new_dga_records": len(new_dga), "all_complete": bool((new_dga.status == "completed").all() & bool_series(new_dga.mission_completed).all())}


summary = {
    "core": core_analysis(),
    "grid": grid_analysis(),
    "preallocation": preallocation_analysis(),
    "timing": timing_analysis(),
}
(OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
print(json.dumps(summary, indent=2))
