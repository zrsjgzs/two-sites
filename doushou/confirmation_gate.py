# -*- coding: utf-8 -*-
"""用户确认门（ConfirmationGate）。

职责：
  择日决策产出后，须由用户确认后方可进入终判（正式定稿）。本模块提供：
  - should_confirm(merged, request)：判定是否应当向用户确认。
    默认策略：默认需要确认（返回 True），除非 request 显式提供 confirm/satisfy 开关
    或 explicit=false 等显式标记，否则返回 False 表示「不自动推进，仅展示待确认」。
  - 提供多种确认策略，便于适配不同使用场景：
      * auto: 默认自动推进（返回 False 的评审流程）
      * manual: 仅提示用户（不自动推进，wait 才确认）
      * require: 必须显式满足条件后继续（判断是否应进入终判）。

设计原则：AI 只做辅助增强，终判以 hecan 两级制为准；确认门是前置闸门，
不代替已定稿的裁决，也不把风险静默吞掉。
"""
from typing import Dict, Optional


class ConfirmationGate:
    """用户确认门。"""

    def __init__(self, strategy: str = "auto", require_conditions: Optional[dict] = None):
        # strategy ∈ auto / manual / require
        self.strategy = strategy
        # require_conditions：当 strategy=require 时，进入终判的显式条件（dict）
        self.require_conditions = require_conditions or {}

    def should_confirm(self, merged: Dict, request: Dict) -> bool:
        """判定是否应向用户确认。

        规则：
        - strategy=manual：始终需要确认（除非 request 显式 flag=skip 且需要原因）。
        - strategy=auto：默认需要确认；显式 flag=skip 才跳过。
        - strategy=require：仅在满足 require_conditions 时才返回 True（即应继续）。
        """
        flag = request.get("flag") or request.get("confirm") or "auto"
        if self.strategy == "require":
            # require：进入终判需显式满足条件；require_conditions 为空即视为无附加条件，
            # 满足则继续（等价于「无条件即可继续」）。
            return bool(self.require_conditions.get("require", True))
        if flag == "skip":
            return False
        # auto/manual 默认需确认
        return True
