# -*- coding: utf-8 -*-
"""场景输入构造：把择日请求结构化成各模型要用的指令（prompt 构造层）。

职责：
  - build_user_prompt(request, model)：针对单个模型构造用户侧提示词，明确输出契约与要求。
  - build_system_prompt(request)：构造系统侧提示词，说明输出 schema、可靠性与边界。
  - build_request(request)：把用户请求归一化为结构化 dict（含建议/兜底模型、系统提示）。

契约口径见 output_contract.JSON_SCHEMA。所有提示词必须把输出契约写清，
否则模型可能产生不可校验的结构化输出，从而触发降级与校验告警。
"""
import json
from typing import Dict, Optional

from llm_config import DEFAULT_MODEL, REASONING_MODEL
from output_contract import JSON_SCHEMA


def _json_default(obj):
    """把 typing 泛型（如 List[str]）序列化为 JSON 可解析形式，兼容 Python 3.13。

    口径：dict/list/str/int/float/bool 直接透传；泛型对象的 __args__ 展开成列表；
    其余兜底为字符串。保证 JSON_SCHEMA 等契约可被 json.dumps 安全序列化，
    避免 3.13 下 typing.List 等泛型别名抛 TypeError。
    """
    if isinstance(obj, (dict, list, str, int, float, bool)):
        return obj
    if isinstance(obj, (list, tuple)):
        return [_json_default(v) for v in obj]
    if isinstance(obj, dict):
        return {str(k): _json_default(v) for k, v in obj.items()}
    # 泛型别名（typing.List[str] / typing.Dict[str, int] 等）
    try:
        origin = getattr(obj, "__origin__", None)
        args = getattr(obj, "__args__", None)
        if origin is not None and args:
            return [_json_default(a) for a in args]
    except Exception:
        pass
    return str(obj)


def build_request(request: Dict) -> Dict:
    """归一化请求，确保各模块都能直接拿到所需字段。

    除原请求字段外，补充：
    - prompt：面向模型构造的完整用户指令（含场景/时刻/四柱/输出契约要求）；
    - system_prompt：系统侧提示词（含输出契约要求与可靠性约束）。
    - prompt_source：生成来源，便于可观测性追溯。
    """
    if not isinstance(request, dict):
        raise ValueError("request 须为 dict")
    scene = request.get("scene", "")
    date = request.get("date", "")
    hour = request.get("hour", "")
    pillars = request.get("pillars", {})
    system = request.get("system_prompt") or (
        "你是择日系统的多模型分析助手，请按输出契约严格结构化回答。")
    parts = [
        "【场景】%s" % scene,
        "【用事】%s" % date,
        "【时刻】%s" % hour,
        "【四柱（事主/日课）】%s" % json.dumps(pillars, ensure_ascii=False),
        "【输出契约】必须返回严格 JSON，字段如下：",
        json.dumps(JSON_SCHEMA, ensure_ascii=False, indent=2, default=_json_default),
        "要求：",
        "1. 所有字段必须为合法 JSON，不得臆造或省略。",
        "2. analysis 需结合四柱、场景模板与（可选）模型分析结果，给出 summary/key_points/risks/suggestions。",
        "3. confidence.score 必须是 0~1 的数值，note 写明所用模型与降级情况。",
        "4. 模型输出与输入不一致时，明确在 pillar_check 中标注一致性=false，不要擅自修改输入。",
        "5. 不要输出任何非 JSON 文本，也不要输出额外说明段落。",
    ]
    if request.get("reason"):
        parts.append("【用事说明】%s" % request["reason"])
    prompt = "\n".join(parts)
    return {
        **request,
        "models": request.get("models") or [DEFAULT_MODEL, DEFAULT_MODEL],
        "system_prompt": system,
        "prompt": prompt,
        "json_schema": JSON_SCHEMA,
        "fallback_model": request.get("fallback_model") or DEFAULT_MODEL,
        "reason": request.get("reason") or "",
        "prompt_source": "build_request",
    }


def build_user_prompt(request: Dict, model: str) -> str:
    """构造针对单个模型的用户提示词（基于 build_request 的 prompt 字段）。"""
    return build_request(request)["prompt"]


def build_system_prompt(request: Dict) -> str:
    """构造系统侧提示词：明确输出契约、可靠性要求与边界约束。"""
    req = build_request(request)
    schema_str = json.dumps(req["json_schema"], ensure_ascii=False, indent=2,
                             default=_json_default)
    return (
        "你是择日系统的多模型分析助手。你需要严格、严谨、结构化地完成以下任务，不得臆造，"
        "不得用西式术语替代传统判语。核心约束：\n"
        "1. 只输出 JSON，字段与 JSON_SCHEMA 完全一致，解析失败即降级，不静默跳过。\n"
        "2. analysis 需结合四柱与场景模板综合给出，summary/key_points/risks/suggestions 非空。\n"
        "3. confidence.score 为 0~1 的数值；note 如实说明所用模型、是否降级、是否兜底。\n"
        "4. 结构核验：若模型输出与输入四柱不一致，在 pillar_check.一致性 置 false，不得伪造一致。\n"
        "5. 遇到解析异常或模型不可用，必须在 degraded/fallback_used 与 reasons 中显式标注，并降级到确定性规则。\n"
        "6. 只输出 JSON 本身，不要附带任何解释文字、前后缀或额外说明。\n"
        "输出契约（JSON）：\n%s" % schema_str
    )
