"""P7 裁决大脑：把结构化裁决结果喂给大模型，产出综合裁量 + 人话解释 + 风险提示。

定位：坐在规则打分之上，不替代规则、不修改/臆造任何分数，只解释数据支持的结论。
默认用推理模型 glm-4.7-flash（REASONING_MODEL），综合裁量更强。
"""
import json

from llm_config import REASONING_MODEL, DEFAULT_MODEL
from llm_client import chat

_SYSTEM = (
    "你是资深民事择吉参谋（裁决大脑）。基于给定的结构化裁决数据做综合裁量与人话解释。"
    "铁律：①不得修改或臆造任何分数、维度、否决项；②只解释数据支持的结论；"
    "③语言通俗，说人话不甩术语；④必须给出风险提示与可操作的改期方向。"
    "⚠️ 这是传统民俗/术数文化，仅供研究参考，无科学依据，结论须如实标注此边界。"
)


def explain(judge_result, focus=None, model=DEFAULT_MODEL):
    """judge_result: hecan.judge_candidate 的输出。focus: 用户特别关注（可选）。

    默认用无限流的 glm-4-flash；遇 429 限流自动降级到 glm-4.7-flash 重试一次。
    返回 {解读, 推理, 模型, error}。
    """
    c = judge_result.get("候选日", {})
    lines = [
        f"场景：{c.get('场景')}",
        f"候选日：{c.get('日期')} 时辰 {c.get('时辰')} 坐山 {c.get('坐山') or '未定'}",
        f"日课四柱：{json.dumps(c.get('日课四柱', {}), ensure_ascii=False)}",
        f"综合推荐度：{judge_result.get('综合推荐度')}（等级 {judge_result.get('等级')}）",
        f"裁决：{judge_result.get('裁决')}",
    ]
    if judge_result.get("否决项"):
        lines.append("铁定律否决项：" + "；".join(judge_result["否决项"]))
    lines.append("五维得分：" + json.dumps(judge_result.get("维度得分", {}), ensure_ascii=False))
    lines.append("权重：" + json.dumps(judge_result.get("权重", {}), ensure_ascii=False))
    lines.append("规则理由：" + "；".join(judge_result.get("理由", [])))
    _dims = judge_result.get("维度得分", {})
    if _dims:
        _lo = min(_dims, key=_dims.get)
        _hi = max(_dims, key=_dims.get)
        lines.append(f"（规则归因）拖累维度={_lo}({_dims[_lo]})；加分维度={_hi}({_dims[_hi]})；"
                     "分数越高越吉、50 为中性")
    if focus:
        lines.append(f"用户特别关注：{focus}")
    user = "\n".join(lines) + \
        "\n\n请按以下四点输出（简洁）：①一句话结论；②五维要点解读（哪维拖累、哪维加分）；" \
        "③风险提示；④若要改期，往哪个方向挑（换坐山/换时辰/换更吉的值日宿/避开何煞）。" \
        "注意：拖累/加分维度请直接引用上方『规则归因』，不要自行改判；不得臆造或修改任何分数。"

    r = chat(user, system_prompt=_SYSTEM, model=model)
    if r["error"] and ("429" in r["error"] or "Too Many" in r["error"]):
        alt = REASONING_MODEL if model != REASONING_MODEL else DEFAULT_MODEL
        r = chat(user, system_prompt=_SYSTEM, model=alt)
    return {"解读": r["content"], "推理": r["reasoning"], "模型": r["model"], "error": r["error"]}


if __name__ == "__main__":
    from hecan import judge_candidate
    j = judge_candidate("2026-11-08", scene="兴工", shan="艮", hour="09:00")
    ex = explain(j, focus="工程赶工期，能否用这天？")
    print("模型:", ex["模型"], "| error:", ex["error"])
    print("解读:\n", ex["解读"])
