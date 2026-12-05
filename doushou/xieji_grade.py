# -*- coding: utf-8 -*-
"""《协纪》六档等第仲裁层（协纪·核心灵魂）。

权威来源：pyLunarCalendar `lunar.py` `getTodayThingLevel()` 实测逻辑
（《钦定协纪辨方书》卷十一铺注条例「先依用事次第察其所宜忌，次按宜忌，较量其凶吉之轻重，以定去取」）。

计算链：
  当日凶煞 × 月建 → 查 badGodDic 取等第（取最高 l 0..5）→ 遇德与否 → 四档取舍结论。

设计纪律（净增，不动既有行为）：
  - 输入沿用 `xieji_shensha.compute_day_shensha()` 的输出（吉神/凶煞/建除），不改动其返回。
  - 不臆造未实算之神：本仓未算的「六合/长生/德大会」等，条件不予触发，自然降档（诚实边界）。
  - 铺注条例「德神解凶」细则（德合/赦愿/月恩/四相/时德日不注忌若干事类）仅以「遇德解凶」体现于取舍，
    逐事类细则表为待补项（见本文件底部说明）。
"""
from typing import Dict, List, Optional


# ============================ 六档等第 ============================
# 0=上 … 5=下下；-1=无（当日无 badGodDic 命中）。
LEVEL_DIC = {
    0: "上：吉足胜凶，从宜不从忌。",
    1: "上次：吉足抵凶，遇德从宜不从忌，不遇从宜亦从忌。",
    2: "中：吉不抵凶，遇德从宜不从忌，不遇从忌不从宜。",
    3: "中次：凶胜于吉，遇德从宜亦从忌，不遇从忌不从宜。",
    4: "下：凶又逢凶，遇德从忌不从宜，不遇诸事皆忌。",
    5: "下下：凶叠大凶，遇德亦诸事皆忌。（卯酉月，灾煞遇月破、月厌，月厌遇灾煞、月破）",
    -1: "无",
}

# 四档取舍结论
THING_LEVEL_DIC = {0: "从宜不从忌", 1: "从宜亦从忌", 2: "从忌不从宜", 3: "诸事皆忌"}

# 等第 → 终选（取日课贴五值）：从宜→可用，从忌→参考，诸事皆忌→排除
DENGDI_TO_ZHONGXUAN = {
    "从宜不从忌": "推荐",
    "从宜亦从忌": "可用",
    "从忌不从宜": "参考",
    "诸事皆忌": "排除",
}


# ============================ badGodDic（凶煞 × 月建 + 附加神煞 → 等第） ============================
# 移植自 pyLunarCalendar `lunar.py` 实测原表。每项结构：(月支pattern, [附加神煞], 等第)。
# 命中条件：当日「月支 ∈ pattern」且「附加神煞之一也在当日神煞集合」→ 计该等第；取最高者。
# 注：原表 '已亥'（月厌）、'寅申已亥'（大时）为 '巳' 之讹写，本仓月支用正字『巳』，
#     故归一为『巳』以使 `月支 in pattern` 能命中；此为对齐本仓数据的必要修正。
BAD_GOD_DIC = {
    "平日": [
        ("亥", ["相日", "时德", "六合"], 0),
        ("巳", ["相日", "六合", "月刑"], 1),
        ("申", ["相日", "月害"], 2),
        ("寅", ["相日", "月害", "月刑"], 3),
        ("卯午酉", ["天吏"], 3),
        ("辰戌丑未", ["月煞"], 4),
        ("子", ["天吏", "月刑"], 4),
    ],
    "收日": [
        ("寅申", ["长生", "六合", "劫煞"], 0),
        ("巳亥", ["长生", "劫煞"], 2),
        ("辰未", ["月害"], 2),
        ("子午酉", ["大时"], 3),
        ("丑戌", ["月刑"], 3),
        ("卯", ["大时"], 4),
    ],
    "闭日": [
        ("子午卯酉", ["王日"], 3),
        ("辰戌丑未", ["官日", "天吏"], 3),
        ("寅申巳亥", ["月煞"], 4),
    ],
    "劫煞": [
        ("寅申", ["长生", "六合"], 0),
        ("辰戌丑未", ["除日", "相日"], 1),
        ("巳亥", ["长生", "月害"], 2),
        ("子午卯酉", ["执日"], 3),
    ],
    "灾煞": [
        ("寅申巳亥", ["开日"], 1),
        ("辰戌丑未", ["满日", "民日"], 2),
        ("子午", ["月破"], 4),
        ("卯酉", ["月破", "月厌"], 5),
    ],
    "月煞": [
        ("卯酉", ["六合", "危日"], 1),
        ("子午", ["月害", "危日"], 3),
    ],
    "月刑": [
        ("巳", ["平日", "六合", "相日"], 1),
        ("寅", ["相日", "月害", "平日"], 3),
        ("辰酉亥", ["建日"], 3),
        ("子", ["平日", "天吏"], 4),
        ("卯", ["收日", "大时", "天破"], 4),
        ("未申", ["月破"], 4),
        ("午", ["月建", "月厌", "德大会"], 4),
    ],
    "月害": [
        ("卯酉", ["守日", "除日"], 2),
        ("丑未", ["执日", "大时"], 2),
        ("巳亥", ["长生", "劫煞"], 2),
        ("申", ["相日", "平日"], 2),
        ("子午", ["月煞"], 3),
        ("辰戌", ["官日", "闭日", "天吏"], 3),
        ("寅", ["相日", "平日", "月刑"], 3),
    ],
    "月厌": [
        ("寅申", ["成日"], 2),
        ("丑未", ["开日"], 2),
        ("辰戌", ["定日"], 3),
        ("巳亥", ["满日"], 3),
        ("子", ["月建", "德大会"], 4),
        ("午", ["月建", "月刑", "德大会"], 4),
        ("卯酉", ["月破", "灾煞"], 5),
    ],
    "大时": [
        ("寅申巳亥", ["除日", "官日"], 0),
        ("辰戌", ["执日", "六合"], 0),
        ("丑未", ["执日", "月害"], 2),
        ("子午酉", ["收日"], 3),
        ("卯", ["收日", "月刑"], 4),
    ],
    "天吏": [
        ("寅申巳亥", ["危日"], 2),
        ("辰戌丑未", ["闭日"], 3),
        ("卯午酉", ["平日"], 3),
        ("子", ["平日", "月刑"], 4),
    ],
}


# ============================ 遇德（岁德/岁德合/月德/月德合/天德/天德合） ============================
# 岁德：依年干取（协纪·岁德）。阳干取自身（甲→甲、丙→丙、戊→戊、庚→庚、壬→壬），
# 阴干取五合干（乙→庚、丁→壬、己→甲、辛→丙、癸→戊）——即"岁德，岁中德神，阳年取本干、阴年取其合"。
# 岁德合：岁德之五合（阳干取合阴、阴干取自身）。
SUI_DE = {"甲": "甲", "乙": "庚", "丙": "丙", "丁": "壬", "戊": "戊",
          "己": "甲", "庚": "庚", "辛": "丙", "壬": "壬", "癸": "戊"}
SUI_DE_HE = {"甲": "己", "乙": "乙", "丙": "辛", "丁": "丁", "戊": "癸",
             "己": "己", "庚": "乙", "辛": "辛", "壬": "丁", "癸": "癸"}

# 天德/月德（及合）按节令月支取，已在本仓 tiande.py 实算（月建按节气）。
from tiande import tiande_month


def _is_de(month_zhi: str, year_gan: Optional[str], day_gz: str) -> bool:
    """判定当日是否「遇德」（六德之一命中）。"""
    if not day_gz or len(day_gz) < 2:
        return False
    tg, tz = day_gz[0], day_gz[1]
    # 天德/月德/天德合/月德合（按节令月支查表，日干或日支见其值即为德日）
    try:
        t = tiande_month(month_zhi)
        de_vals = [t["天德"], t["月德"], t["天德合"], t["月德合"]]
        if tg in de_vals or tz in de_vals:
            return True
    except Exception:
        pass
    # 岁德/岁德合（按年干取德干，日干或日支见德干即遇德）
    if year_gan and year_gan in SUI_DE:
        sd, sdhe = SUI_DE[year_gan], SUI_DE_HE[year_gan]
        if sg := (sd if (tg == sd or tz == sd) else None):
            return True
        if sdhe and (tg == sdhe or tz == sdhe):
            return True
    return False


# ============================ 等第 → 取舍 矩阵（协纪灵魂核心） ============================
def _resolve(l: int, is_de: bool) -> int:
    """等第 l(0..5, -1) × 遇德 → 取舍档位(0..3)。"""
    if l == 5:
        return 3
    if l == 4:
        return 2 if is_de else 3
    if l == 3:
        return 1 if is_de else 2
    if l == 2:
        return 0 if is_de else 2
    if l == 1:
        return 0 if is_de else 1
    if l == 0:
        return 0
    return 1  # l == -1 无：默认从宜不从忌（参考框架，不硬否决）


def compute_level(month_zhi: Optional[str], god_names: List[str]) -> tuple:
    """按 badGodDic 算等第与命中明细。

    返回：(等第 l, 命中条目列表[(凶煞, 月pattern, 附加神煞, 等第)])。
    god_names：当日吉神 + 凶煞 + [建除+'日'] 的并集。
    """
    l = -1
    hits = []
    if not month_zhi:
        return l, hits
    for gno in god_names:
        if gno not in BAD_GOD_DIC:
            continue
        for item in BAD_GOD_DIC[gno]:
            pattern, extras, lv = item[0], item[1], item[2]
            if month_zhi not in pattern:
                continue
            for g in extras:
                if g in god_names and lv > l:
                    l = lv
                    hits.append((gno, pattern, g, lv))
                    break
    return l, hits


def arbitrate(month_zhi: Optional[str], god_names: List[str],
              year_gan: Optional[str], day_gz: str) -> Dict:
    """协纪六档等第仲裁（核心灵魂）。

    参数：
      month_zhi : 节令月支（如『寅』）；可为 None。
      god_names : 当日神煞并集 = 吉神 + 凶煞 + [建除+'日']。
      year_gan  : 年干（岁德推算用）；可不传。
      day_gz    : 日柱干支（如『己卯』）。
    返回（结构化，可读 + 可机器判）：
      {等第, 等第名, 遇德, 取舍, 终选, 命中条目, 德神解凶, 铺注细则覆盖, reason_codes}
    """
    l, hits = compute_level(month_zhi, god_names)
    is_de = _is_de(month_zhi, year_gan, day_gz)
    tl = _resolve(l, is_de)
    qu = THING_LEVEL_DIC[tl]
    dengdi_name = LEVEL_DIC[l]

    # 可解释 reason codes（稳定枚举，供前端/日志定位）
    rc: List[str] = []
    if l == 5:
        rc.append("XIEJI_DENGDI_下下")          # 双凶叠加
    elif l == 4:
        rc.append("XIEJI_DENGDI_下")
    elif l == 3:
        rc.append("XIEJI_DENGDI_中次")
    elif l == 2:
        rc.append("XIEJI_DENGDI_中")
    elif l == 1:
        rc.append("XIEJI_DENGDI_上次")
    elif l == 0:
        rc.append("XIEJI_DENGDI_上")
    else:
        rc.append("XIEJI_DENGDI_无")
    rc.append("YU_DE" if is_de else "WU_DE")
    if is_de and l < 5:
        rc.append("DE_JIE_XIONG")               # 德神解凶，化煞为权

    de_jie = "德神制化，化煞为权" if (is_de and l < 5) else (
        "无德神制化" if l >= 3 else "")

    return {
        "等第": l,
        "等第名": dengdi_name,
        "遇德": is_de,
        "取舍": qu,
        "终选": DENGDI_TO_ZHONGXUAN.get(qu, "参考"),
        "命中条目": [{"凶煞": h[0], "月支pattern": h[1], "附加神煞": h[2], "等第": h[3]}
                     for h in hits],
        "德神解凶": de_jie,
        "铺注细则覆盖": "遇德解凶已体现；逐事类不注忌细则（德合/赦愿/月恩/四相/时德日不注忌若干事类）为待补",
        "reason_codes": rc,
        "诚实边界": "未实算之神（六合/长生/德大会等）不触发对应等第，自然降档；等第表与取舍矩阵源自《协纪》卷十一铺注条例。",
    }


if __name__ == "__main__":
    # 自测：2026-01-01（丙午月，验证等第与遇德）
    import sys
    from xieji_shensha import compute_day_shensha
    ymd = sys.argv[1] if len(sys.argv) > 1 else "2026-01-01"
    from dingju import dingju
    dj = dingju(ymd, "09:00")
    mz = dj["月建"]["月支"]
    gz = dj["四柱"]["日柱"]
    yg = dj["四柱"]["年柱"][0]
    got = compute_day_shensha(mz, gz)
    names = got["吉神"] + got["凶煞"] + [got["建除"] + "日"]
    print("月支=%s 日柱=%s 年干=%s" % (mz, gz, yg))
    r = arbitrate(mz, names, yg, gz)
    print("协纪总评：", r["等第名"], "| 遇德=", r["遇德"], "| 取舍=", r["取舍"], "| 终选=", r["终选"])
    print("命中：", r["命中条目"])
