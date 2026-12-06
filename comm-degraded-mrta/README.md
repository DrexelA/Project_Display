# 通信退化下的多机器人任务分配：基准复现与扩展

在官方基准 CV_MRTA_Benchmark 上完成三层工作：50 组场景 x 5 种通信条件的抽样复现、LLM 任务分配器（MiMo v2.6-pro）接入、Oracle 开环基线对照。目的回答两个问题——丢包如何伤害六种主流分布式分配算法，以及 LLM 分配器在部署时的性能与延迟代价。

## 背景

原论文 *Decentralized Multi-Robot Task Allocation Under Degraded Communication: A Benchmark of Performance, Reliability, and Computation*（arXiv:2609.13711）提出 CV 基准，在理想与退化通信下评测六种去中心化分配算法：CBAA、ACBBA、PI、HIPC、DMCHBA、DGA。

- 论文 PDF：[`paper/2609.13711_CommDegraded-MRTA.pdf`](paper/2609.13711_CommDegraded-MRTA.pdf)
- 官方代码：[`official-code/CV_MRTA_Benchmark/`](official-code/CV_MRTA_Benchmark/)（MIT License，快照自 [jlott22/CV_MRTA_Benchmark](https://github.com/jlott22/CV_MRTA_Benchmark)）
- 原作者与贡献人：**James Lott、Vahraz Honary**（引自官方仓库 CITATION.cff，软件 v1.1.0，2026-10-17 发布）

## 本仓库的补充工作

1. **抽样复现**：从官方 500x25 规模按 1/50 抽样出 50 场景，六算法加两个对照分配器，跑满 5 个通信梯度（ideal / b25 / b50 / ray65 / ge75），落盘 200 组 trial 记录，验证退化趋势与算法排序是否与原文一致。
2. **LLM 分配器接入**：在官方接口上适配 LLM 分配器（[`our-code/llm_allocators/`](our-code/llm_allocators/)），真 LLM 用 MiMo v2.6-pro 实测 20 场景 x 2 通信条件；同时提供零成本规则代理 LLMProxy 供矩阵实验用。
3. **Oracle 开环基线**：新增精确 mTSP 下界分配器（[`our-code/oracle_allocators/`](our-code/oracle_allocators/)）作为对照组——开环、不依赖任何通信，用于界定「丢包伤害」的归因路径。

## 实验设置

- 仿真器：官方 `known_visit_sim` 符号仿真（非物理引擎），通信退化为参数模拟（Bernoulli 丢包、Gilbert-Elliott 突发、灵敏度阈值），不是无线信道实测。
- 目标函数：MinMax（最大机器人行程）为主视图，Smax = `max_robot_steps`。
- 矩阵规模：8 分配器 x 5 通信条件；六算法与 LLMProxy 每格 50 trial，Oracle 对照每格 20 trial；基线 20 场景含 LLM/Oracle 对照。
- 聚合口径：均值 ± 样本标准差（ddof=1），崩溃 trial 记 0。

## 主要结果

### 1. 丢包经协调信息一条路径伤性能，开环免疫

![通信退化曲线](figures/fig1_decay_curves.png)

Oracle 在五种通信条件下逐位相同（Smax = 20.50 +/- 2.46，n=20 有效 trial），证明丢包的全部伤害都经「协调信息丢失」传导；把协调从回路里摘掉，通信好坏无关。

### 2. 协商密集型算法最怕丢包

![退化率热力图](figures/fig2_degradation_heatmap.png)

相对 Ideal，B-50 退化幅度：PI +28.8%、ACBBA +28.1%、CBAA +20.4%、DMCHBA +14.5%、DGA +12.6%，承诺型 HIPC 几乎无感（-1.4%）。重复协商暴露面越大，退化越狠（下图为机制证据：PI 重复目标访问从 0.3 涨到 6.0）。

![伤害机制](figures/fig3_damage_mechanism.png)

### 3. LLM 分配器：性能够用，延迟是部署瓶颈

![LLM 部署对比](figures/fig4_llm_deployment.png)

真 MiMo 分配器 20 场景实测：Ideal Smax 24.75，B-40 丢包下 28.60（+3.85 步，抗退化优于 CBAA 的 +5.20），但单场景全队分配耗时 38.5 s（20 trial 均值），而规则分配器在 0.1 ms（LLMProxy/Oracle）到 8.1 s（DGA）之间——比毫秒级的 CBAA/HIPC 高 3-4 个数量级，比最慢的 DGA 仍高约 5 倍。LLM 的算力开销集中在分配时刻，通信退化下行为稳定，工程瓶颈在响应时间而非成功率。

## 口径与局限

- matrix50 是原文 500x25 规模的 1/50 抽样，结论用于趋势与排序验证，不是原文数值复现。
- 矩阵里的 LLMProxy 是规则代理（验证接口用），真 LLM 只有 baseline20 的 20x2 实测，两者不可混表。
- 全部为符号仿真 + 通信参数模拟，不是物理实测或信道实验。
- LLM 分配器单次运行、单模型（MiMo v2.6-pro），token 与延迟记录见 `data/baseline20/*/sidecar.jsonl`。

## 目录结构

```
paper/          原论文 PDF
official-code/  官方基准快照（模拟器、六算法、场景生成、LICENSE、CITATION.cff）
our-code/       本仓库新增：LLM 分配器、Oracle 基线、矩阵跑批与聚合、绘图脚本
data/           实验记录（baseline10 / baseline20 / matrix50，CSV + JSON）
figures/        结果图（4 张，可由 data 重画）
```

## 复现

```bash
cd official-code/CV_MRTA_Benchmark
python3 -m known_visit_sim.generate_scenarios --num-trials 10 --output scen10.csv
python3 -m known_visit_sim.run_trials --scenario-file scen10.csv --algorithm CBAA --comm-model ideal --out-dir out_cbaa
```

矩阵聚合与对账：`our-code/summarize_matrix50.py`（产出 summary.csv，与本 README 数字逐格一致）。绘图：`our-code/plot_comm_degraded.py`（直接读 `data/` 重画全部 4 张图）。

## 引用

```bibtex
@article{lott2026cvmrta,
  title   = {Decentralized Multi-Robot Task Allocation Under Degraded Communication:
             A Benchmark of Performance, Reliability, and Computation},
  author  = {Lott, James and Honary, Vahraz},
  year    = {2026},
  arXiv   = {2609.13711}
}
```
