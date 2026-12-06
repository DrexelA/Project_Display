#!/usr/bin/env python3
"""汇总 50x5 矩阵结果，输出对比表并验证 G4/G5 闸门。

用法：PYTHONUTF8=1 python3 summarize_matrix50.py
输入：results/matrix50/*/system_performance.csv
输出：results/matrix50/summary.csv + 终端打印对比表与闸门验证
"""
import csv
import statistics as st
from pathlib import Path

BASE = Path(__file__).resolve().parent / "results" / "matrix50"
COND_ORDER = ["ideal", "b25", "b50", "ge75", "ray65"]
COND_LABEL = {"ideal": "I", "b25": "B25", "b50": "B50", "ge75": "GE75", "ray65": "R-65"}


def load_group(d: Path):
    f = d / "system_performance.csv"
    if not f.is_file():
        return None
    with f.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        return None
    def col(name, cast=float):
        vals = []
        for r in rows:
            v = r.get(name, "")
            if v not in ("", None):
                vals.append(cast(v))
        return vals
    smax = col("max_robot_steps")
    total = col("total_team_steps")
    dup = col("duplicate_target_visits")
    alloc = col("allocation_messages_sent_total")
    comp = col("final_target_completion_time_s")
    return {
        "algorithm": rows[0]["algorithm"],
        "n": len(rows),
        "smax_mean": st.mean(smax), "smax_std": st.stdev(smax) if len(smax) > 1 else 0.0,
        "total_mean": st.mean(total),
        "dup_mean": st.mean(dup),
        "alloc_mean": st.mean(alloc),
        "comp_mean": st.mean(comp),
    }


def main():
    groups = {}
    for d in sorted(BASE.iterdir()):
        if not d.is_dir():
            continue
        # 目录名形如 cbaa_ideal / llmproxy_b25 / oracle_ray65
        name = d.name
        cond = None
        for c in COND_ORDER:
            if name.endswith("_" + c):
                cond = c
                algo = name[: -len("_" + c)]
                break
        if cond is None:
            continue
        g = load_group(d)
        if g:
            groups[(algo, cond)] = g

    algos = sorted({a for a, _ in groups})
    # 打印 Smax 主表
    header = f"{'algo':<10}" + "".join(f"{COND_LABEL[c]:>16}" for c in COND_ORDER)
    print(header)
    print("-" * len(header))
    for a in algos:
        line = f"{a:<10}"
        for c in COND_ORDER:
            g = groups.get((a, c))
            line += f"{g['smax_mean']:>8.2f}±{g['smax_std']:<6.2f}" if g else f"{'—':>16}"
        print(line)

    # 落盘 summary.csv
    out = BASE / "summary.csv"
    with out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["algorithm", "condition", "n", "smax_mean", "smax_std",
                    "total_mean", "dup_mean", "alloc_mean", "comp_mean"])
        for (a, c), g in sorted(groups.items()):
            w.writerow([a, c, g["n"], f"{g['smax_mean']:.3f}", f"{g['smax_std']:.3f}",
                        f"{g['total_mean']:.2f}", f"{g['dup_mean']:.2f}",
                        f"{g['alloc_mean']:.1f}", f"{g['comp_mean']:.2f}"])
    print(f"\nwrote {out}")

    # G4：理想条件 MinMax 排序（论文：DMCHBA ≈ DGA < HIPC < CBAA < ACBBA < PI）
    print("\n=== G4 验证：ideal 条件 Smax 排序 ===")
    ideal = sorted(((groups[(a, "ideal")]["smax_mean"], a) for a in algos if (a, "ideal") in groups))
    for v, a in ideal:
        print(f"  {a:<10} {v:.2f}")

    # G5：DGA 退化趋势（pdrop 0 -> 0.5，论文预期 Smax 上升 2-3 步 @0.4）
    print("\n=== G5 验证：DGA 随丢包退化 ===")
    for c in COND_ORDER:
        g = groups.get(("dga", c))
        if g:
            print(f"  {COND_LABEL[c]:<6} Smax {g['smax_mean']:.2f}  total {g['total_mean']:.2f}")


if __name__ == "__main__":
    main()
