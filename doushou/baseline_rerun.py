# -*- coding: utf-8 -*-
"""C.7.5.5 重基线按定义重建：2026 全年 / 婚娶 / soft-priority 枚举 / 女命钉死夹具。

产出：
1. tests/fixtures/marriage_baseline_2026.json —— 集合逐日清单（iso + 日柱 + 寄宫 + L1 判定），
   此后任何口径变更重跑同一清单，保证历史可比（C.7.5.3 固化）。
2. 打印 N（定义输出）、x/N（新 xing 初传口径否决率，带分母）、11-08 仍否决确认。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from bazi import solar_to_bazi
from dingju import dingju
from hunqu import marriage_screen
from liuren import judge, liuren_l1_veto, _JIGONG

# —— 女命钉死入夹具（项目唯一留档女命 1998 戊寅）——
FEMALE = solar_to_bazi("1998-06-23", "14:29", sex="女")["四柱"]
assert FEMALE["年柱"][1] == "寅", "女命年支须为寅（戊寅）"

HOUR = "11:00"
YEAR = 2026

# 重基线定义：soft-priority 枚举（marriage_screen 默认 only_favorable=True）
R = marriage_screen(YEAR, FEMALE, hour=HOUR, with_qimen=False)  # only_favorable 默认 True
N = R["候选数"]
cands = R["候选"]

# 对照：only_favorable=False（全枚举，对应 305 数字溯源）
R_full = marriage_screen(YEAR, FEMALE, hour=HOUR, with_qimen=False, only_favorable=False)
N_full = R_full["候选数"]

days = []
x = 0
cnt_chong = cnt_xing = cnt_kong = 0
for c in cands:
    iso = c["iso"]
    q = judge(iso, HOUR)
    rigan = q["日柱"][0]
    jigong = _JIGONG.get(rigan)
    v = liuren_l1_veto(q)
    if v["veto"]:
        x += 1
    if v["chong_ri_gan"]:
        cnt_chong += 1
    if v["xing_ri_gan"]:
        cnt_xing += 1
    if v["初传空亡"]:
        cnt_kong += 1
    days.append({
        "iso": iso,
        "日柱": q["日柱"],
        "寄宫": jigong,
        "l1_veto": v["veto"],
        "chong": v["chong_ri_gan"],
        "xing": v["xing_ri_gan"],
        "初传空亡": v["初传空亡"],
    })

# 11-08 仍否决确认
q1108 = judge("2026-11-08", HOUR)
v1108 = liuren_l1_veto(q1108)
print("=== 重基线结果 ===")
print(f"女命四柱: {FEMALE}")
print(f"N (soft-priority, only_favorable=True 默认): {N}")
print(f"N_full (only_favorable=False): {N_full}")
print(f"x (L1 否决天数, 新 xing 初传口径): {x}")
print(f"否决率(带分母): {x}/{N} = {x/N*100:.1f}%")
print(f"  其中 chong(三传全查)={cnt_chong}, xing(初传)={cnt_xing}, 初传空亡={cnt_kong}")
print(f"2026-11-08 日柱={q1108['日柱']} 寄宫={_JIGONG.get(q1108['日柱'][0])} L1否决={v1108['veto']} reasons={v1108['reasons']}")

# 固化 fixture
fixture = {
    "meta": {
        "year": YEAR,
        "female": FEMALE,
        "hour": HOUR,
        "category": "婚娶",
        "path": "marriage_screen(soft-priority, only_favorable=True 默认)",
        "with_qimen": False,
        "N": N,
        "x_l1_veto": x,
        "generated_by": "api/baseline_rerun.py (C.7.5.5 重基线按定义重建)",
    },
    "days": days,
}
out_dir = os.path.join(os.path.dirname(__file__), "..", "tests", "fixtures")
os.makedirs(out_dir, exist_ok=True)
out_path = os.path.join(out_dir, "marriage_baseline_2026.json")
with open(out_path, "w", encoding="utf-8") as f:
    json.dump(fixture, f, ensure_ascii=False, indent=2)
print(f"fixture 已写入: {out_path} ({len(days)} 天)")
