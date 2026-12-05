# -*- coding: utf-8 -*-
"""
M3 纳甲静态数据表 —— 加载模块 + M4 玄空消费接口（未激活任何判定）。

数据来源：data/najia_384.json（由 api/build_najia.py 生成，双底本并联：
  主源 A 增删卜易 八宫全图 L242-417 + 浑天甲子章 L468-475；
  主源 B 卜筮全书 纳甲歌 L480-483 + 安世应歌 L488；
  溯源 京氏易传 L8）。

M4 接口约定（仅提供数据访问，不实现判据）：
  - get_line(palace, hexagram, line) -> 单行 dict
  - ganzhi_to_xiantian(ganzhi) -> 先天卦名（纳甲法：宫→本宫先天卦）
  - xiantian_of_line(palace, line) -> 该行干支对应的先天卦（玄空日课运之用）
判据激活须另立 M4 口径裁决（C.8 模式），本模块不含任何阈值/否决逻辑。
"""
import json
import os

_DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "najia_384.json")

_cache = None


def load_najia(force=False):
    global _cache
    if _cache is None or force:
        with open(os.path.abspath(_DATA_PATH), encoding="utf-8") as f:
            _cache = json.load(f)
    return _cache


def get_rows():
    return load_najia()["rows"]


def get_meta():
    return load_najia()["meta"]


def get_line(palace: str, hexagram: str, line: int):
    for r in get_rows():
        if r["palace"] == palace and r["hexagram"] == hexagram and r["line"] == line:
            return r
    raise KeyError(f"未找到 {palace}/{hexagram}/{line}")


def ganzhi_to_xiantian(ganzhi: str):
    """干支 → 先天卦（纳甲法：宫→本宫先天卦）。M4 玄空消费接口（未激活判据）。"""
    return get_meta()["ganzhi_to_xiantian"][ganzhi]


def xiantian_of_line(palace: str, line: int):
    """某宫某爻位的干支对应的先天卦。M4 日课运消费接口（未激活判据）。"""
    for r in get_rows():
        if r["palace"] == palace and r["line"] == line:
            return ganzhi_to_xiantian(r["ganzhi"])
    raise KeyError(f"未找到 {palace}/{line}")


if __name__ == "__main__":
    m = get_meta()
    print("version:", m["version"], "| rows:", m["rows"], "| 干支→先天:", len(m["ganzhi_to_xiantian"]))
    print("甲子 →", ganzhi_to_xiantian("甲子"), "| 壬午 →", ganzhi_to_xiantian("壬午"))
