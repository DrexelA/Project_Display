# MiMo v2.6-pro 复现 SMART-LLM：TABLE I 格式结果

生成日期：2026-12-05
数据来源：`experiments/results/mimo_full36_metrics.csv`（36 行定稿）+ `experiments/results/task_categories_inferred.csv`
规划模型：mimo-v2.6-pro（小米 MiMo Token Plan，`token-plan-cn` 端点）
执行环境：AI2-THOR f082（与官方一致）
可比性：与论文 GPT-4 数字仅作对照，不构成并列比较（模型不同、类别口径不同）

## 主表

| Methods | Elemental SR | TCR | GCR | RU | Exe | Simple SR | TCR | GCR | RU | Exe | Compound SR | TCR | GCR | RU | Exe | Complex SR | TCR | GCR | RU | Exe |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| MiMo v2.6-pro（本次复现） | 0.60 | 0.60 | 0.60 | 0.60 | 0.80 | 0.29 | 0.57 | 0.71 | 0.57 | 0.83 | **0.56** | 0.56 | 0.67 | 0.78 | 0.86 | **0.08** | 0.38 | 0.65 | 0.46 | 0.67 |
| SMART-LLM（GPT-4，论文 Tab.I 原文） | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.62 | 1.00 | 1.00 | 0.62 | 1.00 | 0.69 | 0.76 | 0.85 | 0.92 | 1.00 | 0.71 | 0.85 | 0.92 | 1.00 | 0.97 |
| 有效任务数 | n=5 | | | | | n=7 | | | | | n=9 | | | | | n=13 | | | | |
| 论文任务数 | n=6 | | | | | n=8 | | | | | n=14 | | | | | n=8 | | | | |

## 总体（论文无此列，单列）

| Methods | n | SR | TCR | GCR | RU | Exe |
|---|---|---|---|---|---|---|
| MiMo v2.6-pro（本次复现） | 34 | 0.32 | 0.50 | 0.66 | 0.59 | 0.77 |

## 表注（引用时必须同时给出）

1. **不是并列比较**。论文 Tab.I 的行是 GPT-4 / GPT-3.5 / Llama2-70B / Claude3-Opus；本表只有 MiMo 一个模型。对外只能说「换用国产模型复现同一流水线并与论文对照」，不能说「复现了论文的 GPT-4 结果」。
2. **类别口径不同，Complex 尤其不可比**。论文分类为 6/8/14/8，仓库 36 条任务无类别字段，本表按「机器人数 + 是否异构」推断为 5/7/9/13。推断把论文可能归入 Compound 的异构任务划进了 Complex，因此 Complex 的 0.08 与论文 0.71 之间夹着口径差异，不能当纯粹的模型差距。
3. **剔除 2 条**：`Turn off floor lamp`、`Slice apple and throw it in the trash`，官方数据字段缺失（无 object_states / trans），补占位值会让 GCR 假判为 1，指标不可信，故不入统计。
4. **GCR / RU / Exe 口径**：崩溃任务（无指标输出）记 0。这与论文 GPT-3.5 Elemental 行可反推的口径一致（SR=GCR=0.83=5/6，说明失败任务 GCR 记 0）。若改按「仅统计有输出任务」求均值，GCR/RU/Exe 会略高（总体 GCR 0.66→0.78），但 SR/TCR 不变。
5. **SR / TCR 是二值比率**，分母为该类有效任务数，不是概率估计。
6. **单次运行，无多种子**。同一任务重复跑会得到不同结果，本表不含方差。
7. **这是符号/仿真实验**，不是物理实测；AI2-THOR 是 Unity 仿真器，通信条件为理想链路（无丢包、无时延）。

## 四个可直接讲的观察

1. **RU 是最大短板，比 SR 更说明问题**。Complex 组 RU=0.46，论文 GPT-4 是 1.00。含义：MiMo 能规划出「做对的事」，但做得很啰嗦——多余动作是论文基线的两倍以上。对应失败类型统计里「目标达成但 RU 不达标」5 条。
2. **Simple 组出现「做了大半但没收尾」**。TCR=0.57 但 GCR=0.71：平均完成了七成目标条件，只有不到六成任务全部做完。这是部分完成型失败，不是完全跑飞。
3. **Elemental 组也没拿满分，但有一条不怪模型**。5 条里 2 条失败，其中 `Turn on the laptop` 是官方代码 agent_id 映射缺陷导致越界超时，属于复现环境问题；`Throw the cloth in trash and Fill water in the BathTub` 是模型规划失败。剔除环境问题后 Elemental 实为 3/4。
4. **Complex 组 13 条只成功 1 条**。唯一成功的是 `Open the Laptop and Turn it ON.`，其规划恰好是「不真正依赖多机协作」的两步任务。凡是真需要异构协作的（如 `Put two vegetables in the fridge parallely`、`Toast a slice of the breadloaf`），全部失败。这与论文的核心卖点（异构联盟形成）正面对撞。

## 复现命令

```bash
cd experiments
PYTHONUTF8=1 python3 -I src/../../scripts/analyze_mimo_results.py
```
