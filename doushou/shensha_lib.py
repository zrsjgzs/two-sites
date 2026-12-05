# -*- coding: utf-8 -*-
"""实算库：农历换算 / 嫁娶周堂 / 对冲属相 / 神煞（吉神·凶煞）。

数据源与口径（传统民俗/术数文化，无科学依据，仅供参考研究）：
  - 农历换算：sxtwl 库（公历→农历，含闰月/月大小）。
  - 周堂：协纪辨方书 / 三僚大通书。八位序 夫→姑→堂→翁→第→灶→妇→厨；
          大月(daycount≥30)初一从「夫」顺数、小月初一从「妇」逆数；
          四吉=堂/第/灶/厨，四凶=夫/妇/翁/姑；周堂煞七日(初一/七/九/十五/十七/廿三/廿五)必忌。
  - 妨三相：三元总录口诀（申子辰年蛇鸡牛、巳酉丑年虎马狗、寅午戌年猪兔羊、亥卯未年龙猴鼠），
          即新娘年支所属三合局 → 对冲三合局之生肖。
  - 神煞：天德/月德复用 tiande；天乙贵人(日干口诀)、六合、三合、天喜、黄道(月建起青龙·鳌头通书例)；
          凶煞=岁破(日支冲太岁年支)、月破(日支冲月建)。
人（择日师）始终是最终权威；本模块只做传统推算，不臆造分数/结论。
"""
import sxtwl
from dingju import dingju

ZHI = "子丑寅卯辰巳午未申酉戌亥"
ZHI_SHENG = {"子": "鼠", "丑": "牛", "寅": "虎", "卯": "兔", "辰": "龙", "巳": "蛇",
             "午": "马", "未": "羊", "申": "猴", "酉": "鸡", "戌": "狗", "亥": "猪"}
SHENG_ZHI = {v: k for k, v in ZHI_SHENG.items()}

# 六冲（地支相冲）
_LIUCHONG = {("子", "午"), ("丑", "未"), ("寅", "申"), ("卯", "酉"), ("辰", "戌"), ("巳", "亥")}


def _chong(a, b):
    return (a, b) in _LIUCHONG or (b, a) in _LIUCHONG


# 地支三合局归属 & 三合局生肖集合 & 对冲三合局
_SANHE = {"子": "申子辰", "丑": "巳酉丑", "寅": "寅午戌", "卯": "亥卯未",
          "辰": "申子辰", "巳": "巳酉丑", "午": "寅午戌", "未": "亥卯未",
          "申": "申子辰", "酉": "巳酉丑", "戌": "寅午戌", "亥": "亥卯未"}
_SANHE_SET = {"申子辰": ["猴", "鼠", "龙"], "巳酉丑": ["蛇", "鸡", "牛"],
              "寅午戌": ["虎", "马", "狗"], "亥卯未": ["猪", "兔", "羊"]}
_DUI_SANHE = {"申子辰": "巳酉丑", "巳酉丑": "申子辰", "寅午戌": "亥卯未", "亥卯未": "寅午戌"}


def solar_to_lunar(date_str):
    """公历 YYYY-MM-DD → 农历信息。返回 {农历年, 月, 日, 闰月, 大月, daycount}。"""
    y, m, d = map(int, date_str.split("-"))
    l = sxtwl.fromSolar(y, m, d)
    ly, lm, ld = l.getLunarYear(), l.getLunarMonth(), l.getLunarDay()
    leap = l.isLunarLeap()
    # 大月(30天)/小月(29天)：尝试取该月第30日，能取到即大月
    try:
        d30 = sxtwl.fromLunar(ly, lm, 30, leap)
        is_big = d30.getLunarDay() == 30
    except Exception:
        is_big = False
    return {"农历年": ly, "月": lm, "日": ld,
            "闰月": leap, "大月": is_big, "daycount": 30 if is_big else 29}


# ============ 周堂 ============
_ZHOUTANG_DA = ["夫", "姑", "堂", "翁", "第", "灶", "妇", "厨"]     # 大月顺
_ZHOUTANG_XIAO = ["妇", "灶", "第", "翁", "堂", "姑", "夫", "厨"]  # 小月逆
_ZHOUTANG_JI = {"堂", "第", "灶", "厨"}
_ZHOUTANG_SHA = {1, 7, 9, 15, 17, 23, 25}


def zhou_tang(date_str):
    """嫁娶周堂：返回落位/吉凶/周堂煞七日标记。仅看农历月大小，不论节气。"""
    ln = solar_to_lunar(date_str)
    seq = _ZHOUTANG_DA if ln["大月"] else _ZHOUTANG_XIAO
    pos = seq[(ln["日"] - 1) % 8]
    ji = pos in _ZHOUTANG_JI
    sha = ln["日"] in _ZHOUTANG_SHA
    note = "落位「%s」· %s" % (pos, "可用（堂/第/灶/厨为四吉）" if ji else "忌用（夫/妇/翁/姑为四凶）")
    if sha:
        note += "；逢周堂煞七日(初一/七/九/十五/十七/廿三/廿五)必忌"
    return {"农历": "{}年{}月{}日".format(ln["农历年"], ln["月"], ln["日"]),
            "大小月": "大月" if ln["大月"] else "小月",
            "落位": pos, "吉凶": "吉" if ji else "凶",
            "周堂煞七日": sha, "说明": note}


# ============ 对冲属相 ============
def chong_liu_zhi(rk_ri_zhi):
    """日课日支 → 六冲地支 → 属相（如 未→丑→牛）。"""
    for a, b in _LIUCHONG:
        if rk_ri_zhi == a:
            return ZHI_SHENG[b]
        if rk_ri_zhi == b:
            return ZHI_SHENG[a]
    return None


def fang_san_xiang(niang_nian_zhi):
    """新娘年支 → 三合局 → 对冲三合局生肖（忌三相）。无则返回 []。"""
    ju = _SANHE.get(niang_nian_zhi)
    if not ju:
        return []
    return list(_SANHE_SET.get(_DUI_SANHE.get(ju, ""), []))


def chong_dui_shuxiang(rk_ri_zhi, niang_nian_zhi=None):
    """组合：日支六冲属相 + 新娘妨三相 → 回避属相列表与明细。"""
    liu = chong_liu_zhi(rk_ri_zhi) if rk_ri_zhi else None
    san = fang_san_xiang(niang_nian_zhi) if niang_nian_zhi else []
    avoid = []
    if liu:
        avoid.append(liu)
    avoid += [s for s in san if s not in avoid]
    return {"日支六冲属相": liu, "新娘妨三相": san, "回避属相": avoid}


# ============ 神煞 ============
# 天乙贵人口诀：甲戊庚牛羊，乙己鼠猴乡，丙丁猪鸡位，壬癸兔蛇藏，六辛逢马虎
_TIANYI = {"甲": "牛羊", "戊": "牛羊", "庚": "牛羊", "乙": "鼠猴", "己": "鼠猴",
           "丙": "猪鸡", "丁": "猪鸡", "壬": "兔蛇", "癸": "兔蛇", "辛": "马虎"}
# 贵人支（地支版，用于「真得」成员判定）：生肖名→地支
# 牛羊=丑未 / 鼠猴=子申 / 猪鸡=亥酉 / 兔蛇=卯巳 / 马虎=午寅
_TIANYI_ZHI = {"甲": "丑未", "戊": "丑未", "庚": "丑未", "乙": "子申", "己": "子申",
               "丙": "亥酉", "丁": "亥酉", "壬": "卯巳", "癸": "卯巳", "辛": "午寅"}
# 天喜（日支）：子酉丑申寅未卯午辰巳巳辰午卯未寅申丑酉子戌亥戌
_TIANXI = {"子": "酉", "丑": "申", "寅": "未", "卯": "午", "辰": "巳", "巳": "辰",
           "午": "卯", "未": "寅", "申": "丑", "酉": "子", "戌": "亥", "亥": "戌"}
# 六合（地支）
_LIUHE = {"子": "丑", "丑": "子", "寅": "亥", "卯": "戌", "辰": "酉", "巳": "申",
          "午": "未", "未": "午", "申": "巳", "酉": "辰", "戌": "卯", "亥": "寅"}
# 地支三合
_ZHI_SANHE = {"申": "子辰", "子": "申辰", "辰": "申子", "巳": "酉丑", "酉": "巳丑", "丑": "巳酉",
              "寅": "午戌", "午": "寅戌", "戌": "寅午", "亥": "卯未", "卯": "亥未", "未": "亥卯"}
# 2026-11-04 机主令：黄道定时不用于择日 —— 黄道十二神表、月建起青龙例、判定函数一并摘除。
# （逐日黄历/通胜的"值神·黄黑道"属另一条路径，见 tongsheng.py，未动。）


def shen_sha(date_str, hour="09:00", ming_nian_zhi=None):
    """日课神煞：吉神(天德/月德/天乙贵人/六合/三合/天喜) + 凶煞(岁破/月破)。
    三煞/五黄为方位煞（需坐山，风水类），本日课贴无坐山时不列。

    ming_nian_zhi：命主年支（单字，如「子」；或两字年柱「甲子」取末位）。
        给定时实算「天乙贵人真得」——命主年支恰为贵人支之一方为真得，
        解决旧版「须命主生肖相应方为真得」仅免责文案、未实算的缺口（裁定 2026-11-01-真得）。
    """
    from tiande import tiande_day
    dj = dingju(date_str, hour)
    yuezhi = dj["月建"]["月支"]
    ri = dj["四柱"]["日柱"]
    rg, rz = ri[0], ri[1]
    nian_zhi = dj["四柱"]["年柱"][1]

    td = tiande_day(date_str, hour)
    jishen = []
    if td.get("天德日"):
        jishen.append("天德")
    if td.get("月德日"):
        jishen.append("月德")
    if td.get("天德合日"):
        jishen.append("天德合")
    if td.get("月德合日"):
        jishen.append("月德合")
    ty = _TIANYI.get(rg, "")
    tianyi_zhen_de = None
    if ty:
        # 路径1（日课日干天乙）：协纪卷七列为"时神"吉神（天天可列、能解凶厄），
        # 但协纪从不以其单独作吉级。故仅作参考展示、不进评分，与六壬贵人临命区分。
        jishen.append("天乙贵人·日干神煞参考(%s)" % ty)
        # 真得：命主年支恰为贵人支之一方为真得（八字天乙贵人落地口径）。
        # ming_nian_zhi 可传单字年支或两字年柱；取末位支字判定，容错。
        if ming_nian_zhi:
            _mz = ming_nian_zhi[-1] if len(ming_nian_zhi) >= 2 else ming_nian_zhi
            tianyi_zhen_de = _mz in _TIANYI_ZHI.get(rg, "")
    if rz in _LIUHE:
        jishen.append("六合(%s)" % ZHI_SHENG[_LIUHE[rz]])
    if rz in _ZHI_SANHE:
        jishen.append("三合(%s)" % "".join(ZHI_SHENG[z] for z in _ZHI_SANHE[rz]))
    if rz in _TIANXI:
        jishen.append("天喜(%s)" % ZHI_SHENG[_TIANXI[rz]])
    # 黄道值神：2026-11-04 机主令「黄道定时不用了」——不再入吉神、不再随返回体透出。

    xiongsha = []
    if _chong(rz, nian_zhi):
        xiongsha.append("岁破(日支冲太岁)")
    if _chong(rz, yuezhi):
        xiongsha.append("月破(日支冲月建)")

    return {"吉神": jishen, "凶煞": xiongsha, "日柱": ri,
            "月建": yuezhi, "太岁": nian_zhi,
            "天乙贵人真得": tianyi_zhen_de}


# ===== 本命四柱天乙贵人（择日·相主）=====
# 协纪（论葬/修造·相主）"相主者…从来皆论生年不论生日"（5927）；
#   "取禄马贵人不冲命尅命而又补龙扶山则上上吉课也"（5929）；
#   "用天德月德照之本命贵人禄马制之"（6092 浮天空亡）。
# 用法：用事人【年干】起贵（协纪主生年），贵人支落日课日/时柱为"贴身得贵"，
#       落年/月柱为"背景得贵"；并查力量（不刑冲破害、不落空亡）。
# 注：进贵（年支→日课天干）全典无据，依"不臆造"原则不纳入，只做"人堆贵"。
_DZ_CHONG = {"子": "午", "丑": "未", "寅": "申", "卯": "酉", "辰": "戌", "巳": "亥",
             "午": "子", "未": "丑", "申": "寅", "酉": "卯", "戌": "辰", "亥": "巳"}
_DZ_PO = {"子": "酉", "丑": "辰", "寅": "亥", "卯": "午", "辰": "丑", "巳": "申",
          "午": "卯", "未": "戌", "申": "巳", "酉": "子", "戌": "未", "亥": "寅"}
_DZ_HAI = {"子": "未", "丑": "午", "寅": "巳", "卯": "辰", "辰": "卯", "巳": "寅",
          "午": "丑", "未": "子", "申": "亥", "酉": "戌", "戌": "酉", "亥": "申"}
_XING_SET = {frozenset(p) for p in [("寅", "巳"), ("巳", "申"), ("申", "寅"), ("丑", "戌"),
            ("戌", "未"), ("未", "丑"), ("子", "卯"), ("卯", "子"),
            ("辰", "辰"), ("午", "午"), ("酉", "酉"), ("亥", "亥")]}
_GAN60 = ["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]
_JIAZI60 = [_GAN60[i % 10] + ZHI[i % 12] for i in range(60)]


def _xunkong(rg, rz):
    """日柱旬空两支点。"""
    n = _JIAZI60.index(rg + rz)
    xun = n // 10
    return {_JIAZI60[(xun * 10 + 10) % 60][1], _JIAZI60[(xun * 10 + 11) % 60][1]}


def benming_tianyi(owner_year_gan, day_pillars):
    """本命四柱天乙贵人（择日·相主）。

    owner_year_gan: 用事人生年天干（协纪主生年）。day_pillars: dingju 四柱。
    返回 得助(0-100) 与 理由；无年干或无法起贵则 可用=False（不强行参与）。"""
    gan = (owner_year_gan or "")[0] if owner_year_gan else ""
    zhi_set = _TIANYI_ZHI.get(gan, "")
    if not zhi_set:
        return {"可用": False, "得助": None,
                "理由": ["用事人年干(%s)无法起天乙贵" % (owner_year_gan or "空")]}
    rz = day_pillars["日柱"][1]
    tz = day_pillars.get("时柱", ("", ""))[1]
    yz = day_pillars["年柱"][1]
    mz = day_pillars["月柱"][1]
    hit = []
    if rz in zhi_set:
        hit.append("日柱(%s)" % rz)
    if tz in zhi_set:
        hit.append("时柱(%s)" % tz)
    if yz in zhi_set:
        hit.append("年柱(%s)" % yz)
    if mz in zhi_set:
        hit.append("月柱(%s)" % mz)
    kong = _xunkong(day_pillars["日柱"][0], rz)
    weak = []
    for z in zhi_set:
        if z in kong:
            weak.append("%s落空亡" % z)
        # 贵人双星同位（丑未/子申…）不以自冲自刑为凶：跳过两贵人支之间的互相刑冲破害，
        # 仅查贵人支相对日支的"站得住"（依用户贴文"贵人自身站得住不刑冲破害不空亡"口径）。
        if z in zhi_set and rz in zhi_set and z != rz:
            continue
        if _DZ_CHONG.get(z) == rz or _DZ_CHONG.get(rz) == z:
            weak.append("%s冲日支" % z)
        if _DZ_PO.get(z) == rz:
            weak.append("%s破日支" % z)
        if _DZ_HAI.get(z) == rz:
            weak.append("%s害日支" % z)
        if frozenset((z, rz)) in _XING_SET:
            weak.append("%s刑日支" % z)
    if hit:
        score = 72 if (any("日柱" in h for h in hit) or any("时柱" in h for h in hit)) else 60
    else:
        score = 50
    score += -12 if weak else 8
    score = max(0, min(100, score))
    return {
        "可用": True, "贵人支": zhi_set, "人堆贵": hit,
        "力量": ("弱：" + "、".join(weak)) if weak else "站得住（不刑冲破害、不落空亡）",
        "得助": score,
        "理由": (["用事人年干%s → 天乙贵人支 %s" % (gan, "、".join(zhi_set))]
                 + (["人堆贵命中：%s" % "、".join(hit)] if hit else ["日课四柱无人堆贵，贵人未临"])
                 + ([("力量弱：" + "、".join(weak))] if weak else ["贵人力量足，站得住"])),
    }


# ============ 基础神煞铁律 + 信息（Phase 2 · C1/C2 接入主裁决）============
# 口径裁定 K1：十恶大败 / 四离四绝 / 月忌（通用）+ 阴差阳错（婚娶专用）为铁律否决项。
# 建除 / 值神为信息项，加权整合留 Phase 5（K5 评分收口），此处仅露出供展示。
_SHI_E_DA_BAI = {"甲辰", "乙巳", "丙申", "丁亥", "戊戌", "己丑", "庚辰", "辛巳", "壬申", "癸酉"}
_YUE_JI_DAYS = {5, 14, 23}
_JIEQI_NAMES_SX = ['冬至', '小寒', '大寒', '立春', '雨水', '惊蛰', '春分', '清明', '谷雨',
                   '立夏', '小满', '芒种', '夏至', '小暑', '大暑', '立秋', '处暑', '白露',
                   '秋分', '寒露', '霜降', '立冬', '小雪', '大雪']
_LI_JJ_TERM = {"春分": "四离", "秋分": "四离", "夏至": "四离", "冬至": "四离",
               "立春": "四绝", "立夏": "四绝", "立秋": "四绝", "立冬": "四绝"}


def shi_e_da_bai(ri_gz):
    """十恶大败日（日柱干支，通行本）。"""
    return ri_gz in _SHI_E_DA_BAI


def yue_ji(date_str):
    """月忌日：农历 初五/十四/廿三。"""
    return solar_to_lunar(date_str)["日"] in _YUE_JI_DAYS


def si_li_si_jue(date_str):
    """四离四绝：次日为 二分二至(四离)/四立(四绝) 前一日。返回 '四离'/'四绝'/None。"""
    import datetime as _dt
    y = int(date_str.split("-")[0])
    d = _dt.date(*map(int, date_str.split("-")))
    nxt = d + _dt.timedelta(days=1)
    for q in sxtwl.getJieQiByYear(y):
        if 0 <= q.jqIndex < 24:
            nm = _JIEQI_NAMES_SX[q.jqIndex]
            if nm in _LI_JJ_TERM:
                dd = sxtwl.JD2DD(q.jd)
                if _dt.date(dd.Y, dd.M, dd.D) == nxt:
                    return _LI_JJ_TERM[nm]
    return None


def calendar_vetoes(date_str, ri_gz, marriage=False):
    """基础神煞铁律否决项。命中返回原因列表，供 hecan 注入 all_vetoes。
    铁律：十恶大败 / 四离四绝 / 月忌（通用）；阴差阳错（婚娶专用）。"""
    from hunqu import yincha_yangcuo
    v = []
    if shi_e_da_bai(ri_gz):
        v.append("十恶大败日（%s）" % ri_gz)
    sl = si_li_si_jue(date_str)
    if sl:
        v.append("%s（节气前一日，大事不用）" % sl)
    if yue_ji(date_str):
        v.append("月忌日（农历初五/十四/廿三）")
    if marriage and yincha_yangcuo(ri_gz):
        v.append("阴差阳错日（%s，婚娶大忌）" % ri_gz)
    return v


def shensha_detail(date_str, hour="09:00", ri_gz=None, marriage=False):
    """基础神煞信息项（展示用，不进铁律/评分）。含建除/值神/四离四绝/十恶大败/月忌/阴差阳错。"""
    from tongsheng import _jianchu, HHDAO_SHEN, HUANGDAO
    from hunqu import yincha_yangcuo
    dj = dingju(date_str, hour)
    yuezhi = dj["月建"]["月支"]
    ri = dj["四柱"]["日柱"]
    rz = ri[1]
    jc = _jianchu(rz, yuezhi)
    zs = HHDAO_SHEN[rz]
    return {
        "建除": jc,
        "值神": zs, "黄黑": "黄道" if zs in HUANGDAO else "黑道",
        "十恶大败": shi_e_da_bai(ri_gz or ri),
        "四离四绝": si_li_si_jue(date_str),
        "月忌": yue_ji(date_str),
        "阴差阳错": (yincha_yangcuo(ri_gz or ri) if marriage else None),
    }


if __name__ == "__main__":
    import json
    print("周堂 2026-11-08:", json.dumps(zhou_tang("2026-11-08"), ensure_ascii=False))
    print("对冲 未日+子新娘:", json.dumps(chong_dui_shuxiang("未", "子"), ensure_ascii=False))
    print("神煞 2026-11-08:", json.dumps(shen_sha("2026-11-08"), ensure_ascii=False))
