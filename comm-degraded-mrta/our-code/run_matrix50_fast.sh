#!/bin/bash
# 50 实例 x 5 通信条件矩阵（快速组：5 官方算法 + LLMProxy + Oracle）
# 条件口径（蓝图 20261205，第 177 行）：I、B25、B50、GE(稳态投递 0.75)、R(sens -65dBm)
# 用法：bash run_matrix50_fast.sh
set -u
cd "$(dirname "$0")/vendor/CV_MRTA_Benchmark"
OUT=../../results/matrix50
mkdir -p "$OUT"

run() { # algo model level cond_name [pythonpath]
  local algo=$1 model=$2 level=$3 cond=$4 pp=${5:-}
  local extra=()
  if [ "$model" != "ideal" ]; then extra=(--comm-level "$level"); fi
  echo "=== $cond ($(date +%H:%M:%S)) ==="
  if [ -n "$pp" ]; then
    PYTHONPATH="$pp" PYTHONUTF8=1 python3 -m known_visit_sim.run_trials \
      --scenario-file scen50.csv --algorithm "$algo" \
      --comm-model "$model" "${extra[@]}" --out-dir "$OUT/$cond" 2>&1 | tail -1
  else
    PYTHONUTF8=1 python3 -m known_visit_sim.run_trials \
      --scenario-file scen50.csv --algorithm "$algo" \
      --comm-model "$model" "${extra[@]}" --out-dir "$OUT/$cond" 2>&1 | tail -1
  fi
}

for alg in CBAA ACBBA DMCHBA HIPC PI; do
  lc=$(echo "$alg" | tr 'A-Z' 'a-z')
  run "$alg" ideal            -    "${lc}_ideal"
  run "$alg" bernoulli        0.25 "${lc}_b25"
  run "$alg" bernoulli        0.50 "${lc}_b50"
  run "$alg" gilbert_elliott  0.75 "${lc}_ge75"
  run "$alg" rayleigh_style   -65  "${lc}_ray65"
done

# LLMProxy 与 Oracle 走 PYTHONPATH 注入
run llm_allocator:LLMProxyAllocator ideal           -    llmproxy_ideal ../../llm_allocators
run llm_allocator:LLMProxyAllocator bernoulli       0.25 llmproxy_b25  ../../llm_allocators
run llm_allocator:LLMProxyAllocator bernoulli       0.50 llmproxy_b50  ../../llm_allocators
run llm_allocator:LLMProxyAllocator gilbert_elliott 0.75 llmproxy_ge75 ../../llm_allocators
run llm_allocator:LLMProxyAllocator rayleigh_style  -65  llmproxy_ray65 ../../llm_allocators

run oracle_allocator:OracleAllocator ideal           -    oracle_ideal ../../oracle_allocators
run oracle_allocator:OracleAllocator bernoulli       0.25 oracle_b25  ../../oracle_allocators
run oracle_allocator:OracleAllocator bernoulli       0.50 oracle_b50  ../../oracle_allocators
run oracle_allocator:OracleAllocator gilbert_elliott 0.75 oracle_ge75 ../../oracle_allocators
run oracle_allocator:OracleAllocator rayleigh_style  -65  oracle_ray65 ../../oracle_allocators

echo "=== 快速组全部完成 $(date +%H:%M:%S) ==="
