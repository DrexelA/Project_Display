# -*- coding: utf-8 -*-
"""LLM 客户端：MockLLM 用于无 API 跑通链路；APILLM 走 OpenAI 兼容接口。

设计原则：
1. MockLLM 不是"假模型"，而是一个规则基线。它的任务分解直接读人工标注，
   因此把实验变量隔离到"分配 + 通信"这一层，符合本实验的研究问题。
2. APILLM 只负责把 prompt 变成 JSON，不在客户端里做业务判断。
"""
from __future__ import annotations

import itertools
import json
import os
import random
import re
import time
from typing import Any


# ---------------------------------------------------------------- 工具函数

def _fit_room(robot: dict, room: str) -> bool:
    return room in robot.get("rooms", [])


def _fit_skills(robot: dict, skills: list[str]) -> bool:
    return set(skills).issubset(set(robot.get("skills", [])))


def _fit_payload(robot: dict, mass: float) -> bool:
    return float(mass) <= float(robot.get("payload", 0))


def _fit_high(robot: dict, high: bool) -> bool:
    if not high:
        return True
    return int(robot.get("max_floor", 1)) >= 9


def feasible(robot: dict, subtask: dict) -> bool:
    """单个机器人能否独立完成子任务。"""
    room = subtask.get("target_room") or subtask.get("room")
    dest = subtask.get("dest_room") or room
    return (
        _fit_room(robot, room)
        and _fit_room(robot, dest)
        and _fit_skills(robot, subtask.get("required_skills", []))
        and _fit_payload(robot, subtask.get("mass", 0))
        and _fit_high(robot, bool(subtask.get("high", False)))
    )


def group_feasible(group: list[dict], subtask: dict) -> bool:
    """一组机器人能否协作完成子任务（coop >= 2 或能力互补）。

    判定：技能并集覆盖、载重求和达标、high 至少一人可达、
    每个成员的 rooms 都覆盖源房间与目标房间。
    """
    if not group:
        return False
    coop = int(subtask.get("coop", 1))
    if len(group) < max(coop, 1):
        return False
    skills: set[str] = set()
    for r in group:
        skills |= set(r.get("skills", []))
    if not set(subtask.get("required_skills", [])).issubset(skills):
        return False
    if sum(float(r.get("payload", 0)) for r in group) < float(subtask.get("mass", 0)):
        return False
    room = subtask.get("target_room") or subtask.get("room")
    dest = subtask.get("dest_room") or room
    if any(not _fit_room(r, room) or not _fit_room(r, dest) for r in group):
        return False
    if bool(subtask.get("high", False)) and not any(
        int(r.get("max_floor", 1)) >= 9 for r in group
    ):
        return False
    return True


def find_group(subtask: dict, robots: list[dict], max_size: int = 3) -> list[str]:
    """为子任务搜索可行机器人组：先单机，再枚举 2..max_size 机组合。"""
    coop = int(subtask.get("coop", 1))
    if coop <= 1:
        for r in robots:
            if feasible(r, subtask):
                return [r["name"]]
        return []
    names = [r["name"] for r in robots]
    for size in range(coop, min(max_size, len(names)) + 1):
        for combo in itertools.combinations(names, size):
            group = [r for r in robots if r["name"] in combo]
            if group_feasible(group, subtask):
                return list(combo)
    return []


def _workload(robot_name: str, load: dict[str, float]) -> float:
    return float(load.get(robot_name, 0.0))


# ---------------------------------------------------------------- Mock 基线

class MockLLM:
    """规则基线：分解读 ground truth，联盟与分配用技能匹配 + 负载均衡。"""

    mode = "mock"

    def decompose(self, task: dict, robots: list[dict]) -> dict[str, Any]:
        subtasks = []
        for s in task.get("subtasks", []):
            subtasks.append({
                "id": s["id"],
                "desc": s["desc"],
                "required_skills": list(s.get("skills", [])),
                "target_room": s.get("room"),
                "dest_room": s.get("dest_room", s.get("room")),
                "mass": float(s.get("mass", 0)),
                "high": bool(s.get("high", False)),
                "coop": int(s.get("coop", 1)),
                "bulky": bool(s.get("bulky", False)),
                "depends_on": list(s.get("depends_on", [])),
            })
        return {"subtasks": subtasks, "tokens": 0}

    def form_coalitions(self, subtasks: list[dict], robots: list[dict]) -> dict[str, Any]:
        coalitions = []
        for s in subtasks:
            group = find_group(s, robots)
            if group:
                coalitions.append({
                    "subtask_id": s["id"],
                    "robots": group,
                    "reason": "group satisfies all constraints" if len(group) > 1
                              else "single robot satisfies all constraints",
                })
            else:
                coalitions.append({
                    "subtask_id": s["id"],
                    "robots": [],
                    "reason": "no robot or team satisfies constraints",
                })
        return {"coalitions": coalitions, "tokens": 0}

    def allocate(self, subtasks: list[dict], coalitions: list[dict],
                 robots: list[dict]) -> dict[str, Any]:
        load: dict[str, float] = {r["name"]: 0.0 for r in robots}
        allocations = []
        for s in subtasks:
            members: list[str] = []
            for c in coalitions:
                if c["subtask_id"] == s["id"]:
                    members = c.get("robots", [])
                    break
            coop = int(s.get("coop", 1))
            if coop <= 1 and len(members) > 1:
                # 单机子任务在候选中按负载均衡挑一台
                cands = [r for r in robots if r["name"] in members and feasible(r, s)]
                if not cands:
                    cands = [r for r in robots if feasible(r, s)]
                if not cands:
                    allocations.append({"subtask_id": s["id"], "robots": [],
                                        "start_after": []})
                    continue
                chosen = min(cands, key=lambda r: _workload(r["name"], load))
                members = [chosen["name"]]
            if not members:
                allocations.append({"subtask_id": s["id"], "robots": [],
                                    "start_after": []})
                continue
            est = 2.0 + float(s.get("mass", 0)) * 0.5
            for m in members:
                load[m] = load.get(m, 0.0) + est
            allocations.append({
                "subtask_id": s["id"],
                "robots": members,
                "start_after": list(s.get("depends_on", [])),
            })
        return {"allocations": allocations, "tokens": 0}


# ---------------------------------------------------------------- 基线 planner
# 对齐 SMART-LLM 原文 Table I 的两个 baseline：
# - RandomPlanner：同样的任务分解 + 随机分配（不看技能/载重/房间约束）
# - RulePlanner：同样的任务分解 + 规则分配（第一个可行单机，不做联盟推理、不做负载均衡）
# 分解阶段与 MockLLM 一致（读人工标注），差异只在联盟与分配，与原文一致
# （Source: references/papers/txt/2309.10062_SMART-LLM.txt line 736-741）。

class RandomPlanner(MockLLM):
    """随机分配基线：分解读标注，分配在全体机器人中随机选，无视约束。"""

    mode = "mock-random"

    def __init__(self, seed: int = 0):
        self._rng = random.Random(seed)

    def reseed(self, seed: int) -> None:
        self._rng = random.Random(seed)

    def form_coalitions(self, subtasks: list[dict], robots: list[dict]) -> dict[str, Any]:
        return {"coalitions": [
            {"subtask_id": s["id"], "robots": [r["name"] for r in robots],
             "reason": "random baseline: no constraint screening"}
            for s in subtasks
        ], "tokens": 0}

    def allocate(self, subtasks: list[dict], coalitions: list[dict],
                 robots: list[dict]) -> dict[str, Any]:
        names = [r["name"] for r in robots]
        allocations = []
        for s in subtasks:
            coop = int(s.get("coop", 1))
            k = max(coop, 1)
            picked = self._rng.sample(names, min(k, len(names)))
            allocations.append({
                "subtask_id": s["id"],
                "robots": picked,
                "start_after": list(s.get("depends_on", [])),
            })
        return {"allocations": allocations, "tokens": 0}


class RulePlanner(MockLLM):
    """规则分配基线：分解读标注，只做单机技能匹配，不做协作组队。

    对应原文「rule-based allocation implemented based on [40]」：
    能处理明确的单机技能/载重约束，但在需要组队推理的 complex 任务上失败
    （Source: 2309.10062 line 982-987）。
    """

    mode = "mock-rule"

    def form_coalitions(self, subtasks: list[dict], robots: list[dict]) -> dict[str, Any]:
        coalitions = []
        for s in subtasks:
            coop = int(s.get("coop", 1))
            if coop > 1:
                # 规则基线不会组队：协作子任务直接无解
                coalitions.append({"subtask_id": s["id"], "robots": [],
                                   "reason": "rule baseline cannot form teams"})
                continue
            cands = [r["name"] for r in robots if feasible(r, s)]
            coalitions.append({"subtask_id": s["id"],
                               "robots": cands[:1],
                               "reason": "first feasible single robot"})
        return {"coalitions": coalitions, "tokens": 0}

    def allocate(self, subtasks: list[dict], coalitions: list[dict],
                 robots: list[dict]) -> dict[str, Any]:
        allocations = []
        for s in subtasks:
            members: list[str] = []
            for c in coalitions:
                if c["subtask_id"] == s["id"]:
                    members = c.get("robots", [])
                    break
            allocations.append({
                "subtask_id": s["id"],
                "robots": members,
                "start_after": list(s.get("depends_on", [])),
            })
        return {"allocations": allocations, "tokens": 0}


# ---------------------------------------------------------------- 真 API

class APILLM:
    """OpenAI 兼容接口。国产模型只要改 base_url 即可。"""

    mode = "api"

    def __init__(self, model: str | None = None):
        from openai import OpenAI  # 延迟导入，Mock 模式不需要

        self.model = model or os.getenv("LLM_MODEL", "deepseek-chat")
        self.client = OpenAI(
            api_key=os.getenv("OPENAI_API_KEY"),
            base_url=os.getenv("OPENAI_BASE_URL") or None,
        )
        self.total_tokens = 0

    def _chat_json(self, system: str, user: str, retries: int = 3) -> dict:
        last_err = None
        for attempt in range(retries):
            try:
                resp = self.client.chat.completions.create(
                    model=self.model,
                    temperature=0,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    response_format={"type": "json_object"},
                )
                text = resp.choices[0].message.content or "{}"
                usage = getattr(resp, "usage", None)
                if usage is not None:
                    self.total_tokens += int(getattr(usage, "total_tokens", 0) or 0)
                return json.loads(text)
            except Exception as e:  # 网络、限流、JSON 错误统一重试
                last_err = e
                time.sleep(1.5 * (attempt + 1))
        raise RuntimeError("LLM JSON 调用失败: %s" % last_err)

    def decompose(self, task: dict, robots: list[dict]) -> dict[str, Any]:
        from prompts import SYSTEM, stage1_prompt
        data = self._chat_json(SYSTEM, stage1_prompt(task, robots))
        return {"subtasks": data.get("subtasks", []), "tokens": self.total_tokens}

    def form_coalitions(self, subtasks: list[dict], robots: list[dict]) -> dict[str, Any]:
        from prompts import SYSTEM, stage2_prompt
        data = self._chat_json(SYSTEM, stage2_prompt(subtasks, robots))
        return {"coalitions": data.get("coalitions", []), "tokens": self.total_tokens}

    def allocate(self, subtasks: list[dict], coalitions: list[dict],
                 robots: list[dict]) -> dict[str, Any]:
        from prompts import SYSTEM, stage3_prompt
        data = self._chat_json(SYSTEM, stage3_prompt(subtasks, coalitions, robots))
        return {"allocations": data.get("allocations", []), "tokens": self.total_tokens}


def get_llm(mode: str, planner: str = "full", seed: int = 0):
    """mode: mock / api；planner: full（三阶段）/ random / rule（仅 mock 下有效）。"""
    mode = (mode or "mock").lower()
    planner = (planner or "full").lower()
    if mode == "api":
        return APILLM()
    if planner == "random":
        return RandomPlanner(seed=seed)
    if planner == "rule":
        return RulePlanner()
    return MockLLM()
