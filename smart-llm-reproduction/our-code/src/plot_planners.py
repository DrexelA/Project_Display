# -*- coding: utf-8 -*-
"""三 planner 通信衰减对比图：full / rule / random 在同一张图上。

输入：results/matrix_mock_{full,random,rule}.csv
输出：results/figures/planner_compare_delay.png（0 丢包，SR vs 时延）
      results/figures/planner_compare_pdrop.png（0 时延，SR vs 丢包）
"""
from __future__ import annotations

import csv
import os
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RESULTS = os.path.join(ROOT, "results")
FIGS = os.path.join(RESULTS, "figures")

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

PLANNERS = [("full", "三阶段（本文方法）"), ("rule", "规则分配基线"), ("random", "随机分配基线")]
MARKERS = {"full": "o", "rule": "s", "random": "^"}


def load_sr(path):
    bucket = defaultdict(list)
    with open(path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            bucket[(float(r["pdrop"]), float(r["delay"]))].append(float(r["sr"]))
    return {k: sum(v) / len(v) for k, v in bucket.items()}


def main():
    data = {}
    for pl, _ in PLANNERS:
        path = os.path.join(RESULTS, "matrix_mock_%s.csv" % pl)
        if not os.path.exists(path):
            print("missing", path)
            return
        data[pl] = load_sr(path)

    delays = sorted({k[1] for k in data["full"]})
    pdrops = sorted({k[0] for k in data["full"]})
    os.makedirs(FIGS, exist_ok=True)

    # 图 1：0 丢包下 SR vs 时延
    plt.figure(figsize=(7.2, 4.6))
    for pl, label in PLANNERS:
        ys = [data[pl][(0.0, d)] for d in delays]
        plt.plot([d * 1000 for d in delays], ys, marker=MARKERS[pl], label=label)
    plt.xlabel("反馈时延（ms）")
    plt.ylabel("任务成功率 SR")
    plt.title("三规划器时延衰减对比（丢包 0%，mock）")
    plt.ylim(0, 1.05)
    plt.grid(alpha=0.3)
    plt.legend(fontsize=9)
    plt.tight_layout()
    f1 = os.path.join(FIGS, "planner_compare_delay.png")
    plt.savefig(f1, dpi=160)
    plt.close()

    # 图 2：0 时延下 SR vs 丢包
    plt.figure(figsize=(7.2, 4.6))
    for pl, label in PLANNERS:
        ys = [data[pl][(p, 0.0)] for p in pdrops]
        plt.plot([p * 100 for p in pdrops], ys, marker=MARKERS[pl], label=label)
    plt.xlabel("分配消息丢包率（%）")
    plt.ylabel("任务成功率 SR")
    plt.title("三规划器丢包衰减对比（时延 0，mock）")
    plt.ylim(0, 1.05)
    plt.grid(alpha=0.3)
    plt.legend(fontsize=9)
    plt.tight_layout()
    f2 = os.path.join(FIGS, "planner_compare_pdrop.png")
    plt.savefig(f2, dpi=160)
    plt.close()

    print("saved", f1)
    print("saved", f2)


if __name__ == "__main__":
    main()
