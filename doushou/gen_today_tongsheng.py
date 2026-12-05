#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日通胜卡自动生成器：生成「今日」通胜卡 → static/today.html（固定 URL 内容每天自动换）。

数据源（全部取自引擎，不硬编码当日数据）：
  - tongsheng.generate_day：农历/四柱/生肖/纳音/廿八宿/建除/宜忌/黄道/时辰/神位/紫白/冲煞
  - dingju.dingju：节气（当前节气 + 下节时刻）
  - 属相吉凶：确定性规则（六合/三合/六冲/六害/伏吟）
  - 方位神煞：太岁(年支本宫)/岁破(年支之冲所落宫)/三煞(年支三会局)/五黄(日紫白五黄方)
    ——民俗定式，无流派分歧；均按推导取值，不写死任何一天的宫位
  - 廿八宿本宫：四象固定归属（四正各直一象七宿，四隅与中宫不直宿）

版式说明：公众号编辑器粘贴时会丢弃 <style> 样式表、class 选择器、CSS 变量、
grid/flex 布局和伪元素，故卡片全部采用「内联样式 + 表格布局」生成；页顶「一键复制」
按钮复制整张卡（outerHTML），粘贴进公众号编辑器格式保留。
用法：python3 gen_today_tongsheng.py [YYYY-MM-DD]   （缺省取今天）
"""
import datetime
import os
import sys

# 嵌入式 Python（python311._pth）不会自动把脚本目录加入 sys.path，显式补上
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tongsheng import generate_day
from dingju import dingju

BASE = os.path.dirname(os.path.abspath(__file__))

# ---------------- 民俗定表（确定性规则） ----------------
ZHI = "子丑寅卯辰巳午未申酉戌亥"
SHENGXIAO = dict(zip(ZHI, "鼠牛虎兔龙蛇马羊猴鸡狗猪"))
ZHI_OF_SX = {v: k for k, v in SHENGXIAO.items()}
CHONG = {a: b for a, b in zip(ZHI, ZHI[6:] + ZHI[:6])}          # 六冲
LIUHE = {"子": "丑", "丑": "子", "寅": "亥", "卯": "戌", "辰": "酉",
         "巳": "申", "午": "未", "未": "午", "申": "巳", "酉": "辰",
         "戌": "卯", "亥": "寅"}                                  # 六合
SANHE = [set("申子辰"), set("亥卯未"), set("寅午戌"), set("巳酉丑")]
SANHE_NAME = {frozenset("申子辰"): "申子辰局", frozenset("亥卯未"): "亥卯未局",
              frozenset("寅午戌"): "寅午戌局", frozenset("巳酉丑"): "巳酉丑局"}
HAI = {"子": "未", "丑": "午", "寅": "巳", "卯": "辰", "辰": "卯",
       "巳": "寅", "午": "丑", "未": "子", "申": "亥", "酉": "戌",
       "戌": "酉", "亥": "申"}                                    # 六害
XIANG27 = {  # 廿八宿本宫：四象 → 宫位 → 七宿
    "震": ("苍龙", "角亢氐房心尾箕"),
    "坎": ("玄武", "斗牛女虚危室壁"),
    "兑": ("白虎", "奎娄胃昴毕觜参"),
    "离": ("朱雀", "井鬼柳星张翼轸"),
}
SU_TO_XIANG = {}  # 宿名 → 象名
for _gong, (_xiang, _sus) in XIANG27.items():
    for _s in _sus:
        SU_TO_XIANG[_s] = _xiang
XIANG_TO_GONG = {v[0]: k for k, v in XIANG27.items()}
SANSHA = {"寅": "北", "午": "北", "戌": "北", "申": "南", "子": "南", "辰": "南",
          "巳": "东", "酉": "东", "丑": "东", "亥": "西", "卯": "西", "未": "西"}
# 后天八卦宫位：坎=子，艮=丑寅，震=卯，巽=辰巳，离=午，坤=未申，兑=酉，乾=戌亥
TAI_SUI_GONG = {"子": "坎", "丑": "艮", "寅": "艮", "卯": "震", "辰": "巽", "巳": "巽",
                "午": "离", "未": "坤", "申": "坤", "酉": "兑", "戌": "乾", "亥": "乾"}
# 岁破 = 年支之冲所落宫（子冲午→离，丑冲未→坤，寅冲申→坤，卯冲酉→兑，
#                  辰冲戌→乾，巳冲亥→乾，午冲子→坎，未冲丑→艮，申冲寅→艮，
#                  酉冲卯→震，戌冲辰→巽，亥冲巳→巽）
SUI_PO_GONG = {"子": "离", "丑": "坤", "寅": "坤", "卯": "兑", "辰": "乾", "巳": "乾",
               "午": "坎", "未": "艮", "申": "艮", "酉": "震", "戌": "巽", "亥": "巽"}
DIR_OF = {"巽": "东南", "离": "南", "坤": "西南", "震": "东", "中": "中宫",
          "兑": "西", "艮": "东北", "坎": "北", "乾": "西北"}
HOUR_SPAN = {"子": "23:00–01:00", "丑": "01:00–03:00", "寅": "03:00–05:00",
             "卯": "05:00–07:00", "辰": "07:00–09:00", "巳": "09:00–11:00",
             "午": "11:00–13:00", "未": "13:00–15:00", "申": "15:00–17:00",
             "酉": "17:00–19:00", "戌": "19:00–21:00", "亥": "21:00–23:00"}
CN_NUM = "〇一二三四五六七八九"
WEEK = "一二三四五六日"

# ---------------- 版式常量（公众号编辑器不支持 CSS 变量/类选择器，故全部内联） ----------------
PAPER = "#f6f1e7"     # 宣纸底
CARD = "#fffdf8"     # 卡面
INK = "#2b2620"      # 主文字
INK2 = "#6b6257"     # 次文字
CINN = "#a43232"     # 朱红
CINN_D = "#7e2424"   # 深朱
LINE = "#ddd2bd"     # 线
GOLD = "#8a6d3b"     # 金
WH_BG = "#f7e8e8"    # 五黄格底
XIONG_BG = "#e6e0d4" # 凶徽章底
APP_BG = "#f0ebe1"   # 四柱附载底


def cn_year(y):
    return "".join(CN_NUM[int(c)] for c in str(y))


def cn_month(m):
    if m <= 10:
        return "十" if m == 10 else CN_NUM[m]
    return "十一" if m == 11 else "十二"


def cn_day(d):
    if d <= 10:
        return "十" if d == 10 else CN_NUM[d]
    if d < 20:
        return "十" + CN_NUM[d - 10]
    if d == 20:
        return "二十"
    if d < 30:
        return "廿" + CN_NUM[d - 20]
    return "三十" if d == 30 else "三十一"


def shengxiao_rows(ri_zhi):
    """属相当天吉凶（确定性：六合/三合/六冲/六害/伏吟；龙取伏吟口径——同支当值不重复吃三合）"""
    rows = []
    for z in ZHI:
        tags = []
        if CHONG[z] == ri_zhi:
            tags.append(("六冲 · 凶", "xiong"))
        if LIUHE[z] == ri_zhi:
            tags.append(("六合 · 吉", "ji"))
        for s in SANHE:
            if ri_zhi in s and z in s and z != ri_zhi:
                tags.append(("三合 · 吉", "ji"))
        if HAI[z] == ri_zhi:
            tags.append(("六害 · 慎", "shen"))
        if z == ri_zhi:
            tags.append(("伏吟 · 平", "ping"))
        if not tags:
            rows.append((z, SHENGXIAO[z], "平", "ping"))
        else:
            for t, c in tags:
                rows.append((z, SHENGXIAO[z], t, c))
    return rows


def sha_tags(gong, tai_sui_gong, sui_po_gong, sansha_dir, wh_gong, year_gz):
    """单宫神煞标签（全部推导：太岁/岁破按年支，三煞按年支三会局，五黄按日紫白）"""
    tags = []
    if gong == tai_sui_gong:
        tags.append(f"太岁（{year_gz}）")
    if gong == sui_po_gong:
        tags.append("岁破")
    if DIR_OF[gong] == sansha_dir:
        tags.append("三煞方")
    if gong == wh_gong and gong != "中":
        tags.append("五黄大煞（日）")
    return " · ".join(tags) if tags else "—"


def sec_head(title):
    """小节标题（两格表格：标题 + 通栏边线；替代 CSS flex/::after，公众号兼容）"""
    return (f'<table style="width:100%;border-collapse:collapse;border:none;margin:0 0 10px"><tr>'
            f'<td style="border:none;padding:0 8px 7px 0;font-size:14px;font-weight:bold;'
            f'letter-spacing:3px;color:{CINN_D};white-space:nowrap;vertical-align:bottom">{title}</td>'
            f'<td style="border:none;border-bottom:1px solid {LINE};padding-bottom:8px"></td>'
            f'</tr></table>')


def jiugong_table(day_zi, su_name, val_su_gong, sha_ctx):
    """九宫格（3×3 表格 + 内联样式）：星名 + 方位 + 本宫宿 + 神煞 + 今日值宿标记。
    格子即 td（同行 td 天然等高，边框不会参差）；宿/煞行预留两行高、徽章行全格占位，
    避免七宿文本换行、煞标签长短、徽章独有把格子撑得大小不一。"""
    order = [("巽", "东南"), ("离", "南"), ("坤", "西南"), ("震", "东"), ("中", "中宫"),
             ("兑", "西"), ("艮", "东北"), ("坎", "北"), ("乾", "西北")]
    star_of = {pal.split("(")[0] if "(" in pal else pal: st
               for pal, st in day_zi["九宫"].items()}
    cells = []
    for gong, fw in order:
        key = "中" if gong == "中" else gong
        st = star_of.get(key, "?")
        if gong in XIANG27:
            xiang, sus = XIANG27[gong]
            su_txt = f"宿：{xiang} {sus}"
        elif key == "中":
            su_txt = "宿：中宫不直宿"
        else:
            su_txt = "宿：四隅不直宿"
        if key == "中":
            box = f"background:{CINN};border:1px solid {CINN}"
            st_c, fw_c, su_c = "#ffffff", "#f1e0e0", "#edd6d6"
            sha_txt, sha_c = "", ""
        elif st == "五黄":
            box = f"background:{WH_BG};border:1px solid {CINN}"
            st_c, fw_c, su_c = CINN, INK2, INK2
            sha_txt, sha_c = sha_tags(gong, *sha_ctx), CINN
        else:
            box = f"background:{CARD};border:1px solid {LINE}"
            st_c, fw_c, su_c = CINN_D, INK2, INK2
            sha_txt, sha_c = sha_tags(gong, *sha_ctx), GOLD
        zs = (f'<p style="margin:3px 0 0;min-height:14px;font-size:9.5px;line-height:1.45">'
              f'<span style="display:inline-block;background:{CINN};color:#ffffff;'
              f'border-radius:3px;padding:0 5px;letter-spacing:1px">'
              f'今日值宿 · {su_name}</span></p>' if val_su_gong == gong
              else '<p style="margin:3px 0 0;min-height:14px;font-size:9.5px;line-height:1.45">&nbsp;</p>')
        fw_txt = "中宫" if key == "中" else gong + " · " + fw
        cells.append(
            f'<td style="{box};border-radius:6px;padding:8px 3px;text-align:center;'
            f'vertical-align:top">'
            f'<p style="margin:0;font-size:15px;font-weight:bold;color:{st_c}">{st}</p>'
            f'<p style="margin:2px 0 0;font-size:10.5px;color:{fw_c}">{fw_txt}</p>'
            f'<p style="margin:3px 0 0;min-height:29px;font-size:10px;color:{su_c};'
            f'line-height:1.45">{su_txt}</p>'
            f'<p style="margin:3px 0 0;min-height:29px;font-size:10px;color:{sha_c};'
            f'line-height:1.45">{"煞：" + sha_txt if sha_txt else ""}</p>'
            f'{zs}</td>')
    rows = "".join(
        "<tr>" + "".join(c for c in cells[i:i + 3]) + "</tr>"
        for i in (0, 3, 6))
    return (f'<table style="width:100%;border-collapse:separate;border-spacing:6px;'
            f'table-layout:fixed;margin:0 -6px 4px">{rows}</table>')


def build(iso):
    y, m, d = map(int, iso.split("-"))
    r = generate_day(None, iso, "09:00", "开张")["day"]
    dj = dingju(iso, "09:00")
    ri = r["四柱"]["日柱"]
    ri_zhi = ri[1]
    year_zhi = r["四柱"]["年柱"][1]
    year_gz = r["四柱"]["年柱"]
    su_name = r["廿八宿"]["宿名"]
    su_key = su_name[:-1] if su_name.endswith("宿") else su_name  # "箕宿"→"箕"（映射表键不带宿字）
    su_xiang = SU_TO_XIANG.get(su_key, "?")
    val_su_gong = XIANG_TO_GONG.get(su_xiang)  # 今日值宿所落宫（震/坎/兑/离）
    day_zi = r["紫白"]["日"]
    # 方位神煞（全部推导，不写死任何一天）
    tai_sui_gong = TAI_SUI_GONG[year_zhi]
    sui_po_gong = SUI_PO_GONG[year_zhi]
    sansha_dir = SANSHA[year_zhi]
    sanhe_name = next(n for s, n in SANHE_NAME.items() if year_zhi in s)
    wh_gong = next((k.split("(")[0] for k, v in day_zi["九宫"].items() if v == "五黄"), None)
    sha_ctx = (tai_sui_gong, sui_po_gong, sansha_dir, wh_gong, year_gz)
    # 中文日期
    cn = f"{cn_year(y)}年 {cn_month(m)}月{cn_day(d)}"
    week = "星期" + WEEK[(datetime.date(y, m, d).weekday())]
    lunar = r["农历"]
    sx_year = SHENGXIAO[year_zhi]
    # 节气行
    jq = dj["节气"]
    nxt = jq["下节时刻"]  # 形如 "2026-10-23 17:37"
    jieqi = (f"{jq['当前节气']}（{nxt[:4]} 年 {int(nxt[5:7])} 月 {int(nxt[8:10])} 日 "
             f"{nxt[11:16]}交{jq['下一节气']}）")
    # 日辰宜忌行
    su = (f"{su_name} · {r['廿八宿']['七曜']}曜 · {r['廿八宿']['吉凶']}"
          f"（开张{r['廿八宿']['开张宜忌']} / 兴工{r['廿八宿']['兴工宜忌']}）")
    jianchu = r["建除"]
    huangdao = f"{r['黄道']['值神']} · {r['黄道']['黄黑']}日"
    chongsha = f"冲{r['冲煞']['冲']}（{r['冲煞']['冲支']}）· 煞{r['冲煞']['煞方']}"
    # 宜忌（段落式，公众号最稳；引擎返回空格分隔字符串，须 split 成词）
    yi = "".join(f'<p style="margin:0;font-size:14px;line-height:1.9;color:{INK}">'
                 f'<span style="color:{CINN}">·</span> {x}</p>' for x in r["宜"].split())
    ji_ = "".join(f'<p style="margin:0;font-size:14px;line-height:1.9;color:{INK}">'
                  f'<span style="color:{INK2}">·</span> {x}</p>' for x in r["忌"].split())
    # 属相行（inline-block 两栏）
    SX_COLOR = {"ji": CINN, "xiong": INK, "shen": GOLD, "ping": INK2}
    sx_rows = []
    for z, sx, tag, cls in shengxiao_rows(ri_zhi):
        c = SX_COLOR[cls]
        bold = "font-weight:bold;" if cls == "xiong" else ""
        sx_rows.append(
            f'<p style="margin:0;padding:4px 2px;border-bottom:1px dashed {LINE};font-size:14px">'
            f'<span style="display:inline-block;width:52px;font-weight:bold;letter-spacing:1px;'
            f'color:{c}">{z}{sx}</span>'
            f'<span style="font-size:13px;color:{c};{bold}">{tag}</span></p>')
    sx = "\n    ".join(sx_rows)
    # 时辰行
    TDH = f"border-bottom:1px dashed {LINE};padding:6px 2px;text-align:center"
    hours_rows = []
    for h in r["时辰"]:
        z = h["时支"]
        badge = (f"background:{CINN};color:#ffffff" if h["吉凶"] == "吉"
                 else f"background:{XIONG_BG};color:{INK2}")
        hours_rows.append(
            f"<tr>"
            f'<td style="{TDH};font-size:15px;color:{CINN_D};font-weight:bold;width:52px">{z}</td>'
            f'<td style="{TDH};font-size:11px;color:{INK2};width:86px;white-space:nowrap">{HOUR_SPAN[z]}</td>'
            f'<td style="{TDH};font-size:14px;width:64px">{h["时干支"]}</td>'
            f'<td style="{TDH};font-size:13px;color:{INK2};width:56px">{h["时神"]}</td>'
            f'<td style="{TDH}"><span style="display:inline-block;min-width:30px;padding:1px 8px;'
            f'border-radius:4px;font-size:12.5px;letter-spacing:2px;{badge}">{h["吉凶"]}</span></td>'
            f"</tr>")
    hours = "\n      ".join(hours_rows)
    # 神位 / 紫白
    sw = r["神位"]
    zb = r["紫白"]
    xishen, caishen, fushen = sw["喜神"], sw["财神"], sw["福神"]
    z_year = f"{zb['年']['三元']} · {zb['年']['入中星']}"
    z_month = f"月 · {zb['月']['月支']} · {zb['月']['入中星']}"
    z_day = zb["日"]["入中星"]
    z_hour = f"时 · {zb['时']['时支']} · {zb['时']['入中星']}"
    cells = jiugong_table(day_zi, su_name, val_su_gong, sha_ctx)
    # 神煞总览 + 五黄警示（宫位全部推导）
    wh_dir = DIR_OF[wh_gong] if wh_gong else "（未定）"
    zonglan = (f"方位神煞总览：太岁在{DIR_OF[tai_sui_gong]}（{tai_sui_gong}）· "
               f"岁破在{DIR_OF[sui_po_gong]}（{sui_po_gong}）· "
               f"三煞方在{sansha_dir}（{sanhe_name}）· "
               f"五黄大煞在{'中宫' if wh_gong == '中' else wh_dir}（日行）。"
               f"廿八宿本宫：四正各直一象七宿，四隅与中宫不直宿。"
               f"今日值宿{su_name}，属{su_xiang}，落"
               f"{(val_su_gong + '宫') if val_su_gong else '（未定）'}。")
    wh_where = "中宫" if wh_gong == "中" else f"{wh_gong}（{wh_dir}）"
    # 四柱附载
    gz = " · ".join([r["四柱"]["年柱"], r["四柱"]["月柱"], ri, r["四柱"]["时柱"]])
    nayin_wx = r["日纳音五行"]
    nayin_name = {"木": "大林木", "火": "天上火", "土": "大驿土",
                  "金": "海中金", "水": "天河水"}.get(nayin_wx, "?")
    nayin = f"{nayin_name}（{nayin_wx}）"
    # 小节标题
    h_yc = sec_head("日辰宜忌")
    h_yiji = sec_head("宜 忌")
    h_sx = sec_head("属相当天吉凶")
    h_sc = sec_head("时辰吉凶")
    h_sw = sec_head("神 位")
    h_xk = sec_head("玄空紫白诀")
    h_sz = sec_head("四柱附载")
    # 表格单元格样式片段
    TDI_K = (f"border-bottom:1px dashed {LINE};padding:5px 2px;color:{INK2};"
             f"white-space:nowrap;width:76px;letter-spacing:1px;vertical-align:top")
    TDI_V = f"border-bottom:1px dashed {LINE};padding:5px 2px;color:{INK};vertical-align:top"
    THH = (f"border-bottom:1px solid {LINE};padding:4px 2px;text-align:center;"
           f"font-size:12px;color:{INK2};font-weight:normal;letter-spacing:2px")
    TDA_K = (f"border-bottom:1px dashed {LINE};padding:4px 2px;color:{INK2};"
             f"white-space:nowrap;width:64px;letter-spacing:1px;vertical-align:top")
    TDA_V = f"border-bottom:1px dashed {LINE};padding:4px 2px;color:{INK};vertical-align:top"

    card = f"""<div id="card" style="background:{PAPER};border:1px solid {LINE};border-radius:12px;box-shadow:0 2px 10px rgba(60,40,20,.10);overflow:hidden">

  <div style="text-align:center;padding:18px 12px 14px;border-bottom:2px solid {CINN}">
    <p style="margin:0;font-size:13px;letter-spacing:4px;color:{INK2}"><b style="color:{CINN_D}">赛安馆吉祥堂</b> · 每日通胜</p>
    <p style="margin:10px 0 4px;font-size:26px;letter-spacing:3px;color:{CINN_D};font-weight:bold">{cn}</p>
    <p style="margin:0;font-size:13px;color:{INK2};letter-spacing:2px">{year_gz}年 {lunar} · 生肖{sx_year}</p>
    <p style="margin:8px 0 0"><span style="display:inline-block;font-size:12px;color:{GOLD};border:1px solid {LINE};border-radius:4px;padding:2px 10px;background:{CARD}">{week}</span></p>
  </div>

  <div style="padding:14px 14px 4px">
    {h_yc}
    <table style="width:100%;border-collapse:collapse;font-size:13px;margin:0 0 6px">
      <tr><td style="{TDI_K}">节气</td><td style="{TDI_V}">{jieqi}</td></tr>
      <tr><td style="{TDI_K}">廿八宿</td><td style="{TDI_V}">{su}</td></tr>
      <tr><td style="{TDI_K}">建除</td><td style="{TDI_V}">{jianchu}</td></tr>
      <tr><td style="{TDI_K}">黄道</td><td style="{TDI_V}">{huangdao}</td></tr>
      <tr><td style="{TDI_K}">冲煞</td><td style="{TDI_V}">{chongsha}</td></tr>
    </table>
  </div>

  <div style="padding:14px 14px 4px">
    {h_yiji}
    <table style="width:100%;border-collapse:collapse;table-layout:fixed;margin:0 0 6px"><tr>
      <td style="background:{CARD};border:1.5px solid {CINN};border-radius:10px;padding:10px 10px 8px;text-align:center;vertical-align:top">
        <p style="margin:0 0 6px;font-size:15px;letter-spacing:6px;font-weight:bold;color:{CINN}">宜</p>
        {yi}
      </td>
      <td style="border:none;width:12px;padding:0"></td>
      <td style="background:{CARD};border:1.5px solid {INK2};border-radius:10px;padding:10px 10px 8px;text-align:center;vertical-align:top">
        <p style="margin:0 0 6px;font-size:15px;letter-spacing:6px;font-weight:bold;color:{INK2}">忌</p>
        {ji_}
      </td>
    </tr></table>
  </div>

  <div style="padding:14px 14px 4px">
    {h_sx}
    {sx}
    <p style="margin:6px 0 0;font-size:11.5px;color:{INK2};line-height:1.7;background:{CARD};border:1px dashed {LINE};border-radius:8px;padding:7px 10px">以日支论：六合、三合、六冲、六害、伏吟；余平和。口径：同支当值取伏吟，不重复取三合。</p>
  </div>

  <div style="padding:14px 14px 4px">
    {h_sc}
    <table style="width:100%;border-collapse:collapse;font-size:13px;margin:0 0 6px">
      <tr><th style="{THH}">时辰</th><th style="{THH}">时段</th><th style="{THH}">干支</th><th style="{THH}">值时神</th><th style="{THH}">吉凶</th></tr>
      {hours}
    </table>
  </div>

  <div style="padding:14px 14px 4px">
    {h_sw}
    <table style="width:100%;border-collapse:collapse;border:none;margin:0 0 8px"><tr>
      <td style="border:none;padding:0 4px 0 0;vertical-align:top"><div style="background:{CARD};border:1px solid {LINE};border-radius:8px;text-align:center;padding:8px 2px"><p style="margin:0;font-size:12px;color:{INK2};letter-spacing:2px">喜神</p><p style="margin:3px 0 0;font-size:15px;color:{CINN_D};font-weight:bold">{xishen}</p></div></td>
      <td style="border:none;padding:0 4px;vertical-align:top"><div style="background:{CARD};border:1px solid {LINE};border-radius:8px;text-align:center;padding:8px 2px"><p style="margin:0;font-size:12px;color:{INK2};letter-spacing:2px">财神</p><p style="margin:3px 0 0;font-size:15px;color:{CINN_D};font-weight:bold">{caishen}</p></div></td>
      <td style="border:none;padding:0 0 0 4px;vertical-align:top"><div style="background:{CARD};border:1px solid {LINE};border-radius:8px;text-align:center;padding:8px 2px"><p style="margin:0;font-size:12px;color:{INK2};letter-spacing:2px">福神</p><p style="margin:3px 0 0;font-size:15px;color:{CINN_D};font-weight:bold">{fushen}</p></div></td>
    </tr></table>
  </div>

  <div style="padding:14px 14px 4px">
    {h_xk}
    <table style="width:100%;border-collapse:collapse;border:none;margin:0 0 12px"><tr>
      <td style="border:none;padding:0 3px 0 0;vertical-align:top"><div style="background:{CARD};border:1px solid {LINE};border-radius:8px;text-align:center;padding:7px 2px 5px"><p style="margin:0;font-size:11px;color:{INK2};letter-spacing:2px">年</p><p style="margin:2px 0 0;font-size:16px;color:{CINN_D};font-weight:bold">{z_year}</p></div></td>
      <td style="border:none;padding:0 3px;vertical-align:top"><div style="background:{CARD};border:1px solid {LINE};border-radius:8px;text-align:center;padding:7px 2px 5px"><p style="margin:0;font-size:11px;color:{INK2};letter-spacing:2px">月</p><p style="margin:2px 0 0;font-size:16px;color:{CINN_D};font-weight:bold">{z_month}</p></div></td>
      <td style="border:none;padding:0 3px;vertical-align:top"><div style="background:{CARD};border:1px solid {LINE};border-radius:8px;text-align:center;padding:7px 2px 5px"><p style="margin:0;font-size:11px;color:{INK2};letter-spacing:2px">日</p><p style="margin:2px 0 0;font-size:16px;color:{CINN_D};font-weight:bold">{z_day}</p></div></td>
      <td style="border:none;padding:0 0 0 3px;vertical-align:top"><div style="background:{CARD};border:1px solid {LINE};border-radius:8px;text-align:center;padding:7px 2px 5px"><p style="margin:0;font-size:11px;color:{INK2};letter-spacing:2px">时</p><p style="margin:2px 0 0;font-size:16px;color:{CINN_D};font-weight:bold">{z_hour}</p></div></td>
    </tr></table>
    {cells}
    <p style="margin:6px 0 0;font-size:11.5px;color:{INK2};line-height:1.7;background:{CARD};border:1px dashed {LINE};border-radius:8px;padding:7px 10px">{zonglan}</p>
    <p style="margin:6px 0 8px;font-size:12px;color:{CINN};background:{WH_BG};border:1px dashed {CINN};border-radius:8px;padding:7px 10px;letter-spacing:1px">⚠ 今日五黄大煞在{wh_where}，该方位不宜动土、敲打、搬动重物。</p>
  </div>

  <div style="background:{APP_BG};border-top:1px dashed {LINE};margin-top:10px;padding:14px 14px 4px">
    {h_sz}
    <table style="width:100%;border-collapse:collapse;font-size:12.5px">
      <tr><td style="{TDA_K}">四柱</td><td style="{TDA_V}">{gz}（时柱随用事时辰而变）</td></tr>
      <tr><td style="{TDA_K}">日纳音</td><td style="{TDA_V}">{nayin}</td></tr>
    </table>
  </div>

  <p style="margin:0;text-align:center;font-size:12px;color:{INK2};padding:12px 10px 16px;letter-spacing:3px">—— 赛安馆吉祥堂 · 每日通胜 ——</p>
</div>
"""
    return (HEAD_A + f"<title>每日通胜 · {iso} · 赛安馆吉祥堂</title>\n" + HEAD_B
            + card + "</div>\n" + TIP + JS + "</body>\n</html>\n")


# ---------------- 页面骨架（bar/tip/JS 不参与复制，故可用类选择器） ----------------
HEAD_A = ('<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n<meta charset="UTF-8">\n'
          '<meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
          '<link rel="apple-touch-icon" href="/app/icon-180.png">\n'
          '<meta name="apple-mobile-web-app-capable" content="yes">\n'
          '<meta name="apple-mobile-web-app-title" content="每日通胜">\n'
          '<meta name="theme-color" content="#7e2424">\n'
          '<link rel="manifest" href="/app/manifest-tongsheng.json">\n')
HEAD_B = """<style>
  body{margin:0;background:#e9e4d8;color:#2b2620;font-family:"Noto Serif SC","Songti SC","STSong",serif;font-size:15px;line-height:1.6}
  .bar{position:sticky;top:0;background:#7e2424;color:#fff;text-align:center;padding:12px;font-size:14px;letter-spacing:1px;z-index:9}
  .bar button{margin-left:12px;background:#fff;color:#7e2424;border:none;border-radius:6px;padding:7px 16px;font-size:14px;font-weight:bold;cursor:pointer}
  .bar button:active{transform:scale(.96)}
  .wrap{max-width:430px;margin:0 auto;padding:14px 12px 40px}
  .tip{max-width:430px;margin:0 auto;padding:14px 22px 30px;font-size:12px;color:#999;line-height:1.8}
</style>
</head>
<body>
<div class="bar">📋 点右侧按钮复制全文（带格式），去公众号编辑器粘贴
  <button id="copyBtn" onclick="copyRich()">一键复制</button>
</div>
<div class="wrap">
"""
TIP = """<p class="tip">使用说明：点页面顶部「一键复制」→ 打开 mp.weixin.qq.com 草稿箱正文 → Ctrl+V（Mac 用 ⌘+V）粘贴，字号/颜色/加粗/居中/表格布局都会保留。注意：①不要在微信里点开本页复制——微信内置浏览器复制只带纯文字，粘进去会只剩文本；②粘贴用 Ctrl+V，不要用 Ctrl+Shift+V（那是纯文本粘贴）。若按钮无效，请点微信右上角「…」用手机自带浏览器打开本页再试；在 Safari/Chrome 里也可长按卡片手动全选复制，格式一样在。</p>
"""
JS = """
<script>
function copyRich(){
  var btn = document.getElementById("copyBtn");
  var card = document.getElementById("card");
  var done = function(){ btn.textContent = "✅ 已复制，去公众号编辑器粘贴"; setTimeout(function(){ btn.textContent = "一键复制"; }, 4000); };
  if(navigator.clipboard && window.ClipboardItem){
    try{
      var item = new ClipboardItem({
        "text/html": new Blob([card.outerHTML], {type: "text/html"}),
        "text/plain": new Blob([card.innerText], {type: "text/plain"})
      });
      navigator.clipboard.write([item]).then(done, function(){ fallback(); });
      return;
    }catch(e){}
  }
  fallback();
  function fallback(){
    var r = document.createRange();
    r.selectNode(card);
    var s = window.getSelection();
    s.removeAllRanges(); s.addRange(r);
    var ok = document.execCommand("copy");
    s.removeAllRanges();
    if(ok) done(); else btn.textContent = "复制失败：请用手机自带浏览器（Safari/Chrome）打开本页再试";
  }
}
</script>
"""


def main():
    iso = sys.argv[1] if len(sys.argv) > 1 else str(datetime.date.today())
    html = build(iso)
    out = os.path.join(BASE, "static", "today.html")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"[OK] {iso} 通胜卡已生成 -> {out} ({len(html)} bytes)")


if __name__ == "__main__":
    main()
