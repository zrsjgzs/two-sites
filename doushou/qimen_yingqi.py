"""奇门应期裁决模块（M4 人和 / 应期）。

定位：单层裁决。接收「已排好的盘面」（main.py 的 qimen_paipan 返回结构）+ 日干，
      从盘面提取日干宫的门/星/神吉凶及全局空亡/伏吟/五不遇/格局，输出奇门维度得分(0-100)。

不负责排盘本身（排盘由 qimen_paipan 引擎完成，P5 裁决层负责编排：先排盘→再喂本模块）。

吉凶标准来源：data/qimen_symbols.json（九星/八门/八神吉凶）、data/qimen_patterns.json（格局吉凶）。
"""
import json
import os

_HERE = os.path.dirname(__file__)
_SYMBOLS = json.load(open(os.path.join(_HERE, "data", "qimen_symbols.json"), encoding="utf-8"))
_PATTERNS = json.load(open(os.path.join(_HERE, "data", "qimen_patterns.json"), encoding="utf-8"))

# 名 → 吉凶
_MEN_JX = {x["名"]: x.get("吉凶", "平") for x in _SYMBOLS["八门"]}
_STAR_JX = {x["名"]: x.get("吉凶", "平") for x in _SYMBOLS["九星"]}
_SHEN_JX = {x["名"]: x.get("吉凶", "平") for x in _SYMBOLS["八神"]}
# 三吉门 / 八神吉凶分组（用于附加提示）
_JI_MEN = {"开门", "休门", "生门"}
_JI_SHEN = {"值符", "太阴", "六合", "九地", "九天"}


def _score(jx):
    """吉凶字符串 → 分值。大吉+15 吉+10 平/中0 凶-10 大凶-15。"""
    if not jx:
        return 0
    s = str(jx)
    if "大吉" in s:
        return 15
    if "吉" in s:
        return 10
    if "大凶" in s:
        return -15
    if "凶" in s:
        return -10
    return 0


def _find_rigan_palace(board, rigan):
    """在盘面中定位日干落宫：优先天盘干，否则地盘干。"""
    for cell in board:
        if cell.get("天盘干") == rigan:
            return cell
    for cell in board:
        if cell.get("地盘干") == rigan:
            return cell
    return None


def qimen_yingqi(paipan_result, rigan=None):
    """奇门应期裁决。

    参数：
      paipan_result : main.py qimen_paipan 的返回 dict（含 '盘面'/'空亡'/'伏吟'/'五不遇时'/'格局提示'）
      rigan         : 日干（如 '甲'）。None 时跳过日干宫判定，仅做全局项。
    返回 dict：
      { 得分, 等级, 日干落宫, 日干宫门星神, 理由[], 备注 }
    """
    board = paipan_result.get("盘面", [])
    base = 50
    reasons = []

    # ---- 日干宫 门/星/神 ----
    rg = None
    if rigan:
        rg = _find_rigan_palace(board, rigan)
    if rg:
        men = rg.get("八门")
        star = (rg.get("天盘星") or "").replace("(禽)", "")
        shen = rg.get("八神")
        men_s = _score(_MEN_JX.get(men))
        star_s = _score(_STAR_JX.get(star))
        shen_s = _score(_SHEN_JX.get(shen))
        base += men_s + star_s + shen_s
        reasons.append(f"日干[{rigan}]落{rg['宫名']}：门={men}({_MEN_JX.get(men)},{men_s:+d}) "
                       f"星={star}({_STAR_JX.get(star)},{star_s:+d}) 神={shen}({_SHEN_JX.get(shen)},{shen_s:+d})")
        # 空亡减分（事体落空）
        kong_gongs = {g["宫"] for g in board if g["宫名"] in paipan_result.get("空亡", {}).get("落宫", [])}
        if rg["宫"] in kong_gongs:
            base -= 10
            reasons.append("日干宫逢空亡：事体落空，减10")
    else:
        reasons.append("未提供日干或盘面无日干落宫：跳过日干宫判定")

    # ---- 开门/生门 临宫提示（事业/财，附加）----
    for target in ("开门", "生门"):
        for cell in board:
            if cell.get("八门") == target:
                sj = _score(_STAR_JX.get((cell.get("天盘星") or "").replace("(禽)", "")))
                if sj >= 10:
                    base += 3
                    reasons.append(f"{target}临{cell['宫名']}且星吉(+3)")
                break

    # ---- 全局：伏吟 ----
    if paipan_result.get("伏吟"):
        base -= 8
        reasons.append("伏吟局：主迟滞反复，减8")

    # ---- 全局：五不遇时 ----
    if paipan_result.get("五不遇时"):
        base -= 12
        reasons.append("五不遇时：时干克日干，凶，减12")

    # ---- 全局：格局提示 ----
    for h in paipan_result.get("格局提示", []):
        jx = h.get("吉凶")
        if jx == "吉":
            base += 5
            reasons.append(f"格局[{h.get('格局')}]吉(+5)")
        elif jx == "凶":
            base -= 5
            reasons.append(f"格局[{h.get('格局')}]凶(-5)")

    base = max(0, min(100, base))
    if base >= 70:
        grade = "上吉"
    elif base >= 55:
        grade = "吉"
    elif base >= 40:
        grade = "平"
    else:
        grade = "凶"

    return {
        "得分": base,
        "等级": grade,
        "日干落宫": rg["宫名"] if rg else None,
        "日干宫门星神": (rg.get("八门"), (rg.get("天盘星") or "").replace("(禽)", ""), rg.get("八神")) if rg else None,
        "理由": reasons,
        "备注": "奇门单层裁决（人和/应期）；排盘由 qimen_paipan 引擎完成；吉凶标准取自 qimen_symbols/patterns。",
    }


def qimen_verdict(grade: str = None, score: int = None) -> str:
    """奇门吉凶二元映射（三系统矩阵裁决·奇门输入端）。

    依据 qimen_yingqi 等级体系：上吉/吉→吉；平→平；凶→凶。
    仅作映射，不动既有评分逻辑。
    """
    if grade is not None:
        if grade in ("上吉", "吉"):
            return "吉"
        if grade == "凶":
            return "凶"
        return "平"
    if score is not None:
        if score >= 55:
            return "吉"
        if score < 40:
            return "凶"
        return "平"
    return "平"


if __name__ == "__main__":
    # 最小自测：构造一个「日干甲落坎一宫，临休门/天辅/值符」的吉局
    demo = {
        "盘面": [{"宫": 1, "宫名": "坎一", "天盘干": "甲", "地盘干": "戊",
                  "天盘星": "天辅", "八门": "休门", "八神": "值符"}],
        "空亡": {"落宫": []}, "伏吟": False, "五不遇时": None, "格局提示": [],
    }
    print(qimen_yingqi(demo, "甲"))
