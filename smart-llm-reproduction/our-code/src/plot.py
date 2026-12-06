# -*- coding: utf-8 -*-
"""从 matrix_*.csv 画衰减曲线与热力图。"""
from __future__ import annotations

import csv
import os
import sys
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


def load(path):
    rows = []
    with open(path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            rows.append({
                "pdrop": float(r["pdrop"]),
                "delay": float(r["delay"]),
                "sr": float(r["sr"]),
                "ru": float(r["ru"]),
                "exe": float(r["exe"]),
                "replans": float(r["avg_replans"]),
            })
    return rows


def aggregate(rows):
    bucket = defaultdict(list)
    for r in rows:
        bucket[(r["pdrop"], r["delay"])].append(r)
    agg = {}
    for k, vs in bucket.items():
        agg[k] = {
            "sr": sum(v["sr"] for v in vs) / len(vs),
            "ru": sum(v["ru"] for v in vs) / len(vs),
            "exe": sum(v["exe"] for v in vs) / len(vs),
            "replans": sum(v["replans"] for v in vs) / len(vs),
        }
    return agg


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "mock"
    planner = sys.argv[2] if len(sys.argv) > 2 else "full"
    tag = "%s_%s" % (mode, planner)
    path = os.path.join(RESULTS, "matrix_%s.csv" % tag)
    if not os.path.exists(path):
        # 兼容旧命名 matrix_mock.csv
        alt = os.path.join(RESULTS, "matrix_%s.csv" % mode)
        if os.path.exists(alt):
            path, tag = alt, mode
        else:
            print("missing", path)
            sys.exit(1)
    rows = load(path)
    agg = aggregate(rows)
    pdrops = sorted({k[0] for k in agg})
    delays = sorted({k[1] for k in agg})
    os.makedirs(FIGS, exist_ok=True)

    # 图 1：成功率 vs 丢包率，每条线一个时延
    plt.figure(figsize=(7.2, 4.6))
    for d in delays:
        ys = [agg[(p, d)]["sr"] for p in pdrops]
        plt.plot([p * 100 for p in pdrops], ys, marker="o", label="时延 %.1fs" % d)
    plt.xlabel("分配消息丢包率（%）")
    plt.ylabel("任务成功率 SR")
    plt.title("通信退化下的任务成功率（%s）" % tag)
    plt.ylim(0, 1.05)
    plt.grid(alpha=0.3)
    plt.legend(fontsize=8)
    plt.tight_layout()
    f1 = os.path.join(FIGS, "decay_vs_pdrop_%s.png" % tag)
    plt.savefig(f1, dpi=160)
    plt.close()

    # 图 2：成功率 vs 时延，每条线一个丢包率
    plt.figure(figsize=(7.2, 4.6))
    for p in pdrops:
        ys = [agg[(p, d)]["sr"] for d in delays]
        plt.plot([d * 1000 for d in delays], ys, marker="s", label="丢包 %d%%" % int(p * 100))
    plt.xlabel("反馈时延（ms）")
    plt.ylabel("任务成功率 SR")
    plt.title("反馈时延对任务成功率的影响（%s）" % tag)
    plt.ylim(0, 1.05)
    plt.grid(alpha=0.3)
    plt.legend(fontsize=8)
    plt.tight_layout()
    f2 = os.path.join(FIGS, "decay_vs_delay_%s.png" % tag)
    plt.savefig(f2, dpi=160)
    plt.close()

    # 图 3：热力图
    fig, ax = plt.subplots(figsize=(6.4, 4.8))
    grid = [[agg[(p, d)]["sr"] for d in delays] for p in pdrops]
    im = ax.imshow(grid, cmap="RdYlGn", vmin=0, vmax=1, aspect="auto")
    ax.set_xticks(range(len(delays)))
    ax.set_xticklabels(["%d" % (d * 1000) for d in delays])
    ax.set_yticks(range(len(pdrops)))
    ax.set_yticklabels(["%d" % (p * 100) for p in pdrops])
    ax.set_xlabel("反馈时延（ms）")
    ax.set_ylabel("丢包率（%）")
    ax.set_title("成功率热力图（%s）" % tag)
    for i in range(len(pdrops)):
        for j in range(len(delays)):
            ax.text(j, i, "%.2f" % grid[i][j], ha="center", va="center", fontsize=8)
    fig.colorbar(im, ax=ax, label="SR")
    plt.tight_layout()
    f3 = os.path.join(FIGS, "heatmap_%s.png" % tag)
    plt.savefig(f3, dpi=160)
    plt.close()

    print("saved", f1)
    print("saved", f2)
    print("saved", f3)


if __name__ == "__main__":
    main()
