# -*- coding: utf-8 -*-
"""
廿八宿值日推算 + 商工业宜忌应用层
================================
用途：开张/开业/兴工 择吉的「值日吉凶」软约束维度。

值日推算（两类独立算法交叉验证）：
  A. 锚点法：2026-02-17（周二，壬戌日，丙午年正月初一）= 室宿（index 12）
     来源：今日头条《28星宿值日星宿的推算方法》实例，与农历正月初一 2026-02-17 一致。
  B. 三合口诀法：日支定组（寅午戌→角 / 巳酉丑→斗 / 申子辰→奎 / 亥卯未→井），
     七曜定字（木金土日月火水），逆推当周周四再顺数。来源：百度百科《星宿》七曜歌诀
     「四五六日一二三 → 角亢氐房心尾箕…」+ 易有料《二十八星宿怎么用来看日子》。
  两套算法对任意日期结果必须一致（test_ershiba.py 断言）。

宜忌来源（不抹平分歧，源冲突记入 note）：
  主源：jh5566《二十八宿》逐宿宜忌（最详）
  补充：guoyitang《二十八宿行事吉凶》「阳宅修造动土为吉（奎/昂/星）」
  七曜对应：百度百科《星宿》

注意：属民俗/术数文化，仅供研究参考，无科学依据。
"""

from datetime import date, timedelta

# 二十八宿标准序（东→北→西→南），下标 0..27 即「值日序」
MANSIONS = [
    "角", "亢", "氐", "房", "心", "尾", "箕",
    "斗", "牛", "女", "虚", "危", "室", "壁",
    "奎", "娄", "胃", "昴", "毕", "觜", "参",
    "井", "鬼", "柳", "星", "张", "翼", "轸",
]

# 七曜（每宿固定，按 28 序循环：木金土日月火水）
XIU_YAO = ["木", "金", "土", "日", "月", "火", "水"] * 4

# 七曜 → Python weekday（0=一 … 6=日）；木=四(3) 金=五(4) 土=六(5) 日=日(6) 月=一(0) 火=二(1) 水=三(2)
YAO_TO_PYWK = {"木": 3, "金": 4, "土": 5, "日": 6, "月": 0, "火": 1, "水": 2}
# 七曜顺序（用于三合法取位置）
YAO_ORDER = ["木", "金", "土", "日", "月", "火", "水"]
# 七曜 → 值日序 mod 7（角0木…心4月…）
MOD7_OF_YAO = {"木": 0, "金": 1, "土": 2, "日": 3, "月": 4, "火": 5, "水": 6}

# 锚点：2026-02-17 = 室宿（index 12）
ANCHOR_DATE = date(2026, 2, 17)
ANCHOR_IDX = 12

# 日干支锚点：2026-02-17 = 壬戌（60 甲子 0 起，壬戌=58）
GAN = ["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]
ZHI = ["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]
ANCHOR_GANZHI = 58  # 壬戌

# 三合分组：日支 → 起始木曜宿（周四值宿）index
SANHE = {
    frozenset(["寅", "午", "戌"]): 0,   # 角
    frozenset(["巳", "酉", "丑"]): 7,   # 斗
    frozenset(["申", "子", "辰"]): 14,  # 奎
    frozenset(["亥", "卯", "未"]): 21,  # 井
}

# 事件映射：开张类 / 兴工类
EVENT_MAP = {
    "开张": "kai", "开业": "kai", "开市": "kai", "立券": "kai", "交易": "kai", "纳财": "kai",
    "兴工": "xing", "动土": "xing", "修造": "xing", "上梁": "xing", "建造": "xing",
}

# 宜忌表（主源 jh5566，兴工阳宅补充 guoyitang；冲突记入 note）
# ji=整体吉凶, kai=开张类宜忌, xing=兴工类宜忌
YIJI = {
    "角宿": {"ji": "吉", "kai": "宜", "xing": "宜", "note": "开市源自kexishengwu(宜开业求财)；兴工源自guoyitang(宜修造动土)；jh5566仅言祭祀婚姻远行"},
    "亢宿": {"ji": "凶", "kai": "忌", "xing": "忌", "note": "jh5566百事忌；kexishengwu言利修造交易(冲突，从jh5566忌)"},
    "氐宿": {"ji": "凶", "kai": "忌", "xing": "忌", "note": "jh5566百事忌；kexishengwu言利开市(冲突，从jh5566忌)"},
    "房宿": {"ji": "吉", "kai": "宜", "xing": "宜", "note": "宜修造动土上梁移徒"},
    "心宿": {"ji": "凶", "kai": "忌", "xing": "忌", "note": "jh5566百事忌"},
    "尾宿": {"ji": "吉", "kai": "宜", "xing": "宜", "note": "宜破土造作开门放水"},
    "箕宿": {"ji": "吉", "kai": "宜", "xing": "宜", "note": "宜动土修建开门放水造屋"},
    "斗宿": {"ji": "吉", "kai": "宜", "xing": "宜", "note": "宜动土修建开门放水造屋"},
    "牛宿": {"ji": "凶", "kai": "忌", "xing": "忌", "note": "jh5566百事忌"},
    "女宿": {"ji": "凶", "kai": "忌", "xing": "忌", "note": "jh5566百事忌"},
    "虚宿": {"ji": "凶", "kai": "忌", "xing": "忌", "note": "忌开门放水"},
    "危宿": {"ji": "凶", "kai": "忌", "xing": "忌", "note": "忌起造开门放水"},
    "室宿": {"ji": "吉", "kai": "宜", "xing": "宜", "note": "宜建造修造动土"},
    "壁宿": {"ji": "吉", "kai": "宜", "xing": "宜", "note": "宜开门修造动土"},
    "奎宿": {"ji": "凶", "kai": "忌", "xing": "宜", "note": "jh5566余事皆忌；guoyitang阳宅修造动土为吉(冲突，兴工从guoyitang)"},
    "娄宿": {"ji": "吉", "kai": "宜", "xing": "宜", "note": "宜修造动土开门"},
    "胃宿": {"ji": "吉", "kai": "宜", "xing": "宜", "note": "宜修造动土"},
    "昴宿": {"ji": "凶", "kai": "忌", "xing": "宜", "note": "jh5566忌结婚万事忌、宜修造动土；guoyitang阳宅修造吉(兴工宜)"},
    "毕宿": {"ji": "吉", "kai": "宜", "xing": "宜", "note": "宜开门修造动土"},
    "觜宿": {"ji": "凶", "kai": "忌", "xing": "忌", "note": "大恶日百事皆忌"},
    "参宿": {"ji": "凶", "kai": "宜", "xing": "宜", "note": "jh5566标凶，宜修造动土开门；忌婚礼(兴工/开张宜)"},
    "井宿": {"ji": "吉", "kai": "宜", "xing": "宜", "note": "宜修造动土开门"},
    "鬼宿": {"ji": "凶", "kai": "忌", "xing": "忌", "note": "余事皆忌，仅宜下葬"},
    "柳宿": {"ji": "凶", "kai": "忌", "xing": "忌", "note": "忌开门建造"},
    "星宿": {"ji": "凶", "kai": "忌", "xing": "宜", "note": "jh5566忌丧仪；guoyitang阳宅修造动土为吉(兴工宜)"},
    "张宿": {"ji": "吉", "kai": "宜", "xing": "宜", "note": "宜开市开门修造动土"},
    "翼宿": {"ji": "凶", "kai": "忌", "xing": "忌", "note": "建造凶百事不宜"},
    "轸宿": {"ji": "吉", "kai": "宜", "xing": "宜", "note": "宜建造"},
}

WEEKDAY_CN = ["一", "二", "三", "四", "五", "六", "日"]


def _ganzhi_of(d: date) -> int:
    """返回 60 甲子序号（0=甲子）"""
    return (ANCHOR_GANZHI + (d - ANCHOR_DATE).days) % 60


def zhi_ri_index_anchor(d: date) -> int:
    """锚点法：连续日计数 mod 28"""
    return ((d - ANCHOR_DATE).days + ANCHOR_IDX) % 28


def zhi_ri_index_sanhe(d: date) -> int:
    """三合口诀法：独立重算，用于交叉验证"""
    py = d.weekday()
    # 当周周四（不晚于 d）
    thu = d - timedelta(days=(py - 3) % 7)
    gz = _ganzhi_of(thu)
    zhi_name = ZHI[gz % 12]
    start = None
    for grp, idx in SANHE.items():
        if zhi_name in grp:
            start = idx
            break
    if start is None:
        raise ValueError(f"日支 {zhi_name} 不在三合分组")
    # 周四的七曜恒为木(位置0)，故 thu 值宿 = start；顺数到 d
    return (start + (d - thu).days) % 28


def zhi_ri_index(d: date) -> int:
    """对外统一入口（锚点法）"""
    return zhi_ri_index_anchor(d)


def _parse_date(s: str) -> date:
    return date.fromisoformat(s.strip())


def kai_yi_list() -> list:
    return [n for n, v in YIJI.items() if v["kai"] == "宜"]


def xing_yi_list() -> list:
    return [n for n, v in YIJI.items() if v["xing"] == "宜"]


def query(date_str: str, event: str = "开张") -> dict:
    """查询某日值日宿 + 商工业宜忌。

    event: 开张/开业/开市 → 开张类；兴工/动土/修造 → 兴工类。
    返回：日期、星期、宿名、七曜、吉凶、开张宜忌、兴工宜忌、事类判定、备注。
    """
    d = _parse_date(date_str)
    idx = zhi_ri_index(d)
    name = MANSIONS[idx] + "宿"
    yao = XIU_YAO[idx]
    yiji = YIJI[name]
    ev_key = None
    for k, v in EVENT_MAP.items():
        if event in k or k in event:
            ev_key = v
            break
    if ev_key is None:
        ev_key = "kai"
    verdict = yiji[ev_key]
    return {
        "日期": date_str,
        "星期": "星期" + WEEKDAY_CN[d.weekday()],
        "宿名": name,
        "七曜": yao,
        "吉凶": yiji["ji"],
        "开张宜忌": yiji["kai"],
        "兴工宜忌": yiji["xing"],
        "事类": event,
        "事类宜忌": verdict,
        "备注": yiji["note"],
    }


def shensha_score(date_str: str, event: str = "开张") -> dict:
    """廿八宿 → 神煞维度得分（软约束）。

    按用户 2026-10-16 拍板：廿八宿为软约束，吉宿软加(+8)、凶宿软减(-8)，
    不单独否决，仅作为神煞维度参与 P5 加权汇总。
    """
    q = query(date_str, event)
    verdict = q["事类宜忌"]
    delta = 8 if verdict == "宜" else -8
    score = 50 + delta
    level = "吉" if score >= 58 else ("凶" if score <= 42 else "平")
    return {
        "维度": "神煞(廿八宿)",
        "日期": q["日期"], "事类": q["事类"],
        "宿名": q["宿名"], "吉凶": q["吉凶"], "事类宜忌": verdict,
        "得分": score, "等级": level,
        "理由": f"{q['宿名']}值日，{q['事类']}{verdict}（{q['七曜']}）",
        "note": q["备注"],
    }


if __name__ == "__main__":
    import json
    print(json.dumps(query("2026-02-17", "开张"), ensure_ascii=False, indent=2))
    print(json.dumps(query("2026-11-08", "兴工"), ensure_ascii=False, indent=2))
