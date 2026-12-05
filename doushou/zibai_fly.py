# -*- coding: utf-8 -*-
"""玄空 · 紫白诀（年/月/日/时 紫白入中 + 九宫飞布）

据《紫白期》口诀（百度百科/四川周易论坛等通行本）：
  年紫白: 上元甲子一白起, 中元四绿推甲子, 下元七赤兑位寻, 逐年星逆中宫始。
  月紫白: 子午卯酉八白宫, 辰戌丑未五黄中, 寅申巳亥居何位, 逆行二黑是真踪。
  日紫白: 冬至一白雨水七, 谷雨四顺起初一; 夏至九宫处暑三, 霜降六上逆同关
          （冬至/雨水/谷雨 为阳，顺行；夏至/处暑/霜降 为阴，逆行）。
  时紫白: 冬至后阳顺：子午卯酉日子时一白、辰戌丑未日子时四绿、寅申巳亥日子时七赤；
          夏至后阴逆：子午卯酉日子时九紫、辰戌丑未日子时六白、寅申巳亥日子时三碧。
          （注：寅申巳亥日子时起始星，部分典籍记为七赤，此处采「四生=七赤」通行本；
             folder 内 source 有分歧，已按 suanming/day 通行本实现，如有炉传异文以炉传为准。）

入中后一律：阳顺飞（洛书序 中→乾→兑→艮→离→坎→坤→震→巽），阴逆飞（中→巽→震→坤→坎→离→艮→兑→乾）。

九宫（洛书）：中(5) 坎(北) 坤(西南) 震(东) 巽(东南) 乾(西北) 兑(西) 艮(东北) 离(南)
免责：传统民俗/术数文化，仅供研究参考，无科学依据。
"""
import datetime

import sxtwl

GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"
GZ60 = [GAN[i % 10] + ZHI[i % 12] for i in range(60)]
STAR = {1: "一白", 2: "二黑", 3: "三碧", 4: "四绿", 5: "五黄", 6: "六白", 7: "七赤", 8: "八白", 9: "九紫"}

_JIEQI_NAMES = ['冬至', '小寒', '大寒', '立春', '雨水', '惊蛰', '春分', '清明', '谷雨',
                '立夏', '小满', '芒种', '夏至', '小暑', '大暑', '立秋', '处暑', '白露',
                '秋分', '寒露', '霜降', '立冬', '小雪', '大雪']
# 6 关键节气 → (首甲子入中星, 阴阳: 1=阳/顺, -1=阴/逆)
_DAY_BASE = {'冬至': (1, 1), '雨水': (7, 1), '谷雨': (4, 1), '夏至': (9, -1), '处暑': (3, -1), '霜降': (6, -1)}


def _gz(g, z):
    return GAN[g] + ZHI[z]


def _gz_col(gz):
    return GZ60.index(gz) + 1


def _day_gz(d: datetime.date):
    s = sxtwl.fromSolar(d.year, d.month, d.day)
    return _gz(s.getDayGZ().tg, s.getDayGZ().dz)


def _term_dates(y: int) -> dict:
    out = {}
    for q in sxtwl.getJieQiByYear(y):
        nm = _JIEQI_NAMES[q.jqIndex]
        if nm in _DAY_BASE:
            dd = sxtwl.JD2DD(q.jd)
            out[nm] = datetime.date(dd.Y, dd.M, dd.D)
    return out


def _feibu(star: int, yang: bool) -> dict:
    """入中星 star，阳顺/阴逆，返回 九宫→星名。"""
    mod = lambda x: 9 if x % 9 == 0 else x % 9
    if yang:
        seq = [0, +1, +2, +3, +4, +5, +6, +7, +8]  # 中 乾 兑 艮 离 坎 坤 震 巽
        palaces = ['中', '乾(西北)', '兑(西)', '艮(东北)', '离(南)', '坎(北)', '坤(西南)', '震(东)', '巽(东南)']
    else:
        seq = [0, -1, -2, -3, -4, -5, -6, -7, -8]  # 中 巽 震 坤 坎 离 艮 兑 乾
        palaces = ['中', '巽(东南)', '震(东)', '坤(西南)', '坎(北)', '离(南)', '艮(东北)', '兑(西)', '乾(西北)']
    return {palaces[i]: STAR[mod(star + seq[i])] for i in range(9)}


def year_zi_bai(year: int) -> dict:
    """年紫白入中（据三元）。"""
    g = (year - 4) % 10
    z = (year - 4) % 12
    gz = _gz(g, z)
    r = (year - 1864) % 180
    yuan = '上元' if r < 60 else ('中元' if r < 120 else '下元')
    base = {'上元': 1, '中元': 4, '下元': 7}[yuan]
    col = _gz_col(gz)
    star = ((base - (col - 1) - 1) % 9) + 1
    return {'三元': yuan, '年干支': gz, '入中星': star, '星名': STAR[star],
            '九宫': _feibu(star, True)}


def month_zi_bai(year_zhi: str, yue_zhi: str) -> dict:
    """月紫白入中（节气月，寅正：寅=1 卯=2 … 子=11 丑=12）。"""
    if year_zhi in '子午卯酉':
        base = 8
    elif year_zhi in '辰戌丑未':
        base = 5
    else:  # 寅申巳亥
        base = 2
    mseq = (ZHI.index(yue_zhi) - ZHI.index('寅')) % 12 + 1  # 寅=1
    star = ((base - (mseq - 1) - 1) % 9) + 1
    return {'月支': yue_zhi, '正月入中基准': base, '入中星': star, '星名': STAR[star],
            '九宫': _feibu(star, True)}


def day_zi_bai(iso: str) -> dict:
    """日紫白入中 + 九宫飞布（按日干支柱数 + 三元六段，据《紫白飞星速记法》公式）。

    阳三元（冬至~夏至，入中后顺飞）：
      阳上元(冬至~雨水): 柱数%9；阳中元(雨水~谷雨): (柱数+6)%9；阳下元(谷雨~夏至): (柱数+3)%9。
    阴三元（夏至~冬至，入中后逆飞）：
      阴上元(夏至~处暑): (64-柱数)%9；阴中元(处暑~霜降): (67-柱数)%9；阴下元(霜降~冬至): (61-柱数)%9。
    （柱数 = 日干支在六十甲子的序号 1~60；0 按 9 计。已用首甲子法交叉验证 4 样本一致。）
    """
    y, m, d = map(int, iso.split('-'))
    dt = datetime.date(y, m, d)
    gz = _day_gz(dt)
    col = _gz_col(gz)
    # 收集当年及上一年 6 关键节气（带年份键，避免同名覆盖），取「不晚于当日」且最近者为本段段首
    all_terms = {}
    for yy in (y, y - 1):
        for k, v in _term_dates(yy).items():
            all_terms[(yy, k)] = v
    cand = [k for k in all_terms if all_terms[k] <= dt]
    seg = sorted(cand, key=lambda k: all_terms[k])[-1]
    seg_name = seg[1]
    if seg_name in ('冬至', '雨水', '谷雨'):  # 阳·顺飞
        off = {'冬至': 0, '雨水': 6, '谷雨': 3}[seg_name]
        v = (col + off) % 9
        yang = True
        yuan = {'冬至': '阳上元', '雨水': '阳中元', '谷雨': '阳下元'}[seg_name]
    else:  # 阴·逆飞
        C = {'夏至': 64, '处暑': 67, '霜降': 61}[seg_name]
        v = (C - col) % 9
        yang = False
        yuan = {'夏至': '阴上元', '处暑': '阴中元', '霜降': '阴下元'}[seg_name]
    star = 9 if v == 0 else v
    return {'日干支': gz, '柱数': col, '段': seg_name, '元': yuan,
            '入中星': star, '星名': STAR[star], '阴阳': '阳顺' if yang else '阴逆',
            '九宫': _feibu(star, yang)}


def hour_zi_bai(day_zhi: str, hour_zhi: str, 冬至后: bool) -> dict:
    """时紫白入中（据日支分组 + 冬至后/夏至后）。"""
    if 冬至后:
        if day_zhi in '子午卯酉':
            s0 = 1
        elif day_zhi in '辰戌丑未':
            s0 = 4
        else:
            s0 = 7
        dire = 1
    else:
        if day_zhi in '子午卯酉':
            s0 = 9
        elif day_zhi in '辰戌丑未':
            s0 = 6
        else:
            s0 = 3
        dire = -1
    hseq = ZHI.index(hour_zhi)  # 子=0
    star = ((s0 + dire * hseq - 1) % 9) + 1
    yang = dire == 1
    return {'时支': hour_zhi, '子时入中基准': s0, '入中星': star, '星名': STAR[star],
            '阴阳': '阳顺' if yang else '阴逆', '九宫': _feibu(star, yang)}


if __name__ == "__main__":
    import json
    print("=== 2026 年紫白 ===")
    print(json.dumps(year_zi_bai(2026), ensure_ascii=False))
    print("=== 2026 月紫白(戌月·午年) ===")
    print(json.dumps(month_zi_bai('午', '戌'), ensure_ascii=False))
    print("=== 2026-10-01 日紫白 ===")
    print(json.dumps(day_zi_bai('2026-10-01'), ensure_ascii=False))
    print("=== 2026-10-01 子时紫白(冬至后) ===")
    print(json.dumps(hour_zi_bai('申', '子', True), ensure_ascii=False))
