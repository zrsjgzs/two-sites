# -*- coding: utf-8 -*-
"""奇门问事占断（问事与解答）。

流程：所问之事 → 事类识别 → 取用神 → 定局排盘 → 用神宫门星神 + 空亡 + 格局 → 占断结论。

诚实边界：
  - 用神取法流派众多，本模块取奇门通用共识；占断仅据「用神宫门星神吉凶 + 空亡 + 格局」，
    不做过度演绎（不断生肖 / 不断应期细节 / 不断绝对化结论）。
  - 「综合」类（无法识别事类）以日干为事体，复用 M4 应期裁决。
  - 传统民俗/术数文化，仅供研究参考，无科学依据；不产出任何医疗/投资/法律建议。
"""
from datetime import datetime

# ---- 事类 → 用神（奇门通用共识）----
YONGSHEN = {
    "求财":     {"men": ["生门"], "gan": ["戊"], "desc": "生门为财门，戊为财星"},
    "工作事业": {"men": ["开门"], "desc": "开门为事业/工作门"},
    "婚姻感情": {"shen": ["六合"], "gan": ["乙", "庚"], "desc": "六合主婚，乙为女、庚为男"},
    "官司诉讼": {"men": ["惊门"], "shen": ["值符"], "desc": "惊门主口舌，值符主官方/贵人"},
    "疾病健康": {"star": ["天芮", "天心"], "desc": "天芮为病星，天心为医星"},
    "出行平安": {"men": ["伤门"], "desc": "伤门主车马出行"},
    "考试文书": {"men": ["景门"], "star": ["天辅"], "gan": ["丁"], "desc": "景门主文书，天辅文星，丁奇消息"},
    "田宅房产": {"men": ["死门", "生门"], "desc": "死门主田土，生门主宅产"},
}

KEYWORDS = [
    ("求财", ["求财", "生意", "赚钱", "发财", "财运", "投资", "股", "基金", "订单", "客户", "营业额", "亏", "赚"]),
    ("工作事业", ["工作", "事业", "求职", "升职", "调动", "上班", "创业", "职位", "面试", "跳槽", "项目", "合作"]),
    ("婚姻感情", ["婚", "感情", "对象", "恋爱", "结婚", "姻缘", "相亲", "复合", "出轨", "桃花", "喜欢"]),
    ("官司诉讼", ["官司", "诉讼", "起诉", "纠纷", "官非", "立案", "赔偿", "被骗", "诈骗", "维权"]),
    ("疾病健康", ["病", "健康", "医", "身体", "治疗", "手术", "病情", "康复", "体检", "不舒服"]),
    ("出行平安", ["出行", "旅游", "远行", "平安", "车祸", "交通", "航班", "出差", "搬家", "路上"]),
    ("考试文书", ["考试", "文书", "合同", "消息", "报名", "录取", "签约", "投标", "资质", "考编"]),
    ("田宅房产", ["房", "田", "宅", "地产", "装修", "买房", "卖房", "租房", "商铺", "厂房", "楼盘"]),
]


def detect_event(question):
    """关键词识别事类；无法识别返回『综合』。"""
    q = question or ""
    for ev, kws in KEYWORDS:
        if any(k in q for k in kws):
            return ev
    return "综合"


def _strip(x):
    return (x or "").replace("(禽)", "")


def _verdict(sc):
    if sc >= 65:
        return "吉（事有可为，可谋）"
    if sc >= 50:
        return "平（进退需斟酌，宜缓图）"
    return "凶（多有阻碍，宜避宜待）"


def wenshi(question, date_str=None, time_str=None):
    """奇门问事占断。date_str/time_str 缺省取当前时刻。返回结构化占断。"""
    from dingju import dingju
    from main import qimen_paipan, PaipanIn
    from qimen_yingqi import _score, _MEN_JX, _STAR_JX, _SHEN_JX

    now = datetime.now()
    date_str = date_str or now.strftime("%Y-%m-%d")
    time_str = time_str or now.strftime("%H:%M")

    ev = detect_event(question)
    dj = dingju(date_str, time_str)
    pi = dj["paipan_input"]
    rigan = pi.get("rigan")
    bd = qimen_paipan(PaipanIn(**pi))
    board = bd["盘面"]
    kong = set(bd["空亡"]["落宫"])
    hints = bd["格局提示"]
    ju = {"日期": date_str, "时辰": time_str, "局数": pi["jushu"],
          "阴阳遁": pi["dun"], "时柱": pi["shigan"] + pi["shizhi"]}

    # 综合类：以日干为事体，复用 M4 应期裁决
    if ev == "综合":
        from qimen_yingqi import qimen_yingqi
        m4 = qimen_yingqi(bd, rigan)
        return {
            "问题": question, "事类": "综合", "用神说明": "未识别专门事类，以日干为事体参断",
            "起局": ju,
            "占断": {"综合推荐度": m4["得分"], "结论": _verdict(m4["得分"]), "日干落宫": m4["日干落宫"]},
            "理由": m4["理由"],
            "disclaimer": "传统民俗/术数文化，仅供研究参考，无科学依据",
        }

    yong = YONGSHEN[ev]
    hits = []
    for men in yong.get("men", []):
        for c in board:
            if c["八门"] == men:
                hits.append((men, "门", c)); break
    for st in yong.get("star", []):
        for c in board:
            if _strip(c["天盘星"]) == st:
                hits.append((st, "星", c)); break
    for sh in yong.get("shen", []):
        for c in board:
            if c["八神"] == sh:
                hits.append((sh, "神", c)); break
    for gn in yong.get("gan", []):
        for c in board:
            if c["天盘干"] == gn or c["地盘干"] == gn:
                hits.append((gn, "干", c)); break

    results = []
    for name, typ, c in hits:
        men_s = _score(_MEN_JX.get(c["八门"]))
        star_s = _score(_STAR_JX.get(_strip(c["天盘星"])))
        shen_s = _score(_SHEN_JX.get(c["八神"]))
        sc = 50 + men_s + star_s + shen_s
        kw = c["宫名"] in kong
        if kw:
            sc -= 10
        for h in hints:
            if h["宫"] == c["宫"]:
                sc += 5 if h["吉凶"] == "吉" else -5
        sc = max(0, min(100, sc))
        results.append({"用神": name, "类型": typ, "落宫": c["宫名"],
                        "门": c["八门"], "星": _strip(c["天盘星"]), "神": c["八神"],
                        "空亡": kw, "分": sc})

    avg = round(sum(r["分"] for r in results) / len(results), 1) if results else 50
    return {
        "问题": question, "事类": ev, "用神说明": yong["desc"], "起局": ju,
        "用神落宫": results,
        "占断": {"综合推荐度": avg, "结论": _verdict(avg)},
        "理由": [f"{r['用神']}({r['类型']})落{r['落宫']}：门{r['门']}/星{r['星']}/神{r['神']}"
               + ("，逢空亡" if r["空亡"] else "") + f" → {r['分']}" for r in results],
        "disclaimer": "传统民俗/术数文化，仅供研究参考，无科学依据",
    }


if __name__ == "__main__":
    import json
    print(json.dumps(wenshi("我最近财运如何，适合投资吗", "2026-11-08", "09:00"),
                     ensure_ascii=False, indent=2))
