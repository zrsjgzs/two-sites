"""玄空坐山映射模块（M3 地利 / 定向）。

数据链路：坐山(24山) → 先天卦(用户表) → 地运(二元八运, xuankong_yun) → 坐山运(1-9)
         → 与日课运比较做"些子"判定（一卦纯清 / 合十 / 通气）。

依赖：
  - xian_tian_map.get_by_shan  (24山→先天卦，用户 2026-10-16 提供的表)
  - data/xuankong_yun.json      (运→先天卦 对照，二元八运)

诚实边界（按工程纪律如实标注，不臆造）：
  - 本模块采用"24山→8先天卦→地运"的简化坐山映射（基于二元八运），
    非"24山→64卦抽爻换象"的精细层；精细层待补。
  - 用户表在 乾/兑/艮/巽 四组与经典"先天方位→后天宫"推导不同，按"分歧不抹平"保留用户表为权威。
  - "日课四柱→先天卦→运"需纳甲（干支→先天卦）数据，本项目暂缺，列为 P2 待补；
    xiezi_relation 仅接收两个运数比较，不内含日课运推算。
"""
import json
import os
from xian_tian_map import get_by_shan

_HERE = os.path.dirname(__file__)
_YUN = json.load(open(os.path.join(_HERE, "data", "xuankong_yun.json"), encoding="utf-8"))

# 先天卦 → 地运(二元八运)；排除五黄(运5, 无对应先天卦)
_GUA_TO_YUN = {d["先天卦"]: d["运"] for d in _YUN["yun"] if d["运"] != 5}

# 三般卦元分组（用于"通气"判定）
_PARENTS = {1, 9}      # 父母(父元/母元)
_JIANGXI = {2, 3, 4}   # 江西
_JIANGDONG = {6, 7, 8}  # 江东


def _yuan(yun):
    """运数 → 所属元（三般卦分组）。"""
    if yun in _PARENTS:
        return "父母"
    if yun in _JIANGXI:
        return "江西"
    if yun in _JIANGDONG:
        return "江东"
    return None


def shan_to_xuankong(shan):
    """坐山 → 完整玄空坐山信息（先天卦 / 先天数 / 五行 / 属性 / 坐山运）。

    返回 dict 或 None（坐山名非法）。
    """
    info = get_by_shan(shan)
    if info is None:
        return None
    gua = info["gua"]
    yun = _GUA_TO_YUN.get(gua)
    return {
        "坐山": shan,
        "区间度": info["range"],
        "先天卦": gua,
        "先天数": info["number"],
        "五行": info["wuxing"],
        "核心属性": info["core"],
        "坐山运(地运)": yun,
        "元": _yuan(yun) if yun else None,
    }


def xiezi_relation(yun_a, yun_b):
    """两个运数(1-9, 非5)的些子关系，返回关系标签列表（可多标，按优劣不排序）。

    判定规则：
      - 同运      → 一卦纯清（最优，坐山与日课同属一运）
      - 两数和为10 → 合十
      - 同属一"元" → 通气（父母 / 江西 / 江东）
    三者可并存（如 1 与 9 既合十又通气）。
    """
    if yun_a is None or yun_b is None:
        return ["未知(运缺失)"]
    tags = []
    if yun_a == yun_b:
        tags.append("一卦纯清(同运)")
    if yun_a + yun_b == 10:
        tags.append("合十")
    if _yuan(yun_a) and _yuan(yun_a) == _yuan(yun_b):
        tags.append("通气(同元)")
    return tags or ["无关(无些子关系)"]


if __name__ == "__main__":
    for s in ["壬", "子", "艮", "午", "乾", "坤"]:
        print(s, shan_to_xuankong(s))
    print("1 vs 9:", xiezi_relation(1, 9))
    print("3 vs 7:", xiezi_relation(3, 7))
    print("2 vs 8:", xiezi_relation(2, 8))
    print("1 vs 1:", xiezi_relation(1, 1))
