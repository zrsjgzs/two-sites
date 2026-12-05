# -*- coding: utf-8 -*-
"""修方择日（老房子修缮某方位）判定。

修方与「动土/新建」不同：不立向，只论所修方位当年/当月犯不犯煞。
输入：方位（二十四山单字或八卦宫名）+ 年 + 农历月（+ 可选日干支，用于偷修日判定）
输出：该方位命中的凶煞清单（含来源与分歧标注）+ 变通提示（偷修日）

数据：data/xiufang.json
⚠️ 诚实边界：大月建两派（通书传统版 / 协纪辨方书版）并存，默认按用户拍板用通书传统版，
    可通过 dajian_pai 参数切换；千斤煞三书互异不录入；分金煞、月家飞宫官符待补。
"""
import json
import os

_DIR = os.path.dirname(__file__)
with open(os.path.join(_DIR, "data", "xiufang.json"), encoding="utf-8") as _f:
    _CFG = json.load(_f)

GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"
_GONG2NUM = {g: n for g, n in _CFG["洛书数"].items()}
_NUM2GONG = {n: g for g, n in _CFG["洛书数"].items()}
# 顺飞：坎→坤→震→巽→中→乾→兑→艮→离→坎（洛书序递增）
# 逆飞：坎←坤←震←巽←中←乾←兑←艮←离←坎（洛书序递减）
_SANHE = {"申子辰": "申子辰", "子辰申": "申子辰", "辰申子": "申子辰",
          "巳酉丑": "巳酉丑", "酉丑巳": "巳酉丑", "丑巳酉": "巳酉丑",
          "寅午戌": "寅午戌", "午戌寅": "寅午戌", "戌寅午": "寅午戌",
          "亥卯未": "亥卯未", "卯未亥": "亥卯未", "未亥卯": "亥卯未"}
_CHONG = {"子": "午", "午": "子", "丑": "未", "未": "丑", "寅": "申", "申": "寅",
          "卯": "酉", "酉": "卯", "辰": "戌", "戌": "辰", "巳": "亥", "亥": "巳"}


def year_gz(year: int) -> str:
    """公历年 → 年干支（按农历年近似：以公历年 straight 推算，立春前后边界未细分）。"""
    i = (year - 4) % 60
    return GAN[i % 10] + ZHI[i % 12]


def fang_gong(fang: str) -> str:
    """方位（二十四山字 或 八卦宫名）→ 宫名。"""
    if fang in _CFG["宫位"]:
        return fang
    if fang in _CFG["山_to_宫"]:
        return _CFG["山_to_宫"][fang]
    raise KeyError("未知方位「%s」，可用二十四山单字或八卦宫名（坎离震兑乾坤艮巽中）" % fang)


def _move(start_num: int, steps: int, reverse: bool) -> str:
    """自 start_num 起飞 steps 个月（每月一步），reverse=True 逆飞。"""
    n = start_num
    for _ in range(steps):
        n = n - 1 if reverse else n + 1
        if n < 1:
            n = 9
        elif n > 9:
            n = 1
    return _NUM2GONG[n]


def dajian_gong(year_gz_str: str, month: int, pai: str = "通书传统版") -> str:
    """大月建落宫：年 + 农历月 → 宫名。"""
    key = "通书传统版" if pai.startswith("通书") else "协纪辨方书版"
    cfg = _CFG["大月建"][key]
    if pai.startswith("通书"):
        start = cfg["起宫"][year_gz_str[0]]
    else:
        start = cfg["按年支"][year_gz_str[1]]
    return _move(start, month - 1, reverse=True)


def xiaojian_gong(year_zhi: str, month: int) -> str:
    """小月建（小儿煞）落宫：年支 + 农历月 → 宫名。"""
    cfg = _CFG["小月建"]
    start_gong = cfg["阳年起宫"] if year_zhi in cfg["阳年支"] else cfg["阴年起宫"]
    return _move(_GONG2NUM[start_gong], month - 1, reverse=False)


def xiufang(fang: str, year: int = None, year_gz_str: str = None,
            month: int = 1, ri_gz: str = None, dajian_pai: str = "通书传统版") -> dict:
    """修方判定：方位 + 年 + 农历月（+ 日干支）→ 命中凶煞清单。

    - fang: 二十四山单字（如 甲/卯/巽）或八卦宫名（坎/离/…）
    - year/year_gz_str: 公历年 或 直接给年干支（如 丙午），二者给其一
    - month: 农历月 1-12（修方论月家煞，须农历月）
    - ri_gz: 日干支（可选；用于判定是否偷修日）
    - dajian_pai: 大月建派别，默认「通书传统版」（用户拍板），可传「协纪辨方书版」
    """
    g = year_gz_str or year_gz(year)
    y_gan, y_zhi = g[0], g[1]
    gong = fang_gong(fang)
    hits = []

    # 太岁方（可坐不可向）
    if _CFG["太岁方"].get(y_zhi) == gong:
        hits.append({"煞": "太岁方", "说明": "《象吉通书》：太岁可坐不可向——坐山在太岁方不忌，朝向太岁方大凶",
                     "来源": "象吉通书/协纪", "级别": "忌向"})
    # 岁破方
    if _CFG["岁破方"].get(y_zhi) == gong:
        hits.append({"煞": "岁破方", "说明": "太岁所冲之方，忌动土修建", "来源": "通行", "级别": "大忌"})
    # 三煞（坐煞/灾煞/向煞）
    ju = None
    for k in _SANHE:
        if y_zhi in k:
            ju = k
            break
    if ju:
        san = _CFG["三煞方"][ju]
        if san["向煞"] == gong:
            hits.append({"煞": "向煞", "说明": "三煞向方（坐煞所对之方），不宜修造", "来源": "通行", "级别": "次忌"})
        if san["方"] == gong:
            hits.append({"煞": "三煞坐煞方", "说明": "三煞所临之方（%s局），坐煞方最不利" % ju,
                         "来源": "通行", "级别": "大忌"})
        if fang in san["灾煞"]:
            hits.append({"煞": "灾煞", "说明": "三煞中灾煞为正冲之支，最为凶恶（%s局灾煞在%s）" % (ju, "、".join(san["灾煞"])),
                         "来源": "通行", "级别": "最忌"})
        elif fang in san["坐煞"]:
            hits.append({"煞": "坐煞", "说明": "%s局坐煞在 %s" % (ju, "、".join(san["坐煞"])),
                         "来源": "通行", "级别": "大忌"})
    # 巡山罗睺（太岁下一位山）
    if _CFG["巡山罗睺"].get(y_zhi) == fang:
        hits.append({"煞": "巡山罗睺", "说明": "太岁走向次年太岁的必经之路（%s年在%s），不宜开山立向、修方"
                     % (y_zhi, fang), "来源": "通行（各书略有出入）", "级别": "忌"})
    # 大月建（两派）
    dj = dajian_gong(g, month, dajian_pai)
    if dj == gong:
        hits.append({"煞": "大月建", "说明": "月家土煞，占山占向占方占中宫皆不宜动土（%s，%d月落%s宫）"
                     % (dajian_pai, month, dj), "来源": dajian_pai, "级别": "大忌（修方动土）"})
    # 小月建（小儿煞）
    xj = xiaojian_gong(y_zhi, month)
    if xj == gong:
        hits.append({"煞": "小月建（小儿煞）", "说明": "忌修方，占山占向占方皆宜避（%d月落%s宫）" % (month, xj),
                     "来源": "协纪/象吉/玉匣记", "级别": "忌"})
    # 炙退、劫煞
    if ju:
        if _CFG["炙退"].get(ju) and fang in _CFG["炙退"][ju]:
            hits.append({"煞": "炙退", "说明": "三合局之死方（%s局在%s），无生气需补扶，不宜坐山立向"
                         % (ju, _CFG["炙退"][ju]), "来源": "民间传承", "级别": "忌"})
        if _CFG["劫煞"].get(ju) == fang:
            hits.append({"煞": "劫煞", "说明": "劫煞之方不宜兴建（%s局在%s）" % (ju, fang),
                         "来源": "通行", "级别": "忌"})

    # 变通：偷修日
    tiaojian = []
    if ri_gz and ri_gz in _CFG["偷修日"]["干支"]:
        tiaojian.append("本日为偷修日（%s）：诸位神煞共朝天，小型修缮可用——但只限小修，非大型修造通用" % ri_gz)

    return {
        "方位": fang,
        "宫位": gong,
        "年干支": g,
        "农历月": month,
        "年支三合局": ju,
        "大月建派别": dajian_pai,
        "大月建落宫": dj,
        "小月建落宫": xj,
        "命中凶煞": hits,
        "命中数": len(hits),
        "变通": tiaojian,
        "依据待补": _CFG["_待补"],
        "备注": ("修方不立向，只论所修方位。大月建两派并存（默认通书传统版，可传 dajian_pai=协纪辨方书版）；"
                 "千斤煞三书互异、分金煞缺分金数据、月家飞宫官符待补，均不判定。"),
    }


if __name__ == "__main__":
    import json as _j
    print(_j.dumps(xiufang("坎", year=2026, month=3), ensure_ascii=False, indent=2))
