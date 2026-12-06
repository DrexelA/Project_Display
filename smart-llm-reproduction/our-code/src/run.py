# -*- coding: utf-8 -*-
"""实验入口。

用法：
  python -I src/run.py --mode mock                          # 单点，5 指标 + 分类 mean±std
  python -I src/run.py --mode mock --planner random         # 随机分配基线
  python -I src/run.py --mode mock --planner rule           # 规则分配基线
  python -I src/run.py --mode mock --matrix                 # 5x5xseeds 通信退化矩阵
  python -I src/run.py --mode api --pdrop 0.1 --delay 0.5

指标口径对齐 SMART-LLM 原文 §V-D（SR/TCR/GCR/RU/Exe），
不可行任务对齐原文 Infeasible Scenarios（正确拒绝 = 不生成任何分配）。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from pipeline import run_plan          # noqa: E402
from simulator import execute          # noqa: E402
from llm_client import get_llm         # noqa: E402

ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "data")
RESULTS = os.path.join(ROOT, "results")

ROW_FIELDS = ["task_id", "category", "total", "completed", "sr", "tcr",
              "gcr", "ru", "exe", "transitions", "gt_transitions",
              "completion_rate", "replans", "delivery_lost", "duplicates",
              "makespan_s", "tokens"]
METRICS = ["sr", "tcr", "gcr", "ru", "exe"]


def load_data():
    with open(os.path.join(DATA, "robots.json"), encoding="utf-8") as f:
        robots = json.load(f)["robots"]
    with open(os.path.join(DATA, "tasks.json"), encoding="utf-8") as f:
        tasks = json.load(f)["tasks"]
    return robots, tasks


def run_once(robots, tasks, llm, pdrop, delay, seed):
    """跑全部任务，返回 (可行任务行, 不可行任务行)。"""
    rows, infeasible_rows = [], []
    for t in tasks:
        # 随机基线按任务派生种子，避免 36 个任务共用同一随机序列
        if hasattr(llm, "reseed"):
            llm.reseed(seed * 1000 + int(str(t["id"]).lstrip("TX") or 0))
        plan = run_plan(t, robots, llm)
        task_seed = seed * 1000 + int(str(t["id"]).lstrip("TX") or 0)
        m = execute(plan, robots, pdrop=pdrop, delay_s=delay, seed=task_seed)
        if t.get("infeasible"):
            # 正确拒绝 = 规划器没有生成任何分配（对齐原文 GPT-4 识别不可行场景）
            m["correctly_refused"] = int(
                all(len(a.get("robots", [])) == 0 for a in plan["allocations"]))
            infeasible_rows.append(m)
        else:
            rows.append(m)
    return rows, infeasible_rows


def _mean(rows, key):
    return round(sum(r[key] for r in rows) / (len(rows) or 1), 4)


def _std(rows, key):
    if len(rows) < 2:
        return 0.0
    return round(statistics.pstdev([r[key] for r in rows]), 4)


def summarize(rows):
    """总体 + 按类别的五指标 mean±std（对齐原文 Table I / II 的报告方式）。"""
    out = {"tasks": len(rows)}
    for k in METRICS:
        out[k] = _mean(rows, k)
    out["avg_replans"] = _mean(rows, "replans")
    out["avg_makespan_s"] = _mean(rows, "makespan_s")
    out["total_tokens"] = sum(r["tokens"] for r in rows)
    by_cat = {}
    for cat in ["elemental", "simple", "compound", "complex"]:
        sub = [r for r in rows if r["category"] == cat]
        if not sub:
            continue
        by_cat[cat] = {k: "%.2f±%.2f" % (_mean(sub, k), _std(sub, k))
                       for k in METRICS}
        by_cat[cat]["n"] = len(sub)
    out["by_category"] = by_cat
    return out


def print_summary(s):
    print("tasks=%d  SR=%.3f TCR=%.3f GCR=%.3f RU=%.3f Exe=%.3f  replans=%.2f makespan=%.1fs" %
          (s["tasks"], s["sr"], s["tcr"], s["gcr"], s["ru"], s["exe"],
           s["avg_replans"], s["avg_makespan_s"]))
    for cat, d in s["by_category"].items():
        print("  %-9s n=%d  SR %s  TCR %s  GCR %s  RU %s  Exe %s" %
              (cat, d["n"], d["sr"], d["tcr"], d["gcr"], d["ru"], d["exe"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="mock", choices=["mock", "api"])
    ap.add_argument("--planner", default="full",
                    choices=["full", "random", "rule"])
    ap.add_argument("--pdrop", type=float, default=0.0)
    ap.add_argument("--delay", type=float, default=0.0)
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--matrix", action="store_true")
    args = ap.parse_args()

    os.makedirs(RESULTS, exist_ok=True)
    robots, tasks = load_data()
    n_main = sum(1 for t in tasks if not t.get("infeasible"))
    n_inf = sum(1 for t in tasks if t.get("infeasible"))
    print("mode=%s planner=%s robots=%d tasks=%d(+%d infeasible)" %
          (args.mode, args.planner, len(robots), n_main, n_inf))

    llm = get_llm(args.mode, planner=args.planner)

    if not args.matrix:
        # 单点：多 seed 重复，报 mean±std（对齐原文 Table II 波动性评估）
        all_rows, all_inf = [], []
        for seed in range(args.seeds):
            rows, inf_rows = run_once(robots, tasks, llm, args.pdrop,
                                      args.delay, seed=seed)
            all_rows.extend(rows)
            all_inf.extend(inf_rows)
        tag = "%s_%s_p%02d_d%03d" % (args.mode, args.planner,
                                     int(args.pdrop * 100), int(args.delay * 1000))
        path = os.path.join(RESULTS, "run_%s.csv" % tag)
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=ROW_FIELDS)
            w.writeheader()
            w.writerows(all_rows)
        s = summarize(all_rows)
        print_summary(s)
        if all_inf:
            refused = sum(r["correctly_refused"] for r in all_inf)
            print("infeasible: %d/%d 正确拒绝（不生成任何分配）" %
                  (refused, len(all_inf)))
        print("saved", path)
        return

    # 矩阵：5 x 5 x seeds
    pdrops = [0.0, 0.05, 0.10, 0.20, 0.30]
    delays = [0.0, 0.2, 0.5, 1.0, 2.0]
    path = os.path.join(RESULTS, "matrix_%s_%s.csv" % (args.mode, args.planner))
    fields = ["pdrop", "delay", "seed", "tasks", "sr", "tcr", "gcr", "ru",
              "exe", "avg_replans", "avg_makespan_s", "total_tokens"]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for p in pdrops:
            for d in delays:
                for seed in range(args.seeds):
                    rows, _ = run_once(robots, tasks, llm, p, d, seed)
                    s = summarize(rows)
                    w.writerow({"pdrop": p, "delay": d, "seed": seed,
                                "tasks": s["tasks"], "sr": s["sr"],
                                "tcr": s["tcr"], "gcr": s["gcr"], "ru": s["ru"],
                                "exe": s["exe"], "avg_replans": s["avg_replans"],
                                "avg_makespan_s": s["avg_makespan_s"],
                                "total_tokens": s["total_tokens"]})
                    print("p=%.2f d=%.1f seed=%d -> SR=%.3f RU=%.3f Exe=%.3f replan=%.2f" %
                          (p, d, seed, s["sr"], s["ru"], s["exe"],
                           s["avg_replans"]))
    print("saved", path)


if __name__ == "__main__":
    main()
