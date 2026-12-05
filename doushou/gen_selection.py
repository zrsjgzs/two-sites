#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
多日对比择吉（择日拳头功能）原型 · B
- 复用 api/liuren.py 的 judge() 实算，扫描「日期范围 × 12 时辰」
- 每日起 12 课，取该日综合分最高的时辰作为代表
- 评分 = 透明一阶启发式（非最终传统断语，待 ⑧毕法赋 + ⑨分类占 refinement）：
    神煞：吉+1 / 凶-1
    课格：吉+3 / 凶-3          （课格为 decisive 格局，权重高于神煞）
    空亡：日支落空亡  -2        （日空则事虚）
    冲年命：日支冲事主年命支  -4  （传统最硬规则；未给年命则跳过）
- 输出候选对比单 HTML：排名 / 日期 / 日柱 / 最佳时辰 / 综合分 / 主课格 / 吉凶神计数 / 一句话理由
用法：
    python3 gen_selection.py --start 2026-11-10 --end 2026-11-23 --activity 开业 [--birth_year 1990]
"""
import sys, os, json, argparse, html, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from liuren import judge
import gen_riketie
from scoring_const import (REL_JI, REL_XIONG, REL_KONGWANG, REL_CHONG,
                           BIFA_JI, BIFA_XIONG, GOOD_TOT, BAD_TOT)

ZHI = ["子","丑","寅","卯","辰","巳","午","未","申","酉","戌","亥"]
SHENGXIAO = ["鼠","牛","虎","兔","龙","蛇","马","羊","猴","鸡","狗","猪"]
CHONG = {"子":"午","丑":"未","寅":"申","卯":"酉","辰":"戌","巳":"亥",
         "午":"子","未":"丑","申":"寅","酉":"卯","戌":"辰","亥":"巳"}
# 时辰 -> 起始 HH:MM
SHICHEN = [("子","23:00"),("丑","01:00"),("寅","03:00"),("卯","05:00"),
           ("辰","07:00"),("巳","09:00"),("午","11:00"),("未","13:00"),
           ("申","15:00"),("酉","17:00"),("戌","19:00"),("亥","21:00")]

def esc(x): return html.escape(str(x))
def zhi_sx(z): return SHENGXIAO[ZHI.index(z)] if z in ZHI else z

ENV_CAT={"岁煞","月煞"}  # 年/月级常驻煞：整月恒定，对"挑日子"无区分力，仅作环境上下文

def score_one(o, birth_year=None):
    sh=o.get("神煞",{}); kg=o.get("课格",[]); dun=o.get("遁干",{})
    rz=o.get("日柱",""); rzhi=rz[-1] if rz else ""
    # 仅日级神煞（支/干/旬煞/其他）参与加减分；年/月级煞单列环境
    s_ji=sum(1 for v in sh.values() if v.get("吉凶")=="吉" and v.get("类别") not in ENV_CAT)
    s_xiong=sum(1 for v in sh.values() if v.get("吉凶")=="凶" and v.get("类别") not in ENV_CAT)
    env_n=sum(1 for v in sh.values() if v.get("类别") in ENV_CAT)
    # 权重统一来自 scoring_const（K5 收口）：与 gen_riketie.score 同源，禁止分散硬编码
    k_ji=sum(REL_JI for x in kg if x.get("吉凶")=="吉")
    k_xiong=sum(REL_XIONG for x in kg if x.get("吉凶")=="凶")
    kong=dun.get("空亡",[])
    s_kong=REL_KONGWANG if rzhi in kong else 0
    s_chong=0; chong_note=""
    if birth_year:
        ym=ZHI[(int(birth_year)-4)%12]
        if rzhi==CHONG.get(ym):
            s_chong=REL_CHONG; chong_note=f"日冲年命(冲{zhi_sx(ym)})"
    # 毕法赋断语（⑧已接出 judge 实算命中）：吉+1 / 凶−1，与引擎口径一致
    bifa=o.get("毕法赋",[]) or []
    bf_ji=sum(1 for x in bifa if x.get("吉凶")=="吉")
    bf_xiong=sum(1 for x in bifa if x.get("吉凶")=="凶")
    # 神煞吉凶为"按名称固定"，数人头法逐日恒定、无区分力 → 不计入排序分（临宫加权属⑧毕法赋）
    total=k_ji+k_xiong+s_kong+s_chong+(bf_ji*BIFA_JI-bf_xiong*BIFA_XIONG)
    pos=[]; neg=[]
    gk="/".join(x["格"] for x in kg if x.get("吉凶")=="吉")
    if gk: pos.append("课体"+gk)
    xk="/".join(x["格"] for x in kg if x.get("吉凶")=="凶")
    if xk: neg.append("犯"+xk)
    if bf_ji or bf_xiong:
        bjn="/".join(x["句"] for x in bifa if x.get("吉凶")=="吉")
        bxn="/".join(x["句"] for x in bifa if x.get("吉凶")=="凶")
        if bjn: pos.append("毕法赋"+bjn)
        if bxn: neg.append("毕法赋"+bxn)
    if s_kong: neg.append("日支落空亡")
    if s_chong: neg.append(chong_note)
    reason=("宜："+("、".join(pos) if pos else "无明显吉象")) + \
           ("；忌："+("、".join(neg) if neg else "无明显凶象"))
    return total, reason, dict(shen_ji=s_ji, shen_xiong=s_xiong, env=env_n,
                               ke_ji=sum(1 for x in kg if x.get("吉凶")=="吉"),
                               ke_xiong=sum(1 for x in kg if x.get("吉凶")=="凶"),
                               bf_ji=bf_ji, bf_xiong=bf_xiong,
                               kong=s_kong, chong=s_chong)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--start",default="2026-11-10")
    ap.add_argument("--end",default="2026-11-23")
    ap.add_argument("--activity",default="开业")
    ap.add_argument("--birth_year",type=int,default=None)
    ap.add_argument("--fuzhu",default="福主")
    ap.add_argument("--shitang",default="某某馆")
    ap.add_argument("--master",default="某先生")
    a=ap.parse_args()

    d0=datetime.date.fromisoformat(a.start); d1=datetime.date.fromisoformat(a.end)
    days=[d0+datetime.timedelta(n) for n in range((d1-d0).days+1)]
    rows=[]
    print(f"扫描 {len(days)} 天 × 12 时辰 = {len(days)*12} 课 …")
    for d in days:
        ds=d.isoformat(); best=None
        for sc,hh in SHICHEN:
            o=judge(ds,hh)
            tot,reason,parts=score_one(o,a.birth_year)
            if best is None or tot>best[0]:
                best=(tot,sc,hh,o,reason,parts)
        tot,sc,hh,o,reason,parts=best
        rz=o.get("日柱","")
        kg_names="/".join(x["格"] for x in o.get("课格",[])) or "无"
        rows.append(dict(date=ds, rz=rz, sc=sc, hh=hh, tot=tot,
                         kg=kg_names, reason=reason, parts=parts))
    rows.sort(key=lambda r:-r["tot"])
    print(f"完成。最优：{rows[0]['date']} {rows[0]['sc']}时 综合分{rows[0]['tot']}")

    # 为前 3 名出具日课贴（红纸交付件），首选嵌入对比单预览
    ties = {}
    for r in rows[:3]:
        tp = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          f'日课贴_{a.activity}_{r["date"]}.html')
        gen_riketie.render_tie(r['date'], r['hh'], a.activity, a.fuzhu,
                               a.birth_year, a.shitang, a.master, out=tp)
        ties[r['date']] = tp
    top_tie = ties[rows[0]['date']]

    # ---- 渲染 HTML ----
    trs=""
    for i,r in enumerate(rows):
        cls="good" if r["tot"]>=GOOD_TOT else ("bad" if r["tot"]<=BAD_TOT else "mid")
        medal = "🥇" if i==0 else ("🥈" if i==1 else ("🥉" if i==2 else f"{i+1}"))
        tie_path = ties.get(r['date'])
        link = f'<a href="{esc(tie_path)}" target="_blank">出帖📜</a>' if tie_path else ''
        trs+=f'''<tr class="{cls}"><td>{medal}</td><td>{esc(r['date'])}</td><td>{esc(r['rz'])}</td>
        <td>{esc(r['sc'])}时({esc(r['hh'])})</td><td><b>{r['tot']}</b></td>
        <td>主课：{esc(r['kg'])}</td><td>课格吉{esc(r['parts']['ke_ji'])}/凶{esc(r['parts']['ke_xiong'])}·毕法赋吉{esc(r['parts']['bf_ji'])}/凶{esc(r['parts']['bf_xiong'])}</td>
        <td class="reason">{esc(r['reason'])}</td><td>{link}</td></tr>'''

    by = f"事主年命 {a.birth_year}（{zhi_sx(ZHI[(a.birth_year-4)%12])}）" if a.birth_year else "未提供年命（冲年命硬规则未启用）"
    top=rows[0]
    now=datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    html_out=f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>择日候选对比单 · {esc(a.activity)}</title>
<style>
*{{box-sizing:border-box}}
body{{font-family:-apple-system,"PingFang SC","Microsoft YaHei",serif;background:#f5efe1;color:#2b2620;margin:0;padding:24px;line-height:1.6}}
.wrap{{max-width:1000px;margin:0 auto}}
header{{border-bottom:3px double #b22222;padding-bottom:12px;margin-bottom:18px}}
h1{{font-size:22px;margin:0 0 4px;color:#8a1f1f}}
.sub{{color:#6b5d4f;font-size:13px}}
.badge{{display:inline-block;font-size:11px;padding:1px 7px;border-radius:9px;margin-left:6px}}
.b-real{{background:#e8f3e8;color:#2e7d32;border:1px solid #b7d9b7}}
.b-todo{{background:#fdeaea;color:#b22222;border:1px solid #e8b5b5}}
table{{width:100%;border-collapse:collapse;font-size:13px;margin-top:8px}}
th,td{{border:1px solid #ece2cd;padding:6px 8px}}
th{{background:#f3ead8;color:#6b5d4f}}
tr.good{{background:#eaf6ea}} tr.bad{{background:#fdeaea}} tr.mid{{background:#fbf7ee}}
.reason{{font-size:12px;color:#4a4136;text-align:left}}
.warn{{background:#fff8e8;border:1px dashed #d9a441;color:#7a5a14;padding:10px 12px;border-radius:6px;font-size:13px;margin:10px 0}}
footer{{color:#8a7d6b;font-size:12px;margin-top:18px;border-top:1px solid #e2d6bf;padding-top:10px}}
</style></head><body><div class="wrap">
<header>
  <h1>择日候选对比单<span class="badge b-real">多日排序</span></h1>
  <div class="sub">事由：<b>{esc(a.activity)}</b> ｜ 候选范围：{esc(a.start)} ~ {esc(a.end)}（{len(days)} 天 × 12 时辰）</div>
  <div class="sub">年命口径：{esc(by)} ｜ 起课：北京时间（未修正真太阳时）</div>
</header>

<div class="warn"><b>★ 首选：{esc(top['date'])} {esc(top['sc'])}时（{esc(top['hh'])}）</b> ｜ 日柱 {esc(top['rz'])} ｜ 综合分 <b>{top['tot']}</b><br>
{esc(top['reason'])}</div>
<iframe src="{esc(top_tie)}" style="width:100%;height:600px;border:1px solid #e2d6bf;border-radius:8px" loading="lazy"></iframe>
<p class="sub">↑ 首选日课贴（红纸交付件，可直接打印）。前三名均已在下方「交付」列出帖，浏览器打开即可打印或转发客户。</p>

<section style="background:#fffdf7;border:1px solid #e2d6bf;border-radius:8px;padding:14px">
<h2 style="font-size:16px;color:#7a3b1a;margin:0 0 6px">候选日排序（综合分降序）</h2>
<table>
<tr><th>排名</th><th>日期</th><th>日柱</th><th>最佳时辰</th><th>综合分</th><th>主课格</th><th>课格/毕法赋</th><th>一句话理由</th><th>交付</th></tr>
{trs}
</table>
<p class="sub" style="margin-top:8px">配色：绿=优先候选 ｜ 红=明显不宜 ｜ 米=中性。分差小者（±2内）实际可互为替代。</p>
</section>

<div class="warn"><b>评分说明（透明可审计的一阶启发式，非最终传统断语）：</b><br>
课程分 = <b>课格</b> 吉+3/凶−3（唯一逐日变化的实算信号，权重最高）+ <b>毕法赋断语</b> 吉+1/凶−1（⑧已接出 judge 实算命中，已编码 19 法）+ <b>日支落空亡</b> −2 + <b>日支冲年命</b> −4（最硬规则）。<br>
<b>神煞不计入排序分</b>：神煞吉凶依"名称固定"，数人头法逐日恒定（实测全程约 4吉/8凶），对挑日无区分力；其"临宫生克加权"属 ⑧毕法赋 范畴，已随毕法赋命中以"句"级参与（吉+1/凶−1），后续可对单句做临宫加权细化。神煞逐日实算结果见单日课报告层⑤。<br>
该分基于<b>课格 + 毕法赋 + 空亡 + 冲煞</b>四项实算信号，<b>未含</b> ⑨分类占（按"{esc(a.activity)}"专项用神）。
毕法赋其余 81 法因需天将情状/年命/行人/月令深浅等人工权衡，依「不臆造」挂待核，不强行判定。接入分类占后评分将更贴传统论断，本报告排序可能微调。所有加减分均可逐日复核。</div>

<footer>
生成于 {now}。本报告为<b>候选筛选辅助</b>，披露分析依据而非必然应验的预言。<br>
边界：① 未修正真太阳时；② 未接年命/行年时相关硬规则不启用；③ 神煞/课格吉凶为传统通行口径，属玄学经验范畴，系统保证口径正统、计算无误、出处可查，不担保结果应验。
</footer>
</div></body></html>"""

    out=os.path.join(os.path.dirname(os.path.abspath(__file__)), "择日候选对比单_样例.html")
    with open(out,"w",encoding="utf-8") as f: f.write(html_out)
    print("已生成：",out)

if __name__=="__main__":
    main()
