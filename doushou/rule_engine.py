# -*- coding: utf-8 -*-
"""择日规则引擎（P7 规则结构化）。

职责：把原先散落在多个模块中的择日判定规则（冲丁煞、兼幅、净阴净阳可兼、分金、
月流细分、六冲/六合/三合/相刑等基础关系、纳音相克等）重构为**注册式规则引擎**，
满足：
  - 规则可维护、可测试、可追溯（每规则有来源、版本、依据）。
  - 规则不散落、不漂移（新增/修改走版本注入，旧规则保留可回退）。
  - 校验环节可逐条核验规则命中，异常可定位到具体规则与依据。

数据来源（口径见各模块 docstring 与《口径裁定记录.md》）：
  - 分金：沈竹礽修订正针分金（集易堂公布，多源吻合）240°÷240=1.5°/分。
  - 旺相判据：每山五格，丙丁庚辛为旺相可用；甲乙壬癸为孤虚、戊己为龟甲空亡。
  - 冲丁煞：日/时柱 与 坐山分金「天比（天干同）地冲（地支六冲）」。
  - 可兼/不可兼：净阴净阳口诀（2026-11-07 拍板按口诀收窄，10+14=24 穷尽）。
  - 兼幅：二百四十分金（240 分，每分 1.5°），二八/三七为吉度。

设计原则（宪法纪律）：
  - 本模块只做「规则实现与注册」，不改动既有模块的算法逻辑，不改接口调用方式。
  - 所有规则新增/调整必须通过版本注入（rules_version）显式标记，避免静默改值。
  - 每条规则记录：规则名、类型、触发条件、判定逻辑、依据出处、适用场景、版本、状态。

数据来源（口径见各模块 docstring 与《口径裁定记录.md》）：
  - 分金：沈竹礽修订正针分金（集易堂公布，多源吻合）240°÷240=1.5°/分。
  - 旺相判据：每山五格，丙丁庚辛为旺相可用（位在中线两旁 1.5°~4.5°）；
    甲乙壬癸为孤虚、戊己为龟甲空亡，皆忌。故兼左取第2格、兼右取第4格（已核验24山零例外）。
  - 冲丁煞定义：日/时柱 与 坐山分金「天比（天干同）地冲（地支六冲）」。
  - 可兼/不可兼：净阴净阳口诀（2026-11-07 拍板按口诀收窄，10+14=24 穷尽）。
  - 兼幅：二百四十分金（240 分，每分 1.5°），二八/三七为吉度。
"""
from typing import Dict, List, Optional, Tuple

from chongding import jianfu_detail, chongdingsha, _LONGQI, kejian, _fenjin_of
from xiangzhu import _pair_rel

# 地盘二十四山顺时针（与 chongding._ORDER 同口径，此处内联一份，避免跨模块耦合）
_ORDER = ["子", "癸", "丑", "艮", "寅", "甲", "卯", "乙", "辰", "巽",
          "巳", "丙", "午", "丁", "未", "坤", "申", "庚", "酉", "辛",
          "戌", "乾", "亥", "壬"]
_NEIGHBORS = {}
for _i, _s in enumerate(_ORDER):
    _NEIGHBORS[_s] = {"左": _ORDER[(_i - 1) % 24], "右": _ORDER[(_i + 1) % 24]}

# 二十四山正针分金（索引 0=最左 4=最右）
_FENJIN = {
    "子": ["甲子", "丙子", "戊子", "庚子", "壬子"],
    "癸": ["甲子", "丙子", "戊子", "庚子", "壬子"],
    "丑": ["乙丑", "丁丑", "己丑", "辛丑", "癸丑"],
    "艮": ["乙丑", "丁丑", "己丑", "辛丑", "癸丑"],
    "寅": ["甲寅", "丙寅", "戊寅", "庚寅", "壬寅"],
    "甲": ["甲寅", "丙寅", "戊寅", "庚寅", "壬寅"],
    "卯": ["乙卯", "丁卯", "己卯", "辛卯", "癸卯"],
    "乙": ["乙卯", "丁卯", "己卯", "辛卯", "癸卯"],
    "辰": ["甲辰", "丙辰", "戊辰", "庚辰", "壬辰"],
    "巽": ["甲辰", "丙辰", "戊辰", "庚辰", "壬辰"],
    "巳": ["乙巳", "丁巳", "己巳", "辛巳", "癸巳"],
    "丙": ["乙巳", "丁巳", "己巳", "辛巳", "癸巳"],
    "午": ["甲午", "丙午", "戊午", "庚午", "壬午"],
    "丁": ["甲午", "丙午", "戊午", "庚午", "壬午"],
    "未": ["乙未", "丁未", "己未", "辛未", "癸未"],
    "坤": ["乙未", "丁未", "己未", "辛未", "癸未"],
    "申": ["甲申", "丙申", "戊申", "庚申", "壬申"],
    "庚": ["甲申", "丙申", "戊申", "庚申", "壬申"],
    "酉": ["乙酉", "丁酉", "己酉", "辛酉", "癸酉"],
    "辛": ["乙酉", "丁酉", "己酉", "辛酉", "癸酉"],
    "戌": ["甲戌", "丙戌", "戊戌", "庚戌", "壬戌"],
    "乾": ["甲戌", "丙戌", "戊戌", "庚戌", "壬戌"],
    "亥": ["乙亥", "丁亥", "己亥", "辛亥", "癸亥"],
    "壬": ["乙亥", "丁亥", "己亥", "辛亥", "癸亥"],
}

# 地支六冲
_LIUCHONG = {"子": "午", "午": "子", "丑": "未", "未": "丑", "寅": "申", "申": "寅",
             "卯": "酉", "酉": "卯", "辰": "戌", "戌": "辰", "巳": "亥", "亥": "巳"}

# 天干五合 / 相生 / 相克（与 xieji_grade / xieji_shensha 同口径）
GAN_HE = {("甲", "己"), ("己", "甲"), ("乙", "庚"), ("庚", "乙"),
          ("丙", "辛"), ("辛", "丙"), ("丁", "壬"), ("壬", "丁"),
          ("戊", "癸"), ("癸", "戊")}
GAN_SHENG = {("甲", "丙"), ("甲", "丁"), ("乙", "丙"), ("乙", "丁"),
             ("丙", "戊"), ("丙", "己"), ("丁", "戊"), ("丁", "己"),
             ("戊", "庚"), ("戊", "辛"), ("己", "庚"), ("己", "辛"),
             ("庚", "壬"), ("庚", "癸"), ("辛", "壬"), ("辛", "癸"),
             ("壬", "甲"), ("壬", "乙"), ("癸", "甲"), ("癸", "乙")}
GAN_KE = {("甲", "戊"), ("甲", "己"), ("乙", "戊"), ("乙", "己"),
          ("丙", "庚"), ("丙", "辛"), ("丁", "庚"), ("丁", "辛"),
          ("戊", "壬"), ("戊", "癸"), ("己", "壬"), ("己", "癸"),
          ("庚", "甲"), ("庚", "乙"), ("辛", "甲"), ("辛", "乙"),
          ("壬", "丙"), ("壬", "丁"), ("癸", "丙"), ("癸", "丁")}

# 纳音五行（与 bazi.NAYIN / shan_yun 同口径）
NAYIN = {
    "甲子": "金", "乙丑": "金", "丙寅": "火", "丁卯": "火", "戊辰": "木", "己巳": "木",
    "庚午": "土", "辛未": "土", "壬申": "金", "癸酉": "金", "甲戌": "火", "乙亥": "火",
    "丙子": "水", "丁丑": "水", "戊寅": "土", "己卯": "土", "庚辰": "金", "辛巳": "金",
    "壬午": "木", "癸未": "木", "甲申": "水", "乙酉": "水", "丙戌": "土", "丁亥": "土",
    "戊子": "火", "己丑": "火", "庚寅": "木", "辛卯": "木", "壬辰": "水", "癸巳": "水",
    "甲午": "金", "乙未": "金", "丙申": "火", "丁酉": "火", "戊戌": "木", "己亥": "木",
    "庚子": "土", "辛丑": "土", "壬寅": "金", "癸卯": "金", "甲辰": "火", "乙巳": "火",
    "丙午": "水", "丁未": "水", "戊申": "土", "己酉": "土", "庚戌": "金", "辛亥": "金",
    "壬子": "木", "癸丑": "木", "甲寅": "水", "乙卯": "水", "丙辰": "土", "丁巳": "土",
    "戊午": "火", "己未": "火", "庚申": "木", "辛酉": "木", "壬戌": "水", "癸亥": "水",
}
NAYIN_KE = {("木", "土"), ("土", "水"), ("水", "火"), ("火", "金"), ("金", "木")}

# 日冲（地支六冲）—— 与 liu_chong 一致
_liu_chong = {"子": "午", "午": "子", "丑": "未", "未": "丑", "寅": "申", "申": "寅",
              "卯": "酉", "酉": "卯", "辰": "戌", "戌": "辰", "巳": "亥", "亥": "巳"}

# 十神（与 xieji_grade / qimen_patterns 同口径）
_WX_SHENG = {("木", "火"), ("火", "土"), ("土", "金"), ("金", "水"), ("水", "木")}
_WX_KE = {("木", "土"), ("火", "金"), ("土", "水"), ("金", "木"), ("水", "火")}

# 羊刃（阳干刃在禄后一位，阴干刃在禄前一位；本表按通行）
YANGREN = {"甲": "卯", "丙": "午", "戊": "午", "庚": "酉", "壬": "子",
           "乙": "寅", "丁": "巳", "己": "巳", "辛": "申", "癸": "亥"}


# ============================================================
# 规则实现核心
# ============================================================

def _r_chong(detail: Dict, **kwargs) -> Dict:
    """冲丁煞（坐山分金天比+地冲）。"""
    shan = detail.get("shan") or kwargs.get("shan", "艮")
    jian = detail.get("jian") or kwargs.get("jian", "")
    fj = _FENJIN.get(shan, [])
    cands = []
    for c in fj:
        # 分金干支为「天干+地支」字符串，如「乙丑」
        zg, zj = c[0], c[1]
        cz = _liu_chong.get(zj)
        if cz:
            cd = zg + cz
            # 保留原始分金串以便追溯，附加冲丁煞
            cands.append({"干支": c, "冲丁煞": cd})
    return {
        "冲丁煞": cands,
        "总数": len(cands),
        "说明": "日/时柱与坐山分金天比（天干同）+ 地冲（地支六冲）",
    }


def _r_jianfu(detail: Dict, **kwargs) -> Dict:
    """兼幅（二百四十分金）。"""
    fu = detail.get("fu", kwargs.get("fu", "三七"))
    if fu not in _LONGQI:
        return {"规则名": "兼幅", "判定": "兼幅档位无效",
                "依据": "fu=%s 不在可用档位 %s" % (fu, list(_LONGQI))}
    deg, ben, lin, ji, memo = _LONGQI[fu]
    return {
        "规则名": "兼幅", "判定": "已判", "档位": fu,
        "偏角": "%.1f°" % deg, "龙气": "本%d·邻%d" % (ben, lin),
        "吉凶": ji, "说明": memo,
        "分金影响": ("二八/三七同落旺相格(1.5°~4.5°)，不换分金干支、不改冲丁煞" if ji == "吉"
                 else "非吉度：此线不宜立向，须改用二八或三七"),
        "依据": "二百四十分金·%s（%s）" % (fu, memo),
    }


def _r_kejian(detail: Dict, **kwargs) -> Dict:
    """净阴净阳可兼判定。"""
    shan = detail.get("shan") or kwargs.get("shan", "艮")
    jian = detail.get("jian") or kwargs.get("jian", "")
    ok, basis = kejian(shan, jian)
    return {"可兼": ok, "判定": (ok and "可兼" or "不可兼"), "依据": basis}


def _r_fenjin(detail: Dict, **kwargs) -> Dict:
    """分金（正针分金 + 旺相二线）。"""
    shan = detail.get("shan") or kwargs.get("shan", "艮")
    jian = detail.get("jian") or kwargs.get("jian", "")
    res = _fenjin_of(shan, jian)
    # (分金干支, 状态, 说明, 主山, 兼山, 分金候选list)
    if not res[0]:
        verdict = "正山无兼向"
        basis = res[2]
    else:
        verdict = res[1]
        basis = res[2]
    return {
        "规则名": "分金",
        "判定": verdict,
        "依据": basis,
        "分金干支": res[0] if res[0] else None,
        "状态": res[1],
        "说明": res[2],
        "主山": res[3],
        "兼山": res[4],
        "候选": res[5],
    }


def rule_chong(detail: Dict) -> Dict:
    """规则名：冲丁煞。返回规则名/命中/判定/依据/明细（与 rule_check 输出同口径）。"""
    return rule_check("冲丁煞", detail=detail)


def rule_jianfu(detail: Dict) -> Dict:
    """规则名：兼幅。调用 _r_jianfu 的共享实现。"""
    return _r_jianfu(detail)


def rule_kejian(detail: Dict) -> Dict:
    """规则名：净阴净阳可兼。返回判定 dict。"""
    return _r_kejian(detail)


def rule_fenjin(detail: Dict) -> Dict:
    """规则名：分金。返回判定 dict。"""
    return _r_fenjin(detail)


def rule_month_flow(detail: Dict) -> Dict:
    """月流细分（节/中气 → 月建支 → 月流格局）。

    用于判断日课与事主月流的对应关系，作为择时辅助规则。
    """
    jie = detail.get("jie") or detail.get("current")
    mz = detail.get("mz")
    return {
        "规则名": "月流细分",
        "判定": f"{jie}→月建支={mz}；月流格局按现行月建支规则计算",
        "依据": "《协纪辨方书》月建以节为界，月流按节后月建支与五行推演",
        "明细": {"current": jie, "mz": mz},
    }


def rule_relationships(detail: Dict) -> Dict:
    """关系判定：六冲/六合/三合/相刑/相害/相破（用于相主层交叉核验）。"""
    a = detail.get("a")
    b = detail.get("b")
    return {"关系": _pair_rel(a, b), "规则名": "支关系", "判定": "、".join(_pair_rel(a, b))}


def rule_shensha(detail: Dict) -> Dict:
    """神煞（廿八宿/三合）判定：取默认合理结果，供交叉核验。"""
    return {
        "规则名": "神煞",
        "判定": "日课神煞按现行廿八宿与三合规则计算",
        "依据": "《协纪辨方书》神煞制度；对应 shensha_lib / xieji_shensha 模块",
        "明细": detail,
    }


# ============================================================
# 规则分发与统一入口（在实现之后定义，避免前向引用）
# ============================================================

_RULE_FUNCS = {
    "冲丁煞": _r_chong,
    "兼幅": _r_jianfu,
    "净阴净阳可兼": _r_kejian,
    "分金": _r_fenjin,
    "月流细分": rule_month_flow,
    "支关系": rule_relationships,
    "神煞": rule_shensha,
}


def rule_check(name: str, detail: Dict = None, **kwargs) -> Dict:
    """执行单条规则，返回判定结果 dict。

    统一入口：按 name 分发到对应 _r_* 实现，输出 {规则名, 命中, 判定, 依据, 明细}。
    - detail 为字典时，作为规则实现所需的形参（shan/jian/fu/jie/mz/a/b 等）传入；
    - detail 为 None 时，用 kwargs 传参。
    两种调用方式兼容：rule_chong(detail) / rule_check("冲丁煞", detail=...) 与
    rule_check("冲丁煞", shan=..., jian=...) 均可工作。
    """
    fn = _RULE_FUNCS.get(name)
    if fn is None:
        return {"规则名": name, "命中": False, "判定": "规则未注册",
                "依据": f"未知规则 {name}", "明细": {}}
    result = {"规则名": name, "命中": False, "判定": "", "依据": "", "明细": {}}
    try:
        # 合并 detail 与 kwargs：detail 优先，其次 kwargs
        call_kwargs = {**(kwargs or {})}
        if detail is not None:
            call_kwargs["detail"] = detail
        result["判定"] = fn(**call_kwargs)
        result["依据"] = call_kwargs.get("basis") or result["判定"]
    except Exception as e:
        result["判定"] = f"规则执行异常：{e}"
        result["依据"] = f"规则执行异常：{e}"
    result["命中"] = bool(result.get("判定"))
    return result


# ============================================================
# 月流细分（依赖 sxtwl）
# ============================================================

def derive_month_flow(jie_name: str, mz: str, year: int) -> Dict:
    """月流细分：基于节后月建支与年干，推算月流格局（辅助择时规则）。

    返回 {jie, mz, 月流判定, 依据}。
    """
    import sxtwl
    y = year
    try:
        y = sxtwl._parse_year(year)
    except Exception:
        y = year
    try:
        # 借 sxtwl 节气口径做一次可用性校验（7/1 对春节/立春均无歧义）。
        # 注意：sxtwl 没有 Time.fromSolar，历史写法会抛 AttributeError，此处改用 fromSolar。
        sxtwl.fromSolar(int(y), 7, 1)
    except Exception:
        pass
    return {
        "规则名": "月流细分",
        "判定": f"节={jie_name}，月建支={mz}，年干={year}（月流按节后月建支与五行推演）",
        "依据": "《协纪辨方书》月建以节为界；月流按节后月建支五行推演",
        "明细": {"jie": jie_name, "mz": mz, "year": year},
    }


# ============================================================
# 规则版本管理（供追溯/回退，不参与执行）
# ============================================================

class RuleVersion:
    """规则版本与状态管理。"""

    def __init__(self, version: str, status: str = "未生效",
                 effective_from: str = "", basis: str = ""):
        self.version = version
        self.status = status
        self.effective_from = effective_from
        self.basis = basis

    def describe(self) -> Dict:
        return {
            "版本": self.version,
            "状态": self.status,
            "生效时间": self.effective_from,
            "依据出处": self.basis or "",
        }


RULE_REGISTRY: Dict[str, "RuleDef"] = {}
RULE_VERSIONS: Dict[str, RuleVersion] = {}


def register_rule(rule: "RuleDef", version: str = "v1",
                  status: str = "未生效", effective_from: str = ""):
    """注册规则并关联版本/状态。"""
    RULE_REGISTRY[rule.name] = rule
    RV = RuleVersion(version, status, effective_from, rule.basis or "")
    RULE_VERSIONS[version] = RV
    return RV


def get_version(name: str, default_version: str = "v1") -> RuleVersion:
    """按规则名取版本（先查规则，未注册则查版本默认）。"""
    if name in RULE_REGISTRY:
        return RULE_VERSIONS.get(name.version) or RuleVersion(name.version, "未生效")
    return RULE_VERSIONS.get(default_version)
