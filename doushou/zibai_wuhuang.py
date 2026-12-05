# -*- coding: utf-8 -*-
"""紫白九星（三元九星）推算：年五黄 / 日五黄（值日星）。

依据（C.79-30/31 证据链终态五腿）：
  - 年五黄方位：协纪辨方书卷八「三元九星入中宫」（钦定）。上元甲子一白入中、中元四绿、
    下元七赤，三元一百八十年一周；逐年「逆布」九宫（年际递进逆行：入中星逐年递减一，base − t_in），
    五黄（数字5）所到之宫即五黄方。口诀见国易堂《年上起紫白歌》「逐年逆行是真宗」、三僚「逐年逆数顺宫游」。
  - 日紫白（值日星）：选择纪要三元日白诀（域外漢籍＋多源互证）。冬至阳顺一七四、
    夏至阴逆九三六；以「节气甲子锚」为三元起点：每锚定节气后首甲子日为上元第一天，
    顺（阳遁）/逆（阴遁）布九宫。
  - 五黄定性：协纪卷六「月忌日」按语（中宫五黄·君象至凶，弃廉贞生土之说）；
    紫白诀下篇「正煞为五黄，不拘临方到间，人口常损」（通行本辑校·到间异文）。
  - 年五黄到坐山→L1 否决（占山则忌，与三煞/岁破方同构）；日五黄→L2 提示（凶轻不否决）。

坐山→宫映射：二十四山每宫三山（坎北/艮东北/震东/巽东南/离南/坤西南/兑西/乾西北；中宫无山）。
"""
import datetime
import functools
import sxtwl

GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"
GZ60 = [GAN[i % 10] + ZHI[i % 12] for i in range(60)]

# 洛书飞布次序（中宫起顺飞）：中→乾→兑→艮→离→坎→坤→震→巽，对应数字 x,x+1,…(mod9,0→9)
GONG_ORDER = ["中", "乾", "兑", "艮", "离", "坎", "坤", "震", "巽"]
GONG_DIR = {"中": "中宫", "乾": "西北", "兑": "西", "艮": "东北", "离": "南",
            "坎": "北", "坤": "西南", "震": "东", "巽": "东南"}

# 二十四山 → 宫（每宫三山）
SHAN_TO_GONG = {}
for _sh in "壬子癸":
    SHAN_TO_GONG[_sh] = "坎"
for _sh in "丑艮寅":
    SHAN_TO_GONG[_sh] = "艮"
for _sh in "甲卯乙":
    SHAN_TO_GONG[_sh] = "震"
for _sh in "辰巽巳":
    SHAN_TO_GONG[_sh] = "巽"
for _sh in "丙午丁":
    SHAN_TO_GONG[_sh] = "离"
for _sh in "未坤申":
    SHAN_TO_GONG[_sh] = "坤"
for _sh in "庚酉辛":
    SHAN_TO_GONG[_sh] = "兑"
for _sh in "戌乾亥":
    SHAN_TO_GONG[_sh] = "乾"

# 六关键锚定节气（三元日白）：上元入中星 + 阴阳遁（+1 顺 / -1 逆）
# 冬至阳顺一、雨水阳顺七、谷雨阳顺四、夏至阴逆九、处暑阴逆三、霜降阴逆六
_SOLAR_ANCHORS = {
    "冬至": (1, +1), "雨水": (7, +1), "谷雨": (4, +1),
    "夏至": (9, -1), "处暑": (3, -1), "霜降": (6, -1),
}
JQ_NAMES = ["冬至", "小寒", "大寒", "立春", "雨水", "惊蛰", "春分", "清明",
            "谷雨", "立夏", "小满", "芒种", "夏至", "小暑", "大暑", "立秋",
            "处暑", "白露", "秋分", "寒露", "霜降", "立冬", "小雪", "大雪"]


def _mod9(v):
    """1–9 循环模（0 → 9）。"""
    return ((v - 1) % 9) + 1


def wuhuang_gong_from_center(center):
    """入中星 center(1–9) → 顺飞九宫后数字5（五黄）所在宫位。"""
    idx = (5 - center) % 9  # 0–8，对应 GONG_ORDER 索引
    return GONG_ORDER[idx]


# ---------------- 年紫白（三元九星） ----------------
# 上元甲子基准 1864（甲子年，上元）；三元 180 年一周，每元 60 年。
# 年紫白入中 = 元首入中 − 元内年序（逆推，mod9）。元首入中：上元1/中元4/下元7。
_YUAN_BASE = 1864
# 年五黄判据版本（C.79-32 顺逆钉正）：0.2.4 误版（顺行 base+t）即废，0.2.5 为逆推正版（base−t）。
WUHUANG_JUDGE_VERSION = "0.2.5"


def year_center(year):
    """年紫白入中星（太岁年，立春为界）。逐年逆推（base − t_in）；已用外源 oracle 交叉钉死
    （衍象坊 2024–2043 速查表 20 行＋国易堂口诀例题 1984→1990/1994/1998＋笔记例 1865/1866/1932
    ＋多源实值 2017/2022/2023/2024/2025，全部非退化 t_in%9≠0）。"""
    t = (year - _YUAN_BASE) % 180
    if t < 60:
        base, t_in = 1, t
    elif t < 120:
        base, t_in = 4, t - 60
    else:
        base, t_in = 7, t - 120
    return _mod9(base - t_in)


def year_wuhuang_gong(year):
    """年五黄所在宫位（如 '离'）。"""
    return wuhuang_gong_from_center(year_center(year))


# ---------------- 日紫白（三元日白·节气甲子锚） ----------------
@functools.lru_cache(maxsize=None)
def _jieqi_dates_cached(year):
    """[(节气名, date), …] 覆盖 year-1..year+1，按日期升序（缓存）。"""
    seen = {}
    for yr in (year - 1, year, year + 1):
        for jq in sxtwl.getJieQiByYear(yr):
            dd = sxtwl.JD2DD(jq.jd)
            d = datetime.date(dd.Y, dd.M, dd.D)
            seen[(JQ_NAMES[jq.jqIndex], d)] = True
    return sorted(seen.keys(), key=lambda x: x[1])


def _taisui_year(d):
    """太岁年（立春为界）数值年：d 已过当年立春则取 d.year，否则 d.year-1。"""
    anchors = _jieqi_dates_cached(d.year)
    lichun = next((ad for name, ad in anchors if name == "立春"), None)
    if lichun and d >= lichun:
        return d.year
    return d.year - 1


def day_center(d):
    """日紫白入中星（值日星）。d: datetime.date。节气甲子锚算法。"""
    # 1. 日干支序号（甲子=1）
    g = sxtwl.fromSolar(d.year, d.month, d.day)
    ri = GAN[g.getDayGZ().tg] + ZHI[g.getDayGZ().dz]
    n = GZ60.index(ri) + 1
    # 2. ≤d 最近甲子日 D0 = d - (n-1) 天（日干支每日+1，甲子为序号1）
    d0 = d - datetime.timedelta(days=n - 1)
    # 3. D0 之前最近的锚定节气（取最后一个满足 ad<=d0 者）
    anchors = _jieqi_dates_cached(d.year)
    chosen = None
    for name, ad in anchors:
        if name in _SOLAR_ANCHORS and ad <= d0:
            chosen = (name, ad)
    if chosen is None:  # 极端边界兜底（不应发生，冬至每年必覆盖）
        chosen = ("冬至", datetime.date(d.year - 1, 12, 21))
    s_center, direction = _SOLAR_ANCHORS[chosen[0]]
    k = (d - d0).days
    return _mod9(s_center + direction * k)


def day_wuhuang_gong(d):
    """日五黄所在宫位。"""
    return wuhuang_gong_from_center(day_center(d))


# ---------------- 五黄判定（供 scan 调用） ----------------
def year_wuhuang_for_date(d):
    """某公历日所属太岁年的五黄宫位。"""
    return year_wuhuang_gong(_taisui_year(d))


def shan_gong(shan_name):
    """坐山单字 → 宫位（无则返回 None）。"""
    return SHAN_TO_GONG.get(shan_name)
