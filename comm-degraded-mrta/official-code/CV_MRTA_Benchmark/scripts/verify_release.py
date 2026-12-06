#!/usr/bin/env python3
"""Validate the public CV benchmark data and generated paper artifacts."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path, PurePosixPath, PureWindowsPath

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
ALGORITHMS = {"CBAA", "ACBBA", "PI", "HIPC", "DMCHBA", "DGA"}
HORIZONS = {
    "minmax": {"ACBBA": 2, "HIPC": 2, "PI": 2},
    "minsum": {"ACBBA": 2, "HIPC": 8, "PI": 5},
}
FIGURES = (
    "cv_core_performance",
    "cv_travel_publications",
    "cv_prds_prda",
    "cv_duplicate_visits",
    "cv_preallocation_viable_stable",
    "cv_preallocation_cterm",
    "cv_async_compute",
    "cv_grid_density_heatmap_ideal",
    "cv_grid_density_minsum",
)

DETAIL_ROWS = {
    "core": {
        "trial_summary.csv.gz": 75_000,
        "robot_performance.csv.gz": 300_000,
        "target_performance.csv.gz": 750_000,
    },
    "grid_density": {
        "trial_summary.csv.gz": 9_600,
        "robot_performance.csv.gz": 66_000,
        "target_performance.csv.gz": 96_000,
    },
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def close(actual: float, expected: float, label: str, tolerance: float = 5e-4) -> None:
    require(math.isclose(actual, expected, rel_tol=0.0, abs_tol=tolerance),
            f"{label}: expected {expected}, observed {actual}")


def read(path: str) -> pd.DataFrame:
    full = ROOT / path
    require(full.is_file(), f"missing data file: {path}")
    return pd.read_csv(full, low_memory=False)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def validate_scenario_paths(values: set[str], label: str) -> None:
    require(values, f"{label}: no scenario paths were recorded")
    for value in values:
        require(value and "\\" not in value, f"{label}: scenario path is not portable: {value!r}")
        posix = PurePosixPath(value)
        windows = PureWindowsPath(value)
        require(not posix.is_absolute() and not windows.is_absolute() and ".." not in posix.parts,
                f"{label}: scenario path must be repository-relative: {value!r}")
        require((ROOT / Path(*posix.parts)).is_file(),
                f"{label}: packaged scenario does not exist: {value}")


def validate_detail_tables(study: str, objective: str) -> None:
    columns = ["algorithm", "objective_configuration", "commitment_horizon",
               "scenario_file", "trial_status"]
    for filename, expected_rows in DETAIL_ROWS[study].items():
        relative = f"results/{study}/{objective}/{filename}"
        path = ROOT / relative
        require(path.is_file(), f"missing data file: {relative}")
        observed_rows = 0
        algorithm_counts: dict[str, int] = {}
        objectives: set[str] = set()
        scenarios: set[str] = set()
        horizon_values: dict[str, set[float]] = {name: set() for name in HORIZONS[objective]}
        for chunk in pd.read_csv(path, usecols=columns, chunksize=200_000, low_memory=False):
            observed_rows += len(chunk)
            objectives.update(chunk["objective_configuration"].dropna().astype(str))
            scenarios.update(chunk["scenario_file"].dropna().astype(str))
            for algorithm, count in chunk["algorithm"].value_counts().items():
                name = str(algorithm)
                algorithm_counts[name] = algorithm_counts.get(name, 0) + int(count)
            for algorithm in horizon_values:
                selected = pd.to_numeric(
                    chunk.loc[chunk["algorithm"] == algorithm, "commitment_horizon"],
                    errors="coerce",
                ).dropna()
                horizon_values[algorithm].update(float(value) for value in selected.unique())
        require(observed_rows == expected_rows,
                f"{study}/{objective}/{filename}: expected {expected_rows:,} rows")
        require(set(algorithm_counts) == ALGORITHMS,
                f"{study}/{objective}/{filename}: algorithm identities differ")
        require(len(set(algorithm_counts.values())) == 1,
                f"{study}/{objective}/{filename}: algorithm row counts are unbalanced")
        require(objectives == {objective},
                f"{study}/{objective}/{filename}: objective tag mismatch")
        for algorithm, expected in HORIZONS[objective].items():
            require(horizon_values[algorithm] == {float(expected)},
                    f"{study}/{objective}/{filename}/{algorithm}: horizon mismatch")
        validate_scenario_paths(scenarios, f"{study}/{objective}/{filename}")


def validate_mission_view(study: str, objective: str, rows: int) -> pd.DataFrame:
    base = f"results/{study}/{objective}"
    data = read(f"{base}/system_performance.csv.gz")
    require(len(data) == rows, f"{study}/{objective}: expected {rows} system rows")
    require(set(data["algorithm"]) == ALGORITHMS,
            f"{study}/{objective}: algorithm identities differ from the six-paper set")
    require(set(data["objective_configuration"]) == {objective},
            f"{study}/{objective}: objective tag mismatch")
    validate_scenario_paths(set(data["scenario_file"].dropna().astype(str)),
                            f"{study}/{objective}/system_performance.csv.gz")
    statuses = data["trial_status"].astype(str).str.lower()
    if study == "core":
        require(statuses.eq("completed").all(), f"{study}/{objective}: incomplete core mission")
    else:
        expected_failures = 9 if objective == "minmax" else 10
        require(statuses.isin({"completed", "failed"}).all() and statuses.eq("failed").sum() == expected_failures,
                f"{study}/{objective}: retained scale failure count differs")
    key = ["algorithm", "condition_id", "trial_id"]
    require(not data.duplicated(key).any(), f"{study}/{objective}: duplicate trial keys")
    expected_per_algorithm = rows // 6
    require(set(data["algorithm"].value_counts()) == {expected_per_algorithm},
            f"{study}/{objective}: unbalanced algorithm row counts")
    for algorithm, expected in HORIZONS[objective].items():
        observed = pd.to_numeric(data.loc[data["algorithm"] == algorithm, "commitment_horizon"], errors="coerce")
        require(observed.eq(expected).all(),
                f"{study}/{objective}/{algorithm}: missing or incorrect horizon; expected {expected}")
    manifest = read(f"{base}/condition_manifest.csv")
    expected_conditions = 150 if study == "core" else 192
    require(len(manifest) == expected_conditions,
            f"{study}/{objective}: expected {expected_conditions} conditions")
    condition_key = ["algorithm", "condition_id"]
    require(not manifest.duplicated(condition_key).any(), f"{study}/{objective}: duplicate manifest conditions")
    require(set(manifest["objective_configuration"]) == {objective}, f"{study}/{objective}: manifest objective mismatch")
    require(set(map(tuple, data[condition_key].drop_duplicates().to_numpy())) ==
            set(map(tuple, manifest[condition_key].to_numpy())),
            f"{study}/{objective}: recorded conditions differ from manifest")
    expected_ids = set(range(500 if study == "core" else 50))
    for identity, group in data.groupby(condition_key):
        require(set(group["trial_id"]) == expected_ids,
                f"{study}/{objective}/{identity}: paired trial IDs differ from original design")
    for algorithm, expected in HORIZONS[objective].items():
        require(pd.to_numeric(manifest.loc[manifest["algorithm"] == algorithm, "commitment_horizon"], errors="coerce").eq(expected).all(),
                f"{study}/{objective}/{algorithm}: manifest horizon mismatch")
    validate_detail_tables(study, objective)
    return data


def assert_reused_rows_identical(
    minmax: pd.DataFrame, minsum: pd.DataFrame, study: str
) -> None:
    key = ["algorithm", "condition_id", "trial_id"]
    columns = [name for name in minmax.columns if name != "objective_configuration"]
    require(set(map(tuple, minmax[key].to_numpy())) == set(map(tuple, minsum[key].to_numpy())),
            f"{study}: MinMax and MinSum trial keys are not paired")
    for algorithm in ("CBAA", "ACBBA", "DMCHBA", "DGA"):
        left = minmax[minmax["algorithm"] == algorithm].sort_values(key).reset_index(drop=True)
        right = minsum[minsum["algorithm"] == algorithm].sort_values(key).reset_index(drop=True)
        require(left[columns].equals(right[columns]),
                f"{study}/{algorithm}: reused MinMax and MinSum records differ")


def validate_revised_dga_sources() -> tuple[pd.DataFrame, pd.DataFrame]:
    core = read("extended_results/dga_minsum_sharded_reruns/core_performance_results.csv")
    scale = read("extended_results/dga_minsum_sharded_reruns/grid_density_performance_results.csv")
    for study, data, expected_rows, expected_failures in (
        ("core", core, 12_500, 0),
        ("grid_density", scale, 1_600, 2),
    ):
        require(len(data) == expected_rows, f"revised DGA {study}: row count differs")
        require(set(data["algorithm"]) == {"DGA"}, f"revised DGA {study}: algorithm differs")
        require(set(data["objective_configuration"]) == {"minsum"},
                f"revised DGA {study}: objective tag differs")
        require(set(data["dga_team_objective"]) == {"minsum"},
                f"revised DGA {study}: team objective differs")
        scores = data["dga_team_plan_score"].astype(str).str.replace(" ", "", regex=False)
        require(set(scores) == {"J_sum+0.05*J_max"},
                f"revised DGA {study}: team-plan score differs")
        require(not data.duplicated(["condition_id", "trial_id"]).any(),
                f"revised DGA {study}: duplicate paired keys")
        statuses = data["trial_status"].astype(str).str.lower()
        require(statuses.isin({"completed", "failed"}).all() and
                statuses.eq("failed").sum() == expected_failures,
                f"revised DGA {study}: failure count differs")
    close(float(core.loc[core["comm_model"] == "ideal", "total_team_steps"].mean()),
          53.746, "revised DGA MinSum ideal mean")
    impaired = core[core["comm_model"] != "ideal"]
    close(float(impaired["total_team_steps"].mean()), 67.2221666667,
          "revised DGA MinSum impaired mean")
    close(float(impaired["duplicate_target_visits"].mean()), 1.1504166667,
          "revised DGA MinSum duplicate mean")
    preallocation = read("extended_results/dga_minsum_preallocation/combined_results.csv")
    require(len(preallocation) == 750 and set(preallocation["algorithm"]) == {"DGA"},
            "revised DGA pre-allocation: row count or algorithm differs")
    require(set(preallocation["objective"]) == {"minsum"} and
            set(preallocation["dga_team_plan_objective"]) == {"minsum"},
            "revised DGA pre-allocation: objective differs")
    require(not preallocation.duplicated(
        ["target_count", "communication_condition", "scenario_id"]
    ).any(), "revised DGA pre-allocation: duplicate paired keys")
    return core, scale


def validate_timing() -> tuple[pd.DataFrame, pd.DataFrame]:
    tables: dict[str, pd.DataFrame] = {}
    for view in ("minmax", "minsum_sensitivity"):
        data = read(f"results/computation/{view}/combined/timing_mission_trial_level.csv.gz")
        require(len(data) == 1350, f"timing/{view}: expected 1,350 missions")
        require(set(data["algorithm"]) == ALGORITHMS, f"timing/{view}: algorithm set mismatch")
        objective = "minmax" if view == "minmax" else "minsum"
        require(set(data["objective_configuration"]) == {objective}, f"timing/{view}: objective tag mismatch")
        require(data["mission_completed"].astype(str).str.lower().eq("true").all(), f"timing/{view}: incomplete mission")
        require(set(data["status"]) == {"completed"}, f"timing/{view}: noncompleted status")
        require(set(data["experiment"]) == {"experiment2"}, f"timing/{view}: wrong experiment")
        require(not data.duplicated(["experiment", "algorithm", "task_load", "scenario_id"]).any(),
                f"timing/{view}: duplicate mission key")
        expected_counts = {5: 50, 10: 100, 25: 50, 50: 25}
        for (_, load), group in data.groupby(["algorithm", "task_load"]):
            require(len(group) == expected_counts[int(load)],
                    f"timing/{view}: wrong sample count at load {load}")
            require(set(group["scenario_id"]) == {f"t{int(load):02d}_s{i:03d}" for i in range(expected_counts[int(load)])},
                    f"timing/{view}: wrong scenario IDs at load {load}")
        for algorithm, expected in HORIZONS[objective].items():
            require(pd.to_numeric(data.loc[data["algorithm"] == algorithm, "bundle_length"], errors="coerce").eq(expected).all(),
                    f"timing/{view}/{algorithm}: missing or incorrect bundle length")
        require(data.groupby(["task_load", "scenario_id"])["layout_sha256"].nunique().eq(1).all(),
                f"timing/{view}: algorithm layouts are not paired")
        tables[view] = data

    sensitivity = tables["minsum_sensitivity"]
    key = ["algorithm", "task_load", "scenario_id"]
    columns = [name for name in tables["minmax"].columns if name != "objective_configuration"]
    for algorithm in ("CBAA", "ACBBA", "DMCHBA", "DGA"):
        left = tables["minmax"][tables["minmax"]["algorithm"] == algorithm].sort_values(key).reset_index(drop=True)
        right = sensitivity[sensitivity["algorithm"] == algorithm].sort_values(key).reset_index(drop=True)
        require(left[columns].equals(right[columns]), f"timing/{algorithm}: reused objective records differ")
    return tables["minmax"], sensitivity


def validate_numerical_anchors(
    core_minmax: pd.DataFrame, core_minsum: pd.DataFrame, timing: pd.DataFrame
) -> None:
    impaired_max = (
        core_minmax[core_minmax["comm_model"] != "ideal"]
        .groupby("algorithm")["max_robot_steps"].mean()
    )
    impaired_sum = (
        core_minsum[core_minsum["comm_model"] != "ideal"]
        .groupby("algorithm")["total_team_steps"].mean()
    )
    close(float(impaired_max["DGA"]), 24.4908333333, "DGA MinMax impaired mean")
    close(float(impaired_max["DMCHBA"]), 24.7809166667, "DMCHBA MinMax impaired mean")
    dga_minmax_duplicates = core_minmax[
        (core_minmax["algorithm"] == "DGA") & (core_minmax["comm_model"] != "ideal")
    ]["duplicate_target_visits"].mean()
    close(float(dga_minmax_duplicates), 1.3529166667,
          "DGA MinMax duplicate mean")
    close(float(impaired_sum["HIPC"]), 66.9529166667, "HIPC MinSum impaired mean")
    close(float(impaired_sum["PI"]), 105.9234166667, "PI MinSum impaired mean")
    cbaa_t10 = timing[(timing["algorithm"] == "CBAA") & (timing["task_load"] == 10)]
    close(float(cbaa_t10["cumulative_team_allocator_time_ms"].mean()),
          13.595343, "CBAA primary timing mean", tolerance=1e-6)


def validate_artifacts(require_figures: bool) -> None:
    required_docs = (
        "README.md", "REPRODUCIBILITY.md", "CITATION.cff",
        "docs/ALGORITHMS.md", "docs/ARCHITECTURE.md", "docs/DATA_DICTIONARY.md",
        "docs/DATA_SCOPE.md", "docs/EXPERIMENTS.md", "docs/PROVENANCE.md",
        "docs/RESULTS.md", "analysis/matlab/reproduce_paper.m",
    )
    for name in required_docs:
        require((ROOT / name).is_file(), f"missing release document/script: {name}")
    if require_figures:
        for stem in FIGURES:
            for suffix in (".pdf", ".png"):
                path = ROOT / "figures" / f"{stem}{suffix}"
                require(path.is_file() and path.stat().st_size > 1_000,
                        f"missing or empty generated figure: {path.relative_to(ROOT)}")

    ignored_roots = {".git", ".venv", "venv", "outputs"}
    # Imports legitimately create ignored local caches. They must never be
    # distributed in the release inventory, but do not invalidate a working tree.
    inventory = ROOT / "results/provenance/release_files.json"
    if inventory.is_file():
        published = [Path(item["path"]) for item in json.loads(inventory.read_text(encoding="utf-8"))["files"]]
        forbidden = [path for path in published if "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"}]
        require(not forbidden, "cache artifacts are included in the release manifest")
    oversized = [p for p in ROOT.rglob("*") if p.is_file()
                 and not ignored_roots.intersection(p.relative_to(ROOT).parts)
                 and p.stat().st_size >= 95 * 1024 * 1024]
    require(not oversized, "files exceed the release size guard: " + ", ".join(map(str, oversized)))


def validate_publication_outputs(require_figures: bool) -> None:
    publication = ROOT / "results" / "publication"
    artifact_manifest = read("results/publication/publication_artifact_manifest.csv")
    require(len(artifact_manifest) == 71,
            "publication artifact manifest must describe 53 tables and 18 figure files")
    require(not artifact_manifest["repository_path"].duplicated().any(),
            "publication artifact manifest contains duplicate paths")
    table_count = 0
    figure_count = 0
    for record in artifact_manifest.to_dict("records"):
        relative = str(record["repository_path"])
        posix = PurePosixPath(relative)
        require("\\" not in relative and not posix.is_absolute() and ".." not in posix.parts,
                f"publication artifact path is not portable: {relative!r}")
        kind = str(record["artifact_type"])
        if kind in {"figure_pdf", "figure_png"} and not require_figures:
            figure_count += 1
            continue
        path = ROOT / Path(*posix.parts)
        require(path.is_file(), f"publication artifact is missing: {relative}")
        require(path.stat().st_size == int(record["bytes"]),
                f"publication artifact byte count differs: {relative}")
        if kind == "table":
            table_count += 1
            with path.open("r", encoding="utf-8", newline="") as handle:
                row_count = max(sum(1 for _ in csv.reader(handle)) - 1, 0)
            require(row_count == int(record["data_rows"]),
                    f"publication table row count differs: {relative}")
        elif kind in {"figure_pdf", "figure_png"}:
            figure_count += 1
        else:
            raise AssertionError(f"unknown publication artifact type: {kind}")
    require(table_count == 53 and figure_count == 18,
            "publication artifact type counts differ from the nine-figure release")

    sources = read("results/publication/source_usage_manifest.csv")
    require(len(sources) == 13, "publication source manifest must name thirteen source tables")
    for record in sources.to_dict("records"):
        relative = str(record["repository_path"])
        posix = PurePosixPath(relative)
        require("\\" not in relative and not posix.is_absolute() and ".." not in posix.parts,
                f"publication source path is not portable: {relative!r}")
        path = ROOT / Path(*posix.parts)
        require(path.is_file() and path.stat().st_size == int(record["bytes"]),
                f"publication source is missing or changed: {relative}")

    expected_rows = {
        "core_condition_friedman_kendall.csv": 50,
        "duplicate_visit_prds_pairwise_wilcoxon_holm.csv": 45,
        "preallocation_pairwise_confirmed_wilcoxon_holm.csv": 20,
        "preallocation_stability_mcnemar_holm.csv": 50,
        "preallocation_cterm_ideal_contrasts_wilcoxon_holm.csv": 20,
    }
    for filename, expected in expected_rows.items():
        table = read(f"results/publication/{filename}")
        require(len(table) == expected, f"{filename}: expected {expected} result rows")

    anchors = read("results/publication/reproduction_numerical_anchors.csv")
    require(len(anchors) == 12, "publication numerical anchor table must contain twelve results")
    anchor_values = dict(zip(anchors["result"].astype(str), pd.to_numeric(anchors["value"])))
    close(anchor_values["DGA MinMax impaired mean max-agent steps"], 24.4908333333,
          "generated DGA MinMax anchor")
    close(anchor_values["HIPC MinSum impaired mean total-team steps"], 66.9529166667,
          "generated HIPC MinSum anchor")
    close(anchor_values["DGA MinSum impaired mean total-team steps"], 67.2221666667,
          "generated DGA MinSum anchor")
    close(anchor_values["HIPC MinSum scale mean condition rank"], 1.625,
          "generated HIPC scale-rank anchor", tolerance=1e-10)
    close(anchor_values["HIPC MinSum scale condition leads"], 14,
          "generated HIPC scale-lead anchor", tolerance=1e-10)
    close(anchor_values["DGA MinSum scale unweighted condition mean"], 70.9956816893,
          "generated DGA scale-mean anchor", tolerance=1e-9)
    close(anchor_values["DGA MinSum scale mean condition rank"], 1.4375,
          "generated DGA scale-rank anchor", tolerance=1e-10)
    close(anchor_values["DGA MinSum scale condition leads"], 18,
          "generated DGA scale-lead anchor", tolerance=1e-10)

    claims = read("results/publication/grid_density_claim_checks.csv")
    claim_values = dict(zip(claims["claim"].astype(str), pd.to_numeric(claims["value"])))
    close(claim_values["minsum_common_six_condition_trial_blocks"], 1589,
          "generated MinSum scale common-block count", tolerance=1e-10)
    close(claim_values["minsum_dga_leader_conditions"], 18,
          "generated DGA scale leader count", tolerance=1e-10)
    close(claim_values["minsum_hipc_leader_conditions"], 14,
          "generated HIPC scale leader count", tolerance=1e-10)
    close(claim_values["minsum_dga_top_two_conditions"], 32,
          "generated DGA scale top-two count", tolerance=1e-10)
    close(claim_values["minsum_hipc_top_two_conditions"], 30,
          "generated HIPC scale top-two count", tolerance=1e-10)

    duplicate = read("results/publication/cv_duplicate_visits_source.csv")
    dga_duplicate = duplicate.loc[duplicate["algorithm"] == "DGA", "plotted_mean"]
    require(len(dga_duplicate) == 1, "generated DGA duplicate summary row differs")
    close(float(dga_duplicate.iloc[0]), 1.1504166667,
          "generated DGA MinSum duplicate mean")

    minsum_prds = read("results/publication/minsum_prds_prda_summary.csv")
    require(len(minsum_prds) == 36 and
            set(minsum_prds["objective_configuration"]) == {"minsum"} and
            set(minsum_prds["metric"]) == {"total_team_steps"},
            "generated MinSum PRDS/PRDA table differs")

    table_v = read("results/publication/table_v_preallocation_ideal_t10.csv")
    dga_table_v = table_v[table_v["algorithm"] == "DGA"]
    require(len(dga_table_v) == 1, "generated DGA pre-allocation table row differs")
    close(float(dga_table_v["median_minmax_route_cost"].iloc[0]), 21,
          "generated DGA primary MinMax pre-allocation route cost")
    close(float(dga_table_v["median_minsum_route_cost"].iloc[0]), 50,
          "generated DGA revised MinSum pre-allocation route cost")


def validate_objective_manifest() -> None:
    path = ROOT / "results" / "provenance" / "objective_configuration_manifest.json"
    require(path.is_file(), "objective configuration manifest is missing")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    require(manifest.get("algorithm_identities") == ["CBAA", "ACBBA", "PI", "HIPC", "DMCHBA", "DGA"],
            "objective manifest algorithm identities differ")
    for objective, settings in HORIZONS.items():
        recorded = manifest["objective_configurations"][objective]
        for algorithm, expected in settings.items():
            require(recorded[algorithm]["value"] == expected,
                    f"objective manifest {objective}/{algorithm} setting differs")
    records = manifest.get("files", [])
    require(len(records) == 30, "objective manifest must hash 30 combined source files")
    for record in records:
        relative = str(record["path"])
        posix = PurePosixPath(relative)
        require("\\" not in relative and not posix.is_absolute() and ".." not in posix.parts,
                f"objective manifest path is not portable: {relative!r}")
        source = ROOT / Path(*posix.parts)
        require(source.is_file() and source.stat().st_size == int(record["bytes"]),
                f"objective manifest source is missing or changed: {relative}")
        require(file_sha256(source) == str(record["sha256"]),
                f"objective manifest SHA-256 differs: {relative}")


def validate_preallocation() -> None:
    data = read("results/preallocation/combined/trials.csv.gz")
    require(len(data) == 3750, "preallocation: expected 3,750 trials")
    require(set(data["algorithm"]) == ALGORITHMS - {"CBAA"}, "preallocation: algorithm set mismatch")
    key = ["algorithm", "target_count", "communication_condition", "scenario_id"]
    require(not data.duplicated(key).any(), "preallocation: duplicate trial keys")
    expected_counts = {5: 50, 10: 100, 25: 50, 50: 25}
    expected_conditions = {"ideal", "bernoulli_025", "gilbert_elliott_nominal_025", "rayleigh_sensitivity_m50_66_dbm", "bernoulli_050"}
    for (algorithm, load), group in data.groupby(["algorithm", "target_count"]):
        conditions = expected_conditions if load == 10 else {"ideal", "bernoulli_025"}
        require(set(group["communication_condition"]) == conditions, f"preallocation/{algorithm}/{load}: conditions differ")
        for condition, trials in group.groupby("communication_condition"):
            require(len(trials) == expected_counts[load] and
                    set(trials["scenario_id"]) == {f"t{load:02d}_s{i:03d}" for i in range(expected_counts[load])},
                    f"preallocation/{algorithm}/{load}/{condition}: scenario IDs differ")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-figures", action="store_true",
                        help="validate data and code without requiring rendered paper figures")
    parser.add_argument("--json", action="store_true", help="print a compact JSON result")
    args = parser.parse_args()

    core_minmax = validate_mission_view("core", "minmax", 75_000)
    core_minsum = validate_mission_view("core", "minsum", 75_000)
    assert_reused_rows_identical(core_minmax, core_minsum, "core")
    scale_minmax = validate_mission_view("grid_density", "minmax", 9_600)
    scale_minsum = validate_mission_view("grid_density", "minsum", 9_600)
    assert_reused_rows_identical(scale_minmax, scale_minsum, "grid_density")
    validate_revised_dga_sources()
    timing_minmax, _ = validate_timing()
    validate_preallocation()
    validate_numerical_anchors(core_minmax, core_minsum, timing_minmax)
    validate_artifacts(not args.skip_figures)
    validate_publication_outputs(not args.skip_figures)
    validate_objective_manifest()

    result = {
        "status": "passed",
        "algorithms": sorted(ALGORITHMS),
        "core_rows_per_objective": 75_000,
        "scale_rows_per_objective": 9_600,
        "timing_rows_per_configuration": 1_350,
        "preallocation_rows": 3_750,
        "timing_primary": "minmax",
    }
    if args.json:
        print(json.dumps(result, sort_keys=True))
    else:
        print("PASS: release data, objective configurations, numerical anchors, and artifacts are coherent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
