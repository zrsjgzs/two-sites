#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
奇门遁甲定局引擎：公历日期 + 时刻 → 四柱 / 节气 / 符头 / 三元 / 局数

方法：时家奇门「拆补法」
  1. 严格按节气交节时刻定节气（换局时刻即交节时刻）
  2. 符头 = 当日往前最近的甲日或己日（五日一元的元首）；符头支定元：
     子午卯酉为上元，寅申巳亥为中元，辰戌丑未为下元
  3. 冬至后用阳遁，夏至后用阴遁（由节气行决定）
  4. 查「三元定局表」（节气 × 元 → 局数）

真值出处（三处以上互证）：
  - 三元定局表（节气×元→局数）：《奇门遁甲统宗》卷一「阴阳二遁顺逆起例」，
    转引自爱占星《奇门定局：三元表、拆补与置闰实例》；
    与阳遁歌「冬至惊蛰一七四……」、阴遁歌「夏至白露九三六……」互证
  - 符头三元规则与拆补步骤：易德轩奇门遁甲网《拆补之法》与奇門派《奇門用局(下)》
    （两处同文），配 2004/2009 三个带交节时刻的算例（见 test_dingju.py 断言）
  - 交节时刻：寿星天文历 sxtwl 2.0.7（现代天文计算）。
    注意：部分出版物/软件的节气时刻有数分钟至数十分钟误差（易德轩所引 2004 年
    清明 18:59 等即比天文实测晚 15-47 分钟），本引擎一律以 sxtwl 为准。

已知流派分歧（如实记载，不悄悄抹平）：
  - 定局另有「超神接气置闰法」等，与拆补法在某些日期局数不同（《奇门如话》：
    「定局有五种，每一种方法取出的局数都可能不一样」）。本引擎只实现拆补法。
  - 中五寄宫：永远寄坤二（默认）/ 阳遁寄艮八阴遁寄坤二，由调用方选择，
    见 main.py 排盘端点 jigong 参数。

免责：传统民俗/术数文化，仅供研究参考，无科学依据。
"""
import functools
import sxtwl

GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"
GZ60 = [GAN[i % 10] + ZHI[i % 12] for i in range(60)]

# 二十四节气顺序（sxtwl jqIndex：0=冬至 … 23=大雪；奇数为「节」，偶数为「中气」）
JQ_NAMES = ["冬至", "小寒", "大寒", "立春", "雨水", "惊蛰", "春分", "清明",
            "谷雨", "立夏", "小满", "芒种", "夏至", "小暑", "大暑", "立秋",
            "处暑", "白露", "秋分", "寒露", "霜降", "立冬", "小雪", "大雪"]

# 三元定局表（据《奇门遁甲统宗》卷一「阴阳二遁顺逆起例」）
# key=节气；value=(上元局, 中元局, 下元局, 阴阳遁)
JU_TABLE = {
    "冬至": (1, 7, 4, "阳"), "小寒": (2, 8, 5, "阳"), "大寒": (3, 9, 6, "阳"),
    "立春": (8, 5, 2, "阳"), "雨水": (9, 6, 3, "阳"), "惊蛰": (1, 7, 4, "阳"),
    "春分": (3, 9, 6, "阳"), "清明": (4, 1, 7, "阳"), "谷雨": (5, 2, 8, "阳"),
    "立夏": (4, 1, 7, "阳"), "小满": (5, 2, 8, "阳"), "芒种": (6, 3, 9, "阳"),
    "夏至": (9, 3, 6, "阴"), "小暑": (8, 2, 5, "阴"), "大暑": (7, 1, 4, "阴"),
    "立秋": (2, 5, 8, "阴"), "处暑": (1, 4, 7, "阴"), "白露": (9, 3, 6, "阴"),
    "秋分": (7, 1, 4, "阴"), "寒露": (6, 9, 3, "阴"), "霜降": (5, 8, 2, "阴"),
    "立冬": (6, 9, 3, "阴"), "小雪": (5, 8, 2, "阴"), "大雪": (4, 7, 1, "阴"),
}

# 局歌（用于「局歌依据」的可读回显：上/中/下元三字）
YANG_GE = {"冬至": "一七四", "惊蛰": "一七四", "小寒": "二八五", "大寒": "三九六",
           "春分": "三九六", "立春": "八五二", "雨水": "九六三", "清明": "四一七",
           "立夏": "四一七", "谷雨": "五二八", "小满": "五二八", "芒种": "六三九"}
YIN_GE = {"夏至": "九三六", "白露": "九三六", "小暑": "八二五", "大暑": "七一四",
          "秋分": "七一四", "立秋": "二五八", "处暑": "一七四", "寒露": "六九三",
          "立冬": "六九三", "霜降": "五八二", "小雪": "五八二", "大雪": "四七一"}

# 节令 → 月建支（月柱以「节」为界，不以中气为界）
JIE_TO_MZ = {"立春": "寅", "惊蛰": "卯", "清明": "辰", "立夏": "巳", "芒种": "午",
             "小暑": "未", "立秋": "申", "白露": "酉", "寒露": "戌", "立冬": "亥",
             "大雪": "子", "小寒": "丑"}

# 符头支定元
YUAN_BY_ZHI = {}
for _z in "子午卯酉":
    YUAN_BY_ZHI[_z] = "上元"
for _z in "寅申巳亥":
    YUAN_BY_ZHI[_z] = "中元"
for _z in "辰戌丑未":
    YUAN_BY_ZHI[_z] = "下元"

# 五虎遁（年干→寅月起干）／五鼠遁（日干→子时起干）
WUHU = {"甲": "丙", "己": "丙", "乙": "戊", "庚": "戊", "丙": "庚",
        "辛": "庚", "丁": "壬", "壬": "壬", "戊": "甲", "癸": "甲"}
WUSHU = {"甲": "甲", "己": "甲", "乙": "丙", "庚": "丙", "丙": "戊",
         "辛": "戊", "丁": "庚", "壬": "庚", "戊": "壬", "癸": "壬"}


class DingjuError(ValueError):
    """定局输入/计算错误（调用方转 HTTP 400）"""


def _parse_date(s):
    try:
        y, m, d = s.strip().split("-")
        y, m, d = int(y), int(m), int(d)
    except Exception:
        raise DingjuError("date 须为 YYYY-MM-DD，如 2004-04-04")
    if not (1 <= m <= 12 and 1 <= d <= 31):
        raise DingjuError("date 月份/日期越界")
    return y, m, d


def _parse_time(s):
    parts = s.strip().split(":")
    try:
        if len(parts) == 2:
            h, mi, sec = int(parts[0]), int(parts[1]), 0
        elif len(parts) == 3:
            h, mi, sec = (int(x) for x in parts)
        else:
            raise ValueError
    except Exception:
        raise DingjuError("time 须为 HH:MM 或 HH:MM:SS，如 18:58")
    if not (0 <= h <= 23 and 0 <= mi <= 59 and 0 <= sec <= 59):
        raise DingjuError("time 越界")
    return h, mi, sec


def _fmt_moment(jd):
    """JD → 'YYYY-MM-DD HH:MM:SS'（东八区），秒数按四舍五入进位"""
    dd = sxtwl.JD2DD(jd)
    total = round(dd.h * 3600 + dd.m * 60 + dd.s)
    h, rem = divmod(total, 3600)
    mi, se = divmod(rem, 60)
    return "%04d-%02d-%02d %02d:%02d:%02d" % (dd.Y, dd.M, dd.D, h % 24, mi, se)


@functools.lru_cache(maxsize=None)
def _jieqi_list(y):
    """覆盖日历年 y-1 ~ y+1 的全部节气（每张表跨冬至年，需三年拼接），按 JD 升序"""
    seen = {}
    for yr in (y - 1, y, y + 1):
        for jq in sxtwl.getJieQiByYear(yr):
            seen[round(jq.jd, 6)] = jq
    items = [{"idx": jq.jqIndex, "name": JQ_NAMES[jq.jqIndex],
              "jd": jq.jd, "moment": _fmt_moment(jq.jd)} for jq in seen.values()]
    items.sort(key=lambda x: x["jd"])
    return items


def _pillars(y, m, d, h, mi, sec, cur_jq, target_jd):
    """四柱：年柱以立春为界、月柱以节为界（均按交节时刻），日柱按日历日，时柱五鼠遁"""
    day = sxtwl.fromSolar(y, m, d)
    ri_gan = GAN[day.getDayGZ().tg]
    ri_zhi = ZHI[day.getDayGZ().dz]
    ri = ri_gan + ri_zhi
    ri_pos = GZ60.index(ri)

    # --- 年柱：以当年立春（jqIndex 3）时刻为界 ---
    lichun_jd = None
    for it in _jieqi_list(y):
        if it["idx"] == 3 and it["moment"][:4] == "%04d" % y:
            lichun_jd = it["jd"]
    if lichun_jd is None:
        raise DingjuError("未能定位当年立春")
    nian_year = y if target_jd >= lichun_jd else y - 1
    gz = sxtwl.fromSolar(nian_year, 7, 1).getYearGZ()   # 7/1 对春节/立春均无歧义
    nian = GAN[gz.tg] + ZHI[gz.dz]

    # --- 月柱：节气为「节」直接用其月建；为「中气」则用前一个「节」的月建 ---
    idx = cur_jq["idx"]
    if idx % 2 == 1:   # 节（立春3、惊蛰5……小寒1）
        jie_name = cur_jq["name"]
    else:              # 中气 → 前一个节（跨冬至取 23=大雪）
        jie_name = JQ_NAMES[(idx - 1) % 24]
    mz = JIE_TO_MZ[jie_name]
    mz_off = (ZHI.index(mz) - ZHI.index("寅")) % 12
    yue = GAN[(GAN.index(WUHU[nian[0]]) + mz_off) % 10] + mz

    # --- 时柱：五鼠遁；晚子时(23-24)日柱不变、子时起干取自当日日干 ---
    shi_zhi_idx = ((h + 1) // 2) % 12
    shi = GAN[(GAN.index(WUSHU[ri_gan]) + shi_zhi_idx) % 10] + ZHI[shi_zhi_idx]

    return {"年柱": nian, "月柱": yue, "日柱": ri, "时柱": shi,
            "月建": {"节": jie_name, "月支": mz},
            "_ri_pos": ri_pos, "_ri_gan": ri_gan, "_shi": shi}


def dingju(date_str, time_str):
    """主入口：公历日期+时刻 → 定局结果 dict"""
    y, m, d = _parse_date(date_str)
    h, mi, sec = _parse_time(time_str)
    if not (1000 <= y <= 3000):
        raise DingjuError("年份须在 1000-3000 之间（寿星天文历可靠范围）")

    target_jd = sxtwl.toJD(sxtwl.Time(y, m, d, h, mi, sec))

    items = _jieqi_list(y)
    cur, nxt = None, None
    for it in items:
        if it["jd"] <= target_jd:
            cur = it
        else:
            nxt = it
            break
    if cur is None:
        raise DingjuError("日期早于可用节气范围")

    p = _pillars(y, m, d, h, mi, sec, cur, target_jd)

    # 符头：当日往前最近的甲/己日（五日一元的元首）
    futou = GZ60[p["_ri_pos"] - p["_ri_pos"] % 5]
    yuan = YUAN_BY_ZHI[futou[1]]

    jie = cur["name"]
    shang, zhong, xia, dun = JU_TABLE[jie]
    jushu = {"上元": shang, "中元": zhong, "下元": xia}[yuan]

    ge = (YANG_GE if dun == "阳" else YIN_GE).get(jie, "")
    ge_yuan = {"上元": 0, "中元": 1, "下元": 2}[yuan]
    ge_basis = (f"{jie}{ge}，{yuan}取{jushu}" if len(ge) == 3
                else f"{jie}{yuan}取{jushu}")

    return {
        "input": {"date": date_str, "time": time_str, "时区": "东八区（北京时间）"},
        "四柱": {k: p[k] for k in ("年柱", "月柱", "日柱", "时柱")},
        "节气": {
            "当前节气": cur["name"],
            "交节时刻": cur["moment"],
            "下一节气": (nxt["name"] if nxt else None),
            "下节时刻": (nxt["moment"] if nxt else None),
        },
        "符头": {
            "干支": futou,
            "支": futou[1],
            "元": yuan,
            "规则": "符头支直子午卯酉为上元、寅申巳亥为中元、辰戌丑未为下元",
        },
        "月建": p["月建"],
        "阴阳遁": dun,
        "局数": jushu,
        "局歌依据": ge_basis,
        "方法": "拆补法（严格按交节时刻换局；符头支定元）",
        "paipan_input": {
            "jushu": jushu, "dun": dun,
            "shigan": p["_shi"][0], "shizhi": p["_shi"][1],
            "rigan": p["_ri_gan"],
        },
        "disclaimer": "传统民俗/术数文化，仅供研究参考，无科学依据",
    }
