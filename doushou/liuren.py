# -*- coding: utf-8 -*-
"""大六壬排盘引擎 · 排盘层（月将加时天盘 / 四课 / 贵人十二贵神盘）

2026-10-23 据通行口径 + 《括囊赋略疏》录入（用户授权按通行口径编码，依据等级已逐项标注）。

口径要点：
  - 月将按太阳过中气换将（sxtwl jqIndex 偶数=中气）；换将晚于换月建一个节气
  - 天盘：月将加临时支，转天盘顺行进将（将随宫进；2026-10-23 方向修正，据图书集成乙卯日课式验算）
  - 四课：干上神/干/支上神/支；一三课为阳、二四课为阴（赋文）
  - 贵人：日干查昼贵（卯至申时）或夜贵（酉至寅时）；
    贵临地盘亥至辰六宫顺行布十二贵神、戌至巳六宫逆行（赋文）
  - 起课时间默认北京时间（未作真太阳时修正）——口径裁定 2026-10-23

免责：传统民俗/术数文化，仅供研究参考，无科学依据。
"""
import json
import math
import os
from datetime import datetime, timedelta

import sxtwl

from dingju import dingju, GZ60

_DIR = os.path.dirname(__file__)
_L = json.load(open(os.path.join(_DIR, "data", "liuren.json"), encoding="utf-8"))

ZHI = "子丑寅卯辰巳午未申酉戌亥"
GAN = "甲乙丙丁戊己庚辛壬癸"

# 中气（jqIndex 偶数）→ 月将
_ZHONGQI_JIANG = {0: "丑", 2: "子", 4: "亥", 6: "戌", 8: "酉", 10: "申",
                  12: "未", 14: "午", 16: "巳", 18: "辰", 20: "卯", 22: "寅"}
_JIANG_NAME = {v["将"]: v["将名"] for k, v in _L["十二月将"].items() if not k.startswith("_")}
_JIGONG = _L["十干寄宫"]
_YANG_GUI = _L["昼夜贵人"]["阳贵"]
_YIN_GUI = _L["昼夜贵人"]["阴贵"]
_SHUN = set(_L["贵神顺逆"]["顺"])
# 十二贵神顺序（通行）
GUISHEN_ORDER = ["贵人", "螣蛇", "朱雀", "六合", "勾陈", "青龙",
                 "天空", "白虎", "太常", "玄武", "太阴", "天后"]
_DAY_ZHI = set("卯辰巳午未申")   # 昼
_NIGHT_ZHI = set("酉戌亥子丑寅")  # 夜


def _dt(iso: str, hour: str) -> datetime:
    return datetime.strptime(iso + " " + hour, "%Y-%m-%d %H:%M")


def yue_jiang(iso: str, hour: str = "09:00", lon=None) -> dict:
    """求月将：日期时刻之前最近的一个中气 → 当月月将（太阳过宫换将）。

    lon：站点东经度数。给定时，hour 视为**当地真太阳时刻度**，
         此时节气时刻表（sxtwl 输出为北京时间刻度）会先平移到同一刻度再比较，
         否则等于拿真太阳时去比北京时间刻度的节气时刻，会引入最多 33 分误差——
         仅在换将日附近才显现，但显现即整盘月将错。
         lon=None 时不平移，维持原口径（hour 即北京时间，与节气表同刻度）。
    """
    dt = _dt(iso, hour)
    corr = 0.0
    if lon is not None:
        corr = (float(lon) - 120.0) * 4.0 + _equation_of_time(dt.year, dt.month, dt.day)
    cands = []
    for y in (dt.year - 1, dt.year, dt.year + 1):
        for info in sxtwl.getJieQiByYear(y):
            if info.jqIndex % 2 != 0:
                continue  # 只要中气
            dd = sxtwl.JD2DD(info.jd)
            t = datetime(dd.Y, dd.M, dd.D, int(dd.h), int(dd.m))
            if corr:
                t = t + timedelta(minutes=corr)   # 节气时刻 → 真太阳时刻度
            cands.append((t, _ZHONGQI_JIANG[info.jqIndex], info.jqIndex))
    cands.sort(key=lambda x: x[0])
    past = [c for c in cands if c[0] <= dt]
    if not past:
        raise ValueError("日期早于中气表范围")
    t, jiang, idx = past[-1]
    return {"月将": jiang, "月将名": _JIANG_NAME[jiang], "交将中气时刻": t.strftime("%Y-%m-%d %H:%M")}


def _hour_zhi(hour: str) -> str:
    h = int(hour.split(":")[0])
    return ZHI[((h + 1) // 2) % 12]


# ─── 真太阳时修正（P1-5）──────────────────────────────────────────────────
# 定站点：广东省汕尾市海丰县（县治海城镇）—— 用户 2026-10-31 指定
#   官方地理坐标（海丰县政府公开资料）：东经 114°54′～115°37′、北纬 22°37′～23°14′
#   取县治（海城镇）约 115.33°E、22.82°N
#   经度是「口径常量」而非计算所得；换站点只改此处并留痕，不动算法。
DEFAULT_SITE = {"名": "广东·海丰（县治海城镇）", "经度": 115.33, "纬度": 22.82}


def _equation_of_time(year: int, month: int, day: int) -> float:
    """均时差 EoT（分钟）：真太阳时 − 平太阳时。

    NOAA 太阳位置算法（低精度版）。以天文年历通行值校验，最大偏差 0.20 分（12 秒），
    远小于一个时辰（120 分）的容差。EoT 全年在 −14 ~ +16 分之间摆动，
    是「钟表时间」与「日影时间」的季节性偏差，与经度无关，不可省略。
    """
    y, m, d = year, month, day
    if m <= 2:
        y -= 1
        m += 12
    A = y // 100
    B = 2 - A + A // 4
    jd = int(365.25 * (y + 4716)) + int(30.6001 * (m + 1)) + d + B - 1524.5
    n = jd - 2451545.0
    L = (280.460 + 0.9856474 * n) % 360                                  # 太阳平黄经
    g = math.radians((357.528 + 0.9856003 * n) % 360)                     # 平近点角
    lam = math.radians(L + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g))  # 黄经
    eps = math.radians(23.439 - 0.0000004 * n)                              # 黄赤交角
    ra = math.degrees(math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))) % 360
    eot = (L - ra + 180) % 360 - 180                                      # 归一到 (−180, 180]
    return eot * 4.0                                                       # 度 → 分钟


def true_solar_time(iso: str, hour: str = "09:00", lon=None) -> dict:
    """北京时间（东八区平太阳时）→ 当地真太阳时。

        真太阳时 = 北京时间 + 经度修正 + 均时差
        经度修正 = (当地经度 − 120°) × 4 分      （地球 1° = 4 分钟）
        均时差   = 视太阳时 − 平太阳时           （黄赤交角 + 轨道离心率所致）

    lon：None → 用 DEFAULT_SITE（广东·海丰）；数值 → 按该东经度数；
         False → 不修正，原值透传。

    跨日必须同步回退/前进日历日：如北京时间 00:10 → 真太阳时 23:51（属前一日晚子时），
    若仍按原日历日取日柱，则全盘错一日。此处已按 dingju「晚子时日柱不变」口径处理。
    """
    if lon is False:
        return {"名": "不修正（原值透传）", "日期": iso, "时刻": hour,
                "经度": None, "经度修正分钟": 0.0, "均时差分钟": 0.0,
                "总修正分钟": 0.0, "时支": _hour_zhi(hour)}
    if lon is None:
        lon, site = DEFAULT_SITE["经度"], DEFAULT_SITE["名"]
    else:
        site = "自定义经度 %s°E" % lon
    dt = _dt(iso, hour)
    lon_corr = (float(lon) - 120.0) * 4.0
    eot = _equation_of_time(dt.year, dt.month, dt.day)
    total = lon_corr + eot
    t2 = dt + timedelta(minutes=total)
    hm = t2.strftime("%H:%M")
    return {"名": site, "日期": t2.strftime("%Y-%m-%d"), "时刻": hm,
            "经度": float(lon), "经度修正分钟": round(lon_corr, 2),
            "均时差分钟": round(eot, 2), "总修正分钟": round(total, 2),
            "时支": _hour_zhi(hm), "跨日": t2.strftime("%Y-%m-%d") != iso}


# ─── 行年推演（P1-4）──────────────────────────────────────────────────────
# 狭义「行年」标准用法（用户 2026-10-31 口述）：
#   男命：一岁起 丙寅，顺行六十甲子
#   女命：一岁起 壬申，逆行六十甲子
#   数到「虚岁」对应干支，再取该干支在天地盘上的上神，即「行年上神」，
#   与「本命上神」配合断吉凶。
#
# 要点：丙寅／壬申是**起点**而非生年——即不论何年生，男一岁皆从丙寅起算。
# 自检：丙寅在六十甲子序 3（索引 2）、壬申序 9（索引 8），相差 6 位；
#       寅与申隔六为六冲。与用户「男女起点相差 6 位（六冲）」之说完全自洽。
_XINGNIAN_QI = {"男": 2, "女": 8}   # 六十甲子索引起点：男=丙寅(2)，女=壬申(8)
_XINGNIAN_START = {"男": "丙寅", "女": "壬申"}


def xingnian(birth_year: int, sex: str, year: int = None) -> dict:
    """行年推演：男一岁起丙寅顺行，女一岁起壬申逆行，按虚岁数到对应干支。

    birth_year 出生公历年；sex '男'/'女'；year 目标年（默认当前年）。
    虚岁按「公历年差 + 1」简化：出生即 1 岁，每跨一个公历年 +1。

    诚实边界：严格虚岁应以农历春节（或立春）时刻为界，
    本实现取公历年简化，跨春节前后的个案可能差 1 岁，标注待核。
    """
    if sex not in _XINGNIAN_QI:
        raise ValueError("sex 须为 '男' 或 '女'，收到 %r" % (sex,))
    y = year if year is not None else datetime.now().year
    xu = y - int(birth_year) + 1
    if xu < 1:
        raise ValueError("出生年晚于目标年：%s > %s" % (birth_year, y))
    q = _XINGNIAN_QI[sex]
    step = (xu - 1) if sex == "男" else -(xu - 1)
    idx = (q + step) % 60
    gz = GZ60[idx]
    return {"性别": sex, "出生年": int(birth_year), "目标年": y, "虚岁": xu,
            "行年干支": gz, "行年支": gz[1], "行年干": gz[0],
            "起点": _XINGNIAN_START[sex], "行法": "顺行" if sex == "男" else "逆行"}


def xingnian_shangshen(tp: dict, birth_year: int = None, sex: str = None,
                       year: int = None, ben_ming_zhi: str = None) -> dict:
    """行年上神 + 本命上神：取行年支／本命支在天盘上所乘之神。

    tp 天盘 {地支: 天盘神}；birth_year/sex 给定时推行年；
    ben_ming_zhi 本命（年柱支）给定时一并取本命上神。
    二者任一缺失则该项 None，不臆造。
    """
    out = {"行年": None, "行年上神": None, "本命": None, "本命上神": None}
    if birth_year is not None and sex is not None and tp:
        xn = xingnian(birth_year, sex, year)
        out["行年"] = xn
        out["行年上神"] = tp.get(xn["行年支"])
    if ben_ming_zhi and tp:
        out["本命"] = ben_ming_zhi
        out["本命上神"] = tp.get(ben_ming_zhi)
    return out


def tianpan(iso: str, hour: str = "09:00", lon=None) -> dict:
    """月将加时排天盘：月将加于时支，转天盘顺行（将随宫进）。

    2026-10-23 方向修正：原「宫进将退」公式有误。据《钦定古今图书集成·艺术典》
    乙卯日寅时子将课式逐字验算（四课寅乙/子寅/丑卯/亥丑、二下贼上、涉害取亥），
    《订讹》丁卯日例（丑加卯、亥加丑、两下克上）亦仅在此方向下自洽：
    天盘[宫] = 月将 + (宫 - 时支)，沿十二宫顺行进将。

    lon：给定时 hour 为真太阳时刻度，并同步平移节气时刻表（见 yue_jiang 说明）。
    """
    yj = yue_jiang(iso, hour, lon)
    sz = _hour_zhi(hour)
    m, h = ZHI.index(yj["月将"]), ZHI.index(sz)
    tp = {ZHI[i]: ZHI[(m + (i - h)) % 12] for i in range(12)}
    return {"月将": yj["月将"], "月将名": yj["月将名"], "交将中气时刻": yj["交将中气时刻"],
            "时支": sz, "天地盘": {"地盘": {z: z for z in ZHI}, "天盘": tp}}


def sike(iso: str, hour: str = "09:00", tp: dict = None) -> list:
    """四课（八字）：一课=干寄宫上神/日干；二课=一课上神之上神/一课上神；
    三课=日支上神/日支；四课=三课上神之上神/三课上神。一三阳二四阴（赋文）。

    2026-10-23 修正：原简化结构（二课=日干、四课=日支）有误——真四课为八字相因
    （二课下即一课上、四课下即三课上），贼克判定必须用八字结构。
    「临」= 上神所落之宫（一课临干寄宫），供涉害数加临起算用。
    """
    if tp is None:
        tp = tianpan(iso, hour)["天地盘"]["天盘"]
    p = dingju(iso, hour)["四柱"]
    ri_gan, ri_zhi = p["日柱"][0], p["日柱"][1]
    gg = _JIGONG[ri_gan]                       # 干寄宫
    s1, s2 = tp[gg], tp[tp[gg]]                # 一、二课上神
    s3, s4 = tp[ri_zhi], tp[tp[ri_zhi]]        # 三、四课上神
    return [
        {"课": "第一课", "阴阳": "阳", "上神": s1, "临": gg, "下神": ri_gan,
         "释": f"{ri_gan}寄{gg}宫，上见{s1}"},
        {"课": "第二课", "阴阳": "阴", "上神": s2, "临": s1, "下神": s1,
         "释": f"一课上神{s1}位，上见{s2}"},
        {"课": "第三课", "阴阳": "阳", "上神": s3, "临": ri_zhi, "下神": ri_zhi,
         "释": f"日支{ri_zhi}宫，上见{s3}"},
        {"课": "第四课", "阴阳": "阴", "上神": s4, "临": s3, "下神": s3,
         "释": f"三课上神{s3}位，上见{s4}"},
    ]


def guiren_pan(ri_gan: str, hour: str = "09:00", tp: dict = None) -> dict:
    """贵人起宫 + 十二天将布盘（口径 B，2026-10-23 M1 据《大六壬指南》及诸家校正）。

    贵人歌诀（《六壬大全》卷四 / 《大六壬指南》同用此诀）：
      「甲戊庚牛羊（丑未），乙己鼠猴乡（子申），丙丁猪鸡位（亥酉），
        壬癸蛇兔藏（巳卯），六辛逢马虎（午寅）。」
      每句前一字为昼（阳）贵、后一字为夜（阴）贵；流派差异（如"甲羊戊庚牛"）
      以《大六壬指南》原文为准（甲戊庚昼丑夜未）。
    昼夜界：卯至申时用昼贵，酉至寅时用夜贵（卯酉为界）。

    口径 B（ authoritative ）：贵人「乘」天盘之乘神支（如辛昼贵=午，则贵人骑天盘午）；
    顺逆由该乘神所临之「地盘宫」定——地盘宫在亥子丑寅卯辰则顺行布将，
    在巳午未申酉戌则逆行布将；再按 贵人→螣蛇→朱雀→六合→勾陈→青龙→天空→
    白虎→太常→玄武→太阴→天后 次序，顺行逐宫递增、逆行逐宫递减，天将键于天盘支。

    ⚠️ 旧版缺陷（口径 A，已废弃）：未取天地盘，直接把「贵人之支」当宫并据
    `乘神∈亥辰` 判顺逆，与「贵人乘天盘、顺逆看乘神所临地盘宫」不符；当乘神与其
    所临地盘宫分属顺/逆两区时顺逆判错。现版须传入天地盘 tp（地盘宫→天盘支）。
    """
    sz = _hour_zhi(hour)
    is_day = sz in _DAY_ZHI
    cheng = _YANG_GUI[ri_gan] if is_day else _YIN_GUI[ri_gan]   # 乘神：贵人骑的天盘支
    if tp is None:
        raise ValueError("guiren_pan 现须传入天地盘 tp（口径B：顺逆由乘神所临地盘宫定）")
    lin_gong = next(z for z in ZHI if tp[z] == cheng)           # 乘神所临之地盘宫
    shun = lin_gong in _SHUN                                    # 地盘宫∈亥辰→顺
    c0 = ZHI.index(cheng)
    pan = {}
    for k, shen in enumerate(GUISHEN_ORDER):
        pan[ZHI[(c0 + (k if shun else -k)) % 12]] = shen         # 天将键于天盘支
    return {"昼夜": "昼" if is_day else "夜", "时支": sz, "日干": ri_gan,
            "贵人之支": cheng, "贵人乘天盘": cheng, "所临地盘宫": lin_gong,
            "顺逆": "顺行" if shun else "逆行",
            "贵神盘": pan, "tian_jiang": pan}


def paipan(iso: str, hour: str = "09:00", lon=None) -> dict:
    """六壬排盘（不含三传）：天盘 + 四课 + 贵人盘 + 月令支（附录 C.6.4）。

    lon：给定时 hour 为真太阳时刻度（见 yue_jiang 说明）；None 维持北京时间口径。
    """
    tp = tianpan(iso, hour, lon)
    p = dingju(iso, hour)["四柱"]
    ri_gan = p["日柱"][0]
    return {
        "日期": iso, "占时": hour,
        "日柱": p["日柱"], "时支": tp["时支"],
        "月将": {"将": tp["月将"], "将名": tp["月将名"], "交将中气时刻": tp["交将中气时刻"]},
        "yue_ling": p["月柱"][1],  # C.6.4：月令支（四柱引擎节气口径），得地判据取用
        "天地盘": tp["天地盘"],
        "四课": sike(iso, hour, tp["天地盘"]["天盘"]),
        "贵人": guiren_pan(ri_gan, hour, tp["天地盘"]["天盘"]),
        "口径": "北京时间起课（未作真太阳时修正）；月将按中气换将；昼卯至申/夜酉至寅",
    }


# ==================== 三传（九宗门最小版六法，口径裁定 B10） ====================

from bazi import GAN_WX, ZHI_WX, ZHI_CANG, _KE  # 共享五行/藏干/克关系底座

_YANG_ZHI = set("子寅辰午申戌")
_YIN_ZHI = set("丑卯巳未酉亥")
_YANG_GAN = set("甲丙戊庚壬")
_MENG = set("寅申巳亥")
_ZHONG = set("子午卯酉")
_XING = _L["九宗门"]["_刑"]
_ZIXING = set(_L["九宗门"]["_自刑"])
_YIMA = _L["九宗门"]["_驿马"]
_GAN_HE = {"甲": "己", "己": "甲", "乙": "庚", "庚": "乙", "丙": "辛",
           "辛": "丙", "丁": "壬", "壬": "丁", "戊": "癸", "癸": "戊"}   # 天干五合
_ZHI_HE = {"子": "丑", "丑": "子", "寅": "亥", "亥": "寅", "卯": "戌", "戌": "卯",
           "辰": "酉", "酉": "辰", "巳": "申", "申": "巳", "午": "未", "未": "午"}  # 地支六合
_ZHI_PO = {"子": "酉", "酉": "子", "午": "卯", "卯": "午",
           "申": "巳", "巳": "申", "寅": "亥", "亥": "寅",
           "辰": "丑", "丑": "辰", "戌": "未", "未": "戌"}  # 地支六破


def _chong(z: str) -> str:
    return ZHI[(ZHI.index(z) + 6) % 12]


def _ke(a: str, b: str) -> bool:
    return (a, b) in _KE


def _wx(ch: str) -> str:
    """天干或地支 → 五行。"""
    return GAN_WX[ch] if ch in GAN_WX else ZHI_WX[ch]


def _zeke(sike: list) -> list:
    """四课克贼候选 [(课, '克'/'贼', 上神, 临)]。上克下=克，下贼上=贼。"""
    out = []
    for k in sike:
        uw, dw = ZHI_WX[k["上神"]], _wx(k["下神"])
        if _ke(uw, dw):
            out.append((k, "克", k["上神"], k["临"]))
        elif _ke(dw, uw):
            out.append((k, "贼", k["上神"], k["临"]))
    return out


def _shehai_num(shen: str, lin: str) -> int:
    """涉害数：自加临之宫顺行归本家（不含两端），数沿途克候选神者（支五行+宫藏干）。

    依据 B10-1：《大六壬说约》/易德轩详解互证版；四库本个别例证数不合，已注存疑。
    """
    i0, i1 = ZHI.index(lin), ZHI.index(shen)
    wx = ZHI_WX[shen]
    n, i = 0, (i0 + 1) % 12
    while i != i1:
        z = ZHI[i]
        if _ke(ZHI_WX[z], wx):
            n += 1
        for g in ZHI_CANG[z]:
            if _ke(GAN_WX[g], wx):
                n += 1
        i = (i + 1) % 12
    return n


def _zei_ke_pool(zeke: list) -> list:
    """先贼后克：有下贼上则只取贼课，不论上克下。

    依据《大六壬指南》「取课先从下贼呼，如无下贼上克初」及重审课注
    「因只有一下贼上并无一上克下撬杂于其间」；《贺氏六壬小手册》
    「有的除了一下贼上，还会有一个或几个上克下，但此时只以下贼上取用，不论上克下」。
    """
    zei = [c for c in zeke if c[1] == "贼"]
    return zei if zei else zeke


def _choose_chuan(cands: list, ri_gan: str, tp: dict, ri_zhi: str, gg: str):
    """克贼/遥克候选 → (初传上神, 裁断, 明细)。单一→裁断'直取'（课体名由调用方按宗门定）。"""
    if len(cands) == 1:
        return cands[0][2], "直取", f"一{cands[0][1]}独现，取{cands[0][2]}"
    # 比用：取与日干同阴阳者
    bi = [c for c in cands if (c[2] in _YANG_ZHI) == (ri_gan in _YANG_GAN)]
    if len(bi) == 1:
        return bi[0][2], "比用", f"多{cands[0][1]}并见，比用取同阴阳之{bi[0][2]}"
    pool = bi if bi else cands
    if len(pool) == 1:
        return pool[0][2], "比用", f"多克贼并见，比用取同阴阳之{pool[0][2]}"
    # 涉害
    nums = [(c, _shehai_num(c[2], c[3])) for c in pool]
    mx = max(n for _, n in nums)
    top = [c for c, n in nums if n == mx]
    detail = "；".join(f"{c[2]}（临{c[3]}）害{n}" for c, n in nums)
    if len(top) == 1:
        return top[0][2], "涉害", f"涉害数：{detail}，{top[0][2]}最深"
    # 涉害等 → 孟（见机）→ 仲（察微）→ 复等（缀瑕）；候选按上神去重后判惟一
    # （别责/八专结构日有二课=三课或二课=四课的重复行，不去重会错落缀瑕）
    meng = {c[2] for c in top if c[2] in _MENG}
    if len(meng) == 1:
        z = meng.pop()
        return z, "见机", f"涉害等（{detail}），取四孟{z}"
    if not meng:
        zhong = {c[2] for c in top if c[2] in _ZHONG}
        if len(zhong) == 1:
            z = zhong.pop()
            return z, "察微", f"涉害等（{detail}），无孟取四仲{z}"
    fix = tp[gg] if ri_gan in _YANG_GAN else tp[ri_zhi]
    return fix, "缀瑕", f"涉害孟仲季复等（{detail}），{'阳日取干上神' if ri_gan in _YANG_GAN else '阴日取支上神'}{fix}"


def _zongmen_of(cai: str, default: str) -> str:
    """九宗门独立入口：比用、涉害从贼克/遥克的裁断里独立成宗门名。
    课体/裁断字段原样保留（知一、涉害、见机、察微、缀瑕仍可回溯），仅宗门栏单列。"""
    if cai in ("比用", "知一"):
        return "比用"
    if cai in ("涉害", "见机", "察微", "缀瑕"):
        return "涉害"
    return default


def _fuyin_chain(chu: str, tp: dict, ri_zhi: str) -> list:
    """伏吟中末：中=刑[初]；初自刑→中=支上神；中自刑→末=冲[中]；
    互刑回环（刑[中]回到初传，子卯互刑）→末=冲[中]。
    依据《大六壬指南》：「丁己辛三卯日，初传卯，中传子，末传午，中传虽非自刑，
    亦当取中冲为末传，此又不可不知」；易德轩伏吟全表「丁己卯→卯子午」同。
    """
    zhong = tp[ri_zhi] if chu in _ZIXING else _XING[chu]
    mo = _chong(zhong) if zhong in _ZIXING or _XING[zhong] == chu else _XING[zhong]
    return [chu, zhong, mo]


def _yaoke(sike: list, ri_gan: str):
    """遥克候选：蒿矢=二三四课上神克日干（优先）；弹射=日干克二三四课上神。"""
    gw = GAN_WX[ri_gan]
    haoshi = [(k, "蒿矢", k["上神"], k["临"]) for k in sike[1:]
              if _ke(ZHI_WX[k["上神"]], gw)]
    tanshe = [(k, "弹射", k["上神"], k["临"]) for k in sike[1:]
              if _ke(gw, ZHI_WX[k["上神"]])]
    if haoshi:
        return haoshi, "蒿矢"
    if tanshe:
        return tanshe, "弹射"
    return None, None


def sanchuan(iso: str, hour: str = "09:00", lon=None) -> dict:
    """三传起法（九宗门最小版六法：贼克/比用/涉害/遥克/伏吟/反吟；昴星/八专/别责二期）。

    口径裁定 B10（2026-10-23）。判定顺序（据井栏六日特例校准）：
      1. 伏吟（月将=时支）：有克贼=不虞（仍取克贼发用，伏吟仅干课一课可克）；
         无克贼阳日=自任（干上神）、阴日=自信（支上神）；中末用刑链。不取遥克。
      2. 反吟（月将占时六冲）：有克贼=无依（贼克链发用，中末取上神）；
         无克贼=井栏（初传日支驿马，中传支上神，末传干上神）。不取遥克。
      3. 八专/别责（二期）：仅无克贼时拦截——八专=干寄宫即日支（两课）；
         别责=一课上神临日支（二课=三课，三课）。
      4. 贼克 → 比用 → 涉害（元首/重审/知一/涉害/见机/察微/缀瑕）。
      5. 遥克 → 比用 → 涉害（蒿矢优先、弹射次之）。
      6. 其余（昴星）二期。
    顺序依据：伏吟/反吟先于八专——《六壬大全》井栏六日（丁丑、丁未、己丑、己未、辛丑、辛未）
    中丁未、辛丑本身即八专日，仍归井栏，证天地盘课体优先于课体不全。
    中末传相因：中=天盘[初]，末=天盘[中]（伏吟用刑链除外）。
    """
    pp = paipan(iso, hour, lon)
    tp = pp["天地盘"]["天盘"]
    sk = pp["四课"]
    ri_gan, ri_zhi = pp["日柱"][0], pp["日柱"][1]
    gg = _JIGONG[ri_gan]
    yang = ri_gan in _YANG_GAN
    mj, sz = pp["月将"]["将"], pp["时支"]
    zeke = _zeke(sk)
    base = {"日期": iso, "占时": hour, "日柱": pp["日柱"], "四课": sk,
            "口径": "最小版六法（B10）；北京时间起课；涉害为通行整理本互证口径"}

    # 1. 伏吟：月将即时支（天地盘重合）
    if mj == sz:
        if zeke:
            chu = zeke[0][2]
            chuan = _fuyin_chain(chu, tp, ri_zhi)
            return {**base, "宗门": "伏吟", "课体": "不虞", "三传": chuan,
                    "裁断": f"直取（{zeke[0][1]}）{chu}，伏吟有克贼仍取克贼发用，刑传",
                    "备注": "伏吟仅干课一课可克，单一不须比用"}
        chu = tp[gg] if yang else tp[ri_zhi]
        chuan = _fuyin_chain(chu, tp, ri_zhi)
        return {**base, "宗门": "伏吟", "课体": "自任" if yang else "自信",
                "三传": chuan,
                "裁断": f"{'阳日取干上神' if yang else '阴日取支上神'}{chu}，刑传"}

    # 2. 反吟：月将与占时六冲
    if _chong(mj) == sz:
        if zeke:
            pool = _zei_ke_pool(zeke)          # 先贼后克（同贼克链）
            chu, cai, how = _choose_chuan(pool, ri_gan, tp, ri_zhi, gg)
            chuan = [chu, tp[chu], tp[tp[chu]]]
            return {**base, "宗门": "反吟", "课体": "无依", "三传": chuan,
                    "裁断": f"{cai}：{how}；反吟取上神相因"}
        chu = _YIMA[ri_zhi]
        chuan = [chu, tp[ri_zhi], tp[gg]]
        return {**base, "宗门": "反吟", "课体": "井栏", "三传": chuan,
                "裁断": f"反吟无克，取日支驿马{chu}，中传支上神，末传干上神"}

    # 3. 八专/别责（二期，仅无克贼时拦截）
    if not zeke and gg == ri_zhi:
        chu = tp[gg]
        chuan = [chu, tp[ri_zhi], chu]
        return {**base, "宗门": "八专", "课体": "八专", "三传": chuan,
                "裁断": f"干支同体（{ri_gan}{ri_zhi}），干上神{chu}为初，中支上、末干上（同宫三传相因）",
                "依据": "《六壬大全》八专课：取干上神为初传，支上神为中传，干上神为末传"}
    if not zeke and tp[gg] == ri_zhi:
        if yang:
            he_gan = _GAN_HE[ri_gan]
            chu = tp[_JIGONG[he_gan]]
            cz = f"刚日取干合（{ri_gan}合{he_gan}）上神{chu}为初"
        else:
            he_zhi = _ZHI_HE[ri_zhi]
            chu = tp[he_zhi]
            cz = f"柔日取支合（{ri_zhi}合{he_zhi}）上神{chu}为初"
        chuan = [chu, tp[gg], tp[gg]]
        return {**base, "宗门": "别责", "课体": "别责", "三传": chuan,
                "裁断": f"四课三课（干上神临日支），{cz}，中末俱取干上神{tp[gg]}",
                "依据": "《御定六壬直指》别责法：刚日干合上神发用、柔日支合上神发用，中末俱干上神"}

    # 4. 贼克 → 比用 → 涉害（先贼后克：有下贼上只取贼课，不论上克下）
    if zeke:
        pool = _zei_ke_pool(zeke)
        chu, cai, how = _choose_chuan(pool, ri_gan, tp, ri_zhi, gg)
        if cai == "直取":
            cai = "元首" if pool[0][1] == "克" else "重审"
        elif cai == "比用":
            cai = "知一"
        chuan = [chu, tp[chu], tp[tp[chu]]]
        return {**base, "宗门": _zongmen_of(cai, "贼克"), "课体": cai, "三传": chuan, "裁断": how}

    # 5. 遥克 → 比用 → 涉害
    yk, yname = _yaoke(sk, ri_gan)
    if yk:
        chu, cai, how = _choose_chuan(yk, ri_gan, tp, ri_zhi, gg)
        chuan = [chu, tp[chu], tp[tp[chu]]]
        return {**base, "宗门": _zongmen_of(cai, "遥克"), "课体": yname, "三传": chuan,
                "裁断": f"{cai}：{how}"}

    # 6. 昴星（二期）：四课无克贼、无遥克（已越过伏吟/反吟/八专/别责/贼克/遥克）
    mao = tp["酉"]
    if yang:
        chuan = [mao, tp[ri_zhi], tp[gg]]
        cz = f"刚日取酉上神{mao}为初，中支上{tp[ri_zhi]}、末干上{tp[gg]}"
    else:
        # 柔日：酉下神 = 酉所临地盘本宫（天盘落酉之宫）
        xia = next((z for z in ZHI if tp[z] == "酉"), None)
        chuan = [xia, tp[gg], tp[ri_zhi]]
        cz = f"柔日取酉下神（酉所临地盘本宫）{xia}为初，中干上{tp[gg]}、末支上{tp[ri_zhi]}"
    return {**base, "宗门": "昴星", "课体": "虎视/冬蛇掩目", "三传": chuan,
            "裁断": cz,
            "依据": "昴星课：刚日酉上神为初·支上中·干上末；柔日酉下神（酉所临地盘本宫）为初·干上中·支上末；阴日酉下神取径待权威交叉核验"}


# ==================== 判断层（六亲 / 遁干 / 分类占） ====================
# 净加法：不动排盘层(paipan)与三传层(sanchuan)既有逻辑，仅新增纯函数。
# 依据：《六壬大全》《大六壬指南》六亲定义——
#   阳日主：同性为偏、异性为正；同我→比劫、生我→印、我生→食伤、我克→财、克我→官杀。
#   地支六亲按「本气藏干」阴阳论（子藏癸阴→正印、亥藏壬阳→偏印）。

# 五行相生循环（木→火→土→金→水→木）；与 _KE 克关系互补，覆盖生我/我生/我克/克我
_SHENG = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}


def _liuqin_one(ri_gan: str, obj: str) -> str:
    """日干为「我」，求对象(天干或地支)的六亲关系。

    阴阳规则（日主阳干 vs 对象阴阳；地支取本气藏干阴阳）：
      同我：同阴阳→比肩，异→劫财
      生我：异阴阳→正印，同→偏印
      我生：同阴阳→食神，异→伤官
      我克：异阴阳→正财，同→偏财
      克我：异阴阳→正官，同→七杀
    """
    w1, yang1 = GAN_WX[ri_gan], ri_gan in _YANG_GAN
    if obj in GAN:
        w2, yang2 = GAN_WX[obj], obj in _YANG_GAN
    else:
        w2, yang2 = ZHI_WX[obj], ZHI_CANG[obj][0] in _YANG_GAN   # 地支取本气藏干阴阳
    if w2 == w1:
        return "比肩" if yang2 == yang1 else "劫财"
    if _SHENG[w2] == w1:                       # 生我
        return "正印" if yang2 != yang1 else "偏印"
    if _SHENG[w1] == w2:                       # 我生
        return "食神" if yang2 == yang1 else "伤官"
    if _ke(w2, w1):                            # 克我
        return "正官" if yang2 != yang1 else "七杀"
    return "正财" if yang2 != yang1 else "偏财"  # 我克（余下唯一可能）


def liuqin(ri_gan: str, tp: dict, sk: list, chuan: list) -> dict:
    """六亲标注：天盘十二宫 + 四课 + 三传（逐宫六亲）。纯函数，供 judge/分类占复用。"""
    return {
        "日干": ri_gan,
        "天盘六亲": {z: _liuqin_one(ri_gan, tp[z]) for z in ZHI},
        "四课六亲": [{"课": k["课"], "上神": k["上神"],
                     "六亲": _liuqin_one(ri_gan, k["上神"])} for k in sk],
        "三传六亲": [{"传": i + 1, "支": c, "六亲": _liuqin_one(ri_gan, c)}
                     for i, c in enumerate(chuan)] if chuan else None,
    }


# 六十甲子序（甲子=0 … 癸亥=59），用于求旬首
_GAN_ZHI_60 = [GAN[i % 10] + ZHI[i % 12] for i in range(60)]


def _xunshou(ri_zhu: str) -> str:
    """日柱所在旬的旬首干支（甲子/甲戌/甲申/甲午/甲辰/甲寅为首）。"""
    idx = _GAN_ZHI_60.index(ri_zhu)
    return _GAN_ZHI_60[(idx // 10) * 10]


def dungan(ri_zhu: str, tp: dict = None, chuan: list = None) -> dict:
    """六甲旬遁（遁干）：旬首干加旬首支，顺布十干于旬内十支，空亡二支无干。

    依据：六甲旬遁通例（甲子旬戌亥空、甲戌旬申酉空、甲申旬午未空、
    甲午旬辰巳空、甲辰旬寅卯空、甲寅旬子丑空）。返回 支→干 表；
    若传入天盘(tp)/三传(chuan)，另配「天盘遁干」「三传遁干」（供 judge 与分类占用）。
    """
    xs = _xunshou(ri_zhu)
    g0, z0 = GAN.index(xs[0]), ZHI.index(xs[1])
    table = {}
    for k in range(10):
        table[ZHI[(z0 + k) % 12]] = GAN[(g0 + k) % 10]
    kong = [ZHI[(z0 + 10) % 12], ZHI[(z0 + 11) % 12]]
    for z in kong:
        table[z] = None
    out = {"旬首": xs, "空亡": kong, "遁干表": table}
    if tp is not None:
        out["天盘遁干"] = {z: table[tp[z]] for z in ZHI}
    if chuan is not None:
        out["三传遁干"] = [{"传": i + 1, "支": c, "遁干": table.get(c)}
                           for i, c in enumerate(chuan)]
    return out


# 十干禄（禄神）：甲禄寅、乙禄卯、丙戊禄巳、丁己禄午、庚禄申、辛禄酉、壬禄亥、癸禄子
_LU = {"甲": "寅", "乙": "卯", "丙": "巳", "戊": "巳", "丁": "午",
       "己": "午", "庚": "申", "辛": "酉", "壬": "亥", "癸": "子"}


def _yongshen_status(z: str, ri_gan: str, sk: list, chuan: list, kong: list) -> dict:
    """单一用神支的状态判读：六亲、是否现于四课/三传、空亡、冲、刑。"""
    sike_shen = [k["上神"] for k in sk]
    in_chuan = [i + 1 for i, c in enumerate(chuan) if c == z] if chuan else []
    return {
        "支": z,
        "六亲": _liuqin_one(ri_gan, z),
        "在四课": z in sike_shen,
        "在三传": in_chuan,
        "空亡": z in kong,
        "冲": _chong(z),
        "刑": _XING.get(z),
    }


def fenlei_zhan(zhanlei: str, ri_gan: str, ri_zhi: str, tp: dict, sk: list,
                chuan: list, guiren_pan: dict, sex: str = None) -> dict:
    """分类占（用神取象 + 状态判读）。依据《合参总篇》第三/四/六节口径，首批 5 类。

    用神清单（总篇原文）：
      求财 → 妻财（我克者）；求官 → 官鬼（克我者），兼看印绶禄马；
      婚姻 → 男财女官 + 六合；疾病 → 官鬼 + 白虎/勾陈；出行 → 驿马 + 青龙。
    状态：是否在四课/三传出现、空亡、刑冲、六亲救应。
    注：行年救应（疾病）等精细取法标「依据待补」，不臆造。

    sex 参数（婚姻占专用）：修正「性别视角」局限——
      sex='女' → 女看官（官鬼为用神）；sex='男' → 男看财（妻财为用神）；
      不传（None）→ 退回旧行为（按占日干阴阳切换，向后兼容既有调用）。
    婚嫁场景事主即新娘，调用方（marriage_screen）应传 sex='女'。
    """
    ri_zhu = ri_gan + ri_zhi
    kong = dungan(ri_zhu)["空亡"]
    cai = [z for z in ZHI if _liuqin_one(ri_gan, z) in ("正财", "偏财")]   # 妻财
    guan = [z for z in ZHI if _liuqin_one(ri_gan, z) in ("正官", "七杀")]  # 官鬼
    yin = [z for z in ZHI if _liuqin_one(ri_gan, z) in ("正印", "偏印")]   # 印绶
    shen_zhi = {v: k for k, v in guiren_pan.items()}                      # 神将→支
    yima = _YIMA[ri_zhi]                                                 # 驿马
    lu = _LU[ri_gan]                                                    # 禄

    if zhanlei == "求财":
        ys = [("妻财", z) for z in cai]
    elif zhanlei == "求官":
        ys = [("官鬼", z) for z in guan] + [("印绶", z) for z in yin] + [("禄", lu)]
    elif zhanlei == "婚姻":
        # 性别视角：传 sex 时以事主性别为准；不传则退回「按占日干阴阳」旧行为（向后兼容）
        if sex == "男":
            zhu = cai
        elif sex == "女":
            zhu = guan
        else:
            zhu = cai if ri_gan in _YANG_GAN else guan
        ys = [("用神", z) for z in zhu] + [("六合", shen_zhi["六合"])]
    elif zhanlei == "疾病":
        ys = ([("官鬼", z) for z in guan] +
              [("白虎", shen_zhi["白虎"]), ("勾陈", shen_zhi["勾陈"])])
    elif zhanlei == "出行":
        ys = [("驿马", yima), ("青龙", shen_zhi["青龙"])]
    else:
        return {"占类": zhanlei, "用神": [], "提要": "未支持占类"}

    detail = [_yongshen_status(z, ri_gan, sk, chuan, kong) for _, z in ys]
    for d, (nm, _) in zip(detail, ys):
        d["用神名"] = nm
    # 简记提要
    xian = [d for d in detail if d["在三传"] or d["在四课"]]
    kong_ys = [d["用神名"] + d["支"] for d in detail if d["空亡"]]
    ti = (f"{zhanlei}：用神" + ("现于课传（" + "、".join(
        f"{d['用神名']}{d['支']}第{'/'.join(map(str, d['在三传']))}传" if d["在三传"]
        else f"{d['用神名']}{d['支']}四课"
        for d in xian) + "）" if xian else "未现课传") +
        ("；空亡：" + "、".join(kong_ys) if kong_ys else "；不空亡"))
    return {"占类": zhanlei, "用神": detail, "提要": ti}


# ==================== 六壬神煞库（P0-1，2026-10-30；元数据见 data/liuren.json「神煞」）====================

_SH = {'申': '水', '子': '水', '辰': '水', '亥': '木', '卯': '木', '未': '木',
       '寅': '火', '午': '火', '戌': '火', '巳': '金', '酉': '金', '丑': '金'}
_SH2 = {
    '水': {'驿马': '寅', '将星': '子', '华盖': '辰', '劫煞': '巳', '灾煞': '午', '岁煞': '未'},
    '木': {'驿马': '巳', '将星': '卯', '华盖': '未', '劫煞': '申', '灾煞': '酉', '岁煞': '戌'},
    '火': {'驿马': '申', '将星': '午', '华盖': '戌', '劫煞': '亥', '灾煞': '子', '岁煞': '丑'},
    '金': {'驿马': '亥', '将星': '酉', '华盖': '丑', '劫煞': '寅', '灾煞': '卯', '岁煞': '辰'},
}
_LIU_HAI = {'子': '未', '丑': '午', '寅': '巳', '卯': '辰', '辰': '卯', '巳': '寅',
            '午': '丑', '未': '子', '申': '亥', '酉': '戌', '戌': '酉', '亥': '申'}
_GAN_LU = {'甲': '寅', '乙': '卯', '丙': '巳', '丁': '午', '戊': '巳', '己': '午',
           '庚': '申', '辛': '酉', '壬': '亥', '癸': '子'}
_GAN_DE = {'甲': '寅', '乙': '辰', '丙': '巳', '丁': '未', '戊': '巳', '己': '未',
           '庚': '申', '辛': '戌', '壬': '亥', '癸': '丑'}
_SUI_DE = {'甲': '甲', '丙': '丙', '戊': '戊', '庚': '庚', '壬': '壬',
           '乙': '庚', '丁': '壬', '己': '甲', '辛': '丙', '癸': '戊'}
_YUE_DE = {'寅': '丙', '午': '丙', '戌': '丙', '申': '壬', '子': '壬', '辰': '壬',
           '亥': '甲', '卯': '甲', '未': '甲', '巳': '庚', '酉': '庚', '丑': '庚'}
_TIAN_DE = {'寅': '丁', '卯': '申', '辰': '壬', '巳': '辛', '午': '戌', '未': '甲',
            '申': '癸', '酉': '寅', '戌': '丙', '亥': '乙', '子': '辰', '丑': '庚'}
_TIAN_DE_HE = {'丁': '壬', '壬': '丁', '辛': '丙', '甲': '己', '癸': '戊', '丙': '辛',
               '乙': '庚', '庚': '乙', '申': '巳', '戌': '卯', '寅': '亥', '辰': '酉'}
_TIAN_MA = {'春': '寅', '夏': '巳', '秋': '申', '冬': '亥'}
_TIAN_SHE = {'寅': '戊寅', '卯': '戊寅', '辰': '戊寅', '巳': '甲午', '午': '甲午', '未': '甲午',
             '申': '戊申', '酉': '戊申', '戌': '戊申', '亥': '甲子', '子': '甲子', '丑': '甲子'}
_MU = {'子': '辰', '丑': '丑', '寅': '未', '卯': '未', '辰': '辰', '巳': '戌',
       '午': '戌', '未': '未', '申': '丑', '酉': '丑', '戌': '戌', '亥': '辰'}
# 破碎煞（又称红砂大煞／红沙日），以月支孟仲季取日支
#   口诀：「四孟月金鸡，四仲蛇，四季见丑日是红砂。」
#     四孟月（寅申巳亥月）→ 见酉日；四仲月（子午卯酉月）→ 见巳日；四季月（辰戌丑未月）→ 见丑日
#   定月以交节为准，不以初一。红砂日为凶日，诸事不宜，择日须避。
# ⚠️ 修错：此处原作 {'孟':'酉','仲':'子','季':'卯'}，仲、季二项与口诀不符，已改正。
_POSUI = {'孟': '酉', '仲': '巳', '季': '丑'}
_TIAN_XI = {'春': '戌', '夏': '丑', '秋': '辰', '冬': '未'}
_GU_CHEN = {'寅': '巳', '卯': '巳', '辰': '巳', '巳': '申', '午': '申', '未': '申',
            '申': '亥', '酉': '亥', '戌': '亥', '亥': '寅', '子': '寅', '丑': '寅'}
_GUA_SU = {'寅': '丑', '卯': '丑', '辰': '丑', '巳': '辰', '午': '辰', '未': '辰',
           '申': '未', '酉': '未', '戌': '未', '亥': '戌', '子': '戌', '丑': '戌'}


def _season(yue_zhi: str) -> str:
    if yue_zhi in ('寅', '卯', '辰'):
        return '春'
    if yue_zhi in ('巳', '午', '未'):
        return '夏'
    if yue_zhi in ('申', '酉', '戌'):
        return '秋'
    return '冬'


def _meng_zhong(yue_zhi: str) -> str:
    if yue_zhi in ('寅', '申', '巳', '亥'):
        return '孟'
    if yue_zhi in ('子', '午', '卯', '酉'):
        return '仲'
    return '季'


def liuren_shensha(iso: str, hour: str = "09:00") -> dict:
    """六壬神煞计算（P0-1）：依通行口诀算出各神煞『落支』，并与 data/liuren.json「神煞」元数据装配输出。

    输入由 dingju 取四柱（年/月/日柱）+ 占时；太岁=年支。返回 {神煞名: {落支, 吉凶, 类别}}。
    诚实边界：吉凶依六壬通行口径，个别流派有异，标待核（见 JSON 元数据）。
    """
    p = dingju(iso, hour)["四柱"]
    ng, nz = p["年柱"][0], p["年柱"][1]
    yz = p["月柱"][1]
    rg, rz = p["日柱"][0], p["日柱"][1]
    meta = _L.get("神煞", {})
    raw = {}
    # 岁煞（太岁 nz）
    sh = _SH[nz]
    raw["太岁"] = nz
    raw["岁破"] = _chong(nz)
    _sd = _SUI_DE.get(ng)
    raw["岁德"] = _sd
    raw["岁德合"] = _GAN_HE.get(_sd) if _sd else None
    for k in ("劫煞", "灾煞", "岁煞"):
        raw["三煞·" + k] = _SH2[sh][k]
    # 月煞
    raw["月建"] = yz
    raw["月破"] = _chong(yz)
    _yd = _YUE_DE.get(yz)
    raw["月德"] = _yd
    raw["月德合"] = _GAN_HE.get(_yd) if _yd else None
    raw["月厌"] = ZHI[(ZHI.index(yz) - 4) % 12]
    raw["天德"] = _TIAN_DE.get(yz)
    raw["天德合"] = _TIAN_DE_HE.get(_TIAN_DE.get(yz))
    raw["天马"] = _TIAN_MA[_season(yz)]
    raw["天赦"] = _TIAN_SHE.get(yz)
    # 支煞（日支 rz）
    dsh = _SH[rz]
    raw["驿马"] = _SH2[dsh]["驿马"]
    raw["六害"] = _LIU_HAI.get(rz)
    raw["华盖"] = _SH2[dsh]["华盖"]
    raw["将星"] = _SH2[dsh]["将星"]
    for k in ("劫煞", "灾煞", "岁煞"):
        raw["支三煞·" + k] = _SH2[dsh][k]
    raw["日墓"] = _MU.get(rz)
    # 干煞
    raw["日禄"] = _GAN_LU.get(rg)
    raw["日德"] = _GAN_DE.get(rg)
    raw["日合"] = _GAN_HE.get(rg)
    # 旬煞
    kong = (dungan(rg + rz) or {}).get("空亡") or []
    raw["旬空"] = "、".join(kong) if kong else None
    raw["闭口"] = ZHI[(ZHI.index(kong[0]) - 10) % 12] if kong else None
    # 其他
    raw["破碎"] = _POSUI[_meng_zhong(yz)]
    raw["天喜"] = _TIAN_XI[_season(yz)]
    raw["孤辰"] = _GU_CHEN.get(nz)
    raw["寡宿"] = _GUA_SU.get(nz)
    out = {}
    for name, zi in raw.items():
        m = meta.get(name, {})
        out[name] = {"落支": zi, "吉凶": m.get("吉凶"), "类别": m.get("类别")}
    return out


# ==================== 毕法赋断语库（P0-2，2026-10-30；数据见 data/liuren.json「毕法赋」）====================

# 五行相生：木→火→土→金→水→木；鬼＝克日干五行者
_SHENG = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}
_GUI_WX = {"木": "金", "土": "木", "水": "土", "火": "水", "金": "火"}
# 六阳位 / 六阴位（第五·第六法）
_YANG = set("子寅辰午申戌")
_YIN = set("丑卯巳未酉亥")


def _bifa_facts(sk, chuan, kong, ri_gan, ri_zhi, shensha, qike):
    """毕法赋触发事实集（引擎可判事实 → True/False）。

    标签与 data/liuren.json「毕法赋」各法条「触发」字段一一对应；
    「触发逻辑=AND」者要求全部命中，其余任一命中即算。

    诚实边界：只编码可由四课/三传/天地盘/遁干/神煞/贵神盘直接判定的事实。
    需年命、行人、月令深浅、占事类别等人工权衡者一律不编码，对应法条标待核。
    —— 天将乘临（贵神盘，guiren_pan 口径 B 键于天盘支）本引擎已装配，
       此前曾误判「天将需人工权衡」而整体压为待核，2026-11-09 已纠正（见天将事实层）。
    """
    facts = {}
    sk = list(sk or [])
    c = list(chuan or [])
    gw = sk[0]["上神"] if len(sk) > 0 else None      # 干上神
    dw = sk[2]["上神"] if len(sk) > 2 else None      # 支上神
    gwx = _wx(ri_gan)
    cai_wx = {"木": "土", "火": "金", "土": "水", "金": "木", "水": "火"}.get(gwx)
    gui_wx = _GUI_WX.get(gwx)
    lu = _GAN_LU.get(ri_gan)                          # 日干禄
    ym = (shensha or {}).get("驿马", {}).get("落支")   # 日支驿马
    tp = ((qike or {}).get("天地盘") or {}).get("天盘")
    yl = (qike or {}).get("yue_ling")
    jg = _JIGONG.get(ri_gan)

    def _sheng(a, b):
        return bool(a) and bool(b) and _SHENG.get(_wx(a)) == _wx(b)

    # —— 空亡类（第七四 空空如也事休追 / 第八二 不行传者考初时）
    facts["初传空亡"] = bool(c) and c[0] in kong
    facts["三传皆空亡"] = len(c) >= 3 and all(z in kong for z in c)
    facts["不行传"] = (len(c) >= 3 and c[0] not in kong
                    and c[1] in kong and c[2] in kong)

    # —— 禄·驿马（第七 旺禄临身 / 第八 权摄不正禄临支 / 第四一 富贵干支逢禄马）
    facts["干上禄"] = bool(gw) and gw == lu
    facts["禄临支"] = bool(lu) and bool(tp) and _luo_gong(tp, lu) == ri_zhi
    facts["干上支驿马"] = bool(gw) and bool(ym) and gw == ym
    facts["支上干禄"] = bool(dw) and dw == lu
    facts["富贵格"] = facts["干上支驿马"] and facts["支上干禄"]

    # —— 三传五行（第十一 众鬼虽彰全不畏 / 第十四 传财太旺反财亏）
    facts["三传皆财"] = bool(c) and all(_wx(z) == cai_wx for z in c)
    facts["三传皆鬼"] = bool(c) and all(_wx(z) == gui_wx for z in c)
    facts["干上制鬼"] = bool(gw) and bool(gui_wx) and _ke(_wx(gw), gui_wx)
    facts["众鬼虽彰全不畏"] = facts["三传皆鬼"] and facts["干上制鬼"]
    facts["财旺月"] = bool(yl) and _wx(yl) == cai_wx
    facts["传财太旺反财亏"] = facts["三传皆财"] and facts["财旺月"]

    # —— 递生 / 互克（第三一 / 第三二）
    if len(c) >= 3:
        facts["三传递生日干"] = (
            (_sheng(c[0], c[1]) and _sheng(c[1], c[2])
             and _sheng(c[2], ri_gan)) or
            (_sheng(c[2], c[1]) and _sheng(c[1], c[0])
             and _sheng(c[0], ri_gan)))
        facts["三传互克"] = (
            (_ke(_wx(c[0]), _wx(c[1])) and _ke(_wx(c[1]), _wx(c[2]))) or
            (_ke(_wx(c[2]), _wx(c[1])) and _ke(_wx(c[1]), _wx(c[0]))))
    else:
        facts["三传递生日干"] = False
        facts["三传互克"] = False

    # —— 干支往来（第二三 彼求我事支传干 / 第二四 我求彼事干传支）
    facts["支传干"] = bool(c) and bool(dw) and c[0] == dw and c[-1] == gw
    facts["干传支"] = bool(c) and bool(gw) and c[0] == gw and c[-1] == dw

    # —— 芜淫（第六四）：干被支上神克、支又被干上神克
    facts["芜淫"] = bool(gw) and bool(dw) and \
        _ke(_wx(gw), _wx(ri_zhi)) and _ke(_wx(dw), gwx)

    # —— 三奇（第四二）：三传遁干 甲戊庚 或 乙丙丁 顺布
    dg = (qike or {}).get("遁干") or {}
    cd = [d.get("遁干") for d in (dg.get("三传遁干") or [])]
    facts["三传遁干三奇"] = cd in (["乙", "丙", "丁"], ["甲", "戊", "庚"])

    # —— 六阳格 / 六阴格（第五 / 第六）：干寄宫·日支·四课上神·三传 皆居阳位 / 阴位
    pool = [z for z in ([jg, ri_zhi] + [k["上神"] for k in sk] + c) if z]
    facts["六阳格"] = bool(pool) and all(z in _YANG for z in pool)
    facts["六阴格"] = bool(pool) and all(z in _YIN for z in pool)

    # —— 天地盘关系：魁度天门（第五一）/ 罡塞鬼户（第五二）/ 天罗地网（第五五）
    if tp and jg:
        facts["魁度天门"] = bool(c) and c[0] == "戌" \
            and _luo_gong(tp, "戌") == "亥"
        facts["罡塞鬼户"] = _luo_gong(tp, "辰") == "寅"
        facts["天罗地网"] = bool(gw) and bool(dw) and \
            gw == ZHI[(ZHI.index(jg) + 1) % 12] and \
            dw == ZHI[(ZHI.index(ri_zhi) + 1) % 12]
        _g = (qike or {}).get("贵人")
        gui = _g.get("贵人乘天盘") if isinstance(_g, dict) else None
        if gui:
            facts["贵人临干宫"] = _luo_gong(tp, gui) == jg
            # 帘幕官（第三）＝ 昼夜互换之贵人：昼占用夜贵、夜占用昼贵
            _lm = (_YIN_GUI.get(ri_gan) if gui == _YANG_GUI.get(ri_gan)
                   else _YANG_GUI.get(ri_gan))
            facts["帘幕贵人临干"] = bool(_lm) and _luo_gong(tp, _lm) == jg

    # —— 宗门 / 课体（原口径透传，保留备用）
    if qike:
        t = qike.get("三传", {})
        for km in ["伏吟", "反吟", "昴星", "别责", "八专", "遥克"]:
            facts["宗门==" + km] = t.get("宗门") == km
        for km in ["元首", "重审", "知一", "察微"]:
            facts["课体==" + km] = t.get("课体") == km

    # —— 十二长生（依日干五行）：长生位取 木亥/火寅/金巳/水申/土寅
    _CS_START = {"木": "亥", "火": "寅", "金": "巳", "水": "申", "土": "寅"}
    def _gong(zhi_wx):
        st = ZHI.index(_CS_START[zhi_wx])
        _nm = ["长生", "沐浴", "冠带", "临官", "帝旺", "衰", "病", "死", "墓", "绝", "胎", "养"]
        return {_nm[i]: ZHI[(st + i) % 12] for i in range(12)}
    _gw = _gong(_wx(ri_gan)); _dz = _gong(_wx(ri_zhi))
    # 旬首 / 旬尾（闭口、首尾相见用）
    # 旬首为干支串（如 '甲午'），末位即旬首支；旬尾支直接取引擎权威空亡之首支（计数取真值）
    _xs = (qike or {}).get("遁干", {}).get("旬首")
    if isinstance(_xs, str) and len(_xs) >= 2:
        _xs_z = _xs[1]            # 旬首支
    elif isinstance(_xs, (list, tuple)) and len(_xs) > 1:
        _xs_z = _xs[1]
    else:
        _xs_z = None
    _kong_z = (qike or {}).get("遁干", {}).get("空亡") or []
    _xw_z = _kong_z[0] if isinstance(_kong_z, (list, tuple)) and _kong_z else None  # 旬尾支=空亡首支

    def _he(a, b):  return bool(a) and bool(b) and _ZHI_HE.get(a) == b
    def _hai(a, b): return bool(a) and bool(b) and _LIU_HAI.get(a) == b
    def _xing(a, b): return bool(a) and bool(b) and _XING.get(a) == b

    # —— 干支往来（第九 避难逃生 / 第十二 交车相合 / 第十三 上下皆合）
    facts["干加支或支加干"] = bool(gw) and bool(dw) and (gw == ri_zhi or dw == ri_gan)
    facts["干支上神六合"] = _he(gw, dw)
    # 天地上下皆合 = 干支上神六合(上下) 且 干支自合(天地)：干寄宫与日支地支六合
    _jg = _JIGONG.get(ri_gan)
    _gan_zhi_he = bool(_jg) and bool(ri_zhi) and _ZHI_HE.get(_jg) == ri_zhi
    facts["天地上下皆合"] = _he(gw, dw) and _gan_zhi_he
    # —— 首尾相见（第二）：干上旬尾支上旬首，或干上旬首支上旬尾
    if _xs_z and _xw_z:
        facts["首尾相见"] = ((gw == _xw_z and dw == _xs_z) or
                              (gw == _xs_z and dw == _xw_z))
    # —— 递生 / 互克 延伸（第二八 末助初 / 第七四 来去俱空）
    if len(c) >= 3:
        facts["末助初"] = _sheng(c[2], c[0])
        facts["初末空亡"] = (c[0] in kong) and (c[2] in kong)
    # —— 彼此全伤 / 相害 / 互生 / 相刑（第五四/六七/六八/七五）
    facts["彼此全伤"] = bool(gw) and bool(dw) and \
        _ke(_wx(gw), _wx(ri_zhi)) and _ke(_wx(dw), _wx(ri_gan))
    facts["干支上神相害"] = _hai(gw, dw)
    facts["干支上神互生"] = bool(gw) and bool(dw) and \
        _sheng(gw, ri_gan) and _sheng(dw, ri_zhi)
    facts["干支上神相刑"] = _xing(gw, dw)
    # —— 闭口（第二九）：初传为旬首或旬尾
    facts["初传闭口"] = bool(c) and bool(_xs_z) and c[0] in (_xs_z, _xw_z)
    # —— 十二长生：败/死/绝/墓（干支皆败/人宅皆死/干支值绝/干支乘墓）
    facts["干支上神败"] = bool(gw) and bool(dw) and \
        (gw == _gw["沐浴"]) and (dw == _dz["沐浴"])
    facts["干支上神死"] = bool(gw) and bool(dw) and \
        (gw == _gw["死"]) and (dw == _dz["死"])
    facts["干支上神绝"] = bool(gw) and bool(dw) and \
        (gw == _gw["绝"] or dw == _dz["绝"])
    facts["干乘墓"] = bool(gw) and (gw == _gw["墓"])
    facts["支乘墓"] = bool(dw) and (dw == (_MU.get(ri_zhi)))
    facts["干支乘墓"] = facts["干乘墓"] and facts["支乘墓"]
    facts["干或支坐墓"] = facts["干乘墓"] or facts["支乘墓"]
    # —— 三传三六合（第八三 万事喜忻三六合）
    if len(c) >= 3:
        _sanhe = ({"申","子","辰"}, {"亥","卯","未"}, {"寅","午","戌"}, {"巳","酉","丑"})
        facts["三传三六合"] = (set(c) in _sanhe) or \
            (_he(c[0], c[1]) and _he(c[1], c[2]))
    # —— 天网课（DL10，《六壬大全》课经集）：占时与初传（用神）同克日干五行 → 天网自裹。
    #   与 liuren_kege「天网课」同源判据（#264 落码），此处透传为毕法事实标签，
    #   供第五六法「天网自裹己招非」绑定。占时无则诚实标注未判，不误判。
    _zhs = _hour_zhi(qike["占时"]) if (qike and qike.get("占时")) else None
    _guiwx_tw = _GUI_WX.get(_wx(ri_gan))
    facts["天网课"] = bool(_zhs) and bool(c) and bool(_guiwx_tw) and \
        _wx(_zhs) == _guiwx_tw and _wx(c[0]) == _guiwx_tw

    # —— 天将乘临事实层（2026-11-09 补；纠正「天将需人工权衡」误判）：
    #   贵神盘（guiren_pan 口径 B）键于天盘支，「某支所乘天将」= _pan[该支]。
    #   三光/时泰/三阳/龙德/官爵/富贵等课格已用此盘，毕法事实层此前唯独遗漏，今补齐。
    _pan = ((qike or {}).get("贵人") or {}).get("贵神盘") or {}
    def _jp(zhi):
        return _pan.get(zhi) if zhi else None
    _gw_j, _dw_j = _jp(gw), _jp(dw)
    _c0_j = _jp(c[0]) if len(c) >= 1 else None
    facts["干上乘天空"] = _gw_j == "天空"
    facts["干上乘白虎"] = _gw_j == "白虎"
    facts["干上乘玄武"] = _gw_j == "玄武"
    facts["干上乘贵人"] = _gw_j == "贵人"
    facts["支上乘白虎"] = _dw_j == "白虎"
    facts["初传乘白虎"] = _c0_j == "白虎"
    facts["初传乘贵人"] = _c0_j == "贵人"
    # 干上鬼（干上神五行 == 鬼五行，即干上神为克日干之神）与衍生
    _gan_gui = bool(gw) and bool(gui_wx) and _wx(gw) == gui_wx
    facts["干上鬼"] = _gan_gui
    facts["干上鬼乘白虎"] = _gan_gui and _gw_j == "白虎"
    facts["干上鬼乘贵人"] = _gan_gui and _gw_j == "贵人"
    # 四课三传皆贵人（第四四法 课传俱贵转无依）
    _sk_zhi = [k.get("上神") for k in sk if isinstance(k, dict) and k.get("上神")]
    _all_zhi = [z for z in (_sk_zhi + list(c)) if z]
    facts["四课三传皆贵人"] = bool(_all_zhi) and all(_jp(z) == "贵人" for z in _all_zhi)
    # 干上空亡（空上乘空 等用）
    facts["干上空亡"] = bool(gw) and gw in kong
    # 脱气（我生者泄我，_SHENG[日干五行]==上神五行）；人宅受脱 = 干支上皆乘脱气
    _gan_tuo = bool(gw) and bool(gwx) and _SHENG.get(gwx) == _wx(gw)
    _zhi_tuo = bool(dw) and bool(_wx(ri_zhi)) and _SHENG.get(_wx(ri_zhi)) == _wx(dw)
    facts["干上脱气"] = _gan_tuo
    facts["支上脱气"] = _zhi_tuo
    facts["人宅受脱"] = _gan_tuo and _zhi_tuo
    # 连茹（进/退）：三传相邻顺递/逆递（进茹空亡 / 踏脚空亡）
    if len(c) == 3:
        _s1 = (ZHI[(ZHI.index(c[0]) + 1) % 12] == c[1]
               and ZHI[(ZHI.index(c[1]) + 1) % 12] == c[2])
        _s_1 = (ZHI[(ZHI.index(c[0]) - 1) % 12] == c[1]
                and ZHI[(ZHI.index(c[1]) - 1) % 12] == c[2])
    else:
        _s1 = False
        _s_1 = False
    facts["进茹"] = _s1
    facts["退茹"] = _s_1
    return facts


def liuren_bifa(facts: dict) -> list:
    """按 facts 匹配毕法赋，返回命中句列表 [{句, 全文, 吉凶, 法号}]。

    触发逻辑：默认 ANY（任一命中）；「触发逻辑=AND」要求全部命中。
    无「触发」标签的法条＝需人工权衡，不自动命中。
    """
    bifa = _L.get("毕法赋", {})
    hit = []
    for name, m in bifa.items():
        if name.startswith("_"):
            continue
        conds = m.get("触发", [])
        if not conds:
            continue
        if m.get("触发逻辑") == "AND":
            ok = all(facts.get(c) for c in conds)
        else:
            ok = any(facts.get(c) for c in conds)
        if ok:
            hit.append({"句": name, "全文": m.get("全文"),
                        "吉凶": m.get("吉凶"), "法号": m.get("法号")})
    return hit


# ==================== 课格识别库（P1-3，2026-10-30；数据见 data/liuren.json「课格」）====================

# 九丑课特定日柱集合（干支组合，通行口径）
_JIUCHOU = {"戊子", "戊午", "壬子", "壬午", "乙卯", "乙酉",
            "辛卯", "辛酉", "己卯", "己酉", "丁卯", "丁酉"}

# 十二天将中的吉将（通行口径：贵人/六合/青龙/太常/太阴/天后为吉，余为凶）
# 依据：用户《大六壬择日法》第七节「其中贵人、六合、青龙、太常、太阴、天后为吉神；余为凶」；
#       与《六壬大全》诸课格「乘吉将」取法一致。
_JI_JIANG = {"贵人", "六合", "青龙", "太常", "太阴", "天后"}


def _wx_wang_xiang(wx: str, yue_ling: str):
    """五行相对月令的旺相（供日干等「非地支」对象使用）：当令=旺；月令生我=相；其余 None。
    与 _wang_xiang(zhi, yue_ling) 同源，仅入参由地支改为五行。"""
    if not wx or not yue_ling:
        return None
    yz = ZHI_WX[yue_ling]
    if wx == yz:
        return "旺"
    if _SHENG[yz] == wx:
        return "相"
    return None


def liuren_kege(qike: dict) -> list:
    """课格识别（P1-3）：按四课/三传/宗门/干支形态识别六壬课格，与 data/liuren.json「课格」元数据装配。

    识别规则依通行课格定义编码（铸印=巳戌卯顺逆相生、三交=四课三传皆仲、游子=干支皆孟且三传皆孟、
    龙战=卯酉日卯酉发用、九丑=特定丑日、芜淫=干支交克、八专=干支同位、别责=四课不全、伏吟/反吟/昴星=宗门、
    六仪=旬首发用、三奇=三传遁干乙丙丁/甲戊庚、独足=三传同支、斩关=魁罡加卯酉发用、乘轩=子卯辰）。

    诚实边界：吉凶依《六壬大全》通行，标待核；结构性课格（伏吟/反吟/八专/别责/昴星）与九宗门宗门同源，
    识别优先取宗门标记，避免与排盘判断层重复判定。
    """
    meta = _L.get("课格", {})
    tp = (qike.get("天地盘") or {}).get("天盘") or qike.get("天盘")
    sk = qike.get("四课") or []
    cw = qike.get("三传") or {}
    chuan = cw["三传"] if isinstance(cw, dict) else (cw or [])
    rg, rz = qike["日柱"][0], qike["日柱"][1]
    jigong = _JIGONG.get(rg)
    zongmen = cw.get("宗门") if isinstance(cw, dict) else None
    dg = qike.get("遁干") or {}
    xs = dg.get("旬首") or [None, None]
    xunshou_zhi = xs[1] if len(xs) > 1 else None
    _td = dg.get("三传遁干") or []
    chuan_dg = [d.get("遁干") for d in _td] if _td else []

    sike_shen = [k["上神"] for k in sk]
    all_zhong = bool(sike_shen) and bool(chuan) and \
        all(z in _ZHONG for z in sike_shen) and all(z in _ZHONG for z in chuan)
    all_meng = (jigong in _MENG) and (rz in _MENG) and \
        bool(chuan) and all(z in _MENG for z in chuan)

    hit = []
    for name, m in meta.items():
        if name.startswith("_"):
            continue
        ok = False
        if name == "铸印":
            ok = chuan in (["巳", "戌", "卯"], ["卯", "戌", "巳"])
        elif name == "乘轩":
            ok = chuan == ["子", "卯", "辰"]
        elif name == "斩关":
            lg = _luo_gong(tp, chuan[0]) if (tp and chuan) else None
            ok = bool(chuan) and chuan[0] in ("辰", "戌") and lg in ("卯", "酉")
        elif name == "三交":
            ok = all_zhong
        elif name == "游子":
            ok = all_meng
        elif name == "龙战":
            ok = rz in ("卯", "酉") and bool(chuan) and chuan[0] in ("卯", "酉")
        elif name == "九丑":
            ok = (rg + rz) in _JIUCHOU
        elif name == "芜淫":
            if len(sk) >= 4:
                gw, dw = sk[0]["上神"], sk[2]["上神"]
                # 干上神克日支（支五行）且 支上神克日干（干五行）→ 交克
                ok = _ke(ZHI_WX[gw], ZHI_WX[rz]) and _ke(ZHI_WX[dw], GAN_WX[rg])
        elif name == "八专":
            # 八专/别责/伏吟/反吟/昴星 五个结构性课格一律取宗门为唯一判定源：
            # 其成立条件（是否无克贼、天地盘关系、四课是否全）与九宗门判定顺序耦合，
            # 若在识别层另立结构判据，会与排盘层判定打架（如反吟日反误判别责）。
            ok = zongmen == "八专"
        elif name == "别责":
            ok = zongmen == "别责"
        elif name == "伏吟":
            ok = zongmen == "伏吟"
        elif name == "反吟":
            ok = zongmen == "反吟"
        elif name == "昴星":
            ok = zongmen == "昴星"
        elif name == "天网课":
            # 经典天网课（《六壬大全》课经集，DL10 摘录）：「占时与用神（=初传）同克日干」即天网自裹。
            # 占时无（部分调用场景未传）则不判，诚实标注未判，不误判。
            _zhs = _hour_zhi(qike["占时"]) if qike.get("占时") else None
            _guiwx = _GUI_WX.get(_wx(rg))
            ok = bool(_zhs) and bool(chuan) and bool(_guiwx) and \
                 _wx(_zhs) == _guiwx and _wx(chuan[0]) == _guiwx
        elif name == "六仪":
            ok = bool(chuan) and chuan[0] == xunshou_zhi
        elif name == "三奇":
            ok = chuan_dg == ["乙", "丙", "丁"] or chuan_dg == ["甲", "戊", "庚"]
        elif name == "独足":
            ok = bool(chuan) and chuan[0] == chuan[1] == chuan[2]
        elif name == "合欢课":
            # 通行课格定义：干上神与支上神作六合（子丑/寅亥/卯戌/辰酉/巳申/午未）
            if len(sk) >= 4:
                gw, dw = sk[0]["上神"], sk[2]["上神"]
                ok = _ZHI_HE.get(gw) == dw
        elif name == "冲破课":
            # 通行课格定义：干上神与支上神作六冲（隔六）或六破。
            # 互斥处理：寅亥、巳申 二对「既合又破」，此时依「合能解破」以合论，
            #            故本格排除已构成六合者，避免与「合欢课」同课并出、吉凶自相抵消。
            #            该优先级取通行看法，标待核。
            if len(sk) >= 4:
                gw, dw = sk[0]["上神"], sk[2]["上神"]
                _he = _ZHI_HE.get(gw) == dw
                ok = (not _he) and ((_chong(gw) == dw) or (_ZHI_PO.get(gw) == dw))
        elif name == "三光课":
            # 《六壬大全》卷七·课经集·三光课：
            #   「凡课用神、日辰旺相，吉神在中，为三光课。」
            #   盖日为人、辰为宅、用神为日用动作；三处皆旺相，又皆乘吉将，
            #   则「又光其身、又光其宅、又光其动作」，三者皆有光华，故名三光。
            # 判据四条全真方成格：
            #   ①日干五行旺相 ②日支五行旺相 ③初传（发用）五行旺相
            #   ④干上神·支上神·初传 三处所乘天将皆吉将
            # 注：贵神盘键于天盘支（guiren_pan 口径 B），故「某支所乘天将」= _gp[该支]。
            _yl = qike.get("yue_ling")
            _gp = (qike.get("贵人") or {}).get("贵神盘") or {}
            if _yl and chuan and len(sk) >= 3:
                ok = all([
                    _wx_wang_xiang(GAN_WX.get(rg), _yl),
                    _wx_wang_xiang(ZHI_WX.get(rz), _yl),
                    _wx_wang_xiang(ZHI_WX.get(chuan[0]), _yl),
                ]) and all(_gp.get(z) in _JI_JIANG
                           for z in (sk[0]["上神"], sk[2]["上神"], chuan[0]))
        elif name == "时泰课":
            # 《六壬大全》卷七·课经集·时泰课：
            #   「凡课用起太岁、月建，乘青龙、六合，又带财德之神，为时泰课。」
            #   「如初传青龙末传六合，或初传六合末传青龙，但逢太岁月建月将
            #     并财德合吉神，则为福神相助，利见大人。」
            #   《订讹》：「值逢太岁月建作日财德，太岁发用更佳，入传亦可。」
            # 判据三条全真方成格：
            #   ①初传（发用）为太岁支（年支）或月建支 —— 「用起太岁、月建」
            #   ②初传与末传所乘天将恰为青龙·六合配对 —— 「乘青龙、六合」
            #   ③初传为日干之财（日干克初传）或初传即日德 —— 「又带财德之神」
            _ss = qike.get("神煞") or {}
            # 注：「神煞」各项为 {落支, 吉凶, 类别} 结构，取支须经 ["落支"]，
            #     直接取值为 dict 会导致判据①恒假（首版实现即栽于此，已修）；
            #     兼容旧格式（值为纯支字符串）时不再二次 .get，故先判类型。
            _ts0 = _ss.get("太岁") or {}
            _yj0 = _ss.get("月建") or {}
            _ts = _ts0.get("落支") if isinstance(_ts0, dict) else _ts0  # 太岁 = 年支
            _yj = _yj0.get("落支") if isinstance(_yj0, dict) else _yj0     # 月建 = 月支
            _gp2 = (qike.get("贵人") or {}).get("贵神盘") or {}
            if _ts and _yj and len(chuan) >= 3:
                _c0 = chuan[0]
                _g0 = _gp2.get(_c0)        # 初传所乘天将
                _g2 = _gp2.get(chuan[-1])  # 末传所乘天将
                ok = (
                    _c0 in (_ts, _yj)
                    and {_g0, _g2} == {"青龙", "六合"}
                    and ((GAN_WX.get(rg), ZHI_WX.get(_c0)) in _KE
                         or _c0 == _GAN_DE.get(rg))
                )
        elif name == "三阳课":
            # 《六壬大全》卷七·课经集·三阳课：
            #   「凡课天乙顺行，日辰有气居前，旺相气发用，为三阳课。」
            #   盖天乙贵人左行正理，阳气顺，一也；日辰前于天乙，阳气伸，二也；
            #   日辰旺相，阳气进，三也。此三者阳气开泰，万物光辉，
            #   更兼吉将，故名三阳。
            # 落地判据取同节《袖中金》三条（正文「日辰有气居前」之「居前」
            # 方位口径古本未明定、无法无歧义编码，故挂待核不落地）：
            #   ①天乙顺行 ②用神（初传）五行旺相 ③吉将发用
            _yl3 = qike.get("yue_ling")
            _gr = qike.get("贵人") or {}
            _gp3 = _gr.get("贵神盘") or {}
            if _yl3 and chuan and _gr.get("顺逆") == "顺行":
                ok = (bool(_wx_wang_xiang(ZHI_WX.get(chuan[0]), _yl3))
                      and _gp3.get(chuan[0]) in _JI_JIANG)
        elif name == "龙德课":
            # 《六壬大全》卷七·课经集·龙德课：
            #   「凡太岁月将乘贵人发用，为龙德课。……若太岁与月将并者，
            #     更乘今日之贵神作用神，如龙行雨泽，德及万物，故曰龙德课。」
            # 落地判据（依正文「太岁与月将并……乘贵人作用神」，三条全真）：
            #   ①初传支==太岁支（年支）②初传支==月将支③初传支==贵人乘天盘
            # 月将依「月将加临时支」定理推导为 天盘[时支]，免增顶层键。
            _ss = qike.get("神煞") or {}
            _ts0 = _ss.get("太岁") or {}
            _ts = _ts0.get("落支") if isinstance(_ts0, dict) else _ts0
            _gr3 = qike.get("贵人") or {}
            _yj3 = tp.get(_gr3["时支"]) if (tp and _gr3.get("时支")) else None  # 天盘[时支]=月将
            _cz3 = _gr3.get("贵人乘天盘")
            if _ts and _yj3 and _cz3 and chuan:
                ok = chuan[0] == _ts == _yj3 == _cz3
        elif name == "官爵课":
            # 《六壬大全》卷七·课经集·官爵课：
            #   「凡课得岁月年命驿马发用，又天魁太常入传，为官爵课。」
            # 落地判据（三条全真）：①初传==日支驿马（神煞·驿马·落支）
            #   ②戌（天魁）∈三传 ③太常∈三传所乘天将
            # 注：岁/月/命马挂待核；「四带印绶更遇德神天马青龙」等增益未编码。
            _ss = qike.get("神煞") or {}
            _ym0 = _ss.get("驿马") or {}
            _ym = _ym0.get("落支") if isinstance(_ym0, dict) else _ym0
            _gp_j = (qike.get("贵人") or {}).get("贵神盘") or {}
            if _ym and chuan:
                ok = (chuan[0] == _ym
                      and "戌" in chuan
                      and any(_gp_j.get(c) == "太常" for c in chuan))
        elif name == "富贵课":
            # 《六壬大全》卷七·课经集·富贵课：
            #   「凡课得天乙乘旺相气，上下相生，更临日辰年命发用，为富贵课。」
            # 落地判据（两条全真，取正文核心「天乙……旺相气……发用」）：
            #   ①初传==贵人乘天盘（天乙发用）②初传五行旺相（依月令）
            # 注：「上下相生」「更临日辰年命」口径古本未明定，挂待核。
            _yl_f = qike.get("yue_ling")
            _cz_f = (qike.get("贵人") or {}).get("贵人乘天盘")
            if _yl_f and _cz_f and chuan:
                ok = (chuan[0] == _cz_f
                      and bool(_wx_wang_xiang(ZHI_WX.get(chuan[0]), _yl_f)))
        elif name == "轩盖课":
            # 《六壬大全》卷七·课经集·轩盖课：
            #   「凡课值胜光为用，遇太冲、神后，为轩盖课。」
            # 落地判据：三传恰含午（胜光）、卯（太冲）、子（神后）三神。
            # 注：古本例「三传卯午子」与正文「胜光为用」初传非午存在出入，
            #     取「三神并在三传」落地口径（与古本例逐字吻合）；严格「胜光为用」挂待核。
            if chuan and len(chuan) == 3:
                ok = set(chuan) == {"午", "卯", "子"}
        elif name == "斫轮课":
            # 《六壬大全》卷七·课经集·斫轮课：
            #   「凡课卯加庚或加辛为用，曰斫轮课。」（正文）
            #   《订讹》明订：「卯加申酉为用，名斫轮卦。庚申辛酉金俱为斧斤，若太常加其上者是。」
            # 故「庚/辛」实为地盘申/酉金宫之借代（地盘无天干宫位，天干庚辛=金=申酉），
            # 落地判据以地支申/酉为「加」之对象，与古本例「辛丑日辰时亥将，卯加申为用」吻合。
            # 落地判据（两条全真）：①初传==卯
            #   ②卯所临地盘宫（天盘[g]==卯之宫g）∈{申,酉}
            if chuan and chuan[0] == "卯" and tp:
                _gong = next((g for g, z in tp.items() if z == "卯"), None)
                ok = _gong in ("申", "酉")
        elif name == "引从课":
            # 《六壬大全》卷七·课经集·引从课：
            #   「凡课日辰干支前后上神发用为初末传，曰引从课。……主官职升擢，诸事最吉。」
            #   《订讹》列诸变体：初末传拱干、两贵拱干、初末传拱支、贵临干支拱年命、
            #   干支拱日禄、干支拱贵（伏吟庚午/己酉拱夜贵、甲子拱昼贵、丁巳/己巳/癸亥拱日禄）。
            # —— 本格全待核不落地：初版试以「干/支上神介于初末传临宫之间」编码，
            #    实测 2026 全年命中 3593/4380（≈82%），在十二支环上「介于两点之间」近乎恒成立，
            #    非真「拱夹」；且古本例「庚辰日干上丑、初传寅加酉、末传子加未」按此口径亦不成立
            #    （丑宫介于酉、未之间仅为环上平凡关系）。「前引后从」之确切方位口径古本未明定，
            #    依宪法第三条「不臆造」全待核，取得可靠底本（或用户裁定拱夹精确算法）后再补。
            pass
        elif name == "亨通课":
            # 《六壬大全》卷七·课经集·亨通课：
            #   「凡课用神生日，及三传递生日干，或干支俱互生旺，为亨通课。」
            #   取《订讹》递生格落地（与古本例「申生亥、亥生寅、寅生丙火」吻合）：
            #   ①三传==3支 ②初生中 ③中生末 ④末生日干（五行相生链）
            if chuan and len(chuan) == 3:
                _w = [ZHI_WX.get(c) for c in chuan]
                _wgz = GAN_WX.get(rg)
                if None not in _w and _wgz:
                    ok = (_SHENG.get(_w[0]) == _w[1]
                          and _SHENG.get(_w[1]) == _w[2]
                          and _SHENG.get(_w[2]) == _wgz)
        elif name == "荣华课":
            # 《六壬大全》卷七·课经集·荣华课：
            #   「凡禄马贵人临干支年命并旺相气发用入传，更乘吉将为荣华课。」
            # 落地判据（三条全真）：①初传∈{日禄, 日支驿马, 贵人乘天盘}
            #   ②初传五行旺相（月令）③初传所乘天将∈吉将
            # 注：「临干支年命」「并旺相气」之临年命细节未编码。
            _yl_r = qike.get("yue_ling")
            _ss = qike.get("神煞") or {}
            _cz_r = (qike.get("贵人") or {}).get("贵人乘天盘")
            _ym0 = _ss.get("驿马") or {}
            _ym = _ym0.get("落支") if isinstance(_ym0, dict) else _ym0
            _lu0 = _ss.get("日禄") or {}
            _lu = _lu0.get("落支") if isinstance(_lu0, dict) else _lu0
            _gp_r = (qike.get("贵人") or {}).get("贵神盘") or {}
            if _yl_r and _cz_r and chuan:
                ok = (chuan[0] in {x for x in (_lu, _ym, _cz_r) if x}
                      and bool(_wx_wang_xiang(ZHI_WX.get(chuan[0]), _yl_r))
                      and _gp_r.get(chuan[0]) in _JI_JIANG)
        elif name == "德庆课":
            # 《六壬大全》卷七·课经集·德庆课：
            #   「凡课日辰干支德神，及天月二德发用，并在年命乘吉将，为德庆课。」
            # 落地判据（两条全真）：①初传∈{日德, 支德(子日起巳顺行十二辰), 天德, 月德}
            #   ②初传所乘天将∈吉将（取正文「乘吉将」之约束，施于德神发用支）
            #   注：支德=ZHI[(ZHI.index(rz)+6)%12]；古本例「戊子日戊时卯将，巳为德神加子发用」
            #     即日德发用，与本条吻合；「并在年命乘吉将」之「在年命」需行年(birth_year)，挂待核。
            _ss = qike.get("神煞") or {}
            _gp_d = (qike.get("贵人") or {}).get("贵神盘") or {}
            _de = set()
            for _k in ("日德", "天德", "月德"):
                _v = _ss.get(_k) or {}
                _d = _v.get("落支") if isinstance(_v, dict) else _v
                if _d:
                    _de.add(_d)
            if rz in ZHI:
                _de.add(ZHI[(ZHI.index(rz) + 6) % 12])  # 支德
            if chuan:
                ok = chuan[0] in _de and _gp_d.get(chuan[0]) in _JI_JIANG
        elif name == "和美课":
            # 《六壬大全》卷七·课经集·和美课：
            #   「凡课干支遇三合六合，上下递互相合，取为和美课。」
            # 落地判据（两条全真，取「三传三合+干支六合」核心）：
            #   ①三传成三合局 ②干上神与支上神作六合
            _SANHE = ({"申", "子", "辰"}, {"亥", "卯", "未"},
                      {"寅", "午", "戌"}, {"巳", "酉", "丑"})
            if chuan and len(chuan) == 3 and len(sk) >= 3:
                ok = (set(chuan) in _SANHE
                      and _ZHI_HE.get(sk[0]["上神"]) == sk[2]["上神"])
        elif name == "闭口课":
            # 《六壬大全》卷八·课经集二·闭口课：
            #   「凡旬尾加旬首，或旬首乘元武，或旬首位上神乘元武发用者，为闭口课。」
            # 落地判据（初传为发用，三种形式为或关系，全真方成格）：
            #   ①初传==天盘旬首上神(ts = tp[旬首宫])
            #   ②且（初传==旬尾支 或 玄武乘初传）
            #   旬尾支 = ZHI[(ZHI.index(旬首)+9)%12]
            #   注：「天盘旬首上神」即 tp[旬首宫] 之值（天盘 dict：键为地盘宫、值为天盘支）；
            #       元武=玄武（贵神名见 GUISHEN_ORDER）；玄武为凶将，不在 _JI_JIANG 内。
            _gp_bk = (qike.get("贵人") or {}).get("贵神盘") or {}
            _xw = ZHI[(ZHI.index(xunshou_zhi) + 9) % 12] if xunshou_zhi else None
            _ts = tp.get(xunshou_zhi) if (tp and xunshou_zhi) else None
            if chuan and _ts is not None and _xw:
                ok = (chuan[0] == _ts) and (
                    chuan[0] == _xw or _gp_bk.get(chuan[0]) == "玄武")
        elif name == "乱首课":
            # 《六壬大全》卷九·课经集三·乱首课：
            #   「乱首，干临支被克，为自取乱首。支临干克干，为上门乱首，更兼发用尤的。」
            # 落地判据（支克干为共因，两形式为或关系，全真方成格）：
            #   ①日支五行克日干五行（_ke(ZHI_WX[rz], GAN_WX[rg])）
            #   ②且（干临支：tp[rz]==干寄宫 或 支临干：tp[干寄宫]==rz）
            _ke_zg = _ke(ZHI_WX.get(rz), GAN_WX.get(rg)) if (rz and rg) else False
            _glz = (tp.get(rz) == jigong) if (tp and jigong) else False
            _zlg = (tp.get(jigong) == rz) if (tp and jigong) else False
            ok = bool(_ke_zg) and (_glz or _zlg)
        elif name == "赘婿课":
            # 《六壬大全》卷九·课经集三·赘婿课：
            #   「凡课日干克辰，又自加临为用，曰赘婿课。」《订讹》：「干临支克支，支临干被克，更兼发用尤的。」
            # 落地判据（干克支为共因，两形式为或关系，全真方成格）：
            #   ①日干五行克日支五行（_ke(GAN_WX[rg], ZHI_WX[rz])）
            #   ②且（干临支：tp[rz]==干寄宫 或 支临干：tp[干寄宫]==rz）
            _ke_gz = _ke(GAN_WX.get(rg), ZHI_WX.get(rz)) if (rg and rz) else False
            _glz2 = (tp.get(rz) == jigong) if (tp and jigong) else False
            _zlg2 = (tp.get(jigong) == rz) if (tp and jigong) else False
            ok = bool(_ke_gz) and (_glz2 or _zlg2)
        elif name == "淫泆课":
            # 《六壬大全》卷九·课经集三·淫泆课：
            #   「凡课初传卯酉为用，将乘后合，为淫泆课。盖卯酉为阴私之门，后合乃淫欲之神。」
            # 落地判据（两条全真）：①初传==卯 或 酉 ②初传所乘天将∈{天后, 六合}
            _gp_yl = (qike.get("贵人") or {}).get("贵神盘") or {}
            ok = bool(chuan) and chuan[0] in ("卯", "酉") and _gp_yl.get(chuan[0]) in ("天后", "六合")
        elif name == "元首课":
            # 《六壬大全》卷七·课经集一·元首课：一上克下，余课无克，为九宗之元、六十四课之首。
            # 取排盘层 sanchuan 计算之课体字段（"元首"），与昴星/别责等同源由宗门/课体判定。
            ok = (cw.get("课体") == "元首")
        elif name == "重审课":
            # 卷七·课经集一·重审课：一下贼上，余课无克。取课体=="重审"。
            ok = (cw.get("课体") == "重审")
        elif name == "知一课":
            # 卷七·课经集一·知一课：二上克下或二下克上，择与日干比（阴阳相比）者为用。取课体=="知一"（比用）。
            ok = (cw.get("课体") == "知一")
        elif name == "遥克课":
            # 卷七·课经集一·遥克课：课无克，取遥克为用；神遥克日曰蒿矢，日遥克神曰弹射。
            # 课体字段对二者分别记为"蒿矢"/"弹射"，遥克课为二者统称。
            ok = (cw.get("课体") in ("蒿矢", "弹射"))
        elif name == "解离课":
            # 《六壬大全》卷七·课经集一·解离课 + 《毕法》：「真解离卦者，谓干克支上神，支克干上神。」
            # 与芜淫（干支上神互克下）相对：解离是干支互克其上神。
            if len(sk) >= 4:
                _gw = sk[0]["上神"]   # 干上神
                _dw = sk[2]["上神"]   # 支上神
                ok = _ke(GAN_WX.get(rg), ZHI_WX.get(_gw)) and \
                    _ke(ZHI_WX.get(rz), ZHI_WX.get(_dw))
        elif name == "度厄课":
            # 卷七·课经集一·度厄课：四课内三上克下（幼度厄）或三下贼上（长度厄）。
            _n_up = sum(1 for k in sk if _ke(ZHI_WX.get(k["上神"]), ZHI_WX.get(k["下神"]))) if len(sk) >= 4 else 0
            _n_dn = sum(1 for k in sk if _ke(ZHI_WX.get(k["下神"]), ZHI_WX.get(k["上神"]))) if len(sk) >= 4 else 0
            ok = (_n_up >= 3) or (_n_dn >= 3)
        elif name == "无禄绝嗣课":
            # 卷七·课经集一·无禄绝嗣课：四上俱克下为无禄，四下俱贼上为绝嗣。
            _n_up2 = sum(1 for k in sk if _ke(ZHI_WX.get(k["上神"]), ZHI_WX.get(k["下神"]))) if len(sk) >= 4 else 0
            _n_dn2 = sum(1 for k in sk if _ke(ZHI_WX.get(k["下神"]), ZHI_WX.get(k["上神"]))) if len(sk) >= 4 else 0
            ok = (_n_up2 == 4) or (_n_dn2 == 4)
        elif name == "殃咎课":
            # 卷七·课经集一·殃咎课：「凡三传递克日，神将克战，或干支乘墓，为殃咎课。」
            # 实编码①三传递克日 + ③干支乘墓两结构判据；②神将克战涉将神五行映射，依「不臆造」待核不单列。
            _wx_mu = {"木": "未", "火": "戌", "金": "丑", "水": "辰", "土": "辰"}
            _gan_mu = _wx_mu.get(GAN_WX.get(rg))
            _zhi_mu = _MU.get(rz)
            _san = [ZHI_WX.get(c) for c in (chuan or [])[:3]]
            _rg_wx = GAN_WX.get(rg)
            _d1 = len(_san) == 3 and _ke(_san[0], _san[1]) and _ke(_san[1], _san[2]) and _ke(_san[2], _rg_wx)
            _d2 = len(_san) == 3 and _ke(_san[2], _san[1]) and _ke(_san[1], _san[0]) and _ke(_san[0], _rg_wx)
            _san_di_ke = _d1 or _d2
            _gan_zhi_cheng_mu = (len(sk) >= 4 and
                                 (sk[0]["上神"] == _gan_mu or sk[2]["上神"] == _zhi_mu))
            ok = _san_di_ke or _gan_zhi_cheng_mu
        elif name == "鬼墓课":
            # 卷七·课经集一·鬼墓课：「凡日辰墓神及日鬼发用，为鬼墓课。」
            # 发用(初传) == 干墓支 / 支墓支 / 日鬼支（日干同阴阳之克我支）。
            _gui_zhi = {
                "甲": "申", "乙": "酉", "丙": "子", "丁": "亥", "戊": "寅",
                "己": "卯", "庚": "午", "辛": "巳", "壬": "辰戌", "癸": "丑未",
            }
            _wx_mu = {"木": "未", "火": "戌", "金": "丑", "水": "辰", "土": "辰"}
            _gan_mu = _wx_mu.get(GAN_WX.get(rg))
            _zhi_mu = _MU.get(rz)
            _fa = chuan[0] if chuan else None
            ok = _fa is not None and (_fa == _gan_mu or _fa == _zhi_mu or _fa in _gui_zhi.get(rg, ""))
        elif name == "励德课":
            # 卷七·课经集一·励德课：「凡天乙立卯酉，为励德课。」贵人加临卯或酉地盘。
            _gp_ld = (qike.get("贵人") or {}).get("贵神盘") or {}
            _gui_pos = None
            for _p, _j in _gp_ld.items():
                if _j == "贵人":
                    _gui_pos = _p
                    break
            ok = _gui_pos in ("卯", "酉")
        # 注：「迍福课」八迍/五福判定涉时令旺相死气、神将吉凶、年命克制、丘墓仇神，
        #     需可靠底本与年命/时令数据，依「不臆造」纪律暂挂待核、不单列识别分支（见 liuren.json 待核条目）。
        # 注：「天网课」数据已入库，但起法未得权威依据（用户仅给吉凶倾向），
        #     按「不臆造」纪律暂不编码识别规则——无对应分支即永不命中，
        #     留待取得《大六壬心镜》可靠底本后补。
        if ok:
            hit.append({"格": name, "释义": m.get("释义"), "吉凶": m.get("吉凶")})
    return hit


def _longde_kuansong(qike, chuan, kege):
    """龙德课《象》曰宽松读法（2026-11-05 补建；裁定见《口径裁定记录.md》B42）。

    底本：《六壬大全》卷七·课经集·龙德课《象》曰
      「如太岁乘贵人发用，传中见月将亦是。」（docs/sources/六壬大全.md:4302）

    与正文严格版（liuren_kege「龙德课」：初传==太岁==月将==贵人乘）并存互补：
      本函数只补「太岁乘贵人发用 + 月将∈三传，但月将不必与太岁并」的宽松读法；
      严格版已由课格 +1，故课格命中龙德课时本函数返回 None，不重复计分。

    诚实边界（如实）：
      - 《六壬大全》卷末有「常人占龙德等吉泰卦恐致灾咎」之限定
        （docs/sources/六壬大全.md:7030），现行课格库未区分官/常人，本因子同现行口径，
        标依据待核，不擅自改动既有课格；
      - 讲稿《大六壬择日法》「三传含月将支即吉」比底本更宽、依据等级低，不落码（不臆造）；
      - 输入缺失（天盘/太岁/贵人乘/时支任一缺）一律返回 None＝未判，不臆造。

    返回：命中则返回断语文案（str），否则 None。
    """
    if not qike or not chuan:
        return None
    tp = (qike.get("天地盘") or {}).get("天盘") or qike.get("天盘")
    gr = qike.get("贵人") or {}
    sz = gr.get("时支") if isinstance(gr, dict) else None
    if not sz and qike.get("占时"):
        sz = _hour_zhi(qike["占时"])
    gui = (gr.get("贵人乘天盘") if isinstance(gr, dict) else None) \
        or qike.get("贵人乘天盘")
    ss = qike.get("神煞") or {}
    t0 = ss.get("太岁") or {}
    taishui = t0.get("落支") if isinstance(t0, dict) else t0
    yuejiang = tp.get(sz) if (tp and sz) else None       # 天盘[时支] = 月将
    if not (tp and taishui and gui and yuejiang):
        return None
    # 严格版已由课格计分 → 不重复（同一事实不两次加分）
    if any(g.get("格") == "龙德课" and g.get("吉凶") == "吉"
           for g in (kege or [])):
        return None
    if not (chuan[0] == taishui == gui and yuejiang in chuan):
        return None
    return ("龙德课《象》曰宽松读法：太岁%s乘贵人发用，月将%s入传"
            "（《六壬大全》卷七「如太岁乘贵人发用，传中见月将亦是」），主福神相助"
            % (taishui, yuejiang))


def liuren_verdict(ri_gan: str, sk: list, chuan: list, kong: list,
                   yongshen: list = None, shensha: dict = None, qike: dict = None,
                   zhanlei: str = None) -> dict:
    """六壬整体吉凶判定（三系统矩阵裁决·六壬输入端）。

    以「日干为身（我）」为中心，对 judge() 已产出的结构化字段做确定性组合判定：
    - 官鬼（克我）现课传且非空亡 → 我受压（凶因子）
    - 印/比（生我/同我）现课传且非空亡 → 有扶持（吉因子）
    - 三传空亡≥2 或 初传空亡 → 事多虚阻（凶因子，《毕法赋》初传空亡事虚）
    - 分类占用神（若给定）空亡 → 所求难成（凶因子）

    诚实边界：组合权重取六壬通行要诀（初传空亡事虚、用神空亡不成、官鬼克身受压），
    属通行经验口径，非确定铁律，标注「依据待核」不臆造。返回 verdict∈{吉,平,凶} + 可解释理由。
    """
    sike_shen = [k["上神"] for k in sk]
    obs = sike_shen + (chuan or [])
    reasons, score = [], 0

    kewo = [z for z in obs if _liuqin_one(ri_gan, z) in ("正官", "七杀") and z not in kong]
    if kewo:
        reasons.append("官鬼%s克日干且非空亡，我方受压" % "、".join(kewo))
        score -= len(kewo)

    zhuwo = [z for z in obs if _liuqin_one(ri_gan, z) in ("正印", "偏印", "比肩", "劫财") and z not in kong]
    if zhuwo:
        reasons.append("印比%s现课传且非空亡，有扶持" % "、".join(zhuwo))
        score += len(zhuwo)

    if chuan:
        kong_chuan = [c for c in chuan if c in kong]
        if len(kong_chuan) >= 2 or chuan[0] in kong:
            reasons.append("三传空亡%s，事多虚阻（《毕法赋》初传空亡事虚）" % "、".join(kong_chuan))
            score -= 1

    if yongshen:
        kong_ys = [d["用神名"] + d["支"] for d in yongshen if d.get("空亡")]
        if kong_ys:
            reasons.append("用神%s空亡，所求难成" % "、".join(kong_ys))
            score -= len(kong_ys)

    # 生吉三级（择日实务·用户口述 2026-10-31）：
    #   ① 干上神生干 / 支上神生支 / 干支交叉互生 ＝ 吉
    #   ② 三传递生、末传再生日干     ＝ 更吉
    #   ③ 三传递生、末传生干上神再生日干 ＝ 尤吉
    # 三级递进可叠加，各计 1 分；吉凶程度不同但同向，不作互斥。
    _gw = sk[0]["上神"] if len(sk) > 0 else None
    _dw = sk[2]["上神"] if len(sk) > 2 else None
    # 注：测试与部分调用方构造的四课为简化结构（仅「上神」），故一律用 .get 取值，
    #     缺「下神」时判为不可判定（生吉不触发），不抛 KeyError。
    _rz = sk[2].get("下神") if len(sk) > 2 else None
    _gwx = GAN_WX.get(ri_gan)
    _zwx = ZHI_WX.get(_rz) if _rz else None

    def _sh(a, b):
        """五行：a 生 b。"""
        return bool(a) and bool(b) and _SHENG.get(_wx(a)) == _wx(b)

    # 四项：生干（干上→干、支上→干）／生支（支上→支、干上→支）
    # 去重：生干二项与上文「印比扶持」属同一事实（亥生乙＝偏印扶身），
    #        已由六亲维度计分，此处仅作描述、不重复加分；
    #        生支二项为独立事实（论宅／支），计入评分。
    _lv1_gan, _lv1_zhi = [], []
    if _gwx and _sh(_gw, ri_gan):                       # A 干上神生干
        _lv1_gan.append("干上神%s生干%s" % (_gw, ri_gan))
    if _zwx and _sh(_dw, _rz):                          # B 支上神生支
        _lv1_zhi.append("支上神%s生支%s" % (_dw, _rz))
    # C 交叉互生：用户原文为合取（干上神生支 且 支上神生干），不拆成两个「或」
    if _gwx and _zwx and _sh(_gw, _rz) and _sh(_dw, ri_gan):
        _lv1_zhi.append("干支交叉互生")
    _lv1 = _lv1_gan + _lv1_zhi
    if _lv1:
        reasons.append("生吉①：%s，主有生助" % "、".join(_lv1))
    if _lv1_zhi:
        score += 1

    if len(chuan) >= 3:
        _ds = _sh(chuan[0], chuan[1]) and _sh(chuan[1], chuan[2])
        if _ds and _gwx and _sh(chuan[2], ri_gan):
            reasons.append("生吉②：三传%s递生、末传%s生日干，主事有成助（更吉）"
                            % ("→".join(chuan), chuan[2]))
            score += 1
        if _ds and _gw and _gwx and _sh(chuan[2], _gw) and _sh(_gw, ri_gan):
            reasons.append("生吉③：三传%s递生干上神%s、再生日干，主扶持得力（尤吉）"
                            % ("→".join(chuan), _gw))
            score += 1

    # 神煞凶因子（P0-1）：凶煞临日支/三传 → 主损害避让
    if shensha:
        _rz = sk[2]["下神"] if (sk and len(sk) > 2) else ri_gan
        _targets = set([_rz] + list(chuan or []))
        _xiong = [name for name, v in shensha.items()
                  if v.get("吉凶") == "凶" and v.get("落支") in _targets]
        if _xiong:
            reasons.append("凶煞临日/三传：%s，主损害避让" % "、".join(_xiong))
            score -= 1

    # 凶煞临位忌（择日实务·用户口述 2026-10-31）
    #   只编码引擎可判定者；各条互斥去重（具体条目先判，⑤ 兜底），避免同一凶煞重复扣分。
    #     ① 鬼临三四  ：三/四课（支之阳神·阴神）见克日干之官鬼
    #     ② 破碎临身  ：破碎落支 == 本命支（限婚姻）
    #     ③ 岁破月破  ：岁破或月破落支 == 本命支 或 日干寄宫（限求财）
    #     ④ 虎蛇临支命：贵神盘中白虎/螣蛇所临地盘宫 == 日支 或 本命支
    #     ⑤ 本命见凶神：任意凶煞落支 == 本命支（兜底，②③④ 未命中时才判）
    #   依赖：②③需事类入参；④⑤需本命支（judge 传 birth_year+sex 后由「行年」透传）。
    #   未编码：「夹拱本命」口径未取得可靠依据，按不臆造纪律留待核。
    _bmz = None
    if qike:
        _xn = qike.get("行年")
        if isinstance(_xn, dict):
            _bmz = _xn.get("本命")

    _specific = False   # ②③④ 是否已有命中

    # ① 鬼临三四
    if len(sk) >= 4:
        _gui34 = [z for z in (sk[2]["上神"], sk[3]["上神"])
                  if _liuqin_one(ri_gan, z) in ("正官", "七杀") and z not in kong]
        if _gui34:
            reasons.append("鬼临三四：三/四课见官鬼%s，主讼灾随（《毕法赋》第七十法）"
                        % "、".join(_gui34))
            score -= 1

    # ② 破碎临身（限婚姻）
    if _bmz and shensha and zhanlei and ("婚" in zhanlei or "嫁" in zhanlei):
        if (shensha.get("破碎") or {}).get("落支") == _bmz:
            reasons.append("破碎临身：破碎落%s与本命同位，婚姻不宜" % _bmz)
            score -= 1
            _specific = True

    # ③ 岁破/月破临身临干（限求财）
    if _bmz and shensha and zhanlei and ("财" in zhanlei or "开市" in zhanlei):
        _jg = _L["十干寄宫"].get(ri_gan)
        _hits = []
        for nm in ("岁破", "月破"):
            _z = (shensha.get(nm) or {}).get("落支")
            if _z and _z in {_bmz, _jg}:
                _hits.append("%s落%s" % (nm, _z))
        if _hits:
            reasons.append("岁破月破临身临干：%s，求财不宜" % "、".join(_hits))
            score -= 1
            _specific = True

    # ④ 虎蛇临支临命：白虎/螣蛇所临地盘宫 == 日支 或 本命支
    #    日支：liuren_verdict 入参无 ri_zhi，此处取 qike 日柱支，回退 sk[2].下神（第三课下神＝日支）
    if qike and _bmz:
        _gp = (qike.get("贵人") or {}).get("贵神盘") or {}
        _tp2 = (qike.get("天地盘") or {}).get("天盘") or tp
        _rz2 = None
        if qike.get("日柱"):
            _rz2 = qike["日柱"][1]
        elif sk and len(sk) > 2:
            _rz2 = sk[2].get("下神")
        _bad = []
        if _gp and _tp2:
            for _g in ZHI:
                if _gp.get(_tp2.get(_g)) in ("白虎", "螣蛇"):
                    if _rz2 is not None and _g == _rz2:
                        _bad.append("临支")
                    if _g == _bmz:
                        _bad.append("临命")
        if _bad:
            reasons.append("虎蛇临支临命：%s，主凶（虎蛇凶神不宜在支上、命上相见）"
                           % "、".join(_bad))
            score -= 1
            _specific = True

    # ⑤ 本命见凶神（兜底）：②③④ 均未命中时，任意凶煞落本命支
    if _bmz and shensha and not _specific:
        _xb = [n for n, v in shensha.items()
               if v.get("吉凶") == "凶" and v.get("落支") == _bmz]
        if _xb:
            reasons.append("本命见凶神：%s落本命%s，主凶（本命切合己身）"
                           % ("、".join(_xb), _bmz))
            score -= 1

    # 毕法赋断语（P0-2）：按课体/三传/空亡/禄马/神煞触发匹配
    bifa_hits = []
    if qike is not None:
        _rz = sk[2]["下神"] if (sk and len(sk) > 2) else ri_gan
        _facts = _bifa_facts(sk, chuan, kong, ri_gan, _rz, shensha, qike)
        for _b in liuren_bifa(_facts):
            bifa_hits.append(_b)
            reasons.append("《毕法赋》" + _b["全文"])
            if _b["吉凶"] == "凶":
                score -= 1
            elif _b["吉凶"] == "吉":
                score += 1

    # 课格识别（P1-3）：结构性课格标注（描述性 + 净增评分因子，避宗门重复计分）
    if qike is not None:
        _kg = qike.get("课格") or liuren_kege(qike)
        if _kg:
            _names = "、".join(g["格"] + "（%s）" % g["吉凶"] for g in _kg)
            reasons.append("课格识别：" + _names)
            for g in _kg:
                # 伏吟/反吟/八专/别责/昴星 与毕法赋宗门触发同源，不再重复计分
                if g["格"] in ("伏吟", "反吟", "八专", "别责", "昴星"):
                    continue
                if g["吉凶"] == "吉":
                    score += 1
                elif g["吉凶"] == "凶":
                    score -= 1

        # 龙德课《象》曰宽松读法（B42，2026-11-05）：严格版由课格计分，
        # 本因子只补「太岁乘贵人发用 + 月将入传」宽松版，命中严格版时不重复加分。
        _ld = _longde_kuansong(qike, chuan, _kg)
        if _ld:
            reasons.append(_ld)
            score += 1

    if not reasons:
        reasons.append("课传无显著克助与空亡，六壬中性")
    if score <= -2:
        verdict = "凶"
    elif score >= 2:
        verdict = "吉"
    else:
        verdict = "平"
    return {"verdict": verdict, "score": score, "reasons": reasons,
            "毕法赋命中": bifa_hits,
            "诚实边界": "通行要诀确定性组合，非铁律，依据待核"}


# ==================== 结构化 verdict（附录 C.6 契约修订，M2-S1，2026-10-24） ====================

# 十干寄宫取 liuren.json「十干寄宫」（数据驱动，与九宗门共用同源；
# 歌诀原文与取法依据见 docs/liuren_refs.md §2.4，取法标待核）


def _luo_gong(tp: dict, zhi: str):
    """天盘某支所落之宫（tp[宫]=加临支；天将/加临皆键于天盘支）。"""
    if not zhi:
        return None
    for g, v in tp.items():
        if v == zhi:
            return g
    return None


def _is_chong(a: str, b: str) -> bool:
    """六冲：支序差 6。"""
    return (ZHI.index(a) - ZHI.index(b)) % 12 == 6


def _is_xing(a: str, b: str) -> bool:
    """三刑：互刑（寅巳申/丑戌未/子卯）∪ 自刑（辰午酉亥）。
    含自刑口径标待核——C.6.2.2 只言'三刑静态表'，通行三刑含自刑，从严并入。"""
    if _XING.get(a) == b or _XING.get(b) == a:
        return True
    return a == b and a in _ZIXING


# 类神映射（plan.md §6.3，取每类主类神=表中第一个；次类神并联判定口径标待核，
# refs §2.5 备查。出行驿马为支神，其余为天将）
_LEI_TABLE = {"婚娶": "六合", "求财": "青龙", "上任": "贵人", "安葬": "天后",
              "官司": "勾陈", "疾病": "白虎", "出行": "驿马", "考试": "朱雀"}

_WX_SHENG = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}  # 我生者为相


def _wang_xiang(zhi: str, yue_ling: str):
    """支相对月令的旺相：当令=旺；月令生支=相（春木旺火相…）；其余（休囚死）None。
    取通行四季旺衰（春木旺火相水休金囚土死）。"""
    wz, yz = ZHI_WX[zhi], ZHI_WX[yue_ling]
    if wz == yz:
        return "旺"
    if _WX_SHENG[yz] == wz:
        return "相"
    return None


def _lei_shen_de_di(zhanlei, pan, tp, ri_zhi, nian_ming, yue_ling, jigong) -> dict:
    """类神得地（C.6.3，S3 实装）。

    判据 = 乘神月令旺相 OR 临年命宫 OR 临日干寄宫，**其一即得地**（C.6.3.1）；
    临本位不进引擎（C.6.3.2，refs §2.5 备查标待核）。
    取用链（C.6.4.3）：无 yue_ling → 旺相判据不可用，仅临命/寄宫判；
    无年命 → 临命判据不可用；类神未定（无事类/事类未列/类神未上盘）
    → de_di=None（未判，评分跳过）。
    """
    base = ("C.6.3.1：乘神月令旺相或临年命宫/日干寄宫，其一为得地；"
            "临本位不进引擎（C.6.3.2，refs §2.5 备查）")
    if not zhanlei:
        return {"ming": None, "sheng": None, "de_di": None, "basis": base,
                "shuo": "未给事类：类神未定，得地不判（de_di=null）"}
    if zhanlei not in _LEI_TABLE:
        return {"ming": None, "sheng": None, "de_di": None, "basis": base,
                "shuo": f"事类「{zhanlei}」未列 §6.3 类神映射表，得地不判（de_di=null）"}
    ming = _LEI_TABLE[zhanlei]
    if ming in GUISHEN_ORDER:                     # 天将类神：乘神=该将所键之天盘支
        sheng = next((g for g, s in pan.items() if s == ming), None) if pan else None
    elif ming == "驿马":                          # 支神类：出行驿马=日支三合驿马
        sheng = _YIMA.get(ri_zhi)
    else:                                         # 支神类：乘神即支自身
        sheng = ming
    if sheng is None:
        return {"ming": ming, "sheng": None, "de_di": None, "basis": base,
                "shuo": f"类神{ming}未上盘（贵神盘缺该将），得地不判（de_di=null）"}
    gong = _luo_gong(tp, sheng)
    parts, hits = [], []
    if yue_ling:
        wx = _wang_xiang(sheng, yue_ling)
        parts.append("乘神%s（%s）值月令%s（%s）——%s"
                     % (sheng, ZHI_WX[sheng], yue_ling, ZHI_WX[yue_ling],
                        ("旺相（" + wx + "）") if wx else "非旺相"))
        if wx:
            hits.append("月令旺相")
    else:
        parts.append("无 yue_ling，旺相判据不可用（C.6.4.3）")
    if nian_ming:
        parts.append("乘神落%s宫 vs 年命%s——%s"
                     % (gong, nian_ming, "临命" if gong == nian_ming else "未临命"))
        if gong == nian_ming:
            hits.append("临年命宫")
    if gong == jigong:
        parts.append("乘神落%s宫 == 日干寄宫%s——临寄宫" % (gong, jigong))
        hits.append("临日干寄宫")
    shuo = "；".join(parts) + (" → 得地（%s）" % "、".join(hits) if hits else " → 未得地")
    return {"ming": ming, "sheng": sheng, "de_di": bool(hits),
            "basis": base, "shuo": shuo}


def liuren_verdict_struct(qike: dict, zhanlei: str = None, nian_ming: str = None,
                          shan: str = None, xiang: str = None) -> dict:
    """结构化 verdict（plan.md §6.1 + 附录 C.6 契约修订；M2-S1 结构版）。

    与既有 liuren_verdict（吉/平/凶评分映射，hecan/hunqu 在用）**并存不混**：
    本函数出参为 C.6 新 schema 字段；既有函数返回结构不动、不读本函数字段。

    双轨 null 语义（C.6.1.2）：
    - B 线（临命）：`lu_ma_lin_ming` / `gui_ren_lin_ming`，**年命给定时判**；
    - A 线（到山向）：`lu_ma_dao_shan` / `gui_ren_dao_xiang`，**山/向分别给定时判**；
    - **输入缺失一律 None（未判）**；None 仅表示未判，false = 判而未到
      （评分引擎跳过 None 项并按参与项归一权重，C.6.1.4）。

    取法默认口径（C.6.1.3，均标待核）：
    - 禄 = 日干寄宫（_JIGONG）；马 = 日支三合驿马（A 线）/ 年命支三合驿马（B 线）；
      贵人 = 日干昼夜贵乘神（卯酉界；qike 贵人盘 → 平铺字段 → 占时重算三级取法）。
    - 临命 = 天盘该支落宫 == 年命支；到山/到向 = 落宫 == 山宫或向宫。
      xiang 未显式给时到向字段一律 None（不自动按"向=山对宫"推算，防未判充已判）。
    - chong_ri_gan = 三传支冲日干寄宫（**不含四课**，C.6.2.1，维持三传全查）；
      xing_ri_gan = 初传支（发用）刑日干寄宫（三刑，含自刑计入；C.6.2.2，C.7.1.3 终版；
      L1 否决 = chong OR xing，S2 联动）。
    - lei_shen_de_di 五键（C.6.3.3）：de_di 判据 = 乘神月令旺相 OR 临年命宫 OR
      临日干寄宫，其一即得地（S3 实装）；无 yue_ling 则旺相判据不可用
      （C.6.4.3），仅临命/寄宫判；类神未定 → None（未判，评分跳过）。

    诚实边界：取法为 C.6 默认口径（标待核），非流派铁律；详见返回"依据待核"。
    """
    tp = qike.get("天地盘", {}).get("天盘") or qike.get("天盘")
    if tp is None:
        raise ValueError("qike 须含「天地盘·天盘」（paipan/judge 输出）或「天盘」字段")
    ri_gan, ri_zhi = qike["日柱"][0], qike["日柱"][1]
    shensha = qike.get("神煞") or liuren_shensha(qike.get("日期", "2026-10-23"), qike.get("占时", "09:00"))
    c = qike.get("三传")
    chuan = c["三传"] if isinstance(c, dict) else (c or [])
    # 贵人乘神三级取法：qike 贵人盘 → 平铺字段 → 占时昼夜重算兜底
    _g = qike.get("贵人")
    gui = (_g.get("贵人乘天盘") if isinstance(_g, dict) else None) \
        or qike.get("贵人乘天盘")
    if gui is None:
        sz = _hour_zhi(qike.get("占时", "09:00"))
        gui = _YANG_GUI[ri_gan] if sz in _DAY_ZHI else _YIN_GUI[ri_gan]

    lu = _JIGONG.get(ri_gan)
    ma_a = _YIMA.get(ri_zhi)                        # A 线马：日支三合驿马
    ma_b = _YIMA.get(nian_ming) if nian_ming else None  # B 线马：年命支三合驿马

    # B 线（年命给定时判；禄/年命马其一临命即真——合成口径标待核）
    if nian_ming:
        lm = _luo_gong(tp, lu) == nian_ming or _luo_gong(tp, ma_b) == nian_ming
        gr = _luo_gong(tp, gui) == nian_ming
    else:
        lm = gr = None
    # A 线（山/向分别给定时判，互不自动推导）
    lds = (_luo_gong(tp, lu) == shan or _luo_gong(tp, ma_a) == shan) if shan else None
    grx = (_luo_gong(tp, gui) == xiang) if xiang else None

    jigong = _JIGONG.get(ri_gan)
    chong = any(_is_chong(x, jigong) for x in chuan)        # chong 维持三传全查（C.7.1.3）
    xing = _is_xing(chuan[0], jigong) if chuan else False   # xing 仅初传（发用），含自刑（C.7.1.3 终版）

    # 类神得地（C.6.3；S3 实装：旺相/临命/寄宫三判据，其一即得地）
    _pan = qike.get("贵人")
    _pan = _pan.get("贵神盘") if isinstance(_pan, dict) else qike.get("贵神盘")
    lei = _lei_shen_de_di(zhanlei, _pan, tp, ri_zhi, nian_ming,
                          qike.get("yue_ling"), jigong)

    parts = []
    if nian_ming:
        parts.append("年命%s：禄%s（日干%s寄宫）落%s宫、年命马%s落%s宫——%s；"
                     "贵人%s落%s宫——%s"
                     % (nian_ming, lu, ri_gan, _luo_gong(tp, lu), ma_b,
                        _luo_gong(tp, ma_b), "临命" if lm else "未临命",
                        gui, _luo_gong(tp, gui), "临命" if gr else "未临命"))
    else:
        parts.append("未给年命：临命二字段未判（null）")
    if shan:
        parts.append("山%s：禄%s落%s宫、马%s落%s宫——%s"
                     % (shan, lu, _luo_gong(tp, lu), ma_a, _luo_gong(tp, ma_a),
                        "到山" if lds else "未到山"))
    else:
        parts.append("未给山：到山字段未判（null）")
    if xiang:
        parts.append("向%s：贵人%s落%s宫——%s"
                     % (xiang, gui, _luo_gong(tp, gui), "到向" if grx else "未到向"))
    else:
        parts.append("未给向：到向字段未判（null，不自动按山对宫推算）")
    parts.append("冲：三传%s 冲日干寄宫%s=%s；刑：初传%s 刑日干寄宫%s=%s"
                 "（L1 否决=冲或刑，S2 联动）"
                 % ("、".join(chuan) or "（无）", jigong, "有" if chong else "无",
                    chuan[0] if chuan else "（无）", jigong, "有" if xing else "无"))
    if not zhanlei:
        parts.append("未给事类：类神未定，得地判据不启用（de_di=null）")

    return {
        "lu_ma_lin_ming": lm, "gui_ren_lin_ming": gr,
        "lu_ma_dao_shan": lds, "gui_ren_dao_xiang": grx,
        "chong_ri_gan": chong, "xing_ri_gan": xing,
        "lei_shen_de_di": lei,
        "神煞": shensha,
        "课格": qike.get("课格") or liuren_kege(qike),  # P1-3：课格识别库（净增透传）
        "shuo": parts,
        "依据待核": [
            "禄=日干寄宫（C.6.1.3 默认口径；与通行日禄表甲禄在寅乙禄在卯有别，"
            "乙/丁/己/辛/癸五日取位不同）",
            "三刑含自刑（辰午酉亥）；底本明含（大全1456/5352、指南46，C.7.1.3 终版）："
            "xing_ri_gan 计入自刑（初传支==寄宫且支∈自刑表）；此前『暂不计入自刑』为口径错误，已纠错（同 chu_kong 规格）",
            "禄与马临命/到山取'其一即真'合成口径",
            "到向不自动由山对宫推算（xiang 须显式给，防未判充已判）",
        ],
        "口径": "附录 C.6（C.6.1 双轨 / C.6.2 刑冲 / C.6.3 得地 / C.6.4 yue_ling）；"
                "S3：得地判据已实装（旺相/临命/寄宫）",
    }


def liuren_l1_veto(qike: dict) -> dict:
    """六壬一票否决（plan.md §4：初传落空亡、三传刑冲日干；C.6.2.2 L1=chong OR xing）。

    判据（任一命中即否决）：
    1. `chong_ri_gan`：三传支冲日干寄宫（维持三传全查，S1 结构化 verdict 取用，C.7.1.3）；
    2. `xing_ri_gan`：初传支（发用）刑日干寄宫（三刑，含自刑计入，C.6.2.2 + C.7.1.3 终版）；
    3. **初传落空亡**：三传初传 ∈ 该日旬空（qike「遁干·空亡」取用）。

    诚实边界：否决命中即弃（L1），不做程度打分；否决理由逐条可解释。
    与既有 liuren_verdict（吉/平/凶评分映射）分层：本函数是 L1 闸门，
    评分是闸门后的加权，两者不互相覆盖。
    """
    v = liuren_verdict_struct(qike)          # 刑冲判据复用 S1（不涉年命/山向）
    c = qike.get("三传")
    chuan = c["三传"] if isinstance(c, dict) else (c or [])
    chu = chuan[0] if chuan else None
    kong = (qike.get("遁干") or {}).get("空亡") or []
    chu_kong = bool(chu) and chu in kong
    jigong = _JIGONG.get(qike["日柱"][0])      # 寄宫，理由文案用（C.7.1.3 终版）

    veto = bool(v["chong_ri_gan"] or v["xing_ri_gan"] or chu_kong)
    reasons = []
    if v["chong_ri_gan"]:
        reasons.append("三传冲日干寄宫（chong_ri_gan，C.6.2.1）")
    if v["xing_ri_gan"]:
        reasons.append("初传%s刑日干寄宫%s（xing_ri_gan，C.6.2.2+C.7.1.3，含自刑计入）" % (chu, jigong))
    if chu_kong:
        reasons.append("初传%s落空亡（空%s，§4）" % (chu, "、".join(kong)))
    return {"veto": veto, "reasons": reasons, "初传空亡": chu_kong,
            "chong_ri_gan": v["chong_ri_gan"], "xing_ri_gan": v["xing_ri_gan"],
            "口径": "§4 六壬一票否决 + C.6.2 L1=chong OR xing；chong 三传全查、"
                     "xing 仅初传（发用）+ 自刑计入（C.7.1.3 终版）；含初传空亡"}


# ==================== 六壬维度分（M2-S3，#26；公式首版定死，常数入 refs §2.6） ====================

LIUREN_DIM = "事理·六壬"          # 维度名（plan.md §5 权重表对齐）

# 维度分常数（首版定死；变更任一常数 = major bump，refs §2.6 留痕）
DIM_BASE = 50        # 基准分（维度参与即给）
DIM_LU_MA = 20       # 禄马临命 true 计分
DIM_GUI_REN = 20     # 贵人临命 true 计分
DIM_LEI_SHEN = 10    # 类神得地 true 计分


def liuren_dimension_score(qike: dict, zhanlei: str = None,
                           nian_ming: str = None) -> dict:
    """六壬维度分（B 线临命维度；M2-S3，#26 落码；公式首版定死，常数见上 / refs §2.6）。

    公式（首版定死）：
    - **入口 = 年命给定**：六壬维度为 B 线临命维度（C.6.1），以事主年命为主体；
      年命未给 → 维度 null（不参与加权，明细注明；C.6.1.4 跳过 null 按参与项归一）。
    - 年命给定后：维度分 = 基准 50 + 20·禄马临命 + 20·贵人临命 + 10·类神得地。
      true 记满分；false 记 0（不扣分）；null 判据跳过（不计入，明细标注）。
      三项全 true 恰得 100，无需截断；判据全 null（防御分支）→ 维度 null。

    判据来源 = liuren_verdict_struct 的 B 线三字段（C.6.1.2 null 语义：
    null=未判 / false=判而未到）：
      lu_ma_lin_ming / gui_ren_lin_ming / lei_shen_de_di.de_di。

    诚实边界：常数为首版拍板值（非流派铁律），变更 = major bump；
    取法口径（禄=日干寄宫等）标待核，见 verdict_struct「依据待核」。
    """
    if not nian_ming:
        return {
            "维度": LIUREN_DIM, "得分": None, "参与": False,
            "年命": None, "事类": zhanlei, "判据": [],
            "标注": "未给年命：B 线临命维度以事主年命为主体，维度 null 不参与"
                    "（跳过归一，C.6.1.4）",
            "依据待核": ["维度入口=年命给定（#26 首版锁定；与 C.6.1 B 线主体一致）"],
            "口径": "附录 C.6（B 线临命）+ #26 维度分公式首版（refs §2.6）",
        }
    v = liuren_verdict_struct(qike, zhanlei=zhanlei, nian_ming=nian_ming)
    lei = v["lei_shen_de_di"] or {}
    criteria = [
        {"判据": "禄马临命", "值": v["lu_ma_lin_ming"], "满分": DIM_LU_MA,
         "说明": "禄（日干寄宫）或年命马临年命宫，其一即真（口径待核）"},
        {"判据": "贵人临命", "值": v["gui_ren_lin_ming"], "满分": DIM_GUI_REN,
         "说明": "贵人乘神临年命宫"},
        {"判据": "类神得地", "值": lei.get("de_di"), "满分": DIM_LEI_SHEN,
         "说明": lei.get("shuo") or "类神未定，判据跳过"},
    ]
    vals = [c["值"] for c in criteria]
    if all(x is None for x in vals):                      # 防御分支：判据全 null
        return {
            "维度": LIUREN_DIM, "得分": None, "参与": False,
            "年命": nian_ming, "事类": zhanlei, "判据": criteria,
            "标注": "参与判据全 null：维度 null 跳过（C.6.1.4）",
            "依据待核": ["维度入口=年命给定（#26 首版锁定；与 C.6.1 B 线主体一致）"],
            "口径": "附录 C.6（B 线临命）+ #26 维度分公式首版（refs §2.6）",
        }
    for c in criteria:
        c["得分"] = c["满分"] if c["值"] is True else (0 if c["值"] is False else None)
    score = DIM_BASE + sum(c["得分"] for c in criteria if c["得分"] is not None)
    return {
        "维度": LIUREN_DIM, "得分": score, "参与": True,
        "年命": nian_ming, "事类": zhanlei, "判据": criteria,
        "依据待核": list(v["依据待核"])
                   + ["维度分常数 50/20/20/10 为首版拍板值，变更=major bump"],
        "口径": "附录 C.6（B 线临命三判据）+ #26 维度分公式首版（refs §2.6）："
                "50+20·禄马临命+20·贵人临命+10·类神得地",
    }


def judge(iso: str, hour: str = "09:00", zhanlei: str = None, sex: str = None,
         true_solar: bool = False, lon=None, birth_year: int = None) -> dict:
    """六壬判断层聚合：排盘 + 三传 + 六亲 + 遁干 +（占类给定时）分类占。

    纯函数，复用 paipan/sanchuan/liuqin/dungan/fenlei_zhan，不动既有逻辑。
    本层只做「六壬致其精」（用神取象、三传发出、空亡刑冲救应），不接坐山、不混盘；
    「到山到向」「斗首定纲」留给 scan 合参层。

    sex：求测人性别（'男'/'女'）。两条用途：
        ① 透传给 fenlei_zhan 修正婚姻占的性别视角（既有用法，不变）；
        ② P1-4 行年推演定起点（男起丙寅／女起壬申）。
        语义统一为「求测人」——原注释写作"婚姻占的事主性别"，实践中二者同一人，
        现有调用方传值不变，故本次统一不构成破坏。
    birth_year：求测人出生公历年（P1-4）。仅在其与 sex **同时**给定时才推行年；
        二者缺任一 → 行年／行年上神为 None（未判），评分跳过，不臆造。
        本命支由 birth_year 推得：ZHI[(birth_year − 4) % 12]（1984 甲子 → 子）。
        未传 birth_year 时输出结构与该参数引入前**逐字节一致**（不新增任何键）。

    true_solar（P1-5 开关，默认 False = 关闭）：
        False → 全程按北京时间起课，**与本开关引入前逐字节一致**；
        True  → 先按站点经度把北京时间换算为当地真太阳时再起课，
                输出额外挂「真太阳时」块（含修正量/生效日期时刻/时支/跨日标记），
                原「日期」字段保留用户输入的北京时间日历日以便回溯。
                开启后时支与时柱按真太阳时取；月将判定时节气时刻表同步平移到
                同一时标，避免跨刻度比较。
    lon：站点东经度数；None → 用 DEFAULT_SITE（广东·海丰 115.33°E）。
        true_solar=False 时本参数不起作用。
    """
    ts = None
    if true_solar:
        ts = true_solar_time(iso, hour, lon)
        # 只修正「时」，**不回退日历日**：
        # 北京时间 02-11 00:10 → 真太阳时读数 02-10 23:37，属 02-10 日**晚子时**，
        # 传统晚子时归次日，日柱仍取 02-11；若在此回退日期反而整体错一日。
        hour = ts["时刻"]
    pp = paipan(iso, hour, lon if true_solar else None)
    r = sanchuan(iso, hour, lon if true_solar else None)
    rg, rz = r["日柱"][0], r["日柱"][1]
    tp, sk, chuan = pp["天地盘"]["天盘"], pp["四课"], r["三传"]
    out = {
        "日期": iso, "占时": hour, "日柱": r["日柱"],
        "四课": sk,
        "三传": {"宗门": r["宗门"], "课体": r["课体"], "三传": chuan, "裁断": r["裁断"]},
        "六亲": liuqin(rg, tp, sk, chuan),
        "遁干": dungan(rg + rz, tp, chuan),
        "yue_ling": pp["yue_ling"],  # C.6.4：月令支透传，供 verdict 得地判据取用
        "天地盘": pp["天地盘"],      # M2-S1：结构化 verdict 天盘取用（净增透传）
        "贵人": pp["贵人"],          # M2-S1：贵人乘神取用（净增透传）
        "神煞": liuren_shensha(iso, hour),  # P0-1：六壬神煞库（净增透传）
    }
    # 行年推演（P1-4）：birth_year 与 sex 齐备才判行年；缺任一 → 行年/行年上神 None。
    # 本命支由 birth_year 推得（生年支），与时柱无关；未传 birth_year 则不新增「行年」键。
    if birth_year is not None and tp:
        _by = int(birth_year)
        out["行年"] = xingnian_shangshen(
            tp, _by, sex, int(str(iso)[:4]),
            ben_ming_zhi=ZHI[(_by - 4) % 12],
        )
    out["课格"] = liuren_kege(out)  # P1-3：课格识别库（净增透传，引用已完成装配的 out）
    # 毕法赋断语 + 综合判定（P0-2 接出）：复用已装配的 out，净增透传，不破坏既有键
    if out.get("天地盘"):
        _kong = out["遁干"].get("空亡", [])
        _v = liuren_verdict(rg, sk, chuan, _kong, shensha=out.get("神煞"), qike=out)
        out["毕法赋"] = _v.get("毕法赋命中", [])
        out["verdict"] = {"判定": _v["verdict"], "评分": _v["score"],
                          "理由": _v["reasons"], "边界": _v.get("诚实边界")}
    if ts is not None:
        out["真太阳时"] = ts  # P1-5：仅在开关开启时挂载，关闭时输出结构不变
    if zhanlei:
        out["分类占"] = fenlei_zhan(zhanlei, rg, rz, tp, sk, chuan, pp["贵人"]["贵神盘"], sex)
    return out


if __name__ == "__main__":
    import sys
    iso = sys.argv[1] if len(sys.argv) > 1 else "2026-10-23"
    hour = sys.argv[2] if len(sys.argv) > 2 else "09:00"
    r = sanchuan(iso, hour)
    print(json.dumps(r, ensure_ascii=False, indent=1))
