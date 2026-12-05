# -*- coding: utf-8 -*-
"""M1 八字引擎（共享底座）。

输入：公历生日时刻（东八区）+ 性别
四柱：复用 dingju 定局引擎的节气精度（年柱以立春为界、月柱以节为界、时柱五鼠遁）
新增：日主、五行统计、十神、日主旺衰（扶抑法）、喜用神/忌神（五行+方位）

⚠️ 诚实边界：喜用神为「扶抑法」启发式基线，非绝对真理。流派众多（扶抑/病药/调候/专旺/从格），
本模块只实现最基础的扶抑法；断言验证的是「计算确定性与内部自洽」，不验证流派结论对错。
"""
from dingju import dingju

GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"

# 天干五行
GAN_WX = {"甲": "木", "乙": "木", "丙": "火", "丁": "火", "戊": "土", "己": "土",
           "庚": "金", "辛": "金", "壬": "水", "癸": "水"}
# 地支本气五行
ZHI_WX = {"子": "水", "丑": "土", "寅": "木", "卯": "木", "辰": "土", "巳": "火",
           "午": "火", "未": "土", "申": "金", "酉": "金", "戌": "土", "亥": "水"}
# 地支藏干（本气, 中气, 余气）
ZHI_CANG = {
    "子": ["癸"], "丑": ["己", "癸", "辛"], "寅": ["甲", "丙", "戊"], "卯": ["乙"],
    "辰": ["戊", "乙", "癸"], "巳": ["丙", "戊", "庚"], "午": ["丁", "己"],
    "未": ["己", "丁", "乙"], "申": ["庚", "壬", "戊"], "酉": ["辛"],
    "戌": ["戊", "辛", "丁"], "亥": ["壬", "甲"],
}
CANG_WX = {g: GAN_WX[g] for g in GAN}  # 藏干皆天干，复用其五行
WX_LIST = ["木", "火", "土", "金", "水"]
WX_DIR = {"木": "东方", "火": "南方", "土": "中央", "金": "西方", "水": "北方"}
_SHENG = {("木", "火"), ("火", "土"), ("土", "金"), ("金", "水"), ("水", "木")}
_KE = {("木", "土"), ("火", "金"), ("土", "水"), ("金", "木"), ("水", "火")}


def _yin(g):
    """阳干判定：甲丙戊庚壬（索引偶）为阳。"""
    return GAN.index(g) % 2 == 0


def _sheng(a, b):
    return (a, b) in _SHENG


def _ke(a, b):
    return (a, b) in _KE


def shishen(ri_gan, other):
    """十神：以 ri_gan 为「我」，对 other（天干）取十神名。"""
    rw, ow = GAN_WX[ri_gan], GAN_WX[other]
    same_yin = _yin(ri_gan) == _yin(other)
    if rw == ow:
        return "比肩" if same_yin else "劫财"
    if _sheng(rw, ow):
        return "食神" if same_yin else "伤官"
    if _ke(rw, ow):
        return "偏财" if same_yin else "正财"
    if _sheng(ow, rw):
        return "偏印" if same_yin else "正印"
    if _ke(ow, rw):
        return "七杀" if same_yin else "正官"
    return "未知"


def analyze_bazi(pillars, sex=None):
    """核心分析：输入四柱 dict（年/月/日/时柱各 2 字），输出日主旺衰与喜用。"""
    yg, yz = pillars["年柱"][0], pillars["年柱"][1]
    mg, mz = pillars["月柱"][0], pillars["月柱"][1]
    dg, dz = pillars["日柱"][0], pillars["日柱"][1]
    hg, hz = pillars["时柱"][0], pillars["时柱"][1]
    ri_gan = dg
    ri_wx = GAN_WX[ri_gan]

    # 十神（四天干对日干；日干自身为日主）
    tiangan = [yg, mg, dg, hg]
    shi = [shishen(ri_gan, g) for g in tiangan]

    # 五行统计：天干 1.0；地支本气 1.0 / 中气 0.5 / 余气 0.3
    count = {w: 0.0 for w in WX_LIST}
    for g in tiangan:
        count[GAN_WX[g]] += 1.0
    for z in (yz, mz, dz, hz):
        count[ZHI_WX[z]] += 1.0          # 地支本气
    zhi_wts = [1.0, 0.5, 0.3]
    for z in (yz, mz, dz, hz):
        for i, c in enumerate(ZHI_CANG[z]):
            count[CANG_WX[c]] += zhi_wts[i]

    # 旺衰评分（扶抑法）：月令权重翻倍
    def contrib(wx, wt, yueling=False):
        w = wt * (2.0 if yueling else 1.0)
        if wx == ri_wx:
            return w * 1.0        # 同我
        if _sheng(wx, ri_wx):
            return w * 0.8        # 生我（印）
        if _sheng(ri_wx, wx):
            return -w * 0.6       # 我生（食伤）
        if _ke(wx, ri_wx):
            return -w * 0.8       # 克我（官杀）
        if _ke(ri_wx, wx):
            return -w * 0.5       # 我克（财）
        return 0.0

    score = 0.0
    for g in tiangan:
        score += contrib(GAN_WX[g], 1.0)
    for i, z in enumerate((yz, mz, dz, hz)):
        yueling = (i == 1)
        for j, c in enumerate(ZHI_CANG[z]):
            score += contrib(CANG_WX[c], zhi_wts[j], yueling)

    if score > 1.0:
        strength = "身强"
    elif score < -1.0:
        strength = "身弱"
    else:
        strength = "中和"

    # 喜用神（扶抑法）
    xi, ji = [], []
    if strength == "身强":
        for w in WX_LIST:
            if _ke(w, ri_wx) or _ke(ri_wx, w) or _sheng(ri_wx, w):
                xi.append(w)          # 克泄耗我 → 喜
            else:
                ji.append(w)         # 生我/同我 → 忌
    elif strength == "身弱":
        for w in WX_LIST:
            if _sheng(w, ri_wx) or w == ri_wx:
                xi.append(w)          # 生我/同我 → 喜
            else:
                ji.append(w)         # 克泄耗我 → 忌
    else:
        xi, ji = list(WX_LIST), []

    return {
        "日主": ri_gan,
        "日主五行": ri_wx,
        "四柱": pillars,
        "十神": {"年干": shi[0], "月干": shi[1], "日干": "日主", "时干": shi[3]},
        "五行统计": {w: round(count[w], 2) for w in WX_LIST},
        "旺衰评分": round(score, 2),
        "身强身弱": strength,
        "喜用神": xi,
        "喜用方位": [WX_DIR[w] for w in xi],
        "忌神": ji,
        "性别": sex,
        "备注": "扶抑法启发式基线；流派众多，仅供参考研究",
    }


# 六冲（地支相冲，最公认的体层硬煞）
_LIUCHONG = {("子", "午"), ("丑", "未"), ("寅", "申"), ("卯", "酉"), ("辰", "戌"), ("巳", "亥")}

# 天干相克（用于「天克地冲」判据，底本 5939）：
# 甲乙木克戊己土；丙丁火克庚辛金；戊己土克壬癸水；庚辛金克甲乙木；壬癸水克丙丁火
_TIAN_KE = {
    ("甲", "戊"), ("甲", "己"), ("乙", "戊"), ("乙", "己"),
    ("丙", "庚"), ("丙", "辛"), ("丁", "庚"), ("丁", "辛"),
    ("戊", "壬"), ("戊", "癸"), ("己", "壬"), ("己", "癸"),
    ("庚", "甲"), ("庚", "乙"), ("辛", "甲"), ("辛", "乙"),
    ("壬", "丙"), ("壬", "丁"), ("癸", "丙"), ("癸", "丁"),
}


def _chong(a, b):
    return (a, b) in _LIUCHONG or (b, a) in _LIUCHONG


def ti_vetoes(ti_pillars, rike_pillars, scene="婚娶", family_pillars=None):
    """体层铁定律自动判定：返回硬否决项列表（空 = 不否决）。

    体（婚娶=新娘 / 开张=业主 / 兴工=宅主 八字）+ 家人多四柱：
      硬否决一：日课日支 与 各人年支 或 日支 相冲（六冲：冲本命 / 冲本体·夫妻宫）。
      硬否决二：日课四柱 天干尅命干 且 地支冲命支（天克地冲）—— 底本 5939
                「若又天干尅命干者名天尅地冲最凶」，此为真凶叠凶，升格铁律。
      底本 5940「太岁冲命最凶，月次之，日又次之，时为轻」之太岁冲命、
      5942 之羊刃、6337 之纳音相克：属**吉凶轻重之别**，不作铁律否决
      （依《口径裁定记录》2026-11-01-L1「铁律否决应只保留不可能用之日」），
      由相主层 xiangzhu.shangxia_duizhao 出断语与命中项承接，不静默丢弃。
      仅实现底本明载者；喜用克泄、坐山岁破/三煞等缺规则数据，暂不作自动否决项（不臆造）。
    """
    vetoes = []
    if not ti_pillars or not rike_pillars:
        return vetoes
    who = {"婚娶": "新娘", "开张": "业主", "兴工": "宅主"}.get(scene, "体")
    rk_ri_zhi = rike_pillars["日柱"][1]
    rk_ri_gan = rike_pillars["日柱"][0]
    # 日课年柱（太岁位）、月柱 —— 底本 5940 轻重次第（相主层承接，不作否决）
    _rk_year_zhi = (rike_pillars.get("年柱") or ["", ""])[1]
    people = [(ti_pillars, who)] + [
        (fp, "家人%d" % (i + 1)) for i, fp in enumerate(family_pillars or [])
    ]
    for p, label in people:
        if not p:
            continue
        yz = p["年柱"][1]
        rz = p["日柱"][1]
        yg = p["年柱"][0]
        if _chong(rk_ri_zhi, yz):
            vetoes.append(f"日课日支{rk_ri_zhi}冲{label}年支{yz}（六冲·冲本命）")
        if rz != yz and _chong(rk_ri_zhi, rz):
            vetoes.append(f"日课日支{rk_ri_zhi}冲{label}日支{rz}（六冲·冲本体/夫妻宫）")
        # 2026-11-04 机主令「事主四柱与日课四柱上下行对齐论吉凶」：
        # 天克地冲（底本 5939「名天尅地冲最凶」）→ 真凶叠凶，升格铁律否决。
        if (rk_ri_gan and yg and (rk_ri_gan, yg) in _TIAN_KE
                and _chong(rk_ri_zhi, yz)):
            vetoes.append(f"日课日柱{rk_ri_gan}{rk_ri_zhi}天干尅{label}命干{yg}、"
                          f"日支{rk_ri_zhi}冲命支{yz}（天克地冲·最凶）")
    return vetoes


def solar_to_bazi(date_str, time_str, sex=None):
    """公历 → 八字分析（四柱复用 dingju 节气精度）。"""
    res = dingju(date_str, time_str)
    out = analyze_bazi(res["四柱"], sex)
    out["节气"] = res.get("节气")
    out["月建"] = res.get("月建")
    return out


if __name__ == "__main__":
    p = {"年柱": "甲子", "月柱": "丙寅", "日柱": "丙午", "时柱": "甲午"}
    import json
    print(json.dumps(analyze_bazi(p), ensure_ascii=False, indent=2))
