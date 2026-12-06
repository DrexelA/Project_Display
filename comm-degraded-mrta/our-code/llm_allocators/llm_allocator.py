# -*- coding: utf-8 -*-
"""LLM 分配器：CV-MRTA 官方基准的 AllocatorBase 适配器。

两层结构（对应工作区规则 7：Mock 与真 LLM 分开报告）：

- LLMProxyAllocator：规则代理。决策用「最近贪心 + peer claim 避让」，
  通信协议与真 LLM 版完全一致（事件触发决策 + llm_claim 广播）。
  用途：零 API 成本验证接口、消息协议、统计管道。
  它的 allocator_time 是规则基线延迟（微秒级）。

- LLMAllocator：在 proxy 的协议骨架上，把 _decide 换成真实 LLM 调用。
  带上下文缓存（同 context 不重复调用，控制成本）、
  非法输出/超时 fallback 到贪心（保证仿真正常推进）、
  sidecar JSONL 落盘 token 与延迟（CSV 列固定，自定义指标走旁路）。

运行方式（在 vendor/CV_MRTA_Benchmark 目录下）：

    PYTHONPATH=../../llm_allocators PYTHONUTF8=1 \
    python3 -m known_visit_sim.run_trials \
        --scenario-file scen.csv \
        --algorithm llm_allocator:LLMProxyAllocator \
        --comm-model ideal --out-dir out_proxy

LLMAllocator 额外需要环境变量：
    LLM_MODEL      模型名（如 mimo-v2.6-pro）
    OPENAI_API_KEY API key
    OPENAI_BASE_URL 显式指定，避免被宿主环境劫持（F028 的坑）
    LLM_SIDECAR    sidecar JSONL 输出路径（可选，不设则不落盘）
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from known_visit_sim.algorithms.base import AllocatorBase
from known_visit_sim.core.types import AllocationDecision, Cell


def _manhattan(a: Cell, b: Cell) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


class LLMProxyAllocator(AllocatorBase):
    """规则代理版 LLM 分配器。

    模拟的 LLM 分配器形态：
    - 事件触发：只在 choose_goal 被壳层调用时决策（目标完成/失效后），
      对应真实场景中「一次决策一次 LLM 推理」。
    - 通信：每次改 claim 广播一条 llm_claim；收到 peer 的 claim 后避让。
      丢包由信道统一处理，proxy 不重发（与 CBAA 的 delta 语义一致：
      丢了的协调信息就是丢了，这正是实验要测的退化）。
    """

    name = "LLMProxy"

    def __init__(self) -> None:
        self._peer_claims: Dict[Cell, str] = {}
        self._my_claim: Optional[Cell] = None
        self._pending: List[Dict[str, Any]] = []
        # 决策计数：choose_goal 调用次数 = 模拟的 LLM 推理次数。
        # CSV 的 allocator_calls 列会自动统计，这里冗余一份供 debug_state。
        self.n_decisions: int = 0

    # ------------------------------------------------------------ 决策入口

    def choose_goal(self, robot: Any) -> AllocationDecision:
        self.n_decisions += 1
        goal = self._decide(robot)
        if goal is not None:
            self._claim(robot, goal)
        return AllocationDecision(
            goal=goal,
            debug={
                "alg": self.name,
                "peer_claims_known": len(self._peer_claims),
                "n_decisions": self.n_decisions,
            },
        )

    def _decide(self, robot: Any) -> Optional[Cell]:
        """返回下一个目标格。子类（真 LLM 版）覆写此方法。"""
        active = sorted(robot.active_tasks)
        if not active:
            return None
        claimed_by_peers = {
            cell for cell, rid in self._peer_claims.items() if rid != robot.rid
        }
        free = [c for c in active if c not in claimed_by_peers]
        # 全部被 peer claim 时仍选最近的：重复访问会被指标惩罚，
        # 但返回 None 会触发 stall 恢复，代价更高。
        pool = free if free else active
        return min(pool, key=lambda c: (_manhattan(robot.pos, c), c))

    # ------------------------------------------------------------ 通信协议

    def _claim(self, robot: Any, goal: Cell) -> None:
        if self._my_claim == goal:
            return
        self._my_claim = goal
        self._pending.append(
            {
                "type": "llm_claim",
                "cell": [goal[0], goal[1]],
                "claimer": robot.rid,
            }
        )

    def make_messages(self, robot: Any) -> List[Dict[str, Any]]:
        """壳层周期性调用（robot.py:537）：返回待发送 payload 并清空队列。"""
        payloads = self._pending
        self._pending = []
        return payloads

    def handle_message(self, robot: Any, message: Any) -> None:
        """自定义 category 走这里（robot.py:200），收到的是 Message 对象。"""
        if getattr(message, "category", None) != "llm_claim":
            return
        payload = getattr(message, "payload", None) or {}
        if payload.get("claimer") == robot.rid:
            return
        cell_raw = payload.get("cell")
        try:
            cell = (int(cell_raw[0]), int(cell_raw[1]))
        except (TypeError, IndexError, ValueError):
            return
        self._peer_claims[cell] = str(payload.get("claimer"))

    # ------------------------------------------------------------ 状态维护

    def initialize(self, robot: Any) -> None:
        self._peer_claims = {}
        self._my_claim = None
        self._pending = []
        self.n_decisions = 0

    def on_task_set_changed(self, robot: Any) -> bool:
        active: Set[Cell] = set(robot.active_tasks)
        self._peer_claims = {
            c: r for c, r in self._peer_claims.items() if c in active
        }
        if self._my_claim is not None and self._my_claim not in active:
            self._my_claim = None
        return True

    def recover_stalled_allocation(self, robot: Any) -> bool:
        """stall 恢复：清空本地协调状态，让下一次决策重新开始。"""
        self._peer_claims = {}
        self._my_claim = None
        return True

    def debug_state(self) -> Dict[str, Any]:
        return {
            "n_decisions": self.n_decisions,
            "peer_claims": len(self._peer_claims),
            "my_claim": self._my_claim,
        }


class LLMAllocator(LLMProxyAllocator):
    """真实 LLM 分配器：_decide 换成 LLM 推理，协议骨架继承 proxy。

    成本控制（工作区规则 02）：
    - 缓存：同一 (位置, 活跃任务集, peer claim 集) 不重复调用。
    - 失败即 fallback 到 proxy 贪心，不重试（仿真不能卡在 API 上）。
    - sidecar JSONL 记录每次真实调用的 token 与墙钟。
    """

    name = "LLM"

    def __init__(self) -> None:
        super().__init__()
        self._cache: Dict[Any, Optional[Cell]] = {}
        self._client = None
        self.n_api_calls: int = 0
        self.n_cache_hits: int = 0
        self.n_fallbacks: int = 0
        self.total_tokens: int = 0
        self._sidecar_path = os.getenv("LLM_SIDECAR") or None
        self._last_error: str = ""

    # ------------------------------------------------------------ LLM 决策

    def _decide(self, robot: Any) -> Optional[Cell]:
        active = frozenset(robot.active_tasks)
        if not active:
            return None

        key = (tuple(robot.pos), active, frozenset(self._peer_claims.items()))
        if key in self._cache:
            self.n_cache_hits += 1
            cached = self._cache[key]
            if cached in active:
                self._record_sidecar(robot, cache_hit=True, latency_ms=0.0,
                                     prompt_tokens=0, completion_tokens=0,
                                     fallback=False)
                return cached

        started = time.perf_counter()
        goal, usage, ok = self._ask_llm(robot, active)
        latency_ms = (time.perf_counter() - started) * 1000.0

        fallback = False
        if goal is None:
            self.n_fallbacks += 1
            fallback = True
            goal = super()._decide(robot)  # 贪心 fallback，保证仿真推进

        self._cache[key] = goal
        self._record_sidecar(
            robot,
            cache_hit=False,
            latency_ms=latency_ms,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            fallback=fallback,
            ok=ok,
        )
        return goal

    def _ask_llm(
        self, robot: Any, active: frozenset
    ) -> Tuple[Optional[Cell], Dict[str, int], bool]:
        """调 LLM 选目标。返回 (goal, usage, ok)；任何失败都返回 (None, {}, False)。"""
        try:
            client = self._get_client()
        except Exception:
            return None, {}, False

        cells = sorted(active)
        claims = {
            str(c): r for c, r in self._peer_claims.items() if r != robot.rid
        }
        prompt = (
            f"You are one robot in a team visiting known target cells on a "
            f"{robot.grid_size}x{robot.grid_size} grid.\n"
            f"Your id: {robot.rid}. Your position: {list(robot.pos)}.\n"
            f"Unvisited target cells: {[list(c) for c in cells]}\n"
            f"Cells claimed by teammates (avoid if possible): {claims}\n"
            f"Pick the single cell YOU should visit next. "
            f"Prefer near cells not claimed by teammates.\n"
            f'Reply with JSON only: {{"goal": [x, y]}}'
        )

        # F028/F032：MiMo 默认开 thinking，reasoning token 挤占 max_tokens
        # 会导致 content 为空（finish_reason=length）。分配决策输出短，
        # 默认关 thinking（与 SMART-LLM 口径一致）；LLM_THINKING=1 可开启
        # 作为单变量实验，开启时 max_tokens 必须放大。
        thinking = os.getenv("LLM_THINKING") == "1"
        max_tokens = 2000 if thinking else 128

        try:
            resp = client.chat.completions.create(
                model=os.getenv("LLM_MODEL", "mimo-v2.6-pro"),
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
                max_tokens=max_tokens,
                timeout=30.0,
                extra_body={"thinking": {"type": "enabled" if thinking else "disabled"}},
            )
            text = resp.choices[0].message.content or ""
            usage = {
                "prompt_tokens": getattr(resp.usage, "prompt_tokens", 0) or 0,
                "completion_tokens": getattr(resp.usage, "completion_tokens", 0) or 0,
            }
            self.n_api_calls += 1
            self.total_tokens += usage["prompt_tokens"] + usage["completion_tokens"]
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {exc}"
            return None, {}, False

        goal = self._parse_goal(text, active)
        if goal is None:
            self._last_error = f"parse_fail: {text[:120]!r}"
        return goal, usage, goal is not None

    @staticmethod
    def _parse_goal(text: str, active: frozenset) -> Optional[Cell]:
        """从 LLM 输出提取 goal 并校验合法性；不合法返回 None。"""
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            data = json.loads(text[start : end + 1])
            goal_raw = data["goal"]
            goal = (int(goal_raw[0]), int(goal_raw[1]))
        except (KeyError, TypeError, ValueError, IndexError, json.JSONDecodeError):
            return None
        return goal if goal in active else None

    def _get_client(self):
        if self._client is None:
            from openai import OpenAI  # 延迟导入，proxy 模式不需要

            # F028 坑一：宿主会把 OPENAI_BASE_URL 注入成生图端点，
            # 必须用独立变量 LLM_BASE_URL，默认值硬编码 MiMo 端点。
            self._client = OpenAI(
                api_key=os.getenv("LLM_API_KEY") or os.getenv("MIMO_API_KEY"),
                base_url=os.getenv(
                    "LLM_BASE_URL", "https://token-plan-cn.xiaomimimo.com/v1"
                ),
            )
        return self._client

    # ------------------------------------------------------------ 统计落盘

    def _record_sidecar(
        self,
        robot: Any,
        cache_hit: bool,
        latency_ms: float,
        prompt_tokens: int,
        completion_tokens: int,
        fallback: bool,
        ok: bool = True,
    ) -> None:
        if not self._sidecar_path:
            return
        row = {
            "algorithm": self.name,
            "rid": robot.rid,
            "cache_hit": cache_hit,
            "latency_ms": round(latency_ms, 3),
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "fallback": fallback,
            "ok": ok,
            "n_api_calls": self.n_api_calls,
            "n_fallbacks": self.n_fallbacks,
            "error": self._last_error,
        }
        self._last_error = ""
        try:
            with open(self._sidecar_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError:
            pass  # 统计失败不阻塞仿真
