#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
正五行择日 · 补龙扶山相主（择日系列新增）。

正五行是择日学一大宗（区别于斗首五行/洪范五行/双山五行，四套体系五行可不同，
禁混用）。其总则即「补龙、扶山、相主」：
  - 补龙：造重扶山、葬重补龙；龙与山同气则补龙即以坐山论。日课四柱生扶坐山五行
          （比肩/印绶/三合/三会/六合成局）即补龙得力。
  - 扶山：坐山不可被日课克倒、不可犯大煞（三煞/岁破/阴府等）；有吉星（紫白/三奇/
          禄马贵人）扶起为吉。
  - 相主：只论事主生年（协纪「论生年不论生日」），日课与年命生合、禄马贵人到位、
          不冲克命即相主得力。

本模块只做「结构化对照分析」，不打分、不排序、不替代师断——与系统整体「软件作参谋、
择日师作主」的纪律一致。城市楼宅无清晰来龙时，以坐山代来龙（公墓坐向固定只能以坐山
为来龙），并如实标注「龙山同气近似」。

算法全部基于公开确定口诀，不臆造：
  - 二十四山正五行分组（ZW24，与 data/basics.json 同源，已断言 24 山齐备）
  - 干支正五行、五行生克（生我/我生/我克/克我/同我）
  - 地支三合/三会/六合、十二长生（生旺墓绝）
  - 天乙贵人、禄元
  - 三煞方（坐山三合局对冲三方）、岁破（太岁冲山）
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from dingju import dingju, GAN, ZHI, GZ60
from shan_yun import nayin as _nayin

# 五合（异性相合）：命干 → 合伴之干
_WUHE = {"甲": "己", "己": "甲", "乙": "庚", "庚": "乙", "丙": "辛", "辛": "丙",
         "丁": "壬", "壬": "丁", "戊": "癸", "癸": "戊"}
_YANG = "甲丙戊庚壬"
# 十二时辰名（支→时辰名）
SHICHEN_NAME = {"子": "子时(23-01)", "丑": "丑时(01-03)", "寅": "寅时(03-05)", "卯": "卯时(05-07)",
                "辰": "辰时(07-09)", "巳": "巳时(09-11)", "午": "午时(11-13)", "未": "未时(13-15)",
                "申": "申时(15-17)", "酉": "酉时(17-19)", "戌": "戌时(19-21)", "亥": "亥时(21-23)"}
_CHONG_MAP = {"子": "午", "午": "子", "丑": "未", "未": "丑", "寅": "申", "申": "寅",
              "卯": "酉", "酉": "卯", "辰": "戌", "戌": "辰", "巳": "亥", "亥": "巳"}


def _shishen(m_gan, k_gan):
    """课干 k 相对年命干 m 的十神（同性偏/异性正）。"""
    mw, kw = GAN_WX.get(m_gan), GAN_WX.get(k_gan)
    same_yy = (k_gan in _YANG) == (m_gan in _YANG)
    if kw == mw:
        return "比肩" if same_yy else "劫财"
    if SHENG.get(mw) == kw:
        return "食神" if same_yy else "伤官"
    if WO_KE.get(mw) == kw:
        return "偏财" if same_yy else "正财"
    if KE_WO.get(mw) == kw:
        return "七煞" if same_yy else "正官"
    if SHENG_WO.get(mw) == kw:
        return "偏印(枭)" if same_yy else "正印"
    return "？"


def _geju(m_gan, m_zhi, gans, zhis, ming_gz, ri_gz):
    """《协纪》卷33 成格层：吉格与凶忌判定（不打分，只列格名与定性）。

    吉格：合官格（贵）/合财格（富）/比肩格（上吉）/印绶格（宜正印忌枭）
    凶忌：七煞克命（一位尚可二位必凶）/枭印多/劫财/天克地冲（最凶）/纳音克命
    """
    ge, ji = [], []
    if not m_gan:
        return ge, ji
    sha_cnt, xiao_cnt, jie_cnt = 0, 0, 0
    for g in gans:
        ss = _shishen(m_gan, g)
        if g == _WUHE.get(m_gan) and ss == "正官":
            ge.append("合官格（%s命见%s，贵格·有合不怕多）" % (m_gan, g))
        elif g == _WUHE.get(m_gan) and ss == "正财":
            ge.append("合财格（%s命见%s，富格）" % (m_gan, g))
        elif ss == "比肩":
            ge.append("比肩格（课干%s与命干同·上吉）" % g)
        elif ss == "正印":
            ge.append("印绶格（正印%s生%s命·吉）" % (g, m_gan))
        elif ss == "偏印(枭)":
            xiao_cnt += 1
        elif ss == "七煞":
            sha_cnt += 1
        elif ss == "劫财":
            jie_cnt += 1
    if xiao_cnt:
        ji.append("枭印×%d（宜正印忌枭印；多则凶，柱中有财制之尤妙）" % xiao_cnt)
    if sha_cnt == 1:
        ji.append("七煞一位（尚可：须年月利+食神制之）")
    elif sha_cnt >= 2:
        ji.append("七煞×%d（二点必凶）" % sha_cnt)
    if jie_cnt:
        ji.append("劫财×%d（忌）" % jie_cnt)
    # 天克地冲：课干克命干 且 课支冲命支
    if m_zhi:
        gan_ke = any(_shishen(m_gan, g) in ("七煞",) for g in gans) or any(
            KE_WO.get(GAN_WX.get(m_gan)) == GAN_WX.get(g) for g in gans)
        zhi_chong = any(_CHONG_MAP.get(m_zhi) == z for z in zhis)
        if gan_ke and zhi_chong:
            ji.append("天克地冲（课干克命干+课支冲年命支·最凶）")
        # 纳音克命：日柱纳音克年命纳音
        try:
            mn, rn = _nayin(ming_gz), _nayin(ri_gz)
            if mn and rn and KE_WO.get(mn) == rn:
                ji.append("纳音克命（日柱%s纳音%s 克 年命%s纳音%s）" % (ri_gz, rn, ming_gz, mn))
        except Exception:
            pass
    return ge, ji

# 二十四山正五行分组（通行定论，与 gen_basics.ZW24 / data/basics.json 同源）
ZW24 = {"水": "亥壬子癸", "木": "甲乙寅卯巽", "火": "丙丁巳午",
        "金": "庚辛申酉乾", "土": "辰戌丑未艮坤"}
SHAN_ZHENG_WUXING = {s: wx for wx, ss in ZW24.items() for s in ss}

# 干支正五行
GAN_WX = {"甲": "木", "乙": "木", "丙": "火", "丁": "火", "戊": "土", "己": "土",
          "庚": "金", "辛": "金", "壬": "水", "癸": "水"}
ZHI_WX = {"子": "水", "丑": "土", "寅": "木", "卯": "木", "辰": "土", "巳": "火",
          "午": "火", "未": "土", "申": "金", "酉": "金", "戌": "土", "亥": "水"}

# 五行生克
SHENG = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}      # 我生
SHENG_WO = {"木": "水", "火": "木", "土": "火", "金": "土", "水": "金"}    # 生我（印）
KE_WO = {"木": "金", "火": "水", "土": "木", "金": "火", "水": "土"}        # 克我（官杀）
WO_KE = {"木": "土", "火": "金", "土": "水", "金": "木", "水": "火"}        # 我克（财）

# 地支三合 / 三会 / 六合
SANHE = [("申", "子", "辰"), ("亥", "卯", "未"), ("寅", "午", "戌"), ("巳", "酉", "丑")]
SANHUI = [("寅", "卯", "辰"), ("巳", "午", "未"), ("申", "酉", "戌"), ("亥", "子", "丑")]
LIUHE = [("子", "丑"), ("寅", "亥"), ("卯", "戌"), ("辰", "酉"), ("巳", "申"), ("午", "未")]
# 三煞方：坐山三合局对冲三方。寅午戌→北(亥子丑)；申子辰→南(巳午未)；亥卯未→西(申酉戌)；巳酉丑→东(寅卯辰)
SANSHA = {
    frozenset(("寅", "午", "戌")): ["亥", "子", "丑"],
    frozenset(("申", "子", "辰")): ["巳", "午", "未"],
    frozenset(("亥", "卯", "未")): ["申", "酉", "戌"],
    frozenset(("巳", "酉", "丑")): ["寅", "卯", "辰"],
}
# 天乙贵人（年/日干起贵）
TIANYI = {"甲": ["丑", "未"], "戊": ["丑", "未"], "庚": ["丑", "未"],
          "乙": ["子", "申"], "己": ["子", "申"], "丙": ["亥", "酉"], "丁": ["亥", "酉"],
          "壬": ["卯", "巳"], "癸": ["卯", "巳"], "辛": ["午", "寅"]}
# 禄元
LU = {"甲": "寅", "乙": "卯", "丙": "巳", "丁": "午", "戊": "巳", "己": "午",
      "庚": "申", "辛": "酉", "壬": "亥", "癸": "子"}


def _relation(w1, w2):
    """两五行关系定性。"""
    if w1 == w2:
        return "比和"
    if SHENG_WO.get(w1) == w2:
        return "印绶(生我)"
    if SHENG.get(w1) == w2:
        return "伤食(我生)"
    if WO_KE.get(w1) == w2:
        return "财(我克)"
    if KE_WO.get(w1) == w2:
        return "官杀(克我)"
    return "？"


def _sanhui_of(zhis):
    for g in SANHUI:
        if all(z in zhis for z in g):
            return "".join(g)
    return None


def _sanhe_of(zhis):
    for g in SANHE:
        if all(z in zhis for z in g):
            return "".join(g)
    return None


def _liuhe_of(zhis):
    for a, b in LIUHE:
        if a in zhis and b in zhis:
            return a + b
    return None


def zhengwuxing_analysis(date, shan=None, bazi=None, shi=None):
    """正五行 · 补龙扶山相主三栏分析。

    参数：
      date : 公历 YYYY-MM-DD（用事日）
      shan : 坐山（二十四山之一）；不给则补龙/扶山栏标注「无坐山」
      bazi : 事主四柱 {年柱,月柱,日柱,时柱}；婚娶=新娘(女命=太极点)。年柱末位为年命支、首字为年干
      shi  : 用事时辰 "HH:MM"（如 "12:00"=午时）。给定时柱随之而定，四柱完整；
             不给则日课四柱缺时柱、标注「未定时辰」（时柱不参与生克，不装懂）。
    返回：
      { 坐山, 坐山正五行, 日课四柱, 补龙{...}, 扶山{...}, 相主{...} }
    """
    dj = dingju(date, shi or "00:00")
    p = dj["四柱"]
    ygz, mgz, rgz, tgz = p["年柱"], p["月柱"], p["日柱"], p["时柱"]
    shi_gz = {"干": tgz[0], "支": tgz[1], "名": SHICHEN_NAME.get(tgz[1], tgz[1])} if shi else None
    # 已定时辰：四柱齐全参与生克；未定时辰：时柱不装懂，退出计算列，如实标注
    if shi:
        cols = [ygz, mgz, rgz, tgz]
    else:
        cols = [ygz, mgz, rgz]
    zhis = [c[1] for c in cols]
    gans = [c[0] for c in cols]

    # 坐山正五行
    shan_wx = SHAN_ZHENG_WUXING.get(shan) if shan else None
    long_is_shan = bool(shan)  # 城市楼宅以坐山代来龙

    # -------- 补龙 --------
    bu_long = {"龙（坐山代）": shan or "无坐山", "龙五行": shan_wx or "—", "成局": [], "生助": []}
    if shan_wx:
        # 三合/三会/六合成局（日课地支）
        sh = _sanhe_of(zhis)
        if sh:
            bu_long["成局"].append("三合局 " + sh + "（" + ZHI_WX.get(sh[0], "?") + "局旺）")
        shh = _sanhui_of(zhis)
        if shh:
            bu_long["成局"].append("三会局 " + shh)
        lh = _liuhe_of(zhis)
        if lh:
            bu_long["成局"].append("六合 " + lh)
        # 地支比肩/印绶（生扶坐山）
        for z in zhis:
            zw = ZHI_WX.get(z)
            rel = _relation(shan_wx, zw) if zw else "？"
            if rel in ("比和", "印绶(生我)"):
                bu_long["生助"].append("%s支(%s)·%s坐山" % (z, zw, rel))
        if not bu_long["成局"] and not bu_long["生助"]:
            bu_long["成局"].append("日课地支无与坐山成局/生扶之象（补龙力弱）")

    # -------- 扶山 --------
    fu_shan = {"坐山": shan or "无坐山", "坐山五行": shan_wx or "—",
               "坐山与日课生克": [], "犯煞": []}
    if shan_wx:
        # 坐山五行 vs 四柱干支五行
        for c in cols:
            gw = GAN_WX.get(c[0]); zw = ZHI_WX.get(c[1])
            for tag, w in (("天干", gw), ("地支", zw)):
                if not w:
                    continue
                rel = _relation(shan_wx, w)
                if rel == "印绶(生我)":
                    fu_shan["坐山与日课生克"].append("%s%s(%s)生扶坐山·扶起" % (c, tag, w))
                elif rel == "比和":
                    fu_shan["坐山与日课生克"].append("%s%s(%s)比和坐山·扶" % (c, tag, w))
                elif rel == "官杀(克我)":
                    fu_shan["坐山与日课生克"].append("%s%s(%s)克坐山·克倒(凶)" % (c, tag, w))
                elif rel == "财(我克)":
                    fu_shan["坐山与日课生克"].append("%s%s(%s)坐山所克·泄" % (c, tag, w))
                else:
                    fu_shan["坐山与日课生克"].append("%s%s(%s)%s坐山" % (c, tag, w, rel))
        # 三煞：坐山三合局对冲方，日课地支犯之
        shan_he = None
        for g in SANHE:
            if shan in g:
                shan_he = frozenset(g)
        if shan_he and shan_he in SANSHA:
            for z in SANSHA[shan_he]:
                if z in zhis:
                    fu_shan["犯煞"].append("犯三煞·%s（坐山三合对冲方）" % z)
        # 岁破：太岁年支冲坐山
        year_zhi = ygz[1]
        tai_zhi = year_zhi
        # 六冲表
        CHONG = {"子": "午", "午": "子", "丑": "未", "未": "丑", "寅": "申", "申": "寅",
                 "卯": "酉", "酉": "卯", "辰": "戌", "戌": "辰", "巳": "亥", "亥": "巳"}
        if shan and CHONG.get(tai_zhi) == shan:
            fu_shan["犯煞"].append("岁破·太岁%s冲坐山%s（大忌）" % (tai_zhi, shan))
        if not fu_shan["犯煞"]:
            fu_shan["犯煞"].append("无三煞/岁破犯山（扶山基础无破）")

    # -------- 相主 --------
    ming = None
    if isinstance(bazi, dict):
        ming = bazi.get("年柱")
    m_gan = ming[0] if ming else None
    m_zhi = ming[1] if ming else None
    xiang_zhu = {"年命": ming or "未给", "合局": [], "贵人禄": [], "冲克": [], "格局": [], "格局凶忌": []}
    if ming:
        # 成格层（《协纪》卷33：合官/合财/比肩/印绶 + 七煞/枭印/劫财/天克地冲/纳音克命）
        ge, ji = _geju(m_gan, m_zhi, gans, zhis, ming, rgz)
        xiang_zhu["格局"] = ge
        xiang_zhu["格局凶忌"] = ji
        # 年支三合/六合日课地支
        if m_zhi:
            h = _sanhe_of([m_zhi] + zhis)
            if h and m_zhi in h:
                xiang_zhu["合局"].append("年命支%s入三合%s" % (m_zhi, h))
            for a, b in LIUHE:
                if m_zhi == a and b in zhis:
                    xiang_zhu["合局"].append("年命支%s六合日课%s" % (m_zhi, b))
                elif m_zhi == b and a in zhis:
                    xiang_zhu["合局"].append("年命支%s六合日课%s" % (m_zhi, a))
        # 年干贵人/禄落日课
        if m_gan:
            for z in TIANYI.get(m_gan, []):
                if z in zhis:
                    xiang_zhu["贵人禄"].append("年干%s贵人%s临日课" % (m_gan, z))
            if LU.get(m_gan) in zhis:
                xiang_zhu["贵人禄"].append("年干%s禄元%s临日课" % (m_gan, LU[m_gan]))
        # 冲年命
        # 2026-11-04 修 BUG（重复条目）：此前遍历地支列表 zhis，同一支在四柱中
        #   出现两次（如日课 丙午·己亥·戊子·戊午 有两个「午」）即把同一条
        #   「日课午冲年命子（凶）」报两遍 —— 贴面出现重复结论。
        #   现按位报告（年·月·日·时），既不重复，又合《协纪》卷33 5940
        #   「太岁冲命最凶，月次之，日又次之，时为轻」的按位轻重口径。
        if m_zhi:
            CHONG = {"子": "午", "午": "子", "丑": "未", "未": "丑", "寅": "申", "申": "寅",
                     "卯": "酉", "酉": "卯", "辰": "戌", "戌": "辰", "巳": "亥", "亥": "巳"}
            _W = {"年": "最凶", "月": "次之", "日": "又次之", "时": "为轻"}
            for _lb, _g in (("年", ygz), ("月", mgz), ("日", rgz), ("时", tgz)):
                if not _g:
                    continue
                _z = _g[1]
                if CHONG.get(m_zhi) == _z:
                    xiang_zhu["冲克"].append("日课%s柱%s冲年命%s（凶·%s冲命）" % (_lb, _z, m_zhi, _W[_lb]))
        if not xiang_zhu["合局"] and not xiang_zhu["贵人禄"]:
            xiang_zhu["合局"].append("日课与年命无明显生合/贵人（相主力弱）")

    return {
        "坐山": shan or "无坐山",
        "坐山正五行": shan_wx or "—",
        "龙山同气近似": long_is_shan,
        "日课四柱": {
            "年柱": ygz, "月柱": mgz, "日柱": rgz,
            "时柱": (tgz[0] + tgz[1]) if shi else "未定时辰",
            "时辰名": shi_gz["名"] if shi_gz else None,
            "四柱完整": bool(shi),
            "参与计算": "年·月·日·时四柱" if shi else "年·月·日三柱（未定时辰，时柱不参与，不装懂）",
        },
        "补龙": bu_long,
        "扶山": fu_shan,
        "相主": xiang_zhu,
        "说明": "正五行（补龙扶山相主）结构化对照，不打分不排序，最终以择日师核定为准；"
                "城市楼宅无清晰来龙时以坐山代来龙（龙山同气近似）。",
    }


if __name__ == "__main__":
    demo = zhengwuxing_analysis("2026-11-08", shan="艮",
                                bazi={"年柱": "甲子", "月柱": "丙寅", "日柱": "丙午", "时柱": "甲午"})
    import json
    print(json.dumps(demo, ensure_ascii=False, indent=2))
