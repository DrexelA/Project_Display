# -*- coding: utf-8 -*-
"""离线最优 mTSP 求解器：开环全局分配的下界参照。

口径（写进输出 JSON 的 meta，保证数字可追问）：
- 距离 = 曼哈顿距离。19x19 网格无阻挡，等于最短路径步数。
- 不计转弯代价。A* 实际含 turn_cost=0.3/90度，所以本解是乐观下界。
- 目标 1：min Smax = max_i route_length_i（开环，起点固定，不回起点）。
- 目标 2（tie-break）：min total_team_steps = sum_i route_length_i。

算法：
1. 对每个机器人起点 r，Held-Karp 状态压缩 DP 算出所有目标子集的
   最优开环 TSP 路径长度与路径本身。复杂度 O(2^n * n^2)，n=10 时极快。
2. 枚举 4^10 = 1048576 种目标->机器人分配，查表取 min-max。
   复杂度 4^n，n=10 时 Python 约数秒。

输出 oracle_assignments.json，供 oracle_allocator.py 读取。
不依赖 vendor 内部代码，只依赖标准库。
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from itertools import product
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# 基础几何
# ---------------------------------------------------------------------------

def manhattan(a: Tuple[int, int], b: Tuple[int, int]) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def edge_even_start_positions(grid_size: int, num_robots: int) -> List[Tuple[int, int]]:
    """与 known_visit_sim.config.edge_even_start_positions 严格一致。"""
    if num_robots == 1:
        return [(0, (grid_size - 1) // 2)]
    return [
        (0, round(index * (grid_size - 1) / (num_robots - 1)))
        for index in range(num_robots)
    ]


# ---------------------------------------------------------------------------
# Held-Karp：固定起点，访问子集内全部目标，不返回起点
# ---------------------------------------------------------------------------

def held_karp_all_subsets(
    start: Tuple[int, int],
    targets: List[Tuple[int, int]],
) -> List[Tuple[float, Tuple[int, ...]]]:
    """返回表 ans[mask] = (最短路径长度, 目标索引元组)。

    mask 的第 t 位为 1 表示第 t 个目标被访问。空集长度为 0。
    """
    n = len(targets)
    if n == 0:
        return [(0.0, tuple())]
    if n > 20:
        raise ValueError("held_karp 仅适用于 n<=20，当前 n=%d" % n)

    INF = float("inf")
    size = 1 << n

    # dist_s[t] = start -> target_t
    dist_s = [manhattan(start, targets[t]) for t in range(n)]
    # dist_t[t][u] = target_t -> target_u
    dist_t = [[manhattan(targets[t], targets[u]) for u in range(n)] for t in range(n)]

    # dp[mask][i] = (cost, prev) 访问 mask 且停在目标 i
    dp_cost: List[List[float]] = [[INF] * n for _ in range(size)]
    dp_prev: List[List[int]] = [[-1] * n for _ in range(size)]

    for i in range(n):
        dp_cost[1 << i][i] = float(dist_s[i])

    for mask in range(size):
        # 先推进：从 mask 的每个停留点 j 走到未访问的 k
        row = dp_cost[mask]
        for j in range(n):
            cj = row[j]
            if cj == INF:
                continue
            for k in range(n):
                if mask & (1 << k):
                    continue
                nmask = mask | (1 << k)
                nc = cj + dist_t[j][k]
                if nc < dp_cost[nmask][k]:
                    dp_cost[nmask][k] = nc
                    dp_prev[nmask][k] = j

    # 汇总每个子集的最优值并重建路径
    ans: List[Tuple[float, Tuple[int, ...]]] = [(0.0, tuple())] * size
    full = size - 1
    for mask in range(1, size):
        best_cost = INF
        best_end = -1
        for i in range(n):
            if dp_cost[mask][i] < best_cost:
                best_cost = dp_cost[mask][i]
                best_end = i
        if best_end < 0:
            ans[mask] = (INF, tuple())
            continue
        # 重建路径
        path_rev: List[int] = []
        cur = best_end
        cmask = mask
        while cur >= 0:
            path_rev.append(cur)
            prev = dp_prev[cmask][cur]
            cmask ^= (1 << cur)
            cur = prev
        path = tuple(reversed(path_rev))
        ans[mask] = (best_cost, path)

    ans[0] = (0.0, tuple())
    _ = full
    return ans


# ---------------------------------------------------------------------------
# 分配枚举
# ---------------------------------------------------------------------------

def solve_assignment(
    starts: List[Tuple[int, int]],
    targets: List[Tuple[int, int]],
) -> Dict:
    """枚举全部分配，返回 min-max 最优解（tie-break min total）。"""
    n_r = len(starts)
    n_t = len(targets)
    if n_r == 0 or n_t == 0:
        raise ValueError("starts 与 targets 均不能为空")

    t0 = time.perf_counter()
    tables = [held_karp_all_subsets(starts[r], targets) for r in range(n_r)]
    t_dp = time.perf_counter() - t0

    best_smax = float("inf")
    best_total = float("inf")
    best_assign: Optional[Tuple[int, ...]] = None

    t1 = time.perf_counter()
    n_enum = 0
    for assign in product(range(n_r), repeat=n_t):
        n_enum += 1
        subsets = [0] * n_r
        for ti, r in enumerate(assign):
            subsets[r] |= (1 << ti)
        lengths = [tables[r][subsets[r]][0] for r in range(n_r)]
        smax = max(lengths)
        if smax > best_smax:
            continue
        total = sum(lengths)
        if smax < best_smax or total < best_total:
            best_smax = smax
            best_total = total
            best_assign = assign
    t_enum = time.perf_counter() - t1

    if best_assign is None:
        raise RuntimeError("枚举未找到可行分配")

    # 还原每个机器人的目标顺序与坐标
    assignment: Dict[str, List[Tuple[int, int]]] = {}
    route_lengths: Dict[str, int] = {}
    for r in range(n_r):
        mask = 0
        for ti, rr in enumerate(best_assign):
            if rr == r:
                mask |= 1 << ti
        length, path = tables[r][mask]
        route_id = "%02d" % r
        assignment[route_id] = [targets[ti] for ti in path]
        route_lengths[route_id] = int(round(length))

    return {
        "assignment": assignment,
        "route_lengths": route_lengths,
        "smax": int(round(best_smax)),
        "total_team_steps": int(round(best_total)),
        "assign_tuple": list(best_assign),
        "timing": {
            "dp_s": round(t_dp, 3),
            "enum_s": round(t_enum, 3),
            "n_enumerated": n_enum,
        },
    }


# ---------------------------------------------------------------------------
# 场景读取
# ---------------------------------------------------------------------------

def read_scenarios(csv_path: Path) -> List[Dict]:
    """读 known_visit_sim.generate_scenarios 产出的 CSV。"""
    trials: List[Dict] = []
    with csv_path.open("r", encoding="utf-8") as handle:
        # 跳过注释行
        lines = [ln for ln in handle if not ln.startswith("#")]
    reader = csv.DictReader(lines)
    for row in reader:
        trial_id = int(row["trial_id"])
        targets: List[Tuple[int, int]] = []
        idx = 1
        while True:
            xk = "target%d_x" % idx
            yk = "target%d_y" % idx
            if xk not in row or yk not in row:
                break
            targets.append((int(row[xk]), int(row[yk])))
            idx += 1
        trials.append({"trial_id": trial_id, "targets": targets})
    return trials


def main() -> None:
    parser = argparse.ArgumentParser(description="离线最优 mTSP 求解器")
    parser.add_argument(
        "--scenario-file",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "vendor" / "CV_MRTA_Benchmark" / "scen20.csv",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parent / "oracle_assignments.json",
    )
    parser.add_argument("--grid-size", type=int, default=19)
    parser.add_argument("--num-robots", type=int, default=4)
    args = parser.parse_args()

    starts = edge_even_start_positions(args.grid_size, args.num_robots)
    robot_ids = ["%02d" % i for i in range(args.num_robots)]
    scenarios = read_scenarios(args.scenario_file)

    print("[solver] grid=%d robots=%d starts=%s" % (args.grid_size, args.num_robots, starts))
    print("[solver] scenarios=%d from %s" % (len(scenarios), args.scenario_file))

    trials_out: Dict[str, Dict] = {}
    t_all = time.perf_counter()
    for sc in scenarios:
        t0 = time.perf_counter()
        result = solve_assignment(starts, sc["targets"])
        elapsed = time.perf_counter() - t0
        tid = str(sc["trial_id"])
        trials_out[tid] = {
            "targets": [list(t) for t in sc["targets"]],
            "assignment": {
                rid: [list(c) for c in cells]
                for rid, cells in result["assignment"].items()
            },
            "route_lengths": result["route_lengths"],
            "smax": result["smax"],
            "total_team_steps": result["total_team_steps"],
            "assign_tuple": result["assign_tuple"],
            "timing": result["timing"],
        }
        print(
            "[solver] trial=%s Smax=%d total=%d  route=%s  (%.2fs)"
            % (
                tid,
                result["smax"],
                result["total_team_steps"],
                result["route_lengths"],
                elapsed,
            )
        )
    t_total = time.perf_counter() - t_all

    payload = {
        "meta": {
            "purpose": "开环全局最优分配，作为分布式算法的下界参照",
            "distance": "manhattan（网格无阻挡，等于最短路径步数）",
            "turn_cost_included": False,
            "objective": "min max_robot_steps，tie-break min total_team_steps",
            "algorithm": "Held-Karp 全子集预计算 + 枚举 4^n 分配（精确）",
            "grid_size": args.grid_size,
            "num_robots": args.num_robots,
            "starts": [list(s) for s in starts],
            "robot_ids": robot_ids,
            "scenario_file": str(args.scenario_file),
            "n_trials": len(scenarios),
            "wall_time_s": round(t_total, 2),
            "caveat": "曼哈顿距离不含转弯代价，是乐观下界；实际开环执行见仿真 CSV",
        },
        "trials": trials_out,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    print("[solver] wrote %s  (%.2fs total)" % (args.output, t_total))


if __name__ == "__main__":
    main()
