# -*- coding: utf-8 -*-
"""三阶段 prompt。结构对齐 SMART-LLM，输出改为 JSON 以便通信层注入与解析。

与原文的差异（必须在 README 和方案里如实说明）：
1. 原文用 Pythonic prompt 直接生成可执行代码；本实验用 JSON，便于拦截分配消息并模拟丢包/时延。
2. 原文的阶段四是真实机器人执行；本实验用离散符号仿真。
3. 这些差异不影响"三阶段结构"这一核心复现对象。
"""
from __future__ import annotations

import json

SYSTEM = (
    "You are a multi-robot task planner. "
    "You must reply with a single valid JSON object and nothing else. "
    "Never invent robots or skills that are not in the input."
)

_FEWSHOT_DECOMP = {
    "subtasks": [
        {
            "id": "s1",
            "desc": "把杯子从客厅拿到厨房",
            "required_skills": ["goto", "grab", "put"],
            "target_room": "living",
            "dest_room": "kitchen",
            "mass": 0.5,
            "high": False,
            "depends_on": [],
        }
    ]
}


def _robot_view(robots: list[dict]) -> list[dict]:
    return [
        {
            "name": r["name"],
            "type": r["type"],
            "skills": r["skills"],
            "payload_kg": r["payload"],
            "rooms": r["rooms"],
            "max_floor": r.get("max_floor", 1),
        }
        for r in robots
    ]


def stage1_prompt(task: dict, robots: list[dict]) -> str:
    schema = {
        "subtasks": [
            {
                "id": "s1",
                "desc": "short description",
                "required_skills": ["goto", "grab"],
                "target_room": "room name from the robot room list",
                "dest_room": "room name or same as target_room",
                "mass": 0.0,
                "high": False,
                "depends_on": ["id of a subtask that must finish first"],
            }
        ]
    }
    return (
        "Stage 1: task decomposition.\n"
        "Available robots (capabilities only, do not assign yet):\n"
        + json.dumps(_robot_view(robots), ensure_ascii=False)
        + "\n\nFew-shot example:\n"
        + json.dumps(_FEWSHOT_DECOMP, ensure_ascii=False)
        + "\n\nInstruction: " + task["instruction"]
        + "\n\nSplit it into the minimum set of subtasks. "
        "Each subtask must list the skills it needs, the room where the object is, "
        "the destination room, the object mass, whether it is at an unreachable height, "
        "and any dependency on another subtask id.\n"
        "Return JSON with exactly this shape:\n"
        + json.dumps(schema, ensure_ascii=False)
    )


def stage2_prompt(subtasks: list[dict], robots: list[dict]) -> str:
    schema = {
        "coalitions": [
            {
                "subtask_id": "s1",
                "robots": ["robot name"],
                "reason": "why this robot or team can do it",
            }
        ]
    }
    return (
        "Stage 2: coalition formation.\n"
        "Robots:\n" + json.dumps(_robot_view(robots), ensure_ascii=False)
        + "\n\nSubtasks:\n" + json.dumps(subtasks, ensure_ascii=False)
        + "\n\nFor each subtask, decide which robot or robot team has every required skill, "
        "enough payload, and access to both rooms. "
        "If one robot cannot satisfy all constraints, return an empty robot list and explain. "
        "Do not assign the same robot to two subtasks that must run at the same time.\n"
        "Return JSON with exactly this shape:\n"
        + json.dumps(schema, ensure_ascii=False)
    )


def stage3_prompt(subtasks: list[dict], coalitions: list[dict],
                  robots: list[dict]) -> str:
    schema = {
        "allocations": [
            {
                "subtask_id": "s1",
                "robots": ["robot name"],
                "start_after": ["subtask id"],
            }
        ]
    }
    return (
        "Stage 3: task allocation.\n"
        "Robots:\n" + json.dumps(_robot_view(robots), ensure_ascii=False)
        + "\n\nSubtasks:\n" + json.dumps(subtasks, ensure_ascii=False)
        + "\n\nCoalitions:\n" + json.dumps(coalitions, ensure_ascii=False)
        + "\n\nProduce the final allocation. Respect dependencies and avoid assigning "
        "one robot to two subtasks that can run in parallel. "
        "Return JSON with exactly this shape:\n"
        + json.dumps(schema, ensure_ascii=False)
    )
