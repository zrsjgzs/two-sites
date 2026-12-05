# -*- coding: utf-8 -*-
"""日课贴生成器 —— 输出民间日馆馆贴（福寿双全红纸格式），用本引擎真实数据出帖。

馆贴结构（据《协纪辨方书》卷十一铺注条例与市面日馆红纸样本）：
  福寿双全 / 万福之源 标题 → 乾造/坤造（事主四柱）→ 用事日课四柱 → 课体吉神叠加 →
  吉时冲煞 → 坐山立向（风水）→ 各法批语（分工合作）→ 协纪总评（顾问）→ 落款。

裁决权威来源：hecan 两级制裁决（final_verdict）—— 协纪六档等第作顾问参诊意见，
各师傅（六壬/斗首/参诊队）同列参诊输入；铁律否决（如月忌）为资格线，一票否决且不进评分。
六壬课体仅作「课理参考」展示，不再独立定夺。
诚实边界：本帖为六壬 / 五术法口径，与「正五行择日」(夫星/天嗣/紫白) 不同流派，不混用不臆造。
用法：python3 gen_riketie.py --date 2026-09-21 --hour 16:00 --activity 开业 \
      --fuzhu 王先生 [--birth_year 1990] [--shitang 某某馆] [--master 某先生] [--shan 艮] \
      [--template 民事|婚娶|风水] [--qian_zao "甲子年…"] [--kun_zao "乙丑年…"]
"""
import sys, os, json, argparse, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sxtwl
from liuren import judge

GAN = '甲乙丙丁戊己庚辛壬癸'
ZHI12 = '子丑寅卯辰巳午未申酉戌亥'
SX = '鼠牛虎兔龙蛇马羊猴鸡狗猪'
CHONG = {'子':'午','午':'子','丑':'未','未':'丑','寅':'申','申':'寅','卯':'酉','酉':'卯','辰':'戌','戌':'辰','巳':'亥','亥':'巳'}
SHICHEN = [('子',23,1,'夜十一点至凌晨一点'),('丑',1,3,'凌晨一点至三点'),('寅',3,5,'清晨三点至五点'),
           ('卯',5,7,'清晨五点至七点'),('辰',7,9,'上午七点至九点'),('巳',9,11,'上午九点至十一点'),
           ('午',11,13,'中午十一点至一点'),('未',13,15,'下午一点至三点'),('申',15,17,'下午三点至五点'),
           ('酉',17,19,'傍晚五点至七点'),('戌',19,21,'晚上七点至九点'),('亥',21,23,'晚上九点至十一点')]
CN_NUM = '〇一二三四五六七八九十'

def esc(s): return str(s).replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')

def lnum(n):
    if n <= 10: return CN_NUM[n]
    if n < 20: return '十' + (CN_NUM[n-10] if n > 10 else '')
    return CN_NUM[n//10] + '十' + (CN_NUM[n%10] and CN_NUM[n%10] or '')

def lunar_str(d):
    y, m, day = d.getLunarYear(), d.getLunarMonth(), d.getLunarDay()
    leap = '闰' if d.isLunarLeap() else ''
    return f'{y}年{leap}{lnum(m)}月{lnum(day) if day>10 else CN_NUM[day] if day<=10 else lnum(day)}日'

def shichen_of(hour):
    h = int(hour.split(':')[0])
    if h >= 23: h -= 24
    for name, a, b, plain in SHICHEN:
        if a <= h < b:
            return name, plain
    return '子', SHICHEN[0][3]

def four_pillars(date, hour):
    y, m, dd = map(int, date.split('-'))
    d = sxtwl.fromSolar(y, m, dd)
    hh = int(hour.split(':')[0])
    hTG = d.getHourGZ(hh)
    def s(t): return GAN[t.tg] + ZHI12[t.dz]
    return s(d.getYearGZ()), s(d.getMonthGZ()), s(d.getDayGZ()), s(hTG), lunar_str(d)

def score(o, birth_year=None):
    """透明评分：基准60；课格吉+8/凶−8；日支落空亡−5；日冲年命−10。脚注公示。
    权重常量统一来自 scoring_const（K5 收口，禁止分散硬编码）。
    注意：本分仅「六壬课体分（参考）」，非综合权威裁决，切勿与 hecan 综合推荐度混称。"""
    from scoring_const import BASE, JI, XIONG, KONGWANG, CHONG_PENALTY, CLAMP_LO, CLAMP_HI
    kg = o.get('课格', []); dun = o.get('遁干', {})
    rz = o.get('日柱', ''); rzhi = rz[-1] if rz else ''
    n_ji = sum(1 for x in kg if x.get('吉凶') == '吉')
    n_xg = sum(1 for x in kg if x.get('吉凶') == '凶')
    sc = BASE + n_ji*JI - n_xg*XIONG
    kong = dun.get('空亡', [])
    if isinstance(kong, str): kong = [kong]
    if rzhi in kong: sc -= KONGWANG
    chong_note = ''
    if birth_year:
        yz = ZHI12[(int(birth_year)-4) % 12]
        if rzhi == CHONG[yz]:
            sc -= CHONG_PENALTY; chong_note = f'日冲年命（冲{SX[(int(birth_year)-4)%12]}）'
    sc = max(CLAMP_LO, min(CLAMP_HI, sc))
    if sc >= 75: verdict = '大吉'
    elif sc >= 55: verdict = '中吉'
    else: verdict = '慎用·建议改期'
    return sc, verdict, n_ji, n_xg, chong_note

def _sanitize_jiuchou(text):
    """源数据九丑释义有误（混入八专丁卯丁酉、且统称「丑日」），展示层按《六壬大全》正典订正。"""
    if '九丑' in text:
        return '九丑课（戊子、戊午、壬子、壬午、乙卯、乙酉、辛卯、辛酉、己卯、己酉十日，主祸乱不顺）'
    return text

def parse_bazi(s):
    """把「丙子 庚寅 甲子 丙寅」或 JSON {"年柱":..,"月柱":..,"日柱":..,"时柱":..} 解析为 hecan 所需 bazi 字典。"""
    if not s:
        return None
    s = str(s).strip()
    try:
        d = json.loads(s)
        if isinstance(d, dict) and d.get('年柱') and d.get('日柱'):
            return d
    except Exception:
        pass
    toks = s.split()
    if len(toks) == 4 and all(len(t) == 2 for t in toks):
        return {'年柱': toks[0], '月柱': toks[1], '日柱': toks[2], '时柱': toks[3]}
    return None

def render_tie(date, hour, activity, fuzhu, birth_year=None, shitang='某某馆', master='某先生',
               out=None, shan=None, template='民事', qian_zao=None, kun_zao=None, bazi=None):
    """生成单张日课贴 HTML（民间馆贴格式）。out 给定则写文件，返回 (out_path, meta, html)。
    裁决权威：hecan 两级制（协纪六档等第仲裁收口，铁律最上）；协纪总评写入每张贴内。
    六壬课体仅作课理参考，不独立定夺。"""
    yz, mz, rz, tz, lunar = four_pillars(date, hour)
    o = judge(date, hour)
    rzhi = rz[-1]
    sc_name, plain = shichen_of(hour)

    # —— 权威裁决：hecan（主法为体·协纪顾问，铁律最上）——
    from hecan import judge_candidate
    he = judge_candidate(date, scene=activity, hour=hour, birth_year=birth_year, shan=shan, bazi=bazi)
    fv = he.get('final_verdict', {}) or {}
    verdict = fv.get('终选') or he.get('等级') or '参考'      # 否决/排除/推荐/可用/参考
    vetoes = fv.get('铁律否决') or []
    _VMAP = {'否决': '不可用', '排除': '不宜用', '推荐': '大吉可用', '可用': '可用', '参考': '可用·参考'}
    verdict_word = _VMAP.get(verdict, '参考')

    # —— 协纪神煞（吉神/凶煞/建除）+ 协纪总评（顾问）——
    month_zhi = None
    xj = {'吉神': [], '凶煞': [], '建除': ''}
    try:
        from dingju import dingju as _dj
        from xieji_shensha import compute_day_shensha as _xjsha
        month_zhi = _dj(date, hour)['月建']['月支']
        xj = _xjsha(month_zhi, rz) or xj
    except Exception:
        pass
    xj_ji = xj.get('吉神', []) or []
    xj_xiong = xj.get('凶煞', []) or []
    xj_jc = xj.get('建除', '') or ''
    # 协纪六档等第顾问参诊：优先取 hecan 已算结果，保证与全系统同源
    xj_zp = he.get('协纪总评') or fv.get('协纪灵魂') or {}
    if not xj_zp:
        try:
            from xieji_grade import arbitrate as _xj_arb
            yg = yz[0] if len(yz) >= 1 else None
            xj_zp = _xj_arb(month_zhi, list(xj_ji) + list(xj_xiong) + ([xj_jc + '日'] if xj_jc else []), yg, rz)
        except Exception:
            xj_zp = {}
    dd = xj_zp.get('等第名', '—')
    yude = xj_zp.get('遇德')
    qu = xj_zp.get('取舍', '—')
    zx = xj_zp.get('终选', '—')
    dejie = xj_zp.get('德神解凶', '')

    # —— 六壬课体分（参考，非综合权威）——
    sc, _, n_ji, n_xg, chong_note = score(o, birth_year)
    wangjin = f'日冲{CHONG[rzhi]}，属{SX[ZHI12.index(CHONG[rzhi])]}者届时勿近'
    if chong_note: wangjin += '；' + chong_note
    year_ming = f'{int(birth_year)}年（属{SX[(int(birth_year)-4) % 12]}）' if birth_year else ''
    lunar_noyear = lunar.split('年', 1)[1] if '年' in lunar else lunar

    kg = o.get('课格', [])
    ji_items = [f'{x["格"]}（{x.get("释义","")}）' for x in kg if x.get('吉凶') == '吉']
    xiong_items = [f'{x["格"]}（{x.get("释义","")}）' for x in kg if x.get('吉凶') == '凶']
    bifa = o.get('毕法赋', []) or []
    ji_items += [f'{x["句"]}' for x in bifa if x.get('吉凶') == '吉']
    xiong_items += [f'{x["句"]}' for x in bifa if x.get('吉凶') == '凶']
    xiong_items = [_sanitize_jiuchou(i) for i in xiong_items]
    sanchuan = o.get('三传', {})
    chuan = sanchuan.get('三传') if isinstance(sanchuan, dict) else sanchuan
    fa = sanchuan.get('宗门', '') if isinstance(sanchuan, dict) else ''

    # —— 事主四柱（乾造/坤造）× 用事日课四柱 ——
    if template == '婚娶':
        zao_title = '万福之源'
        zao_lines = []
        if qian_zao: zao_lines.append(f'乾造（新郎）：{esc(qian_zao)}')
        if kun_zao: zao_lines.append(f'坤造（新娘）：{esc(kun_zao)}')
        if not zao_lines:
            zao_lines.append('乾造/坤造：（事主四柱未提供，仅列用事日课四柱）')
    elif template == '风水':
        zao_title = '福寿双全'
        zao_lines = [f'坐山（太极点）：{esc(shan)}（二十四山）' if shan else '坐山（太极点）：（未提供）']
    else:
        zao_title = '福寿双全'
        zao_lines = []
        if qian_zao: zao_lines.append(f'福主造：{esc(qian_zao)}')
        else: zao_lines.append(f'福主：{esc(fuzhu)}' + (f'（{esc(year_ming)}）' if year_ming else ''))
        if kun_zao: zao_lines.append(f'坤造：{esc(kun_zao)}')

    # 太极点（论吉凶的中心，手工择日第 1 步·立极）
    if template == '风水':
        _tj = f'坐山 {esc(shan)}（二十四山）' if shan else '坐山（未提供）'
    elif template == '婚娶':
        _tj = '新娘四柱（女命=太极点）' + (f'（{esc(kun_zao or qian_zao or fuzhu)}）' if (kun_zao or qian_zao) else '（未提供）')
    else:
        _tj = '福主四柱（太极点）' + (f'（{esc(fuzhu)}·{esc(year_ming)}）' if year_ming else f'（{esc(fuzhu)}）')

    # 课体吉神叠加
    ke_ti_parts = ([xj_jc + '日'] if xj_jc else []) + [g for g in xj_ji[:6]]
    ke_ti = ' + '.join(esc(g) for g in ke_ti_parts) if ke_ti_parts else '（当日无显著吉神叠加）'

    # 各法批语（分工合作）
    liuren_txt = (f'六壬课体：三传{"、".join(esc(c) for c in chuan) if chuan else "—"}（发用：{esc(fa)}）。'
                  f'吉象：{("　".join(esc(i) for i in ji_items) if ji_items else "无明显吉课格")}；'
                  f'凶象：{("　".join(esc(i) for i in xiong_items) if xiong_items else "无明显凶课格")}')
    canzhen_keys = ('天德', '月德', '天德合', '月德合', '廿八', '紫白', '三合', '六合', '天喜', '岁德')
    canzhen = '、'.join(esc(g) for g in xj_ji if any(k in g for k in canzhen_keys)) or '（天月德/廿八宿/紫白等参诊项详见协纪神煞）'

    # —— 评课总结（福主面向批语）——
    if verdict == '否决':
        piyu = ('本日经本堂【五术法两级制裁决】判定为「不可用」：犯铁律「'
                + '、'.join(vetoes) + '」。铁律为择日资格线，纵有吉神临日亦不救，断不可用于'
                + activity + '。请另择非月忌、非黑道之吉日，本堂可代为重课。')
    elif verdict == '排除':
        piyu = '本日主法判定为凶，不建议用于' + activity + '，宜改期另择。'
    else:
        piyu = ('本日经裁决可用（' + verdict_word + '），仍请结合实际谨慎择时；'
                '吉凶属传统经验范畴，不担保应验。')

    # 协纪总评块（顾问）
    xj_lines = [
        f'六档等第：{esc(dd)}',
        f'遇德：{"是" if yude else "否"}' + (f'（{esc(dejie)}）' if dejie else '') + f' → 取舍：{esc(qu)}',
        f'终选（取日课贴五值）：{esc(zx)}',
    ]
    if xj_zp.get('命中条目'):
        xj_lines.append('命中凶煞等第：' + '；'.join(
            f'{esc(h.get("凶煞"))}→等第{esc(str(h.get("等第")))}' for h in xj_zp['命中条目'][:6]))

    zhuan = (f'谨择 公历{date.replace("-","年",1).replace("-","月",1)}日 '
             f'农历{lunar_noyear} {sc_name}时，为{activity}用事日课。')
    veto_line = ('铁律否决：<span class="v">{0}</span>'.format(esc('、'.join(vetoes)))) if vetoes else ''
    score_note = (f'六壬课体分（参考，非裁决）：{sc}分（基准60＋吉格×8－凶格×8－空亡5－冲年命10，限10～98，公式公开可复核）。'
                  f'综合推荐度（hecan）：{esc(str(he.get("综合推荐度")))}。')

    zao_html = '<br>'.join(zao_lines)
    batch_html = (f'<div class="sec"><h3>各法批语（分工合作）</h3>'
                  f'<p><b>正五行（太极点论吉凶）</b>：'
                  + ('风水以坐山 ' + esc(shan) + ' 为太极点论吉凶；补龙扶山相主。' if shan
                     else '民事以福主四柱为太极点论吉凶；补龙扶山相主。')
                  + f'</p><p><b>大六壬 / 斗首（主法参诊）</b>：{esc(liuren_txt)}</p>'
                  f'<p><b>参诊队（天月德·廿八宿·紫白等）</b>：{canzhen}</p></div>')
    xj_html = ('<div class="sec"><h3>协纪总评（顾问意见）</h3>'
               + '<br>'.join(xj_lines) + '</div>')

    html = f'''<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"><!-- 2026-11-05 补viewport：真机窄屏不再按980宽缩放，见《界面体验体检_2026-11-05》P0 -->
<title>日课贴·{esc(activity)}</title><style>
body{{background:#f2ece0;margin:0;padding:24px;font-family:"Kaiti SC","STKaiti","KaiTi",serif}}
.tie{{position:relative;max-width:640px;margin:0 auto;background:#c8161d;color:#f7e6b8;
padding:30px 26px 24px;box-shadow:0 4px 18px rgba(0,0,0,.35)}}
.tie:before{{content:"";position:absolute;inset:10px;border:3px solid #f7d774;pointer-events:none}}
.hall{{text-align:center;font-size:28px;color:#f7d774;letter-spacing:8px;margin:2px 0 8px}}
.ftitle{{text-align:center;font-size:24px;color:#fff;font-weight:bold;letter-spacing:6px;margin:0 0 6px}}
.theme{{text-align:center;font-size:22px;color:#fff;font-weight:bold;letter-spacing:3px;
background:#a90f14;border:1px solid #f7d774;margin:0 0 12px;padding:6px 0}}
.grid{{display:flex;gap:14px}}
.col{{flex:1}}
.side{{writing-mode:vertical-rl;font-size:20px;letter-spacing:6px;color:#ffe9a8;background:#a90f14;
border:1px solid #f7d774;padding:14px 10px;text-align:center}}
.zao{{text-align:center;font-size:15px;color:#ffe9a8;line-height:1.9;margin:8px 0;letter-spacing:1px}}
.nm{{text-align:center;font-size:14.5px;color:#ffe9a8;margin:0 0 10px;letter-spacing:1px}}
.main{{background:#a90f14;border:1px solid #f7d774;padding:12px 16px;font-size:16.5px;line-height:1.9}}
.main .v{{color:#ffe14d;font-weight:bold}}
.sec{{margin-top:12px;font-size:15px;line-height:1.85}}
.sec h3{{color:#ffe14d;font-size:16px;margin:0 0 4px;border-bottom:1px dashed #f7d77466;padding-bottom:3px}}
.sec.soul{{background:#a90f14;border:1px solid #f7d774;padding:10px 14px}}
.sec.soul h3{{color:#ffe14d}}
.sec p{{margin:4px 0}}
.foot{{margin-top:18px;font-size:12.5px;line-height:1.8;color:#f2d9a0}}
.warn{{color:#ffd24d;font-weight:bold}}
@media print{{body{{background:#fff;padding:0}} .tie{{box-shadow:none}}}}
</style></head><body><div class="tie">
<div class="hall">{esc(shitang)}</div>
<div class="ftitle">{esc(zao_title)}</div>
<div class="theme">{esc(activity)}用事日课</div>
<div class="grid">
<div class="side">福主 {esc(fuzhu)} · {esc(activity)}择吉课</div>
<div class="col">
<div class="zao">{zao_html}</div>
<div class="nm">用事日课四柱：年 {yz}　月 {mz}　日 {rz}　时 {tz}（{esc(lunar)}）</div>
<div class="nm">太极点：{_tj}</div>
<div class="main">{esc(zhuan)}<br>
本日裁决：<span class="v">{esc(verdict_word)}</span>（协纪顾问参诊：{esc(verdict)}）{('<br>'+veto_line) if veto_line else ''}</div>
<div class="sec"><h3>课体吉神叠加 · 吉时冲煞</h3>{ke_ti}<br>
吉时：{esc(sc_name)}时（{esc(hour)}）　冲煞：{esc(wangjin)}</div>
{batch_html}
{xj_html}
<div class="sec"><h3>评课总结</h3>{esc(piyu)}</div>
<div class="foot">{score_note}<br>
课体吉凶与毕法赋断语出自《六壬大全》；协纪六档等第仲裁依据《协纪辨方书》卷十一铺注条例；判定过程可复核（推演链路见配套单日课报告）。<br>
<span class="warn">此日课为浅见仅供参考，请高明先生明鉴；吉凶属传统经验范畴，不担保应验，用事后一切与本堂无关。</span><br>
{esc(shitang)}　{esc(master)} 具浅见　·　出具日期 {datetime.date.today().isoformat()}（农历{lunar}）</div>
</div></div></div></body></html>'''
    meta = dict(pillars=f'{yz} {mz} {rz} {tz}', lunar=lunar, score=sc, verdict=verdict_word,
                hecan_verdict=verdict, 协纪等第=dd, 协纪取舍=qu, 协纪终选=zx,
                n_ji=n_ji, n_xg=n_xg, wangjin=wangjin, shichen=sc_name)
    if out:
        open(out, 'w', encoding='utf-8').write(html)
    return out, meta, html

def build(args):
    out = args.out or os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        f'日课贴_{args.activity}_{args.date}.html')
    bz = parse_bazi(args.bazi)
    path, meta, _ = render_tie(args.date, args.hour, args.activity, args.fuzhu,
                               args.birth_year, args.shitang, args.master, out,
                               shan=args.shan, template=args.template,
                               qian_zao=args.qian_zao, kun_zao=args.kun_zao, bazi=bz)
    print(f'四柱: {meta["pillars"]} | 农历 {meta["lunar"]} | {meta["shichen"]}时')
    print(f'hecan终选: {meta["hecan_verdict"]} → {meta["verdict"]} | 协纪: {meta["协纪等第"]} / {meta["协纪取舍"]} / {meta["协纪终选"]}')
    print(f'课格: 吉{meta["n_ji"]}/凶{meta["n_xg"]} | {meta["wangjin"]}')
    print('输出:', path)
    return path

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--date', required=True); p.add_argument('--hour', required=True)
    p.add_argument('--activity', required=True); p.add_argument('--fuzhu', required=True)
    p.add_argument('--birth_year', type=int, default=None)
    p.add_argument('--shitang', default='某某馆'); p.add_argument('--master', default='某先生')
    p.add_argument('--shan', default=None, help='坐山（风水线场景，如 艮）')
    p.add_argument('--template', default='民事', help='模板：民事 / 婚娶 / 风水（决定标题与乾造坤造口径）')
    p.add_argument('--qian_zao', default=None, help='乾造（事主四柱），如 甲子年…（婚娶=新郎）')
    p.add_argument('--kun_zao', default=None, help='坤造（新娘四柱），仅婚娶模板用')
    p.add_argument('--bazi', default=None, help='福主四柱，如 "丙子 庚寅 甲子 丙寅" 或 JSON，传入后跑相主层上下对照与降档')
    p.add_argument('--out', default=None)
    build(p.parse_args())
