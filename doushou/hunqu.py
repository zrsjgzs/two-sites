# -*- coding: utf-8 -*-
"""婚娶择日专项（周堂图 / 白虎图 / 女命忌日 / 禁婚年 / 正煞歌 / 大小利月）。

数据：data/hunqu.json（自家库《三家民事择吉-婚娶秘籍汇编.md》1.1–1.8 原文照抄）
⚠️ 诚实边界：不将日已落码（data/hunqu.json 已补「逐月不将日清单」_日表，is_bujian 读表判定；用户 2026-10-23 提供并自述多源互证）；
    红沙/披麻/受死/流霞/三娘煞/杨公忌等俗煞库内仅列名无起例，不判定（仍未落码）。
"""
import json
import os
import sxtwl

_DIR = os.path.dirname(__file__)
with open(os.path.join(_DIR, "data", "hunqu.json"), encoding="utf-8") as _f:
    _CFG = json.load(_f)

_ZT = _CFG["周堂图"]
_BH = _CFG["白虎图"]

# 节气月支次序（立春后寅=正月…大寒前丑=十二月）；不将日按节气月支查表，非农历月
_YUEZHI_ORDER = "寅卯辰巳午未申酉戌亥子丑"


def _yue_idx(yue_zhi: str) -> int:
    """节气月支 → 不将日表索引（寅=1…丑=12）。"""
    return _YUEZHI_ORDER.index(yue_zhi) + 1


def zhoutang(month_is_big: bool, day: int) -> dict:
    """嫁娶周堂图：农历月大/小 + 农历日 → 值位与吉凶。

    大月从夫顺数：夫·姑·堂·翁·第·灶·妇·厨
    小月从妇逆数：妇·灶·第·翁·堂·姑·夫·厨
    取 第、堂、灶、厨；值翁姑无翁姑者不忌；周堂歌七忌日不论值位皆忌。
    """
    cfg = _ZT["大月"] if month_is_big else _ZT["小月"]
    wei = cfg["序"][(day - 1) % 8]
    忌 = day in _ZT["周堂歌忌日"]
    if wei in _ZT["吉位"]:
        jx = "吉"
    elif wei in ("翁", "姑"):
        jx = "凶（无翁姑者不忌）"
    else:
        jx = "凶"
    return {
        "月大小": "大月" if month_is_big else "小月",
        "农历日": day,
        "值位": wei,
        "行法": cfg["行法"],
        "吉凶": jx,
        "周堂歌忌日": 忌,
        "结论": ("周堂歌忌日（初一初七初九十五十七廿三廿五），不论值位皆忌" if 忌 else
                 ("宜（值%s）" % wei if jx == "吉" else jx)),
        "备注": _ZT["豁免"],
    }


def baihu(month_is_big: bool, day: int) -> dict:
    """白虎图：取 死、睡、厨、灶 为吉，门、床、堂、路 为凶。"""
    cfg = _BH["大月"] if month_is_big else _BH["小月"]
    wei = cfg["序"][(day - 1) % 8]
    return {"月大小": "大月" if month_is_big else "小月", "农历日": day, "值位": wei,
            "吉凶": "吉" if wei in _BH["吉位"] else "凶", "歌": _BH["白虎歌"]}


def nvming_jiri(nian_zhi: str) -> list:
    """女命行嫁忌日（当梁·勾绞）：年支 → 忌日支列表。"""
    return _CFG["女命行嫁忌日"].get(nian_zhi, [])


def yincha_yangcuo(ri_gz: str) -> bool:
    """是否阴差阳错日。"""
    return ri_gz in _CFG["阴差阳错日"]


def zhengsha(month: int, ri_zhi: str) -> bool:
    """正煞歌：每月逢该日支为正煞不可用。"""
    return ri_zhi in _CFG["正煞歌"].get(str(month), [])


def jinhuonian(nian_zhi: str, sex: str = "女") -> str:
    """禁婚年忌属相。"""
    return _CFG["禁婚年"]["女命" if sex == "女" else "男命"].get(nian_zhi, "?")


def linyue(nian_zhi: str, month: int) -> str:
    """女命行嫁月：年支 + 农历月 → 大利/小利(妨媒人)/翁姑/父母/夫主/女身/不利。"""
    for k, v in _CFG["大小利月"].items():
        if not isinstance(v, dict):
            continue
        if nian_zhi in k:
            for name, months in v.items():
                if month in months:
                    return name
    return "不利月"


def judge(month_is_big: bool, day: int, ri_gz: str = None, nian_zhi: str = None,
          month: int = None, nv_nian_zhi: str = None) -> dict:
    """婚娶日综合判定（只判有数据支撑的项）。"""
    out = {"周堂图": zhoutang(month_is_big, day), "白虎图": baihu(month_is_big, day)}
    hard = []
    if ri_gz:
        if yincha_yangcuo(ri_gz):
            hard.append("阴差阳错日（%s）" % ri_gz)
        if month and zhengsha(month, ri_gz[1]):
            hard.append("正煞（%d月逢%s日支）" % (month, ri_gz[1]))
        if nv_nian_zhi and ri_gz[1] in nvming_jiri(nv_nian_zhi):
            hard.append("女命行嫁忌日（当梁/勾绞，女命%s忌%s日支）" % (nv_nian_zhi, ri_gz[1]))
    if out["周堂图"]["周堂歌忌日"]:
        hard.append("周堂歌忌日（农历%d）" % day)
    elif out["周堂图"]["吉凶"].startswith("凶"):
        hard.append("周堂值%s（%s）" % (out["周堂图"]["值位"], out["周堂图"]["吉凶"]))
    info = {}
    if nv_nian_zhi and month:
        info["行嫁月"] = linyue(nv_nian_zhi, month)
    if nian_zhi:
        info["禁婚年忌"] = {"女命": jinhuonian(nian_zhi, "女"), "男命": jinhuonian(nian_zhi, "男")}
    return {
        "周堂图": out["周堂图"],
        "白虎图": out["白虎图"],
        "行嫁月": info.get("行嫁月"),
        "禁婚年忌": info.get("禁婚年忌"),
        "硬忌": hard,
        "硬忌数": len(hard),
        "依据待补": ["不将日（缺逐月日表，仅记原理与两派分歧）",
                     "红沙/披麻/受死/流霞/三娘煞/杨公忌等俗煞（库内仅列名，无起例）"],
        "备注": "大小利月按用户定位属软约束不作否决；夫主月、女身月为硬忌。",
    }


def is_bujian(lunar_month: int, gan: str, zhi: str) -> bool:
    """不将日：农历月 + 日干支 是否在不将日逐月清单内。

    闰月以基准月计（lunar_month>12 减 12）。数据见 data/hunqu.json 不将日._日表。
    """
    tbl = _CFG.get("不将日", {}).get("_日表", {})
    m = lunar_month if lunar_month <= 12 else lunar_month - 12
    return (gan + zhi) in tbl.get(str(m), [])


def marriage_screen(year: int, nv_pillars: dict, hour: str = "11:00",
                    scene: str = "婚娶", with_qimen: bool = True,
                    only_favorable: bool = True, exclude_l1: bool = False) -> dict:
    """婚嫁综合筛选（以女方八字为准）。

    逐日套用：年命六冲铁定律(硬否决) → 大小利月(软优先) → 不将日(优选)
            → 六壬婚姻(吉凶) → 奇门维度(可选)。
    婚娶无坐山，斗首维度不适用（接入 hecan 时斗首置 None）。

    M2-S3 #26 增补（additive，不影响过滤/排序）：候选行附 六壬维度分 / 六壬L1 /
    六壬L1理由 三字段（年命透传 B 线临命判据；原断链：nv_nian_zhi 只用于六冲否决）。
    六壬 L1 剔除与排序键归 H4 合参排序（#15）。C.7.1.3 终版裁定（自刑计入 L1、xing 收窄初传）后，
    原"自刑子口径待拍板前不预剔除"的停用已解除；本层提供 exclude_l1 开关（默认 False 以保留基线全量集合，
    最终产品路径传 True 剔除并标注「六壬 L1：…」，与 hecan.py ③ 一致）。

    返回 {候选数, 女命年支, 候选:[...], 说明}。候选按
        大利月>小利月>其他、不将日优先、六壬吉>平>凶、周末优先 排序。

    诚实边界：不将日日表以 hunqu.json 为权威（月厌算法交叉核验待权威核）；
    不将日已按节气月支查表（立春后属寅月、惊蛰后属卯月…，非农历月近似）——边界③已校正；
    奇门排盘对五黄寄宫日(局数5)会跳过（既有限制，非本函数引入）。
    """
    from datetime import date, timedelta
    from bazi import ti_vetoes
    from dingju import dingju
    from liuren import judge as _lj, liuren_verdict as _lv, \
        liuren_l1_veto, liuren_dimension_score

    nv_nian_zhi = nv_pillars["年柱"][1]
    rows, d = [], date(year, 1, 1)
    end = date(year, 12, 31)
    while d <= end:
        iso = d.isoformat()
        try:
            dj = dingju(iso, hour)
            pillars = dj["四柱"]
            rk = pillars["日柱"]; rg, rz = rk[0], rk[1]
            sd = sxtwl.fromSolar(d.year, d.month, d.day)
            lm = sd.getLunarMonth(); ld = sd.getLunarDay()
            lm_base = lm if lm <= 12 else lm - 12
        except Exception:
            d += timedelta(days=1); continue
        vetoes = ti_vetoes(nv_pillars, pillars, scene)          # 1) 年命六冲 硬否决
        xingjia = linyue(nv_nian_zhi, lm_base)                  # 2) 大小利月（按农历月，正确）
        # 3) 不将日：按节气月支查表（立春后属寅月=正月，惊蛰后属卯月=二月…），
        #    农历正月里立春前的日子仍属上一年丑月，须用十二月不将日——此即边界③的校正
        bujiang = is_bujian(_yue_idx(pillars["月柱"][1]), rg, rz)
        try:                                                    # 4) 六壬婚姻（婚嫁以新娘为主体，固定女看官）
            L = _lj(iso, hour, "婚姻", sex="女")
            v = _lv(L["日柱"][0], L["四课"], L["三传"]["三传"],
                    L["遁干"]["空亡"], L.get("分类占", {}).get("用神"))
            luren, luren_reasons = v["verdict"], v["reasons"]
            # M2-S3 #26：年命透传六壬 B 线临命判据（原断链：nv_nian_zhi 只用于六冲否决）。
            # 本轮只补字段不断链——L1 剔除与排序键归 H4 合参排序（#15）。
            _l1 = liuren_l1_veto(L)
            _ds = liuren_dimension_score(L, zhanlei="婚娶", nian_ming=nv_nian_zhi)
        except Exception:
            luren, luren_reasons = "平", ["六壬计算跳过"]
            _l1, _ds = None, None
        rows.append({
            "iso": iso, "农历": f"{lm_base}月{ld}日", "日柱": rg + rz,
            "年命冲": bool(vetoes), "否决": vetoes,
            "行嫁月": xingjia, "不将日": bujiang,
            "六壬": luren, "六壬理由": luren_reasons,
            "六壬L1": (_l1 or {}).get("veto"),
            "六壬L1理由": (_l1 or {}).get("reasons"),
            "六壬维度分": (_ds or {}).get("得分"),
            "奇门": None, "weekday": d.weekday(),
        })
        d += timedelta(days=1)
    rows = [r for r in rows if not r["年命冲"]]                 # 硬过滤
    # 六壬 L1 剔除恢复（C.7.1.3 终版裁定后启用）：默认不剔除以保留基线全量集合（枚举先于判定，C.7.5.2）；
    # 终产品路径传 exclude_l1=True 剔除候选并标注「六壬 L1：…」（与 hecan.py ③ 一致）。
    if exclude_l1:
        rows = [r for r in rows if not r["六壬L1"]]
    if only_favorable:
        rows = [r for r in rows
                if r["行嫁月"] in ("大利", "小利_妨媒人") or r["不将日"]]
    if with_qimen:                                             # 仅对幸存者算奇门
        from main import qimen_paipan, PaipanIn
        from qimen_yingqi import qimen_yingqi, qimen_verdict as _qv
        for r in rows:
            try:
                dj = dingju(r["iso"], hour)
                pi = dj["paipan_input"]
                board = qimen_paipan(PaipanIn(**pi))
                m4 = qimen_yingqi(board, pi.get("rigan"))
                r["奇门"] = _qv(m4["等级"])
            except Exception:
                r["奇门"] = "平(奇门跳过)"
    order_jia = {"大利": 0, "小利_妨媒人": 1}
    rank_liu = {"吉": 0, "平": 1, "凶": 2}
    rows.sort(key=lambda x: (
        order_jia.get(x["行嫁月"], 2),
        0 if x["不将日"] else 1,
        rank_liu.get(x["六壬"], 2),
        0 if x["weekday"] >= 5 else 1,
        0 if (x["奇门"] in ("吉", "平") or x["奇门"] is None) else 1,
    ))
    return {
        "候选数": len(rows), "女命年支": nv_nian_zhi, "候选": rows,
        "说明": "硬过滤：年命六冲；软优先：大利月>小利月>其他；不将日优先；"
                "六壬吉>平>凶；默认仅保留大利/小利月或不将日。",
    }


if __name__ == "__main__":
    import json as _j
    print(_j.dumps(judge(True, 3, "甲子", "午", 3, "午"), ensure_ascii=False, indent=2))
