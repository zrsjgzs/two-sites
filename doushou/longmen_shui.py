# -*- coding: utf-8 -*-
"""三元龙门八局水法（三合三元水法·新工具，数据表 data/longmen_baju.json）。

输入：坐山（24山单字，或 "X山Y向" 文本取首山）+ 来水方（24山）+ 去水方（24山）
      + 聚潭（去水方外有湖潭/水塘深聚，默认否；阳宅路巷当水与真水同论）
算法：
  1. 一卦管三山：24山 → 所属卦（乾=戌乾亥、坎=壬子癸、艮=丑艮寅、震=甲卯乙、
     巽=辰巽巳、离=丙午丁、坤=未坤申、兑=庚酉辛）
  2. 查 baju[坐山卦] 八位表，定位来水卦/去水卦所中之位（一卦可中多位，级别取最凶）
  3. 单端判定（照录「来水去水两大原则」）：
     来水宜：先天(旺丁)/后天(旺财)/地刑/辅卦；来水忌：天劫(最凶)/案劫；来水慎：宾位/客位
     去水宜：天劫(出煞)/案劫(明堂)/宾位/客位/正窍(最佳)；去水忌：先天(损丁)/后天(破财)/地刑(妻财两空)；辅卦不宜去
  4. 组合凶格（三元水法详细论第11条）：
     消 = 先天位来 + 流破后天位；亡 = 后天位来 + 流破先天位；
     第三局 = 天劫位来 + 流破先天或后天位。三者合称消亡败绝，至凶。
  5. 反局：去水流破先天/后天 + 聚潭 → 先凶后吉；不赦消亡败绝，地刑破不赦。
  6. 合局：先天水朝堂 + 出天劫/正窍 → 合龙门八局水法，财丁贵全备，大吉。
  7. 三曜警示：正曜(坐山卦曜)/天曜(先天位卦曜)/地曜(后天位卦曜)，口诀「坎龙坤兔震山猴，
     巽鸡乾马兑蛇头，艮虎离猪为曜煞」，文档云来去皆不可（作独立警示层，不覆盖八位判定）。
  8. 正窍/副窍：去水命正窍 = 最佳，副窍 = 福力减半；巽、离二卦正窍文档缺载。
  9. 分房：来/去水山按一四七/二五八/三六九归房（断语含各房应事）。
输出：结构化 dict，附逐坐山断语照录。

⚠️ 诚实边界：
  - 玄空挨星/元运、来龙入首、净阴净阳纳水、先后天龙水四局、倒插黄泉：文档有述但无输入或数据缺，未实现。
  - 消/亡按通用规则（详细论第11条）判定。逐坐山断语中的消/亡示例与此多不一致
    （24 例中 22 例实为「来水方与去水方互为先后天」读法），断语照录、通用规则判定，差异见数据文件 meta。
  - 逐山特殊水局名（恶死/地网/痼疾/癫狂/自缢/桃花/游魂桃花/咸池/刑戮/不全/客盛主衰等）
    见断语原文，未逐条程序化。
  - 坐坤时兑方（庚酉辛）、坐兑时乾方（戌乾亥）不在八位之内（文档未定位），不作吉凶判定。
  - 先后天两水齐来（财丁两旺）需两个来水口输入，本工具单来水口不覆盖。
"""
import json
import os

_DIR = os.path.dirname(__file__)
with open(os.path.join(_DIR, "data", "longmen_baju.json"), encoding="utf-8") as _f:
    _D = json.load(_f)

_S2G = _D["shan_to_gua"]          # 24山 → 卦
_BAJU = _D["baju"]                # 8坐山 × 8位
_DUI = {"乾": "巽", "巽": "乾", "坎": "离", "离": "坎", "艮": "坤", "坤": "艮", "震": "兑", "兑": "震"}
_YAOSHI = _D["yaoshi"]            # 卦 → 曜煞山（八曜口诀）
_KUICHI = _D["kuichi"]
_ZHENGQIAO = _D["zhengqiao"]
_SHAN_FANG = _D["shan_fang"]

# 来水判定表：位 → (级别, 判词)（依据「来水去水两大原则」及各条详细论）
_LAI = {
    "先天": ("吉", "先天水主应人丁，来水朝堂主旺男丁（宜来不宜去）"),
    "后天": ("吉", "后天水主应妻财，来水朝堂主财旺妻健（宜来不宜去）"),
    "地刑": ("可用", "地刑水宜来不宜出（两大原则·来水者：先天、后天、地刑、辅卦）"),
    "辅": ("吉", "辅卦水宜来不宜出，来则主旺人丁、有贵人相助"),
    "宾": ("慎", "宾位不宜来水，来则发女口、本枝姓伶丁退财；唯家中无男丁者可用"),
    "客": ("慎", "客位吉凶与宾位同断，宜去不宜来"),
    "天劫": ("凶", "天劫水最凶，宜出不宜来，应主吐血痨伤、出癫狂不善之人"),
    "案劫": ("凶", "案劫方水宜出不宜来，主损幼丁、绝败"),
}
# 去水判定表
_QU = {
    "先天": ("凶", "走破先天，主损男丁、家业退败"),
    "后天": ("凶", "走破后天，主破财、妇人多病"),
    "地刑": ("凶", "流破地刑，防妻财两空、妇女经病"),
    "辅": ("不宜", "辅卦水宜来不宜出"),
    "宾": ("可用", "宾客水宜去不宜来，流破宾客并不是凶水"),
    "客": ("可用", "宾客水宜去不宜来，流破宾客并不是凶水"),
    "天劫": ("吉", "水流向天劫方而出称为出煞，是吉象"),
    "案劫": ("吉", "案劫为明堂朱雀位，水宜出不宜来"),
}
_XIAOWANG = {
    "消": "水由先天位来而流破后天位，称为消，主出人不良、破败祖业",
    "亡": "水由后天位来而流破先天位，称为亡，主先发财富、后损丁破财败业，久必孤绝",
    "第三局": "水由天劫位而来，流破先天或后天位，主丁虚孤绝、破财败业",
}


def _shan(ch):
    """'戌' / '戌山乾向' / '坐乾向巽' → 24山单字。"""
    if ch in _S2G:
        return ch
    for c in str(ch):
        if c in _S2G:
            return c
    raise KeyError(f"未知山名（需二十四山之一）: {ch}")


_G2S = _D["gua_san_shan"]        # 卦 → 三山


def _hits(shan_gua, water_gua):
    """来/去水卦命中坐山八位中的哪些位（一卦可中多位）。"""
    return [pos for pos, g in _BAJU[shan_gua].items() if g == water_gua]


def _level(levels):
    """聚合级别：凶/大凶/不宜/慎 任一在即取之；否则有吉取吉；余可用。"""
    for lv in ("大凶", "凶", "不宜", "慎"):
        if lv in levels:
            return lv
    if "吉" in levels:
        return "吉"
    return "可用"


def _side(table, hits, shan_gua):
    out = []
    for pos in hits:
        lv, txt = table[pos]
        gua = _BAJU[shan_gua][pos]
        out.append({"位": pos, "位于": f"{gua}（{''.join(_G2S[gua])}）", "级别": lv, "判词": txt})
    return out


def _fang(shan):
    return _SHAN_FANG.get(shan, "")


def query(坐山, 来水方, 去水方, 聚潭=False):
    """龙门八局水法判定。返回结构化 dict（见模块 docstring）。"""
    shan = _shan(坐山)
    jin = _shan(来水方)
    chu = _shan(去水方)
    sg, ig, og = _S2G[shan], _S2G[jin], _S2G[chu]
    bj = _BAJU[sg]
    notes = []

    # ---- 来水端 ----
    in_hits = _hits(sg, ig)
    if not in_hits:
        if ig == sg:
            in_side = {"方": jin, "属卦": ig, "命中位": [], "级别": "无",
                       "判词": "坐山本方（%s宫），不在八位之内，不作吉凶判定；断语中或有零星记述，请查断语原文" % sg}
            notes.append("坐山本方来水：八位不适用（文档仅乾卦正文有「乾卦来水由艮卦出水称为消」之述，与通用规则不合，未据此判定）")
        else:
            in_side = {"方": jin, "属卦": ig, "命中位": [], "级别": "无",
                       "判词": "%s宫不在本局八位之内（文档未定位），不作吉凶判定" % ig}
            notes.append("%s方来水：坐%s局八位未定位此方（文档缺），中性处理" % (jin, sg))
    else:
        hits = _side(_LAI, in_hits, sg)
        in_side = {"方": jin, "属卦": ig, "命中位": hits, "级别": _level([h["级别"] for h in hits])}
    in_side["房"] = _fang(jin)

    # ---- 去水端 ----
    out_hits = _hits(sg, og)
    if not out_hits:
        if og == sg:
            out_side = {"方": chu, "属卦": og, "命中位": [], "级别": "无",
                        "判词": "坐山本方（%s宫），不在八位之内，不作吉凶判定；断语中或有零星记述，请查断语原文" % sg}
            notes.append("坐山本方去水：八位不适用（如坤卦断语「申位出口三房极凶、未位出口二房极凶」，请查断语原文）")
        else:
            out_side = {"方": chu, "属卦": og, "命中位": [], "级别": "无",
                        "判词": "%s宫不在本局八位之内（文档未定位），不作吉凶判定" % og}
            notes.append("%s方去水：坐%s局八位未定位此方（文档缺），中性处理" % (chu, sg))
    else:
        hits = _side(_QU, out_hits, sg)
        out_side = {"方": chu, "属卦": og, "命中位": hits, "级别": _level([h["级别"] for h in hits])}
    out_side["房"] = _fang(chu)

    # ---- 正窍/副窍（去水） ----
    zq = _ZHENGQIAO.get(sg)
    if zq is None:
        out_side["正窍"] = "正窍位文档缺载（巽、离二卦未录），按天劫/案劫出水论"
        notes.append("坐%s卦正副窍文档缺载（仅录乾坎艮震坤兑六卦），正窍吉凶不断" % sg)
    elif chu == zq["正"]:
        out_side["正窍"] = "正窍位出水——最佳方位，出水口宜由正窍位或天劫位而去，合龙门八局水法"
    elif chu in zq["副"]:
        out_side["正窍"] = "副窍位出水——福力减半（文档：如水从副水口放出，福力减半）"
    else:
        out_side["正窍"] = None

    # ---- 组合凶格：消亡败绝 ----
    xw = None
    in_pos = set(in_hits)
    out_pos = set(out_hits)
    if "先天" in in_pos and "后天" in out_pos:
        xw = "消"
    elif "后天" in in_pos and "先天" in out_pos:
        xw = "亡"
    elif "天劫" in in_pos and (out_pos & {"先天", "后天"}):
        xw = "第三局"

    # ---- 反局（去水流破先天/后天 + 聚潭；不赦消亡败绝） ----
    fanju = None
    break_xt = bool(out_pos & {"先天", "后天"})
    if break_xt and 聚潭 and not xw:
        fanju = {"说明": "去水流破%s而得湖潭深聚，称反局水法，主先凶后吉、先贫后富（不赦消亡败绝，地刑破不赦）"
                  % ("先天" if "先天" in out_pos else "后天")}
        for h in out_side.get("命中位", []):
            if h["位"] in ("先天", "后天"):
                h["反局化解"] = True
                h["判词"] = "反局·先凶后吉：" + h["判词"]
                h["级别"] = "可用"
        if out_side.get("命中位"):
            out_side["级别"] = _level([h["级别"] for h in out_side["命中位"]])

    # ---- 合局 ----
    heju = None
    if "先天" in in_pos and ("天劫" in out_pos or (zq and chu == zq["正"])):
        heju = {"说明": "先天水朝堂而出天劫/正窍，合龙门八局水法，主财丁贵全备，大吉"}

    # ---- 综合 ----
    lv_in = in_side["级别"] if in_side["级别"] != "无" else None
    lv_out = out_side["级别"] if out_side["级别"] != "无" else None
    parts = []
    if xw:
        zong = "大凶"
        parts.append("组合犯%s：%s" % (xw, _XIAOWANG[xw]))
    elif not lv_in and not lv_out:
        zong = "无"
    else:
        lv = _level([x for x in (lv_in, lv_out) if x])
        if fanju and lv in ("吉", "可用"):
            zong = "先凶后吉"
        else:
            zong = lv
        if heju and zong == "吉":
            zong = "大吉"
    if lv_in:
        parts.append("来水%s方属%s宫，%s" % (jin, ig, _side_desc(in_side)))
    if lv_out:
        parts.append("去水%s方属%s宫，%s" % (chu, og, _side_desc(out_side)))
    if fanju:
        parts.append(fanju["说明"])
    if heju:
        parts.append(heju["说明"])
    if not parts:
        parts.append("来去水两方均不在八位之内，无八位吉凶可断")

    # ---- 三曜警示（独立层） ----
    yao = [("正曜", _YAOSHI[sg], "坐山卦曜"), ("天曜", _YAOSHI[bj["先天"]], "先天位卦曜"), ("地曜", _YAOSHI[bj["后天"]], "后天位卦曜")]
    yao_hit = [{"名": n, "山": s, "由来": d, "文档": "三曜（正曜/天曜/地曜）来去皆不可"}
               for n, s, d in yao if jin == s or chu == s]
    if yao_hit:
        notes.append("三曜警示：口诀「坎龙坤兔震山猴，巽鸡乾马兑蛇头，艮虎离猪为曜煞」，文档云三曜来去皆不可；"
                     "坐坎时巳位兼属天劫宫（辰巽巳）与天曜位，文档坎卦正文以天劫论巳（可出、忌亥年冲动），两说并存")

    # ---- 库池注 ----
    kc = _KUICHI.get(sg)
    kuichi_notes = []
    if kc:
        if ig == kc:
            kuichi_notes.append("来水方即本局库池位（%s宫，%s）——库池最宜澄清近穴、有湖泊主财帛旺盛" % (kc, _D["kuichi_source"].get(sg, "")))
        if og == kc:
            kuichi_notes.append("去水方即本局库池位（%s宫）——最宜深聚；若直出仍按所破之位论断" % kc)

    # ---- 天劫同正窍警示（来水） ----
    # 文档：天劫之水不可和正窍同位，如坤卦山、震卦山、坎卦山之天劫同正窍，正窍水来必损成才之子
    if zq and "天劫" in in_pos and _S2G[zq["正"]] == bj["天劫"]:
        notes.append("文档：天劫之水不可和正窍同位（坤卦山、震卦山、坎卦山之天劫同正窍），正窍水来必损成才之子，早归阴")

    # ---- 分歧披露（按命中精简） ----
    if "地刑" in in_pos:
        notes.append("地刑宜忌两说：三处言「宜来不宜去」，一处言「不宜来去」，工具取多数说")
    if set(in_pos) & {"宾", "客"}:
        notes.append("宾客两说：一处言「宾客位不可流破」，「来水去水两大原则」将宾客列入宜去，工具取两大原则")

    return {
        "输入": {"坐山": shan, "来水方": jin, "去水方": chu, "聚潭": bool(聚潭)},
        "坐山卦": sg,
        "向首": _DUI[sg],
        "八位表": bj,
        "来水": in_side,
        "去水": out_side,
        "组合": {"消亡败绝": {"型": xw, "说明": _XIAOWANG[xw]} if xw else None,
                "反局": fanju, "合局": heju},
        "三曜警示": yao_hit,
        "库池注": kuichi_notes,
        "综合": zong,
        "综合说明": "；".join(parts),
        "断语": _D["duanyu"][sg],
        "备注": notes,
    }


def _side_desc(side):
    """单端中文描述，如「中天劫位（凶：天劫水最凶……）」。"""
    hits = side.get("命中位") or []
    if not hits:
        return side.get("判词", "无位可论")
    seg = "、".join("%s位（%s：%s）" % (h["位"], h["级别"], h["判词"]) for h in hits)
    return "中%s——%s" % (seg, side["级别"])
