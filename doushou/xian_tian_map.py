"""坐山 → 先天卦 映射模块（M3 玄空坐山映射前置数据）。

数据来源：用户 2026-10-16 提供的《二十四山→先天卦》表。
仅做「查表 + 度数反查」，不含卦运/些子判定（卦运 1-9 需六十四卦父母子息层，另行补建）。

用法：
    from xian_tian_map import get_by_shan, get_by_degree, GUAS
    get_by_shan("艮")            -> {"shan":"艮","range":[37.5,52.5],"gua":"震", ...gua_info}
    get_by_degree(350)           -> 同结构（按罗盘度数定位坐山）
"""
import json
import os

_DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "xian_tian_mountain.json")

with open(_DATA_PATH, "r", encoding="utf-8") as _f:
    _DATA = json.load(_f)

GUAS = _DATA["gua_info"]
_MOUNTAINS = _DATA["mountains"]


def _range_width(rng):
    """区间宽度，处理跨 0°（如 子 [352.5, 7.5]）的回绕。"""
    start, end = rng
    return (end - start) % 360


def _in_range(deg, rng):
    """deg 是否落在该坐山区间（处理回绕）。"""
    start, end = rng
    if start <= end:
        return start <= deg < end
    # 跨 0°：如 [352.5, 7.5] 覆盖 352.5-360 与 0-7.5
    return start <= deg < 360 or 0 <= deg < end


def get_by_shan(shan):
    """按山名查先天卦信息；找不到返回 None。"""
    for m in _MOUNTAINS:
        if m["shan"] == shan:
            info = dict(m)
            info.update(GUAS[m["gua"]])
            return info
    return None


def get_by_degree(deg):
    """按罗盘度数（0-360，0=正北子，顺时针）反查坐山与先天卦。"""
    deg = deg % 360
    for m in _MOUNTAINS:
        if _in_range(deg, m["range"]):
            info = dict(m)
            info.update(GUAS[m["gua"]])
            return info
    return None


if __name__ == "__main__":
    for s in ["子", "艮", "午", "乾"]:
        print(s, get_by_shan(s))
    print("deg 350 ->", get_by_degree(350)["shan"], get_by_degree(350)["gua"])
    print("deg 0   ->", get_by_degree(0)["shan"], get_by_degree(0)["gua"])
    print("deg 180 ->", get_by_degree(180)["shan"], get_by_degree(180)["gua"])
