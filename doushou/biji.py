# -*- coding: utf-8 -*-
"""避忌神煞三表 · 杨公忌 / 红沙 / 四废（2026-10-23 用户投喂歌诀录入）

数据源：data/biji.json（歌诀逐字照录，红沙两派并存，四废季节取节气口径）
算法：
  杨公忌 — 农历月日对表（sxtwl 农历）
  红沙   — 农历月分组（孟仲季）对日支；默认「孟酉仲巳季丑」派（用户歌诀口径），另派可切换
  四废   — 节气季节（月建分组）对日柱干支
无流派分歧项：杨公忌、四废（节气口径）。红沙有两派，默认按用户歌诀派，切换参数 pai='mengsi'。

免责：传统民俗/术数文化，仅供研究参考，无科学依据。
"""
import json
import os

import sxtwl

from dingju import dingju

_DIR = os.path.dirname(__file__)
_B = json.load(open(os.path.join(_DIR, "data", "biji.json"), encoding="utf-8"))

_YANGONG = set(tuple(x) for x in _B["杨公忌"]["月日"])
_HONGSHA = _B["红沙"]
_SIFEI = _B["四废"]["_日柱"]
# 节气季节：月建分组（寅卯辰春、巳午未夏、申酉戌秋、亥子丑冬）
_JIJIE = {"春": "寅卯辰", "夏": "巳午未", "秋": "申酉戌", "冬": "亥子丑"}
_JIJIE_OF = {z: s for s, zs in _JIJIE.items() for z in zs}


def is_yangong(iso: str) -> bool:
    """杨公十三忌：农历月日是否在忌表。"""
    y, m, d = map(int, iso.split("-"))
    sd = sxtwl.fromSolar(y, m, d)
    lm = sd.getLunarMonth()
    if lm > 12:
        lm -= 12  # 闰月按普通月查（通书惯例：闰月不另设忌日）
    return (lm, sd.getLunarDay()) in _YANGONG


def is_hongsha(iso: str, pai: str = "mengwu") -> bool:
    """红沙日：农历月所属孟仲季组 → 当日支是否为该组忌支。

    pai: 'mengwu'=孟酉仲巳季丑（默认，用户歌诀口径）；'mengsi'=孟巳仲酉季丑（另派）
    """
    y, m, d = map(int, iso.split("-"))
    sd = sxtwl.fromSolar(y, m, d)
    lm = sd.getLunarMonth()
    if lm > 12:
        lm -= 12
    if lm in _HONGSHA["孟月"]:
        grp = "孟"
    elif lm in _HONGSHA["仲月"]:
        grp = "仲"
    else:
        grp = "季"
    ji_zhi = _HONGSHA["本派_孟酉" if pai == "mengwu" else "另派_孟巳"][grp]
    ri_zhi = dingju(iso, "09:00")["四柱"]["日柱"][1]
    return ri_zhi == ji_zhi


def is_sifei(iso: str) -> bool:
    """四废日：节气季节对日柱干支（日柱为庚申/辛酉等即废）。"""
    y, m, d = map(int, iso.split("-"))
    dj = dingju(iso, "09:00")
    season = _JIJIE_OF[dj["月建"]["月支"]]
    ri = dj["四柱"]["日柱"]
    return ri in _SIFEI[season]


if __name__ == "__main__":
    import sys
    iso = sys.argv[1] if len(sys.argv) > 1 else "2026-10-23"
    print(iso, "→ 杨公忌:", is_yangong(iso), "| 红沙:", is_hongsha(iso),
          "| 四废:", is_sifei(iso))
