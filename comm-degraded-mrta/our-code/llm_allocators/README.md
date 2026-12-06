# LLM 分配器（CV-MRTA 基准适配器）

对接官方基准 `known_visit_sim` 的 `AllocatorBase` 接口，把「选目标」这一个函数换成 LLM 推理。不修改 vendor 里的任何官方文件，靠 `PYTHONPATH` 注入加载。

## 文件

- `llm_allocator.py`：两个类
  - `LLMProxyAllocator`：规则代理（最近贪心 + peer claim 避让），通信协议与真 LLM 版一致。用途：零成本验证接口与统计管道；其 `allocator_time`（约 0.2 ms/trial 全队）是规则基线延迟。
  - `LLMAllocator`：真 LLM 版。上下文缓存（同 context 不重复调用）、非法输出/异常 fallback 到贪心、`LLM_SIDECAR` 指定 JSONL 落盘 token 与延迟。

## 通信协议

- 决策：事件触发。壳层只在本机器人无目标时调 `choose_goal`（robot.py:241），对应「一次决策 = 一次 LLM 推理」。
- 发送：`make_messages` 返回 `{"type": "llm_claim", "cell": [x,y], "claimer": rid}`，只在 claim 改变时发一条，不重发（与 CBAA delta 语义一致，丢包即丢失协调信息——这正是实验变量）。
- 接收：自定义 category 走 `handle_message`（robot.py:200），更新 `_peer_claims`。

## 运行（在 vendor/CV_MRTA_Benchmark 目录下）

```bash
export PYTHONPATH=/home/drexel/essay_realization/experiments/cv_mrta/llm_allocators
export PYTHONUTF8=1
V=/home/drexel/essay_realization/.tmp/ai2thor-venv/bin/python   # 见「环境」节

# 规则代理
$V -m known_visit_sim.run_trials --scenario-file scen20.csv \
  --algorithm llm_allocator:LLMProxyAllocator \
  --comm-model ideal --out-dir out_proxy_ideal

# 真 LLM（key 从文件注入，不回显）
export LLM_API_KEY=<your-key>
LLM_SIDECAR=/tmp/sidecar.jsonl LLM_MODEL=mimo-v2.6-pro \
$V -m known_visit_sim.run_trials --scenario-file scen20.csv \
  --algorithm llm_allocator:LLMAllocator \
  --comm-model ideal --out-dir out_llm_ideal
```

环境变量：`LLM_API_KEY`（必需）、`LLM_MODEL`（默认 mimo-v2.6-pro）、`LLM_BASE_URL`（默认 `https://token-plan-cn.xiaomimimo.com/v1`）、`LLM_SIDECAR`（可选）、`LLM_THINKING=1`（开 thinking 的单变量实验，max_tokens 自动升到 2000）。

## 环境

系统 python3.10 无 pip 且缺 openai；ai2thor-venv（python 3.13）已补装 pandas + matplotlib（清华镜像），五个依赖齐全，仿真与 openai 都能跑。**不要**用系统 python 跑真 LLM 版——没有 openai 时 `_get_client` 抛异常会被 fallback 吞掉，表现为「全程 fallback、n_api_calls=0」（2026-12-05 实测踩坑）。

## 已踩的坑（勿复踩）

1. **F028 坑一复刻**：`_get_client` 最初读 `OPENAI_BASE_URL`，被宿主注入的生图端点劫持。必须用独立变量 `LLM_BASE_URL`，默认硬编码 MiMo 端点。
2. **max_tokens=64 被 thinking 吃光**：MiMo 默认开 thinking，64 token 连 reasoning 都不够，content 为空、`finish_reason=length`，33 次决策全部静默 fallback。修复：默认 `extra_body={"thinking": {"type": "disabled"}}`（与 SMART-LLM 口径一致），开 thinking 时 max_tokens=2000。
3. **run_trials 断点续跑**：`--out-dir` 已有结果时跳过已记录 trial。重跑前必须删输出目录，否则「0.07 秒跑完」的假象。
4. **宽 except 必须留痕**：`_ask_llm` 的异常现在写入 sidecar 的 `error` 字段，禁止静默吞。

## 基线数字（scen20.csv，20 trial，seed=0，2026-12-05）

| 算法 | 条件 | 完成 | Smax | 消息 | 分配调用 | 分配耗时 |
|---|---|---|---|---|---|---|
| CBAA | ideal | 10.0 | 22.8±2.6 | 471.4 | 76.0 | 6.1ms |
| CBAA | p=0.40 | 10.0 | 28.0±6.0 | 525.1 | 49.2 | 4.2ms |
| DMCHBA | ideal | 10.0 | 21.6±2.5 | 159.2 | 58.5 | 10.4ms |
| DMCHBA | p=0.40 | 10.0 | 25.6±4.5 | 195.7 | 50.6 | 10.1ms |
| HIPC | ideal | 10.0 | 25.6±4.2 | 167.9 | 165.9 | 39.5ms |
| HIPC | p=0.40 | 10.0 | 25.4±4.0 | 204.7 | 163.9 | 47.2ms |
| LLMProxy | ideal | 10.0 | 25.8±4.9 | 230.8 | 41.4 | 0.2ms |
| LLMProxy | p=0.40 | 10.0 | 26.9±4.9 | 234.4 | 31.1 | 0.1ms |
| LLM（真） | ideal | 10.0 | 24.8±4.5 | 216.7 | 35.4 | 38489.9ms |
| LLM（真） | p=0.40 | 10.0 | 28.6±4.9 | 250.5 | 32.4 | 32459.1ms |

真 LLM（mimo-v2.6-pro，thinking disabled，20 trial × 2 条件）：

- ideal：701 次 API 调用、fallback 7（1.0%）、延迟 mean 1087ms / p95 2764ms、119527 token
- b40：624 次 API 调用、fallback 3（0.5%）、缓存命中 20、延迟 mean 1035ms / p95 2455ms、106980 token
- 结果文件：`experiments/cv_mrta/results/baseline20/llm_ideal/`、`llm_b40/`（含 sidecar.jsonl）

可读出的三个论点（20 实例，样本小，std 约 5，下结论需保守）：

1. **决策质量**：ideal 下 LLM（24.8）优于规则代理（25.8）约 1 步，接近 HIPC，距 CBAA 约 2 步——LLM 的分配决策不是瞎选，比纯贪心好。
2. **丢包稳健性存疑**：b40 下 LLM（28.6）退化幅度（+3.8）大于 proxy（+1.1），与 CBAA（+5.2）同向——claim 消息丢失后 LLM 拿到的是不完整的协调状态，决策优势被侵蚀。这是后续「通信退化 × LLM」研究问题的直接动机。
3. **成本**：LLM 单次决策约 1087ms，是规则基线的 4-5 个数量级；但事件触发设计把每 trial 调用压到 32-35 次，全队决策墙钟 32-38s/trial，20 实例两条件总 token 约 22.7 万——成本可控。

口径声明：本实验是符号仿真 + Bernoulli 参数丢包，不是物理仿真也不是信道实测；LLMProxy 是规则基线，与真 LLM 分开报告（工作区规则 7）。
