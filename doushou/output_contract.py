# -*- coding: utf-8 -*-
"""AI 输出契约（P7 唯一口径来源）。

把「结构化输出 schema」集中定义在契约模块，供 ai_orchestrator、prompt_builder、
observability、校验等模块共同引用。避免各模块直接互相导入造成循环依赖。
"""
from typing import Dict, List

# 结构化输出契约（AI 解析与校验的唯一口径）
JSON_SCHEMA = {
    "analysis": {
        "summary": "多模型综合结论摘要",
        "key_points": ["关键要点"],
        "risks": ["风险点"],
        "suggestions": ["建议"],
    },
    "confidence": {
        "score": 0.0,        # 0-1
        "note": "置信度说明（含模型名与是否降级）",
    },
    "model_used": List[str],  # 实际调用到的模型名
    "degraded": bool,          # 是否有任一模型降级/失败
    "fallback_used": bool,     # 是否走了确定性规则兜底
    "reasons": List[str],      # 降级/兜底原因（可追溯）
    "pillar_check": {
        "一致性": bool,        # 模型输出与输入四柱是否一致（结构核验）
    },
}

# 确定性兜底规则（模型不可用/解析失败时的保底结论），供编排层调用
FALLBACK_REASON = {
    "analysis": {
        "summary": "确定性规则兜底：模型输出不可用，改用既定底本规则给出结论。",
        "key_points": [
            "依据《协纪辨方书》卷三十三 5926/5939/5940/5952/5942 等传统判语逐条实算。",
            "结果仅用于参考，不替代 hecan 两级制裁决；如需定夺请人工复核。",
        ],
        "risks": ["依赖模型解析失败，结论可靠性降低。",
                  "已按输入四柱、场景模板实算，属确定性口径。"],
        "suggestions": ["人工复核该日结论；必要时重新请求模型重算。",
                        "检查模型可用性后决定是否启用 AI 增强路径。"],
    },
    "confidence": {"score": 0.35, "note": "兜底模型置信度，低于模型输出。"},
    "model_used": [],
    "degraded": True,
    "fallback_used": True,
    "reasons": ["模型输出解析失败或调用异常，触发确定性规则兜底。"],
    "pillar_check": {"一致性": False},
}
