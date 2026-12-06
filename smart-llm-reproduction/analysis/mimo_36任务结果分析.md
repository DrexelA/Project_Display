# MiMo 全量 36 任务复现结果分析

- 规划模型: mimo-v2.6-pro(小米 MiMo Token Plan), 三阶段流水线与官方 SMART-LLM 一致
- 执行环境: AI2-THOR(f082), 与官方相同; 每任务单次运行, 未做多种子
- 口径: 与论文 TABLE I 的 GPT-4 数字仅作对照, 不构成并列比较(模型不同)
- 剔除: Turn off floor lamp、Slice apple and throw it in the trash 共 2 条(官方数据字段缺失, 指标不可信)
- 类别为推断口径: Elemental/Simple 可信; Compound/Complex 细分为近似(官方 14/8 无法从数据复现)

## 总体

有效任务 34 条: SR=0.32 TCR=0.50 GCR=0.78 Exec=0.91 RU=0.69

## 按类别(与 GPT-4 对照)

| 类别 | n | SR | TCR | GCR | Exec | RU | GPT-4 SR(参考) |
|---|---|---|---|---|---|---|---|
| Elemental | 5 | 0.60 | 0.60 | 0.75 | 1.00 | 0.75 | 1.00 |
| Simple | 7 | 0.29 | 0.57 | 0.83 | 0.97 | 0.67 | 0.62 |
| Compound? | 9 | 0.56 | 0.56 | 0.75 | 0.97 | 0.88 | 0.69 |
| Complex? | 13 | 0.08 | 0.38 | 0.77 | 0.80 | 0.55 | 0.71 |

## 失败任务明细

| 任务 | 类别 | SR | GCR | 失败类型 |
|---|---|---|---|---|
| Break a vase and Turn on TV | Simple | 0 | 0.5 | 目标未全达成(规划或物理不可行) |
| Microwave a plate containg a egg and a | Complex? | 0 | 2.0 | 指标异常(GCR>1, 官方计数缺陷) |
| Open a book in a well lit room | Complex? | 0 | 1.0 | 目标达成但 RU/TC 不达标(冗余动作) |
| Put plunger in cabinet and Turn off th | Complex? | 0 | 0.5 | 目标未全达成(规划或物理不可行) |
| Put the book in the box and Turn on th | Simple | 0 | 0.5 | 目标未全达成(规划或物理不可行) |
| Put the vase on the dining table and o | Complex? | 0 | 0.5 | 目标未全达成(规划或物理不可行) |
| Trash the book and newspaper | Compound? | 0 | 0.0 | 目标未全达成(规划或物理不可行) |
| Turn on Sink faucet and put toilet pap | Complex? | 0 | 0.0 | 目标未全达成(规划或物理不可行) |
| Wash the fork and put it in the bowl | Complex? | 0 | 1.0 | 目标达成但 RU/TC 不达标(冗余动作) |
| Break the Cellphone and Close the blin | Complex? | 0 | 0.5 | 目标未全达成(规划或物理不可行) |
| Cook the potato and put it in the Frid | Compound? | 0 | 0.5 | 目标未全达成(规划或物理不可行) |
| Place the Bar of soap in the sink firs | Simple | 0 | 1.0 | 目标达成但 RU/TC 不达标(冗余动作) |
| Put the baseballbat and tennis racket  | Simple | - | - | 真实失败: 规划无有效执行(ZeroDivision) |
| Put the watch in the box and watering  | Compound? | 0 | 0.5 | 目标未全达成(规划或物理不可行) |
| Put two vegetables in the fridge paral | Complex? | 0 | 1.0 | 目标达成但 RU/TC 不达标(冗余动作) |
| Throw the Spatula in the trash | Complex? | - | - | 真实失败: 生成代码API签名错误(ThrowObject多参) |
| Throw the cloth in trash and Fill wate | Elemental | 0 | 0.0 | 目标未全达成(规划或物理不可行) |
| Toast a slice of the breadloaf | Complex? | - | - | 真实失败: GoToObject死循环两轮超时 |
| Turn on the laptop | Elemental | - | - | 真实失败: agent_id越界/超时(官方编号映射缺陷) |
| Wash the lettuce and place lettuce on  | Complex? | 0 | 0.0 | 目标未全达成(规划或物理不可行) |
| put mug in the coffee machine and swit | Complex? | 0 | 1.0 | 目标达成但 RU/TC 不达标(冗余动作) |
| Put apple in fridge and switch off the | Simple | 0 | 1.0 | 目标达成但 RU/TC 不达标(冗余动作) |
| Put the vase on the sofa | Compound? | - | - | 真实失败: 存帧线程__file__ NameError(官方代码缺陷), 两轮复现 |

## 成功任务清单(SR=1)

- Chill the apple and wash the knife (Simple, fp21, 58s)
- Make the kitchen dark (Elemental, fp15, 21s)
- Open the Laptop and Turn it ON. (Complex?, fp201, 52s)
- Pick up the Pillow (Compound?, fp201, 33s)
- Put mug in coffee machine (Elemental, fp21, 23s)
- Put the watch and Keychain inside the drawer (Compound?, fp201, 111s)
- Slice the lettuce, trash the mug and switch off the light (Compound?, fp15, 96s)
- Slice the tomato (Simple, fp6, 453s)
- Fill water in the BathTub (Elemental, fp414, 31s)
- Place the laptop on the bed (Compound?, fp303, 294s)
- Put the Box on the sofa and the bowl in the box (Compound?, fp201, 379s)

## 剔除任务(指标不可信)

- Slice apple and throw it in the trash (fp21): SR=- GCR=- —— 官方字段缺失, 占位值导致口径无效
- Turn off floor lamp (fp209): SR=1 GCR=1 —— 官方字段缺失, 占位值导致口径无效
