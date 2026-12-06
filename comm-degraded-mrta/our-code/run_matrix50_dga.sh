#!/bin/bash
# DGA 慢算法组：50x5 矩阵 5 条件 + baseline20 补缺（ideal/b40）
# DGA 约 7s/trial：matrix50 约 29 分钟，baseline20 约 5 分钟
# 用法：bash run_matrix50_dga.sh
set -u
cd "$(dirname "$0")/vendor/CV_MRTA_Benchmark"

run() { # scenfile outdir model level
  local scen=$1 out=$2 model=$3 level=$4
  local extra=()
  if [ "$model" != "ideal" ]; then extra=(--comm-level "$level"); fi
  echo "=== $out ($(date +%H:%M:%S)) ==="
  PYTHONUTF8=1 python3 -m known_visit_sim.run_trials \
    --scenario-file "$scen" --algorithm DGA \
    --comm-model "$model" "${extra[@]}" --out-dir "$out" 2>&1 | tail -1
}

OUT=../../results/matrix50
run scen50.csv "$OUT/dga_ideal" ideal           -
run scen50.csv "$OUT/dga_b25"   bernoulli       0.25
run scen50.csv "$OUT/dga_b50"   bernoulli       0.50
run scen50.csv "$OUT/dga_ge75"  gilbert_elliott 0.75
run scen50.csv "$OUT/dga_ray65" rayleigh_style  -65

# baseline20 补缺（与已有 12 组同场景同条件）
run scen20.csv ../../results/baseline20/dga_ideal ideal    -
run scen20.csv ../../results/baseline20/dga_b40   bernoulli 0.40

echo "=== DGA 全部完成 $(date +%H:%M:%S) ==="
