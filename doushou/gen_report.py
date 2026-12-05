#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
单日课报告（择日披露单）原型生成器
- 数据全部来自 api/liuren.py 的 judge() 实算输出，不硬编码吉凶结论
- 借鉴成熟择日软件交付亮点：
    ① 分层披露（基础事实 / 课格 / 神煞 / 贵人 / 待补断语 ）
    ② 验算可审计（每节标注数据来源；底部「推演链路」展示关键计算）
    ③ 冲煞硬规则（日支六冲生肖，择日最硬约束）
- 待补层（毕法赋 / 分类占按事 / 多日对比）明确标注，不假装已实现
用法：
    python3 gen_report.py --date 2026-11-15 --hour 08:00 --activity 开业
输出：
    /workspace/单日课报告_样例.html
"""
import sys, os, json, argparse, html, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from liuren import judge

# 地支 ↔ 生肖 / 六冲
ZHI = ["子","丑","寅","卯","辰","巳","午","未","申","酉","戌","亥"]
SHENGXIAO = ["鼠","牛","虎","兔","龙","蛇","马","羊","猴","鸡","狗","猪"]
CHONG = {"子":"午","丑":"未","寅":"申","卯":"酉","辰":"戌","巳":"亥",
         "午":"子","未":"丑","申":"寅","酉":"卯","戌":"辰","亥":"巳"}

def esc(x): return html.escape(str(x))

def jx(v):  # 吉凶 -> css class
    v = str(v)
    if v in ("吉","吉神"): return "good"
    if v in ("凶","凶神"): return "bad"
    return "mid"

def zhi_shengxiao(z):
    return SHENGXIAO[ZHI.index(z)] if z in ZHI else z

def build(o, activity):
    date = o.get("日期",""); hour=o.get("占时",""); rz=o.get("日柱","")
    rzhi = rz[-1] if rz else ""
    chong_zhi = CHONG.get(rzhi,""); chong_sx = zhi_shengxiao(chong_zhi)
    yue = o.get("yue_ling","")
    sk = o.get("四课",[]); chuan=o.get("三传",{}); liuqin=o.get("六亲",{})
    dun=o.get("遁干",{}); tp=o.get("天地盘",{}); guiren=o.get("贵人",{})
    sh=o.get("神煞",{}); kg=o.get("课格",[])

    # ---- 神煞按类别分组 ----
    order=["岁煞","月煞","季煞","干煞","支煞","旬煞","其他"]
    groups={}
    for n,v in sh.items():
        cat=v.get("类别","其他")
        groups.setdefault(cat,[]).append((n,v))
    sh_html=""
    for cat in order:
        if cat not in groups: continue
        chips="".join(
            f'<span class="chip {jx(v.get("吉凶"))}">{esc(n)}·落{esc(v.get("落支"))}</span>'
            for n,v in groups[cat])
        sh_html+=f'<div class="group"><div class="gtitle">{esc(cat)}</div><div class="chips">{chips}</div></div>'

    # ---- 四课表 ----
    sk_rows=""
    for k in sk:
        sk_rows+=f'<tr><td>{esc(k.get("课"))}</td><td>{esc(k.get("阴阳"))}</td>' \
                 f'<td>{esc(k.get("下神"))}⊕{esc(k.get("上神"))}</td>' \
                 f'<td>临{esc(k.get("临"))}</td><td class="muted">{esc(k.get("释",""))}</td></tr>'

    # ---- 课格卡 ----
    kg_html="".join(
        f'<div class="card {jx(x.get("吉凶"))}"><div class="ct"><b>{esc(x.get("格"))}</b>'
        f'<span class="tag">{esc(x.get("吉凶"))}</span></div>'
        f'<div class="cx">{esc(x.get("释义",""))}</div></div>' for x in kg)

    # ---- 贵人十二神盘 ----
    tian = tp.get("天盘",{}) if isinstance(tp,dict) else {}
    tj = guiren.get("tian_jiang",{}) if isinstance(guiren,dict) else {}
    gp_rows=""
    for z in ZHI:
        tz = tian.get(z,z); god=tj.get(z,"")
        mark = ' class="hl"' if god=="贵人" else ""
        gp_rows+=f'<tr{mark}><td>{esc(z)}</td><td>{esc(tz)}</td><td>{esc(god)}</td></tr>'

    # ---- 六亲（四课六亲） ----
    fq = liuqin.get("四课六亲",[]) if isinstance(liuqin,dict) else []
    lq_rows="".join(f'<tr><td>第{esc(x.get("课","?"))}课</td><td>{esc(x.get("上神"))}</td>'
                    f'<td>{esc(x.get("六亲"))}</td></tr>' for x in fq)

    # ---- 遁干 ----
    san_dun = dun.get("三传遁干",{}) if isinstance(dun,dict) else {}
    san_dun_s = " · ".join(f'{esc(k)}→{esc(v)}' for k,v in (san_dun.items() if isinstance(san_dun,dict) else [])) or "—"
    kong = dun.get("空亡",[]) if isinstance(dun,dict) else []
    kong_s = ("".join(f'空{esc(x)} ' for x in kong)) or "无"

    # ---- 毕法赋断语（接出 judge 实算命中） ----
    bifa = o.get("毕法赋", []) or []
    if bifa:
        bf_cards = "".join(
            f'<div class="card {jx(x.get("吉凶"))}"><div class="ct"><b>第{esc(x.get("法号","?"))}法 · {esc(x.get("句"))}</b>'
            f'<span class="tag">{esc(x.get("吉凶"))}</span></div>'
            f'<div class="cx">{esc(x.get("全文",""))}</div></div>' for x in bifa)
        bf_html = f'<p class="muted">共触发 <b>{len(bifa)}</b> 条。每条含原文+吉凶+法号，出处详见《六壬大全·毕法赋》。</p>{bf_cards}'
    else:
        bf_html = '<div class="warn">本日课传未触发已编码的毕法赋条目（已编码 {19} 法；其余依「不臆造」挂待核，不强行判定）。</div>'

    # ---- 推演链路（验算） ----
    trace = [
        ("日柱", rz),
        ("月将", yue),
        ("旬首 / 空亡", f'{esc(dun.get("旬首","—"))} / {kong_s}'),
        ("发用(初传)", esc(chuan.get("三传",["—"])[0]) if chuan.get("三传") else "—"),
        ("宗门 / 课体", f'{esc(chuan.get("宗门","—"))} / {esc(chuan.get("课体","—"))}'),
        ("三传", "→".join(esc(x) for x in chuan.get("三传",[]))),
        ("贵人", f'{esc(guiren.get("贵人之支","—"))}（{esc(guiren.get("昼夜","—"))}{esc(guiren.get("顺逆","—"))}）'),
        ("命中课格", "、".join(esc(x.get("格")) for x in kg) or "无"),
    ]
    trace_html="".join(f'<div class="trace-row"><span class="tk">▸ {esc(k)}</span><span class="tv">{esc(v)}</span></div>' for k,v in trace)

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>六壬择日披露单 · {esc(activity)}</title>
<style>
*{{box-sizing:border-box}}
body{{font-family:-apple-system,"PingFang SC","Microsoft YaHei",serif;background:#f5efe1;color:#2b2620;margin:0;padding:24px;line-height:1.6}}
.wrap{{max-width:920px;margin:0 auto}}
header{{border-bottom:3px double #b22222;padding-bottom:12px;margin-bottom:18px}}
h1{{font-size:22px;margin:0 0 4px;color:#8a1f1f}}
.sub{{color:#6b5d4f;font-size:13px}}
.badge{{display:inline-block;font-size:11px;padding:1px 7px;border-radius:9px;margin-left:6px;vertical-align:middle}}
.b-real{{background:#e8f3e8;color:#2e7d32;border:1px solid #b7d9b7}}
.b-todo{{background:#fdeaea;color:#b22222;border:1px solid #e8b5b5}}
section{{background:#fffdf7;border:1px solid #e2d6bf;border-radius:8px;padding:14px 16px;margin:12px 0;box-shadow:0 1px 2px rgba(0,0,0,.04)}}
.verdict-box{{background:#fffdf7;border:2px solid #b22222;border-radius:8px;padding:14px 16px;margin:12px 0;box-shadow:0 1px 2px rgba(0,0,0,.04)}}
.v-main{{font-size:18px;margin:4px 0 8px}}
.v-tag{{display:inline-block;font-size:16px;padding:2px 12px;border-radius:14px;margin-right:8px;font-weight:bold}}
.v-tag.good{{background:#eaf6ea;color:#1b7a2e}}
.v-tag.bad{{background:#fdeaea;color:#b22222}}
.v-tag.mid{{background:#f1ece2;color:#6b5d4f}}
.v-reasons{{margin:6px 0 4px;padding-left:18px;font-size:13px;color:#4a4136}}
.v-reasons li{{margin:2px 0}}
h2{{font-size:16px;margin:0 0 10px;color:#7a3b1a;border-left:4px solid #b22222;padding-left:8px}}
.muted{{color:#9a8c79;font-size:12px}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th,td{{border:1px solid #ece2cd;padding:5px 8px;text-align:center}}
th{{background:#f3ead8;color:#6b5d4f}}
tr.hl{{background:#fff3cd;font-weight:bold}}
.chip{{display:inline-block;font-size:12px;padding:2px 8px;margin:2px;border-radius:10px;border:1px solid}}
.good{{background:#eaf6ea;color:#1b7a2e;border-color:#b7d9b7}}
.bad{{background:#fdeaea;color:#b22222;border-color:#e8b5b5}}
.mid{{background:#f1ece2;color:#6b5d4f;border-color:#d8cdb6}}
.card{{border:1px solid #e2d6bf;border-radius:6px;padding:8px 10px;margin:6px 0}}
.card.good{{border-left:4px solid #2e7d32}}
.card.bad{{border-left:4px solid #b22222}}
.card.mid{{border-left:4px solid #b8884a}}
.ct{{font-size:14px}}.tag{{font-size:11px;margin-left:6px}}.cx{{font-size:13px;color:#4a4136;margin-top:3px}}
.group{{margin:6px 0}}.gtitle{{font-size:12px;color:#7a3b1a;font-weight:bold;margin-bottom:3px}}
.chips{{line-height:2}}
.warn{{background:#fff8e8;border:1px dashed #d9a441;color:#7a5a14;padding:10px 12px;border-radius:6px;font-size:13px}}
.trace-row{{display:flex;gap:10px;font-size:13px;padding:2px 0;border-bottom:1px dotted #e2d6bf}}
.tk{{color:#7a3b1a;min-width:120px;font-weight:bold}}
footer{{color:#8a7d6b;font-size:12px;margin-top:18px;border-top:1px solid #e2d6bf;padding-top:10px}}
details{{margin-top:8px}}
</style></head><body><div class="wrap">
<header>
  <h1>六壬择日披露单<span class="badge b-real">实算可复核</span></h1>
  <div class="sub">事由：<b>{esc(activity)}</b> ｜ 公历 {esc(date)} {esc(hour)} ｜ 日柱 {esc(rz)} ｜ 月将 {esc(yue)}</div>
  <div class="sub">起课口径：北京时间（<b>未修正真太阳时</b>）；未接入年命/行年（维度分按缺失跳过）</div>
</header>

<section class="verdict-box">
  <h2>综合判定<span class="badge b-real">实算·三系统矩阵裁决</span></h2>
  <div class="v-main"><span class="v-tag {jx(o.get('verdict',{}).get('判定','平'))}">{esc(o.get('verdict',{}).get('判定','平'))}</span> 评分 <b>{esc(o.get('verdict',{}).get('评分',0))}</b></div>
  <ul class="v-reasons">{''.join(f'<li>{esc(r)}</li>' for r in o.get('verdict',{}).get('理由',[]))}</ul>
  <p class="muted">{esc(o.get('verdict',{}).get('边界',''))}</p>
</section>

<section>
  <h2>① 冲煞（择日最硬规则）</h2>
  <div class="warn">本日 {esc(rzhi)} 日，<b>冲 {esc(chong_sx)}（{esc(chong_zhi)}）</b>。
  属{esc(chong_sx)}之人或事主年支为{esc(chong_zhi)}者，此日行事需格外谨慎（传统口径"日冲年，事难圆"）。</div>
</section>

<section>
  <h2>② 四课（八字结构）<span class="badge b-real">实算</span></h2>
  <table><tr><th>课</th><th>阴阳</th><th>干支⊕上神</th><th>临宫</th><th>释</th></tr>{sk_rows}</table>
</section>

<section>
  <h2>③ 三传（发用走向）<span class="badge b-real">实算</span></h2>
  <p>宗门（发传法）：<b>{esc(chuan.get('宗门','—'))}</b> ｜ 课体：<b>{esc(chuan.get('课体','—'))}</b></p>
  <p>三传：<b>{' → '.join(esc(x) for x in chuan.get('三传',[]))}</b></p>
  <p class="muted">裁断：{esc(chuan.get('裁断',''))}</p>
</section>

<section>
  <h2>④ 课格（本课格局）<span class="badge b-real">实算·含《六壬大全》释义</span></h2>
  {kg_html}
</section>

<section>
  <h2>⑤ 神煞（岁/月/干/支/旬煞）<span class="badge b-real">实算·33项</span></h2>
  {sh_html}
  <p class="muted">说明：神煞吉凶依《六壬大全》通行口径，落支为神煞所临地盘宫位。</p>
</section>

<section>
  <h2>⑥ 贵人十二神盘<span class="badge b-real">实算</span></h2>
  <table><tr><th>地盘</th><th>天盘</th><th>所乘神将</th></tr>{gp_rows}</table>
  <p class="muted">贵人取法：{esc(guiren.get('昼夜','—'))}贵 · {esc(guiren.get('顺逆','—'))}行 · 日干 {esc(guiren.get('日干','—'))}</p>
</section>

<section>
  <h2>⑦ 六亲 / 遁干<span class="badge b-real">实算</span></h2>
  <table><tr><th>课</th><th>上神</th><th>六亲</th></tr>{lq_rows}</table>
  <p>旬首：<b>{esc(dun.get('旬首','—'))}</b> ｜ 空亡：<b>{kong_s}</b></p>
  <p>三传遁干：{san_dun_s}</p>
</section>

<section>
  <h2>⑧ 毕法赋断语<span class="badge b-real">实算·已编码 {esc(len(bifa))} 法命中</span></h2>
  {bf_html}
  <p class="muted">说明：当前已编码 19 法（依《六壬大全》可机判事实触发），其余 81 法因需天将情状/年命/行人/月令深浅等人工权衡，依「不臆造」挂待核，不强行判定。评分含毕法赋吉+1/凶−1（见底部 verdict）。</p>
</section>

<section>
  <h2>⑨ 分类占（按「{esc(activity)}」专项）<span class="badge b-todo">待串联</span></h2>
  <div class="warn">引擎已有 fenlei_zhan 模块（求财/婚姻/出行/疾病/求官 5 类），但 judge 输出未串联本层。
  完善后此处将针对"{esc(activity)}"给出用神旺衰、救应与专项宜忌（如开业看青龙/财爻/日干）。</div>
</section>

<section>
  <h2>⑩ 多日对比择吉（候选排序）<span class="badge b-todo">待建</span></h2>
  <div class="warn">当前仅能"看一天"。完善后输入日期范围+事由，系统批量起课、按神煞/毕法赋/分类占加权排序，
  输出候选日表（每日评分+主课格+一句话结论），最优排前——这才是"择日"的核心。</div>
</section>

<section>
  <h2>推演链路（验算·可审计）</h2>
  <details open><summary style="cursor:pointer;color:#7a3b1a">点开/收起关键计算步骤</summary>
  {trace_html}
  </details>
</section>

<footer>
  本报告由大六壬引擎实算生成（{now}）。披露的是<b>分析过程与依据</b>，非<b>必然应验</b>的预言。<br>
  边界：① 起课用北京时间，未修正真太阳时，东西经偏差可能差一个时辰；② 未接入年命/行年，相关课格暂不参与；
  ③ 神煞/课格吉凶为传统通行口径，属玄学经验范畴，本系统保证"口径正统、计算无误、出处可查"，不担保结果应验。
</footer>
</div></body></html>"""

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--date",default="2026-11-15")
    ap.add_argument("--hour",default="08:00")
    ap.add_argument("--activity",default="开业")
    a=ap.parse_args()
    o=judge(a.date,a.hour)
    html_out=build(o,a.activity)
    out=os.path.join(os.path.dirname(os.path.abspath(__file__)), "单日课报告_样例.html")
    with open(out,"w",encoding="utf-8") as f: f.write(html_out)
    print(f"已生成：{out}")
    print(f"  事由={a.activity} 日期={a.date} {a.hour} 日柱={o.get('日柱')} 课格={[x.get('格') for x in o.get('课格',[])]} 神煞={len(o.get('神煞',{}))}项")

if __name__=="__main__":
    main()
