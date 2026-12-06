# -*- coding: utf-8 -*-
"""Oracle 开环分配器：离线全局最优解的执行端。

定位：分布式算法的**下界参照**，不是参赛算法。

设计（对应用户「开环执行全局最优」的反驳方案）：
- 初始化时按 active_tasks（= world.targets）指纹反查
  solver.py 算好的最优分配，得到本机器人的目标队列。
- choose_goal 只按队列吐目标，不看队友、不协商、不重规划分配。
- 不产生任何 allocation 消息（开环）。壳层仍会广播位置（publish_state），
  这是 RobotShell 职责，与分配器无关。

确定性共识：4 个机器人各自反查同一份 JSON，得到同一份分配，
互不通信也能各走各的那一份 —— 这正是「信息一致时无需通信」的机制演示。

运行（在 vendor/CV_MRTA_Benchmark 目录下）：

    PYTHONPATH=../../oracle_allocators PYTHONUTF8=1 \
    python3 -m known_visit_sim.run_trials \
        --scenario-file scen20.csv \
        --algorithm oracle_allocator:OracleAllocator \
        --comm-model ideal --out-dir out_oracle

JSON 路径默认取本目录 oracle_assignments.json，可用环境变量
ORACLE_ASSIGNMENTS 覆盖。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from known_visit_sim.algorithms.base import AllocatorBase
from known_visit_sim.core.types import AllocationDecision, Cell


DEFAULT_ASSIGNMENTS = Path(__file__).resolve().parent / "oracle_assignments.json"


class OracleAllocator(AllocatorBase):
    """离线最优分配的开环执行器。

    只做一件事：按 solver.py 预先算好的顺序，把属于自己的目标
    逐个吐给壳层。不协商、不改主意、不发消息。
    """

    name = "Oracle"

    def __init__(self, assignments_path: Optional[Path] = None) -> None:
        path = Path(assignments_path or os.environ.get("ORACLE_ASSIGNMENTS") or DEFAULT_ASSIGNMENTS)
        if not path.is_file():
            raise FileNotFoundError(
                "oracle_assignments.json 不存在，请先运行 solver.py。期望路径：%s" % path
            )
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)

        self._meta: Dict[str, Any] = payload.get("meta", {})
        # 指纹 -> trial 数据。指纹是目标坐标集合（与场景一一对应）。
        self._by_targets: Dict[frozenset, Dict[str, Any]] = {}
        for tid, trial in payload.get("trials", {}).items():
            key = frozenset(tuple(c) for c in trial["targets"])
            self._by_targets[key] = trial

        self._queue: List[Cell] = []
        self._predicted_length: Optional[int] = None
        self._trial_id: Optional[str] = None
        self._n_decisions: int = 0

    # ---------------------------------------------------------------- 初始化

    def initialize(self, robot: Any) -> None:
        # robot.py:61 已把 world.targets 拷进 active_tasks，此处可直接反查。
        key = frozenset(robot.active_tasks)
        trial = self._by_targets.get(key)
        if trial is None:
            raise RuntimeError(
                "场景指纹未命中 oracle_assignments.json，"
                "请确认 solver.py 的 --scenario-file 与本次仿真一致。"
                "active_tasks=%s" % sorted(key)
            )
        rid = str(robot.rid)
        routes = trial["assignment"]
        if rid not in routes:
            raise RuntimeError("assignment 缺少机器人 %s，routes=%s" % (rid, list(routes)))
        self._queue = [tuple(c) for c in routes[rid]]
        self._predicted_length = int(trial["route_lengths"][rid])
        self._trial_id = None
        # 从 timing 里反查 trial_id 不可靠，这里只记指纹命中即可。
        self._n_decisions = 0

    # ---------------------------------------------------------------- 决策入口

    def choose_goal(self, robot: Any) -> AllocationDecision:
        self._n_decisions += 1
        active: Set[Cell] = robot.active_tasks

        # 开环语义：严格按预排顺序，跳过已被他人意外完成的目标。
        goal: Optional[Cell] = None
        skipped = 0
        for cell in self._queue:
            if cell in active:
                goal = cell
                break
            skipped += 1

        return AllocationDecision(
            goal=goal,
            debug={
                "alg": self.name,
                "queue_len": len(self._queue),
                "skipped": skipped,
                "predicted_length": self._predicted_length,
                "n_decisions": self._n_decisions,
                "open_loop": True,
            },
        )

    def debug_state(self) -> Dict[str, Any]:
        return {
            "queue": [list(c) for c in self._queue],
            "predicted_length": self._predicted_length,
            "n_decisions": self._n_decisions,
        }
