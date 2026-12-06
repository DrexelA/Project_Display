# Reproducibility guide

This guide covers three levels of reproduction: inspect the released records,
regenerate the paper tables and figures, and execute new simulations from the
frozen designs. The MATLAB workflow overlays the objective-specific DGA MinSum
reruns before producing paper outputs. For the campaign data map, see
[Submitted-manuscript data](docs/SUBMISSION_2026.md). Commands assume the
repository root as the working directory.

## Requirements

- Python 3.10 or newer
- MATLAB with Statistics and Machine Learning Toolbox, plus `readtable`,
  `writetable`, `tiledlayout`, and `exportgraphics` support; a current release
  is recommended. The analysis uses the toolbox for paired Wilcoxon and
  Friedman tests, ranks, and confidence intervals.
- enough local storage for new campaign output under `outputs/`

The simulator itself uses the Python standard library. The optional `analysis`
dependencies install NumPy, pandas, SciPy, and Matplotlib for validation and
independent inspection.

## 1. Install

```bash
python -m venv .venv
```

Activate the environment, then run:

```bash
python -m pip install --upgrade pip
python -m pip install -e ".[analysis]"
```

PowerShell activation is `.\.venv\Scripts\Activate.ps1`; macOS and Linux use
`source .venv/bin/activate`.

## 2. Verify the publication snapshot

```bash
python scripts/verify_release.py
python scripts/build_release_manifest.py --check
```

`verify_release.py` checks required files, schemas, row counts, canonical
algorithm labels, objective-specific horizons, and complete-block accounting.
`build_release_manifest.py --check` independently checks every tracked
release-file size and SHA-256 digest against the release manifest. Both
commands inspect the published snapshot without launching a campaign.

## 3. Run the smoke suite

```bash
python scripts/smoke_test.py
```

The smoke suite imports all six allocators, validates the campaign plans,
executes small MinMax and MinSum examples, exercises the synchronous runner,
and confirms that all generated files remain under the ignored `outputs/`
tree. It does not alter `results/`.

## 4. Regenerate the paper data and figures

Run the single MATLAB entry point:

```bash
matlab -batch "addpath('analysis/matlab'); reproduce_paper"
```

It reads the objective-specific combined records and the DGA MinSum reruns,
rebuilds the publication summary and figure-source CSVs, and exports the paper
figures as PDF and PNG.
Outputs are written to:

```text
results/publication/
figures/
```

The script validates the expected objectives, configurations, algorithms,
paired sample counts, and complete-block counts before export. Run the Python
verifier again after MATLAB to validate the regenerated tables, numerical
anchors, source lineage, and figure inventory:

```bash
python scripts/verify_release.py
```

The SHA-256 release manifest authenticates the downloaded snapshot and should
be checked before regeneration. MATLAB can encode different metadata in PDF
and PNG exports even when every plotted value is identical, so regenerated
figure binaries are not expected to retain the snapshot hashes.

## 5. Inspect the objective views directly

```python
import pandas as pd

mm = pd.read_csv("results/core/minmax/system_performance.csv.gz")
ms = pd.read_csv("results/core/minsum/system_performance.csv.gz")

assert set(mm["algorithm"]) == {"CBAA", "ACBBA", "PI", "HIPC", "DMCHBA", "DGA"}
assert set(ms["algorithm"]) == set(mm["algorithm"])

print(mm.groupby("algorithm")["max_robot_steps"].mean().sort_values())
print(ms.groupby("algorithm")["total_team_steps"].mean().sort_values())
```

For paper claims, use the condition-weighted summaries in
`results/publication/`; a pooled row mean may weight conditions differently.
`results/submission_2026/` contains additional paired DGA comparisons and
objective-specific checks.

## 6. Inspect campaign plans

Planning commands are read-only unless `--write-manifest` is supplied.

```bash
python experiments/run_async_campaign.py plan --study core --objective minmax
python experiments/run_async_campaign.py plan --study core --objective minsum
python experiments/run_async_campaign.py plan --study grid-density --objective minmax
python experiments/run_async_campaign.py plan --study grid-density --objective minsum
python experiments/run_preallocation.py --plan
```

The plan records all scenario files, treatments, seeds, algorithms, planning
depths, trial counts, and output directories. MinMax selects ACBBA/HIPC/PI
2/2/2; MinSum selects 2/8/5.

## 7. Run small paired examples

Run two ideal HIPC layouts in each objective configuration:

```bash
python experiments/run_async_campaign.py run --study core --objective minmax --algorithm HIPC --comm-model ideal --max-trials 2
python experiments/run_async_campaign.py run --study core --objective minsum --algorithm HIPC --comm-model ideal --max-trials 2
```

Run a supported impaired PI condition:

```bash
python experiments/run_async_campaign.py run --study core --objective minsum --algorithm PI --comm-model bernoulli --comm-level 0.40 --max-trials 2
```

The core campaign has no Bernoulli-0.25 condition; 0.25 belongs to the
grid-density study.

## 8. Run or resume asynchronous campaigns

Review the corresponding plan first. A complete unfiltered campaign requires
the explicit `--all` acknowledgement. Twelve concurrent condition workers are
supported for asynchronous campaigns:

```bash
python experiments/run_async_campaign.py run --study core --objective minmax --all --jobs 12
python experiments/run_async_campaign.py run --study core --objective minsum --all --jobs 12
python experiments/run_async_campaign.py run --study grid-density --objective minmax --all --jobs 12
python experiments/run_async_campaign.py run --study grid-density --objective minsum --all --jobs 12
```

Check progress or validate a finished selection:

```bash
python experiments/run_async_campaign.py status --study core --objective minsum --verbose
python experiments/run_async_campaign.py verify --study core --objective minsum
```

The runner is trial-aware and resumes validated output. New files go to
`outputs/<objective>/<study>/`; `results/` is protected.

To reproduce only the unique objective-specific additions after completing the
MinMax campaigns, select HIPC, PI, and DGA for MinSum. ACBBA, CBAA, and DMCHBA
reuse records between objective views. The paper's authoritative DGA MinSum
performance reruns are the checked-in `extended_results/` tables.

## 9. Run the synchronous pre-allocation study

Start with the five-algorithm ideal smoke cohort:

```bash
python experiments/run_preallocation.py --smoke
```

Run a small filtered cohort:

```bash
python experiments/run_preallocation.py --target-count 10 --condition bernoulli_050 --algorithm DGA,HIPC --max-scenarios 2
```

The synchronous experiment must use one measured worker. The public runner is
serial and applies strict communication-round barriers. Do not parallelize
these measured trials.

## 10. Reproduce the primary timing campaign

Prepare timing jobs beneath the ignored output tree, run the timing smoke test,
and then run with 12 asynchronous workers:

```bash
python analysis/python/cv_computational_timing.py --study-root outputs/computation/minmax prepare
python analysis/python/cv_computational_timing.py --study-root outputs/computation/minmax --workers 12 smoke-test
python analysis/python/cv_computational_timing.py --study-root outputs/computation/minmax --workers 12 run
python analysis/python/cv_computational_timing.py --study-root outputs/computation/minmax verify
python analysis/python/cv_computational_timing.py --study-root outputs/computation/minmax analyze
```

The primary timing leaderboard uses the MinMax settings. The stored initial
`results/computation/minsum_sensitivity/` table reuses 900 missions and adds
450 HIPC/PI missions. For the current MinSum sensitivity view, replace its 225
DGA rows with `extended_results/dga_minsum_asynchronous_timing/` records. The
resulting 1,350-mission view reuses 675 missions and adds 675 HIPC/PI/DGA
missions. Across both views there are 2,025 unique timing missions. The MinSum
view quantifies configuration cost and does not replace the main ranking.

Allocator milliseconds depend on the host, operating system, Python build, and
concurrent load. Preserve the worker count and environment information and
compare call counts alongside time.

## 11. Preserve pairing when performing independent analysis

- pair core runs by objective, communication condition, algorithm, and
  `trial_id`
- compare algorithms on the shared scenario or trial identifier
- use equal condition weighting for the manuscript's impaired-condition means
- use complete six-algorithm blocks for continuous scale comparisons
- retain failures in status denominators
- compute executed-path Gini from robot-level `steps_total` where those records
  are available; the new DGA MinSum core rerun is performance-only
- use MinMax data for the main timing and maximum-travel degradation claims
- treat MinSum HIPC/PI/DGA timing as configuration-sensitivity evidence

See [Data dictionary](docs/DATA_DICTIONARY.md) for metric definitions and
[Provenance](docs/PROVENANCE.md) for record reuse and normalization.
