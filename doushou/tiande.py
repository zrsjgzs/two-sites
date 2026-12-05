# -*- coding: utf-8 -*-
"""天德 / 月德（及合神）引擎 · 2026-10-23 据两篇公众号文章录入

数据源：data/tiande.json（含两篇文章标题/公众号/日期/URL 与歌诀原文）
算法：月建按节气（dingju），日干/日支对当月建查表。
无流派分歧项：天德日/月德日（歌诀与两文列举一致）；天德合/月德合（天干五合推导）。
存疑项：申月天德合（文章作戌、五合当为戊）——数据文件已标，未擅自裁定。

免责：传统民俗/术数文化，仅供研究参考，无科学依据。
"""
import json
import os

from dingju import dingju

_DIR = os.path.dirname(__file__)
_T = json.load(open(os.path.join(_DIR, "data", "tiande.json"), encoding="utf-8"))

# 月建三合局分组（与斗首/择日通用）
_SANHE_OF = {"寅": "寅午戌", "午": "寅午戌", "戌": "寅午戌",
             "申": "申子辰", "子": "申子辰", "辰": "申子辰",
             "亥": "亥卯未", "卯": "亥卯未", "未": "亥卯未",
             "巳": "巳酉丑", "酉": "巳酉丑", "丑": "巳酉丑"}


def tiande_month(yue_zhi: str) -> dict:
    """月建支 → 当月 天德/月德/天德合/月德合/天德方/月德方。"""
    if yue_zhi not in "子丑寅卯辰巳午未申酉戌亥" or len(yue_zhi) != 1:
        raise ValueError("yue_zhi 须为十二地支之一")
    ju = _SANHE_OF[yue_zhi]
    return {
        "月建": yue_zhi,
        "三合局": ju,
        "天德": _T["天德"][yue_zhi],
        "月德": _T["月德"][ju],
        "天德合": _T["天德合"][yue_zhi],
        "月德合": _T["月德合"][ju],
        "天德方": _T["天德方"][yue_zhi],
        "月德方": _T["月德方"][ju],
    }


def tiande_day(iso: str, hour: str = "09:00") -> dict:
    """公历日期 → 当日是否 天德日/月德日/天德合日/月德合日（月建按节气）。"""
    dj = dingju(iso, hour)
    yue_zhi = dj["月建"]["月支"]
    ri = dj["四柱"]["日柱"]
    ri_gan, ri_zhi = ri[0], ri[1]
    t = tiande_month(yue_zhi)
    td_val, yd_val, tdh_val, ydh_val = t["天德"], t["月德"], t["天德合"], t["月德合"]

    def _hit(val):
        return ri_gan == val or ri_zhi == val

    return {
        "日期": iso,
        "日柱": ri,
        "月建": yue_zhi,
        "天德": td_val,
        "月德": yd_val,
        "天德合": tdh_val,
        "月德合": ydh_val,
        "天德日": _hit(td_val),
        "月德日": _hit(yd_val),
        "天德合日": _hit(tdh_val),
        "月德合日": _hit(ydh_val),
    }


if __name__ == "__main__":
    import sys
    iso = sys.argv[1] if len(sys.argv) > 1 else "2026-10-23"
    print(iso, "→", json.dumps(tiande_day(iso), ensure_ascii=False))
