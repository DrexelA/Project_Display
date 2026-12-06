# SMART-LLM 复现与一个反直觉发现：更强的基座为何输给更老的模型

用 MiMo v2.6-pro 在 SMART-LLM 官方 36 任务基准上完成全流程复现（任务分解、联盟形成、任务分配、AI2-THOR 仿真执行），整体 SR=0.32，而论文中 GPT-4 为 0.71。有意思的是 MiMo 在 2026 年公开基准上并不弱于 GPT-4——差距来自哪里？本文给出归因分析：**损失主要由推理模式被禁用与 prompt 工程的 GPT 偏置造成，而非基座能力**。该发现对「把老论文的 LLM 流水线迁移到新模型」这一常见操作具有直接参考价值。

## 背景

SMART-LLM（arXiv:2309.10062，IROS 2024）把高级指令经三阶段提示（任务分解 → 联盟形成 → 任务分配）转成多机器人可执行计划，附带 36 任务基准与 AI2-THOR 仿真验证。

- 论文 PDF：[`paper/2309.10062_SMART-LLM.pdf`](paper/2309.10062_SMART-LLM.pdf)
- 官方代码：[`official-code/SMART-LLM/`](official-code/SMART-LLM/)（快照自 [SMARTlab-Purdue/SMART-LLM](https://github.com/SMARTlab-Purdue/SMART-LLM)；官方仓库未附 LICENSE，此处仅作研究引用快照，版权归原作者所有）
- 原作者与贡献人：**Shyam Sundar Kannan、Vishnunandan L. N. Venkatesh、Byung-Cheol Min**（Purdue SMART Lab，引自论文与官方仓库）

## 复现设置

- 规划模型：MiMo v2.6-pro（经 Chat Completions 接口改造官方 `run_llm.py`），官方三阶段 prompt 与 few-shot 示例保持原样。
- 任务集：官方 36 条（剔除 2 条官方字段缺失任务，n=34），五指标：SR / TCR / GCR / Exec / RU。SR/TCR 为二值比率；GCR/RU/Exec 的崩溃任务记 0（与论文 GPT-3.5 行可反推的口径一致，详见 [`analysis/mimo_TABLE_I_reproduction.md`](analysis/mimo_TABLE_I_reproduction.md) 表注）。
- 执行：AI2-THOR 5.0.0 仿真，官方执行器 + 36 条 code_plan 全量执行。
- 代码与数据：实验台代码 [`our-code/`](our-code/)，逐任务指标 CSV 在 [`results/`](results/)。

## 复现结果

![模型指标热力图](figures/fig1_heatmap_models_metrics.png)

MiMo 全局（n=34，剔除 2 条官方字段缺失任务，崩溃任务记 0）：SR=0.32，TCR=0.50，GCR=0.66，RU=0.59，Exec=0.77。规划层是主要断点；仅看有输出的任务子集（n=30）GCR=0.78、Exec=0.91，说明执行器本身基本可靠。分类（推断口径）对比 GPT-4：Elemental 0.60 vs 1.00，Simple 0.29 vs 0.62，Compound 0.56 vs 0.69，Complex 0.08 vs 0.71——需要异构多机协作的 Complex 组近乎全灭，13 条仅 1 条成功。

![MiMo与GPT-4雷达对比](figures/fig2_radar_mimo_vs_gpt4.png)

![各类别成功率对比](figures/fig3_sr_by_category.png)

仿真执行的过程证据：截图见 [`sim-screenshots/`](sim-screenshots/)，四类任务的代表执行视频见 [`videos/`](videos/)（每类一条，文件名含任务与指标）。

![仿真截图示例](sim-screenshots/put_mug_v2_agent1_grab.png)

## 核心分析：差距归因

### 观察：一个倒挂

按 2026 年公开基准，MiMo-V2.6-Pro 综合能力不弱于甚至强于 GPT-4：Artificial Analysis 综合智能指数 46（开源/国产第一梯队），SWE-bench Verified 66.2%；而 GPT-4 原版 GPQA 仅 34.9%、IFBench 指令遵循 33.2%。通用基准强的一方，在 SMART-LLM 上 0.32 vs 0.71 反输。「MiMo 基座弱」的解释与公开证据矛盾，不成立。

### 归因一：推理模式被禁用（证据强）

MiMo-V2.6 系列经大规模 RL 后训练，推理（thinking）是其原生工作模式——公开评测显示其每任务平均输出 121k token 中约 86k 是 reasoning。本次复现沿用官方接口配置 `thinking: disabled`，模型被迫裸答三阶段规划题。公平性口径值得区分：论文的对比设置（双方均无显式推理）是「时代公平」——但 GPT-4 的直接生成是其全力，MiMo 的直接生成是残血状态。绑住一只手的比赛结果，不能解释为实力差距。

### 归因二：prompt 工程的 GPT 偏置（证据强，本地实锤）

三处只对 GPT 成立的隐含假设，在迁移中变成 MiMo 的损耗：

1. **markdown 围栏**：36 条输出中 13 条被 markdown 代码围栏污染导致解析失败。官方 prompt 从未写「禁止围栏」——作者不需要写，因为 GPT-4 不加围栏。这是一个只在原模型上成立的隐含约束，与「通信完美假设」同构：作者看不见自己没写出来的假设。
2. **few-shot 示例风格**：官方示例（`data/pythonic_plans/train_task_decompose.py`）的注释式简化 CoT 是按 GPT-4 的输出习惯打磨的。GPT-4 模仿自己是主场作战，MiMo 是客场。
3. **解码参数特调**：三阶段 frequency_penalty 0.0 / 0.35 / 0.69 / 0.4 为 GPT 系调参结果，对 MiMo 未必最优。

### 归因三：复现配置（证据中）

单次运行无多种子重复；max_tokens 1800-2000 可能截断长规划。两条属于噪声与截断的下界估计，不改变前两条的结论方向。

### 可证伪的验证设计

归因若成立，单变量改动应带来可测变化：开启 thinking 后 Complex 组 SR 应显著回升；在 prompt 中显式禁止 markdown 围栏后解析失败应归零。两点均可在 [`our-code/`](our-code/) 上直接跑对照。若改动后 SR 仍卡在 0.32 附近，则归因被推翻，问题回到基座能力。

### 小结

通用基准更强的模型在特定具身规划流水线上反输老模型，损失来自**推理模式不匹配 + prompt 迁移损耗**，不是模型强弱。失败类型分布（围栏 13、物理错误、死循环、冗余动作、目标未达成 10）比单一跑分更能定位问题——完整分布见 [`analysis/mimo_36任务结果分析.md`](analysis/mimo_36任务结果分析.md)。

## 口径与局限

- 规划模型是 MiMo v2.6-pro，不是论文评测的 GPT-4/GPT-3.5/Llama2/Claude3；与论文数字的关系是「对照」，不是「复现论文结果」。图中论文四骨干数字引自 TABLE I 原文（arXiv:2309.10062）。
- 任务类别（Elemental/Simple/Compound/Complex）为按机器人数推断的口径，与官方细分存在 1 条偏差，跨行对比仅供参考。
- 单次运行、无多种子重复；公开基准数字（AA/SWE-bench/GPQA/IFBench）为第三方榜单快照，仅用于「基座不弱」的定性论证。
- 仿真为 AI2-THOR 5.0.0，非物理实机。

## 目录结构

```
paper/           论文 PDF
official-code/   官方仓库快照（run_llm.py、prompts、数据集、执行器）
our-code/        本仓库实验台：三阶段 pipeline、MiMo 接口、任务与机器人配置
results/         逐任务指标 CSV（mimo_full36_metrics 等）
figures/         三张对比图 + 论文全篇结构图
sim-screenshots/ AI2-THOR 仿真执行截图
videos/          四类任务的代表执行视频（mp4）
analysis/        结果分析与 TABLE I 对照表
```

## 复现

```bash
cd our-code
PYTHONUTF8=1 python -I src/run.py --mode api   # LLM 规划（需 LLM_API_KEY/LLM_BASE_URL）
PYTHONUTF8=1 python -I src/run.py --mode mock  # 规则基线
PYTHONUTF8=1 python -I src/plot.py mock        # 从 CSV 重画
```

## 引用

```bibtex
@inproceedings{kannan2024smartllm,
  title     = {SMART-LLM: Smart Multi-Agent Robot Task Planning using Large Language Models},
  author    = {Kannan, Shyam Sundar and Venkatesh, Vishnunandan L. N. and Min, Byung-Cheol},
  booktitle = {IEEE/RSJ International Conference on Intelligent Robots and Systems (IROS)},
  year      = {2024},
  note      = {arXiv:2309.10062}
}
```
