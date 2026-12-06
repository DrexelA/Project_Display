# -*- coding: utf-8 -*-
"""通信退化下多机器人协作（CV-MRTA）科学画图。

数据来源（单一来源 = experiments/cv_mrta/results/ 原始 CSV，本脚本聚合并与
summary.csv 逐格对账；崩溃/失败 trial 不存在，全部 completed）：
1. matrix50：8 分配器 x 5 通信条件 x 50 trial（1/50 抽样，趋势验证非数值复现）
   Source: experiments/cv_mrta/results/matrix50/*/system_performance.csv
   对账基准：experiments/cv_mrta/results/matrix50/summary.csv（summarize_matrix50.py 产物）
2. baseline20：7 分配器 x 2 条件 x 20 trial，含真 LLM（MiMo v2.6-pro）
   Source: experiments/cv_mrta/results/baseline20/*/system_performance.csv
   真 LLM 与 LLMProxy 分开报告（规则 7），不得混为一谈。

指标口径：MinMax 目标（objective=minmax，最小化最大完成时间），
Smax = max_robot_steps（越小越好）；std 为样本标准差（ddof=1，与 summary.csv 一致）。

仿真口径（铁律 6）：符号仿真 known_visit_sim；通信退化是参数模拟
（Bernoulli 丢包 / Gilbert-Elliott 突发 / 灵敏度阈值），不是无线信道实测。

运行：
    cd scripts
    PYTHONUTF8=1 python -I plot_comm_degraded.py

输出：outputs/cv_mrta/figures/ 四张 PNG（300 dpi）
"""

import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

# ---- 路径硬编码（中文路径不走命令行参数） ----
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR_M50 = os.path.join(ROOT, "experiments", "cv_mrta", "results", "matrix50")
DIR_B20 = os.path.join(ROOT, "experiments", "cv_mrta", "results", "baseline20")
OUT_DIR = os.path.join(ROOT, "outputs", "cv_mrta", "figures")

# ---- 样式（注意顺序：set_style 会重置字体 rcParams，字体必须在它之后设） ----
sns.set_style("whitegrid")
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "sans-serif"]
plt.rcParams["axes.unicode_minus"] = False
PALETTE = sns.color_palette("tab10", 10)

# 条件按实测平均严重度升序（ideal < ray65 < ge75 ≈ b25 < b50）
CONDS = ["ideal", "ray65", "ge75", "b25", "b50"]
COND_LABEL = {
    "ideal": "Ideal\n无损",
    "ray65": "R-65\n灵敏度阈值",
    "ge75": "GE-75\n突发丢包",
    "b25": "B-25\n丢包 25%",
    "b50": "B-50\n丢包 50%",
}
ALGOS = ["oracle", "dga", "dmchba", "cbaa", "acbba", "llmproxy", "hipc", "pi"]
ALG_LABEL = {
    "oracle": "Oracle（开环下界）",
    "dga": "DGA",
    "dmchba": "DMCHBA",
    "cbaa": "CBAA",
    "acbba": "ACBBA",
    "llmproxy": "LLMProxy",
    "hipc": "HIPC",
    "pi": "PI",
}
ALG_COLOR = {
    "oracle": "#222222",
    "dga": PALETTE[0],
    "dmchba": PALETTE[1],
    "cbaa": PALETTE[2],
    "acbba": PALETTE[3],
    "llmproxy": PALETTE[4],
    "hipc": PALETTE[5],
    "pi": PALETTE[7],
}

FOOT = ("符号仿真 known_visit_sim（非物理实测），通信退化为参数模拟；"
        "MinMax 目标，Smax=max_robot_steps 越小越好，误差带/棒 = ±1 样本标准差。\n"
        "matrix50 为原文 500x25 的 1/50 抽样（n=50/点），结论仅用于趋势验证。")


def load_matrix(dirpath):
    """从原始 system_performance.csv 聚合 (alg, cond) -> 指标。"""
    rows = []
    for d in sorted(os.listdir(dirpath)):
        p = os.path.join(dirpath, d, "system_performance.csv")
        if not os.path.isfile(p):
            continue
        alg, cond = d.rsplit("_", 1)
        df = pd.read_csv(p)
        s = df["max_robot_steps"]
        rows.append({
            "alg": alg, "cond": cond, "n": len(df),
            "smax_mean": s.mean(), "smax_std": s.std(ddof=1),
            "msg_mean": df["messages_sent_total"].mean(),
            "dup_mean": df["duplicate_target_visits"].mean(),
            "alloc_ms": df["allocator_time_ms_team_total"].mean(),
        })
    return pd.DataFrame(rows)


# ---- 聚合并与 summary.csv 对账（规则 02：图能从 CSV 重画） ----
m50 = load_matrix(DIR_M50)
summ = pd.read_csv(os.path.join(DIR_M50, "summary.csv"))
chk = m50.merge(summ, left_on=["alg", "cond"], right_on=["algorithm", "condition"],
                suffixes=("_c", "_s"))
assert len(chk) == 40, "matrix50 对账组数不符: %d" % len(chk)
d_mean = (chk["smax_mean_c"] - chk["smax_mean_s"]).abs().max()
d_std = (chk["smax_std_c"] - chk["smax_std_s"]).abs().max()
assert d_mean < 0.01 and d_std < 0.01, "与 summary.csv 不一致: mean=%f std=%f" % (d_mean, d_std)
print("[对账 PASS] matrix50 40 组 max|dMean|=%.4f max|dStd|=%.4f" % (d_mean, d_std))

b20 = load_matrix(DIR_B20)
print("[baseline20] %d 组聚合完成（含真 LLM）" % len(b20))

os.makedirs(OUT_DIR, exist_ok=True)


# ==================== 图 1：通信退化曲线（主图） ====================
fig, ax = plt.subplots(figsize=(10, 6.2))
x = np.arange(len(CONDS))
for alg in ALGOS:
    sub = m50[m50.alg == alg].set_index("cond").loc[CONDS]
    y, sd = sub["smax_mean"].values, sub["smax_std"].values
    if alg == "oracle":
        ax.plot(x, y, color=ALG_COLOR[alg], lw=2.6, ls="--", marker="s", ms=7,
                label=ALG_LABEL[alg], zorder=5)
    else:
        ax.plot(x, y, color=ALG_COLOR[alg], lw=1.8, marker="o", ms=5,
                label=ALG_LABEL[alg])
        ax.fill_between(x, y - sd, y + sd, color=ALG_COLOR[alg], alpha=0.12, lw=0)

ax.annotate("Oracle 全条件恒定 20.50：开环免疫\n（丢包伤害全部经协调信息丢失传导）",
            xy=(0, 20.5), xytext=(0.55, 18.2), fontsize=9.5, color="#222222",
            arrowprops=dict(arrowstyle="->", color="#222222", lw=1.2))
ax.set_xticks(x)
ax.set_xticklabels([COND_LABEL[c] for c in CONDS], fontsize=10)
ax.set_ylabel("Smax（最大机器人步数）", fontsize=12)
ax.set_xlabel("通信条件（严重度递增）", fontsize=12)
ax.set_title("通信退化下 8 种分配器的 MinMax 性能退化曲线（n=50/点）", fontsize=14, pad=12)
ax.legend(fontsize=9.5, ncol=2, loc="upper left")
ax.set_ylim(16, 40)
fig.text(0.5, 0.008, FOOT, ha="center", va="bottom", fontsize=8, color="#666666")
fig.tight_layout(rect=(0, 0.085, 1, 1))
fig.savefig(os.path.join(OUT_DIR, "fig1_decay_curves.png"), dpi=300)
plt.close(fig)

# ==================== 图 2：退化率热力图 ====================
mat = np.zeros((len(ALGOS), len(CONDS)))
for i, alg in enumerate(ALGOS):
    sub = m50[m50.alg == alg].set_index("cond")
    base = sub.loc["ideal", "smax_mean"]
    for j, c in enumerate(CONDS):
        mat[i, j] = (sub.loc[c, "smax_mean"] - base) / base * 100.0

fig, ax = plt.subplots(figsize=(8.6, 5.6))
vmax = 30.0
sns.heatmap(mat, ax=ax, annot=True, fmt=".1f", cmap="RdBu_r", center=0.0,
            vmin=-vmax, vmax=vmax, linewidths=0.6, linecolor="#cccccc",
            xticklabels=[COND_LABEL[c].replace("\n", " ") for c in CONDS],
            yticklabels=[ALG_LABEL[a] for a in ALGOS],
            annot_kws={"fontsize": 10}, cbar_kws={"label": "Smax 相对 Ideal 退化（%）"})
ax.set_title("退化率热力图：协商密集型算法怕丢包，承诺型/开环无感", fontsize=13, pad=12)
ax.set_xlabel("通信条件", fontsize=11)
ax.tick_params(axis="both", labelsize=10)
fig.text(0.5, 0.008, FOOT, ha="center", va="bottom", fontsize=8, color="#666666")
fig.tight_layout(rect=(0, 0.085, 1, 1))
fig.savefig(os.path.join(OUT_DIR, "fig2_degradation_heatmap.png"), dpi=300)
plt.close(fig)

# ==================== 图 3：伤害机制（重复访问 + 消息开销） ====================
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2))
for alg in ALGOS:
    sub = m50[m50.alg == alg].set_index("cond").loc[CONDS]
    sty = dict(color=ALG_COLOR[alg], lw=2.2, ls="--", marker="s", ms=6) \
        if alg == "oracle" else dict(color=ALG_COLOR[alg], lw=1.7, marker="o", ms=5)
    ax1.plot(x, sub["dup_mean"].values, label=ALG_LABEL[alg], **sty)
    ax2.plot(x, sub["msg_mean"].values, label=ALG_LABEL[alg], **sty)

ax1.set_title("重复目标访问数（协调丢失的直接伤害）", fontsize=12, pad=10)
ax1.set_ylabel("duplicate_target_visits（均值）", fontsize=11)
ax2.set_title("消息发布总量（重协调推高通信开销）", fontsize=12, pad=10)
ax2.set_ylabel("messages_sent_total（均值）", fontsize=11)
for a in (ax1, ax2):
    a.set_xticks(x)
    a.set_xticklabels([COND_LABEL[c] for c in CONDS], fontsize=9.5)
    a.set_xlabel("通信条件", fontsize=11)
ax2.legend(fontsize=8.5, ncol=2)
fig.suptitle("退化伤害机制：丢包 → 协调失效 → 重复访问与消息膨胀", fontsize=14, y=0.98)
fig.text(0.5, 0.008, FOOT, ha="center", va="bottom", fontsize=8, color="#666666")
fig.tight_layout(rect=(0, 0.085, 1, 0.94))
fig.savefig(os.path.join(OUT_DIR, "fig3_damage_mechanism.png"), dpi=300)
plt.close(fig)

# ==================== 图 4：真 LLM 部署对比（baseline20） ====================
B_ALGOS = ["oracle", "dga", "dmchba", "llm", "llmproxy", "cbaa", "hipc"]
B_LABEL = dict(ALG_LABEL)
B_LABEL["llm"] = "MiMo-LLM\n（真 LLM）"
B_COLOR = dict(ALG_COLOR)
B_COLOR["llm"] = "#d62728"

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.6),
                               gridspec_kw={"width_ratios": [1.35, 1]})

# 左：Smax ideal vs B-40 双柱
bw = 0.36
xi = np.arange(len(B_ALGOS))
for k, cond in enumerate(["ideal", "b40"]):
    ys, es = [], []
    for alg in B_ALGOS:
        sub = b20[(b20.alg == alg) & (b20.cond == cond)]
        ys.append(sub["smax_mean"].values[0])
        es.append(sub["smax_std"].values[0])
    lbl = "Ideal 无损" if cond == "ideal" else "B-40 丢包 40%"
    bars = ax1.bar(xi + (k - 0.5) * bw, ys, bw * 0.92, yerr=es, capsize=3,
                   label=lbl, color=["#4c92db", "#e8833a"][k],
                   edgecolor="white", lw=0.5, error_kw={"lw": 1})
    for b, v in zip(bars, ys):
        ax1.text(b.get_x() + b.get_width() / 2, v + 0.9, "%.1f" % v,
                 ha="center", fontsize=8.5)

oracle_val = b20[(b20.alg == "oracle") & (b20.cond == "ideal")]["smax_mean"].values[0]
ax1.axhline(oracle_val, color="#222222", ls="--", lw=1.4)
ax1.text(len(B_ALGOS) - 0.45, oracle_val + 0.35, "Oracle 开环下界 %.1f" % oracle_val,
         fontsize=9, color="#222222", ha="right")
ax1.set_xticks(xi)
ax1.set_xticklabels([B_LABEL[a] for a in B_ALGOS], fontsize=9, rotation=15)
ax1.set_ylabel("Smax（最大机器人步数，越小越好）", fontsize=11)
ax1.set_title("MinMax 性能：真 MiMo 分配器与基线（n=20/柱）", fontsize=12, pad=10)
ax1.legend(fontsize=9.5)
ax1.set_ylim(0, 36)

# 右：分配器耗时（对数轴，部署开销）
alloc = [b20[(b20.alg == a) & (b20.cond == "ideal")]["alloc_ms"].values[0] for a in B_ALGOS]
bars = ax2.bar(xi, alloc, 0.6, color=[B_COLOR[a] for a in B_ALGOS],
               edgecolor="white", lw=0.5)
ax2.set_yscale("log")
ax2.set_ylim(0.05, 200000)
for b, v in zip(bars, alloc):
    txt = "%.0f ms" % v if v >= 10 else "%.1f ms" % v
    ax2.text(b.get_x() + b.get_width() / 2, v * 1.35, txt,
             ha="center", fontsize=8.5)
ax2.set_xticks(xi)
ax2.set_xticklabels([B_LABEL[a] for a in B_ALGOS], fontsize=9, rotation=15)
ax2.set_ylabel("分配器总耗时（ms/队，对数轴）", fontsize=11)
ax2.set_title("部署开销：真 LLM 推理延迟高出规则法 3 个数量级", fontsize=12, pad=10)

fig.suptitle("baseline20 部署对比：真 MiMo 分配器（与 LLMProxy 分开报告）", fontsize=14, y=0.98)
fig.text(0.5, 0.012,
         "baseline20：7 分配器 x 2 条件 x 20 trial；Smax 误差棒 = ±1 样本标准差。"
         "真 LLM = MiMo v2.6-pro（thinking 关闭）；LLMProxy 为规则代理（非 LLM）。"
         "符号仿真 known_visit_sim，通信退化为参数模拟。",
         ha="center", fontsize=8, color="#666666")
fig.tight_layout(rect=(0, 0.06, 1, 0.94))
fig.savefig(os.path.join(OUT_DIR, "fig4_llm_deployment.png"), dpi=300)
plt.close(fig)

print("[完成] 4 张图 -> %s" % OUT_DIR)
