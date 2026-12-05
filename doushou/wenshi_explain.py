"""P7 裁决大脑·问事解答：把结构化问事占断喂给大模型，产出综合裁量 + 人话解释。

定位：坐在规则占断之上，不替代规则、不修改/臆造任何分数与结论，只解释数据支持的结论。
默认用无限流的 glm-4-flash；遇 429 限流自动降级到 glm-4.7-flash 重试一次。
"""
import json

from llm_config import REASONING_MODEL, DEFAULT_MODEL
from llm_client import chat

_SYSTEM = (
    "你是资深奇门问事参谋（裁决大脑）。基于给定的结构化占断数据做综合裁量与人话解释。"
    "铁律：①不得修改或臆造任何分数、用神落宫、结论；②只解释数据支持的结论；"
    "③语言通俗，说人话不甩术语；④必须给出可操作的建议方向（宜攻/宜守/宜待何时类方向）。"
    "⚠️ 这是传统民俗/术数文化，仅供研究参考，无科学依据，结论须如实标注此边界；"
    "不得产出任何医疗、投资、法律等专业建议。"
)


def explain(wenshi_result, focus=None, model=DEFAULT_MODEL):
    """wenshi_result: wenshi.wenshi 的输出。focus: 用户特别关注（可选）。
    返回 {解读, 推理, 模型, error}。
    """
    zhan = wenshi_result.get("占断", {})
    lines = [
        f"问题：{wenshi_result.get('问题')}",
        f"事类：{wenshi_result.get('事类')}（用神：{wenshi_result.get('用神说明')}）",
        f"起局：{json.dumps(wenshi_result.get('起局', {}), ensure_ascii=False)}",
        f"综合推荐度：{zhan.get('综合推荐度')}",
        f"规则结论：{zhan.get('结论')}",
    ]
    if zhan.get("日干落宫"):
        lines.append(f"日干落宫：{zhan['日干落宫']}")
    if wenshi_result.get("用神落宫"):
        _ys = wenshi_result["用神落宫"]
        lines.append("用神落宫：" + json.dumps(_ys, ensure_ascii=False))
        _hi = max(_ys, key=lambda x: x["分"])
        _lo = min(_ys, key=lambda x: x["分"])
        lines.append(f"（规则归因）最吉用神={_hi['用神']}({_hi['落宫']},{_hi['分']})；"
                     f"最凶用神={_lo['用神']}({_lo['落宫']},{_lo['分']})；"
                     "分数越高越吉、50 为中性")
    lines.append("规则理由：" + "；".join(wenshi_result.get("理由", [])))
    lines.append("（规则口径）分数越高越吉、50 为中性；结论分界：≥65 吉 / ≥50 平 / <50 凶")
    if focus:
        lines.append(f"用户特别关注：{focus}")
    user = "\n".join(lines) + \
        "\n\n请按以下四点输出（简洁）：①一句话解答（直接回答用户的问题）；" \
        "②用神宫门星神要点解读（哪象吉利、哪象不利）；③风险提示；" \
        "④行动建议（宜攻/宜守/宜缓，具体可操作的一两步）。" \
        "注意：结论请直接引用上方『规则结论』，不要自行改判；不得臆造或修改任何分数。"

    r = chat(user, system_prompt=_SYSTEM, model=model)
    if r["error"] and ("429" in r["error"] or "Too Many" in r["error"]):
        alt = REASONING_MODEL if model != REASONING_MODEL else DEFAULT_MODEL
        r = chat(user, system_prompt=_SYSTEM, model=alt)
    return {"解读": r["content"], "推理": r["reasoning"], "模型": r["model"], "error": r["error"]}


if __name__ == "__main__":
    from wenshi import wenshi
    r = wenshi("我最近财运如何，适合投资吗", "2026-11-08", "09:00")
    ex = explain(r)
    print("模型:", ex["模型"], "| error:", ex["error"])
    print("解读:\n", ex["解读"])
