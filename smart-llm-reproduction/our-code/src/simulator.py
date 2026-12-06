# -*- coding: utf-8 -*-
"""离散符号执行器 + 通信退化。

明确边界（写进 README 与方案）：
- 这是符号级仿真，不是物理仿真，也不是无线信道仿真。
- 通信退化只作用于"分配消息"：丢失则执行机器人收不到指令，触发重规划。
- 时延以固定超时代替连续时间，用于观察"迟到的计划"是否仍然有效。

指标口径（对齐 SMART-LLM 原文 §V-D，Source: references/papers/txt/2309.10062_SMART-LLM.txt line 916-938）：
- Exe = 实际执行的动作数 / 计划动作总数（不管是否影响任务完成）。
- GCR = 达成的 goal condition 数 / 任务 goal condition 总数。
- TCR = 1 当且仅当 GCR == 1，否则 0。
- RU：比较实际机器人组切换次数 transitions 与人工标注的 gt_transitions；
  相等为 1，达到子任务数（每次都换组）为 0，中间线性。
- SR = 1 当且仅当 TCR == 1 且 RU == 1。
"""
from __future__ import annotations

import itertools
import random

from llm_client import group_feasible

# 房间坐标（曼哈顿距离），floor 用于高处/越层约束
ROOM_POS = {
    "living": (0, 0, 1),
    "kitchen": (1, 0, 1),
    "bedroom": (0, 1, 1),
    "study": (1, 1, 1),
    "balcony": (2, 0, 1),
    "dining": (2, 1, 1),
}

START_ROOM = {
    "dog_fast": "living",
    "dog_strong": "living",
    "drone": "living",
    "arm_dining": "dining",
}

ACTION_TIME = {"grab": 1.0, "put": 1.0, "open": 0.5, "close": 0.5, "switch": 0.5}


def dist(a: str, b: str) -> float:
    pa = ROOM_POS.get(a, (0, 0, 1))
    pb = ROOM_POS.get(b, (0, 0, 1))
    return abs(pa[0] - pb[0]) + abs(pa[1] - pb[1])


def task_duration(subtask: dict, robot: dict, from_room: str) -> float:
    """一个子任务的执行耗时：移动到源 + 动作 + 移动到目标。"""
    speed = float(robot.get("speed", 1.0)) or 1.0
    src = subtask.get("target_room") or from_room
    dst = subtask.get("dest_room") or src
    move = (dist(from_room, src) + dist(src, dst)) / speed
    acts = sum(ACTION_TIME.get(s, 1.0) for s in subtask.get("required_skills", []))
    return move + acts


def _topo_ready(subtask: dict, finished: set[str]) -> bool:
    return all(d in finished for d in subtask.get("depends_on", []))


def execute(plan: dict, robots: list[dict], pdrop: float = 0.0,
            delay_s: float = 0.0, max_replans: int = 2,
            seed: int = 0) -> dict:
    """执行一份分配方案，返回五指标与过程量。

    pdrop: 每条分配消息的独立丢失概率。
    delay_s: 每条分配消息的端到端时延；按概率使计划过期。
    """
    rng = random.Random(seed)
    # 时延按概率造成计划过期，而非一刀切：0.2s->3%，0.5s->7.5%，1s->15%，2s->30%
    stale_prob = min(0.7, delay_s * 0.15)
    robot_by_name = {r["name"]: r for r in robots}
    subtask_by_id = {s["id"]: s for s in plan["subtasks"]}

    alloc_by_sub: dict[str, dict] = {}
    for a in plan["allocations"]:
        alloc_by_sub[a["subtask_id"]] = a

    total = len(subtask_by_id)
    finished: set[str] = set()
    failed: set[str] = set()
    robot_free_at: dict[str, float] = {r["name"]: 0.0 for r in robots}
    robot_room: dict[str, str] = {n: START_ROOM.get(n, "living") for n in robot_free_at}
    end_time = 0.0
    replans = 0
    duplicates = 0
    delivery_lost = 0
    # (start, end, 组key)，用于 transitions 统计
    exec_records: list[tuple[float, float, tuple]] = []

    def attempt(ids: list[str]) -> None:
        nonlocal end_time, delivery_lost, duplicates
        pending = [i for i in ids if i not in finished and i not in failed]
        for _ in range(len(pending) + 1):
            progressed = False
            for sid in list(pending):
                st = subtask_by_id[sid]
                if not _topo_ready(st, finished):
                    continue
                alloc = alloc_by_sub.get(sid, {})
                members = [m for m in alloc.get("robots", []) if m in robot_by_name]
                coop = int(st.get("coop", 1))
                if coop <= 1 and len(members) > 1:
                    # 单机子任务被分多机：浪费，只用第一台
                    duplicates += 1
                    members = members[:1]

                # 通信：整条分配消息丢失或过期
                lost = rng.random() < pdrop
                stale = rng.random() < stale_prob
                if lost or stale:
                    delivery_lost += 1
                    failed.add(sid)
                    pending.remove(sid)
                    progressed = True
                    continue

                if not members:
                    failed.add(sid)
                    pending.remove(sid)
                    progressed = True
                    continue

                group = [robot_by_name[m] for m in members]
                if not group_feasible(group, st):
                    failed.add(sid)
                    pending.remove(sid)
                    progressed = True
                    continue

                # 协作执行：所有成员同时占用，耗时取最慢者
                start = max(max(robot_free_at[m] for m in members), delay_s)
                dur = max(task_duration(st, robot_by_name[m], robot_room[m])
                          for m in members)
                for m in members:
                    robot_free_at[m] = start + dur
                    robot_room[m] = (st.get("dest_room") or st.get("target_room")
                                     or robot_room[m])
                end_time = max(end_time, start + dur)
                finished.add(sid)
                exec_records.append((start, start + dur, tuple(sorted(members))))
                pending.remove(sid)
                progressed = True
            if not progressed:
                break

    attempt(list(subtask_by_id.keys()))
    end_time = max(end_time, delay_s)

    # 重规划：对失败子任务重新分配（模拟反馈闭环）。
    # 时延 >= 1s 时反馈-重规划窗口关闭。
    effective_replans = max_replans if delay_s < 1.0 else 0
    while failed and replans < effective_replans:
        replans += 1
        retry_ids = []
        for st in [s for s in plan["subtasks"] if s["id"] in failed]:
            coop = int(st.get("coop", 1))
            group_names: list[str] = []
            if coop <= 1:
                for r in robots:
                    if group_feasible([r], st):
                        group_names = [r["name"]]
                        break
            else:
                names = [r["name"] for r in robots]
                for size in range(coop, min(3, len(names)) + 1):
                    found = None
                    for combo in itertools.combinations(names, size):
                        g = [robot_by_name[m] for m in combo]
                        if group_feasible(g, st):
                            found = list(combo)
                            break
                    if found:
                        group_names = found
                        break
            if group_names:
                alloc_by_sub[st["id"]] = {"subtask_id": st["id"],
                                          "robots": group_names, "start_after": []}
                failed.discard(st["id"])
                retry_ids.append(st["id"])
        if not retry_ids:
            break
        # 重规划本身消耗一个通信往返
        end_time += delay_s + 0.2
        attempt(retry_ids)

    # ---------------- 五指标 ----------------
    planned_actions = sum(len(s.get("required_skills", []))
                          for s in plan["subtasks"])
    executed_actions = sum(len(subtask_by_id[sid].get("required_skills", []))
                           for sid in finished)
    exe = (executed_actions / planned_actions) if planned_actions else 1.0

    gc = plan.get("goal_conditions", [])
    if gc:
        gc_hit = sum(1 for c in gc if c.get("subtask") in finished)
        gcr = gc_hit / len(gc)
    else:
        gcr = (len(finished) / total) if total else 1.0
    tcr = 1.0 if gcr >= 1.0 else 0.0

    # transitions：忠实原文「一组完成、另一组接手」的接力语义
    # （Source: 2309.10062 line 676-678）。按开始时间排序后，
    # 仅当后一个子任务在前一个完成后才开始（串行接力）且执行组不同才 +1；
    # 时间重叠的并行分工不计切换。
    recs = sorted(exec_records, key=lambda r: (r[0], r[2]))
    transitions = 0
    for i in range(1, len(recs)):
        prev, cur = recs[i - 1], recs[i]
        if cur[0] >= prev[1] - 1e-9 and cur[2] != prev[2]:
            transitions += 1
    gt = int(plan.get("gt_transitions", 0))
    max_t = max(total, gt + 1)
    if transitions == gt:
        ru = 1.0
    elif transitions >= max_t:
        ru = 0.0
    else:
        ru = max(0.0, (max_t - transitions) / (max_t - gt))
    ru = min(1.0, ru)  # RU 值域 [0,1]，对齐原文
    sr = 1.0 if (tcr == 1.0 and ru >= 1.0) else 0.0

    completed = len(finished)
    return {
        "task_id": plan["task_id"],
        "category": plan["category"],
        "total": total,
        "completed": completed,
        "sr": sr,
        "tcr": tcr,
        "gcr": round(gcr, 4),
        "ru": round(ru, 4),
        "exe": round(exe, 4),
        "transitions": transitions,
        "gt_transitions": gt,
        "completion_rate": (completed / total) if total else 0.0,
        "replans": replans,
        "delivery_lost": delivery_lost,
        "duplicates": duplicates,
        "makespan_s": round(end_time, 2),
        "tokens": plan.get("tokens", 0),
    }
