#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
十二时辰择时分析（择日·真功夫所在）。

传统择日不止挑「日」，更要就选定日，把当天十二个时辰逐一按事主四柱
（年命干支）推演：哪个时辰与事主相生相合、哪个犯冲、哪个贵人临、哪个落空亡。
本模块只做这件事——输出 12 时辰宜忌对照，供择日师定夺「用事时辰」，
绝不打分、不排序、不替代师断。

算法均为公开确定口诀，不臆造：
  - 五鼠遁（时柱推算）：甲己还加甲、乙庚丙作初、丙辛从戊起、丁壬庚子居、戊癸壬子发
  - 天乙贵人（日干/年干起贵）：甲戊庚牛羊、乙己鼠猴乡、丙丁猪鸡位、
    壬癸兔蛇藏、六辛逢马虎
  - 六冲：子午、丑未、寅申、卯酉、辰戌、巳亥
  - 六合：子丑、寅亥、卯戌、辰酉、巳申、午未
  - 三合：申子辰、亥卯未、寅午戌、巳酉丑
  - 旬空：甲子旬空戌亥、甲戌旬空申酉、甲申旬空午未、甲午旬空辰巳、
    甲辰旬空寅卯、甲寅旬空子丑
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from dingju import dingju, GAN, ZHI, GZ60

# 十二时辰（子时 23–01 顺推）
SHICHEN = list("子丑寅卯辰巳午未申酉戌亥")
SHICHEN_NAMES = {
    "子": "子时 23–01", "丑": "丑时 01–03", "寅": "寅时 03–05", "卯": "卯时 05–07",
    "辰": "辰时 07–09", "巳": "巳时 09–11", "午": "午时 11–13", "未": "未时 13–15",
    "申": "申时 15–17", "酉": "酉时 17–19", "戌": "戌时 19–21", "亥": "亥时 21–23",
}

# 五鼠遁：日干 → 子时天干
_WUZI = {"甲": "甲", "己": "甲", "乙": "丙", "庚": "丙", "丙": "戊", "辛": "戊",
         "丁": "庚", "壬": "庚", "戊": "壬", "癸": "壬"}

# 天乙贵人支（日干/年干起贵）
_TIANYI = {
    "甲": ["丑", "未"], "戊": ["丑", "未"], "庚": ["丑", "未"],
    "乙": ["子", "申"], "己": ["子", "申"],
    "丙": ["亥", "酉"], "丁": ["亥", "酉"],
    "壬": ["卯", "巳"], "癸": ["卯", "巳"],
    "辛": ["午", "寅"],
}
_CHONG = [("子", "午"), ("丑", "未"), ("寅", "申"), ("卯", "酉"), ("辰", "戌"), ("巳", "亥")]
_LIUHE = [("子", "丑"), ("寅", "亥"), ("卯", "戌"), ("辰", "酉"), ("巳", "申"), ("午", "未")]
_SANHE = [("申", "子", "辰"), ("亥", "卯", "未"), ("寅", "午", "戌"), ("巳", "酉", "丑")]


def _is_chong(a, b):
    return (a, b) in _CHONG or (b, a) in _CHONG


def _is_liuhe(a, b):
    return (a, b) in _LIUHE or (b, a) in _LIUHE


def _is_sanhe(a, b):
    for g in _SANHE:
        if a in g and b in g and a != b:
            return True
    return False


def _tianyi_zhi(gan):
    return set(_TIANYI.get(gan, []))


def _shi_gan(day_gan, zhi):
    """五鼠遁：日干 + 时支 → 时干。"""
    base = _WUZI[day_gan]
    return GAN[(GAN.index(base) + ZHI.index(zhi)) % 10]


def _xunkong(rizhu):
    """日柱旬空两支点。"""
    idx = GZ60.index(rizhu)
    xun_shou = (idx // 10) * 10
    k1 = (xun_shou + 10) % 12
    k2 = (xun_shou + 11) % 12
    return {ZHI[k1], ZHI[k2]}


def shichen_analysis(date, bazi=None, shan=None):
    """选定日 → 十二时辰按事主四柱分析。

    参数：
      date : 公历 YYYY-MM-DD（已定的用事日）
      bazi : 事主四柱 {年柱,月柱,日柱,时柱}；婚娶=新娘(女命=太极点)。年柱末位为年命支。
      shan : 坐山（可选，预留山家时煞扩展位，当前仅透出不做否决）
    返回：
      { 日期, 日柱, 事主年命, 坐山, 十二时辰:[{时辰,时辰名,时柱,判定,宜忌[]}] }
      判定：忌(红,含冲年命/日破) / 弱(空亡降级) / 宜(贵人临/合) / 平
    """
    dj = dingju(date, "00:00")
    p = dj["四柱"]
    rz = p["日柱"]
    r_gan, r_zhi = rz[0], rz[1]

    ming = None
    if isinstance(bazi, dict):
        ming = bazi.get("年柱")
    m_gan = ming[0] if ming else None
    m_zhi = ming[1] if ming else None

    kong = _xunkong(rz)
    rows = []
    for zhi in SHICHEN:
        sg = _shi_gan(r_gan, zhi)
        shi_zhu = sg + zhi
        flags = []
        level = "平"
        # 大忌：时冲事主年命 / 日破（时冲日支）
        if m_zhi and _is_chong(zhi, m_zhi):
            flags.append("时冲年命·大忌")
            level = "忌"
        if _is_chong(zhi, r_zhi):
            flags.append("日破·时冲日支")
            level = "忌"
        # 弱：落空亡
        if zhi in kong:
            flags.append("落空亡·事虚力弱")
            if level != "忌":
                level = "弱"
        # 吉：贵人临 / 合（仅在「平」时升级为宜；空亡已落「弱」则力弱不升宜，
        #     但 flags 仍透明列出贵人/合信号，由择日师权衡，不替师定夺）
        if m_gan and zhi in _tianyi_zhi(m_gan):
            flags.append("贵人临时干·年命")
            if level == "平":
                level = "宜"
        if zhi in _tianyi_zhi(r_gan):
            flags.append("贵人临日干")
            if level == "平":
                level = "宜"
        if m_zhi and _is_liuhe(zhi, m_zhi):
            flags.append("六合年命")
            if level == "平":
                level = "宜"
        if m_zhi and _is_sanhe(zhi, m_zhi):
            flags.append("三合年命")
            if level == "平":
                level = "宜"
        if not flags:
            flags.append("无特殊冲合·平")
        rows.append({
            "时辰": zhi,
            "时辰名": SHICHEN_NAMES[zhi],
            "时柱": shi_zhu,
            "判定": level,
            "宜忌": flags,
        })
    return {
        "日期": date,
        "日柱": rz,
        "事主年命": ming or "未给（仅作日课层面的时辰冲合参考）",
        "坐山": shan or "—",
        "十二时辰": rows,
    }


if __name__ == "__main__":
    demo = shichen_analysis("2026-11-08",
                            bazi={"年柱": "甲子", "月柱": "丙寅", "日柱": "丙午", "时柱": "甲午"})
    print("日柱:", demo["日柱"], " 事主年命:", demo["事主年命"])
    for r in demo["十二时辰"]:
        print(f"  {r['时辰']} {r['时柱']:>3}  [{r['判定']}]  {'、'.join(r['宜忌'])}")
