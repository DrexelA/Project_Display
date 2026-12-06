# CV MRTA Benchmark

[![CI](https://github.com/jlott22/CV_MRTA_Benchmark/actions/workflows/ci.yml/badge.svg)](https://github.com/jlott22/CV_MRTA_Benchmark/actions/workflows/ci.yml)

This repository contains the code and processed records for the Collaborative
Visit (CV) study of decentralized multi-robot task allocation under degraded
communication. It includes the simulator, six evaluated allocators, campaign
runners, analysis-ready records, and source tables for the submitted manuscript
*Decentralized Multi-Robot Task Allocation Under Degraded Communication: A
Benchmark of Performance, Reliability, and Computation*.

The benchmark compares **six algorithms**: CBAA, ACBBA, PI, HIPC, DMCHBA, and
DGA. An algorithm keeps one identity throughout the repository. For the
objective results, its frozen configuration depends on the metric being
evaluated:

| Objective view | ACBBA | HIPC | PI | DGA team-plan score |
|---|---:|---:|---:|---|
| MinMax: maximum-robot travel | 2 | 2 | 2 | `J_max + 0.05*J_sum` |
| MinSum: total-team travel | 2 | 8 | 5 | `J_sum + 0.05*J_max` |

CBAA, ACBBA, and DMCHBA use the same records in both objective views. DGA
retains one algorithm identity but uses the objective-specific team-plan score shown
above. The main
execution-timing comparison uses the MinMax configuration. The MinSum timing
reruns for HIPC, PI, and DGA are retained as a configuration-cost sensitivity
check, not as a second timing leaderboard. See [Algorithms and
parameters](docs/ALGORITHMS.md) for the complete interpretation.

The internal Python package remains named `known_visit_sim` because that module
path is part of the experiment provenance. It implements the CV task in which
all target locations are known at mission start.

## What is included

- the six allocator implementations behind one common event-driven robot shell
- two 75,000-row core objective views, assembled from 112,500 unique missions
- two 9,600-row grid and density objective views, assembled from 14,400 unique
  missions, including 17 retained terminal failures
- 4,500 unique synchronous pre-allocation attempts: a 3,750-trial primary
  five-method campaign and 750 objective-specific DGA MinSum attempts
- 2,025 unique timing missions: 1,350 primary MinMax missions and 675
  objective-specific MinSum checks for HIPC, PI, and DGA
- compressed trial-, robot-, and target-level records
- submitted-manuscript summary tables in `results/submission_2026/`, plus
  MATLAB paper tables, figure sources, and rendered figures
- release verification, smoke tests, scenario files, and provenance manifests

Process logs, restart state, per-round debug traces, and discarded development
runs are omitted because they do not enter a paper result. The combined records
needed to inspect and regenerate the submitted analysis are included. See
[Submitted-manuscript data](docs/SUBMISSION_2026.md).

## Quick start

Python 3.10 or newer is supported. The simulator uses the standard library;
NumPy, pandas, SciPy, and Matplotlib support verification and analysis.

```bash
git clone https://github.com/jlott22/CV_MRTA_Benchmark.git
cd CV_MRTA_Benchmark
python -m venv .venv
```

Activate the environment, then install and run the release checks.

```bash
python -m pip install --upgrade pip
python -m pip install -e ".[analysis]"
python scripts/verify_release.py
python scripts/build_release_manifest.py --check
python scripts/check_submission_2026.py
python scripts/smoke_test.py
```

On PowerShell, activate with `.\.venv\Scripts\Activate.ps1`. On macOS or
Linux, use `source .venv/bin/activate`.

## Inspect the processed mission data

The objective is explicit in each path. Pandas reads the deterministic gzip
files directly.

```python
import pandas as pd

minmax = pd.read_csv("results/core/minmax/system_performance.csv.gz")
minsum_base = pd.read_csv("results/core/minsum/system_performance.csv.gz")
minsum_dga = pd.read_csv(
    "extended_results/dga_minsum_sharded_reruns/core_performance_results.csv"
)
minsum = pd.concat(
    [minsum_base[minsum_base.algorithm != "DGA"], minsum_dga],
    ignore_index=True,
)

print(minmax.groupby("algorithm")["max_robot_steps"].mean())
print(minsum.groupby("algorithm")["total_team_steps"].mean())
```

The example pools trial rows for a quick look. The submitted comparison uses
equal weight across communication conditions; see
`results/submission_2026/core_minsum_algorithm_summary.csv` for those values.

The main data entry points are:

- `results/core/minmax/` and `results/core/minsum/` for the asynchronous core
  objective views
- `results/grid_density/minmax/` and `results/grid_density/minsum/` for the
  scale objective views
- `results/computation/minmax/` for the primary timing benchmark
- `results/computation/minsum_sensitivity/` for the initial six-algorithm
  sensitivity view; the 225 DGA MinSum timing reruns are in `extended_results/`
- `results/preallocation/` for the synchronous static-allocation study
- `results/submission_2026/` for current objective-specific DGA MinSum
  comparisons and submitted-manuscript summary tables
- `results/publication/` for the paper's statistics and figure-source tables
- `extended_results/` for the target/robot sensitivity campaign and the
  objective-specific DGA MinSum pre-allocation, timing, authoritative-core,
  and grid-density performance tables
- `figures/` for the paper's PDF and PNG figures

## Run a small asynchronous experiment

Inspect either frozen design without running a simulation.

```bash
python experiments/run_async_campaign.py plan --study core --objective minmax
python experiments/run_async_campaign.py plan --study core --objective minsum
python experiments/run_async_campaign.py plan --study grid-density --objective minsum
```

Run two paired ideal HIPC trials with the MinSum configuration. New output is
written only below the ignored `outputs/` directory.

```bash
python experiments/run_async_campaign.py run --study core --objective minsum --algorithm HIPC --comm-model ideal --max-trials 2
```

Run a supported impaired core condition and inspect its resumable status.

```bash
python experiments/run_async_campaign.py run --study core --objective minmax --algorithm DMCHBA --comm-model bernoulli --comm-level 0.40 --max-trials 2
python experiments/run_async_campaign.py status --study core --objective minmax --verbose
```

The core Bernoulli levels are 0.05, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, and
0.70. The grid-density study uses Bernoulli 0.25. A full unfiltered campaign
requires `run --all` so a large run cannot be started accidentally.

## Run the synchronous pre-allocation protocol

```bash
python experiments/run_preallocation.py --plan
python experiments/run_preallocation.py --smoke
python experiments/run_preallocation.py --target-count 10 --condition bernoulli_050 --algorithm DGA,HIPC --max-scenarios 2
```

This runner is serial by design, preserves the deterministic seed streams and
strict synchronous rounds, resumes validated per-job output, and never writes
into the tracked `results/` tree.

## Regenerate the submitted-manuscript summaries

The submitted analysis replaces DGA rows in the MinSum view with the
objective-specific DGA reruns in `extended_results/`. It leaves all MinMax
records intact. Regenerate its tables in an ignored directory, then compare
them with the tracked snapshot:

```bash
python scripts/rebuild_submission_2026.py --output-dir outputs/submission_2026_check
python scripts/check_submission_2026.py
```

See [Submitted-manuscript data](docs/SUBMISSION_2026.md) for the data map,
campaign accounting, and table definitions.

## Regenerate the paper figures

MATLAB regenerates the paper CSVs and PDF/PNG figures from tracked objective
views and the DGA MinSum reruns in `extended_results/`:

```bash
matlab -batch "addpath('analysis/matlab'); reproduce_paper"
```

The command writes to `results/publication/` and `figures/`. The supplemental
tables in `results/submission_2026/` provide independent paired comparisons and
objective-specific checks. See [Reproducibility](REPRODUCIBILITY.md) for the
complete workflow.

## Paper resources

- [Communication tables and model](communication_tables/)
- [DGA generation setting and available evidence](DGA_tuning/)
- [Paper statistics and figure sources](results/publication/)
- [Submitted-manuscript summaries](results/submission_2026/)
- [Paper figures](figures/)
- [Reproducibility and verification](REPRODUCIBILITY.md)
- [Algorithms and parameters](docs/ALGORITHMS.md)
- [Experimental campaigns](docs/EXPERIMENTS.md)

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Algorithms and parameters](docs/ALGORITHMS.md)
- [Experimental campaigns](docs/EXPERIMENTS.md)
- [Data dictionary](docs/DATA_DICTIONARY.md)
- [Submitted-manuscript data map](docs/SUBMISSION_2026.md)
- [Paper results map](docs/RESULTS.md)
- [Paper update guide](docs/PAPER_UPDATE_GUIDE.md)
- [Reproducibility guide](REPRODUCIBILITY.md)
- [Provenance and release transformations](docs/PROVENANCE.md)

## License

Author-owned code, data, and figures in this repository are released under the
[MIT License](LICENSE). Third-party materials remain under their own terms.
