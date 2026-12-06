# -*- coding: utf-8 -*-
"""三阶段管线：分解 -> 联盟 -> 分配，带输出校验。"""
from __future__ import annotations

from typing import Any


def _valid_robot_names(robots: list[dict]) -> set[str]:
    return {r["name"] for r in robots}


def _sanitize(plan: dict, robots: list[dict]) -> dict:
    """过滤模型幻觉：不存在的机器人、不存在的子任务、重复分配。"""
    names = _valid_robot_names(robots)
    subtask_ids = {s["id"] for s in plan["subtasks"]}

    for s in plan["subtasks"]:
        s.setdefault("depends_on", [])
        s["depends_on"] = [d for d in s["depends_on"] if d in subtask_ids and d != s["id"]]

    clean_alloc = []
    for a in plan["allocations"]:
        if a.get("subtask_id") not in subtask_ids:
            continue
        members = [m for m in a.get("robots", []) if m in names]
        clean_alloc.append({
            "subtask_id": a["subtask_id"],
            "robots": members,
            "start_after": [d for d in a.get("start_after", []) if d in subtask_ids],
        })
    plan["allocations"] = clean_alloc
    return plan


def run_plan(task: dict, robots: list[dict], llm) -> dict[str, Any]:
    """跑一次完整三阶段规划，返回统一结构。"""
    d = llm.decompose(task, robots)
    subtasks = d.get("subtasks", [])

    c = llm.form_coalitions(subtasks, robots)
    coalitions = c.get("coalitions", [])

    a = llm.allocate(subtasks, coalitions, robots)
    allocations = a.get("allocations", [])

    plan = {
        "task_id": task["id"],
        "category": task.get("category", "unknown"),
        "infeasible": bool(task.get("infeasible", False)),
        "goal_conditions": task.get("goal_conditions", []),
        "gt_transitions": int(task.get("gt_transitions", 0)),
        "subtasks": subtasks,
        "coalitions": coalitions,
        "allocations": allocations,
        "tokens": int(d.get("tokens", 0) or 0),
    }
    return _sanitize(plan, robots)
