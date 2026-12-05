# -*- coding: utf-8 -*-
"""斗首择日通胜 · 单日/月历生成器（L0 斗首择日 · 民间民事吉凶主线）

参考全网通胜/通书模板：
  通胜通用栏 = 公历 + 农历 + 干支 + 节气 + 廿八宿 + 建除十二神 + 冲煞 + 彭祖百忌 + 宜忌
  斗首专属层 = 选坐山时叠加「斗首五曜/番化/山运/克山家」（斗首以山家为主，同日均对不同山不同）

设计原则（严守 WB 工程宪法）：
  - 仅复用现有引擎，不造第二份真值源：
      四柱/月建    ← dingju(date, hour)
      斗首/山运/克山家 ← doushou(shan, 四柱)（已含洪范五行山运）
      廿八宿宜忌    ← ershiba_xiu.query(date, event)
      农历          ← sxtwl
  - 仅新增两个确定性强的小算法：建除十二神、冲煞、彭祖百忌（全部为民俗定式，无流派分歧）
  - 农历「岁次」取斗首四柱年柱干支（立春为界，与斗首一致）；农历月/日取 sxtwl（朔望为界）。
    两套年界不同（立春 vs 正月初一）是通胜固有现象，已在 note 中如实标注，不悄悄抹平。

免责：传统民俗/术数文化，仅供研究参考，无科学依据。
"""
import os
import calendar
from datetime import date as _date

import sxtwl

from dingju import dingju
from doushou import doushou, parse_mountain
from ershiba_xiu import query as _ershiba_query
import zibai_fly

_DIR = os.path.dirname(__file__)

GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"
GZ60 = [GAN[i % 10] + ZHI[i % 12] for i in range(60)]
ZHI_SHENG = {"子": "鼠", "丑": "牛", "寅": "虎", "卯": "兔", "辰": "龙", "巳": "蛇",
             "午": "马", "未": "羊", "申": "猴", "酉": "鸡", "戌": "狗", "亥": "猪"}
# 三合煞方：寅午戌煞北、申子辰煞南、亥卯未煞西、巳酉丑煞东
SHA_FANG = {"寅": "北", "午": "北", "戌": "北", "申": "南", "子": "南", "辰": "南",
            "亥": "西", "卯": "西", "未": "西", "巳": "东", "酉": "东", "丑": "东"}
# 建除十二神（日支相对节气月建支的序）
JIANCHU = ["建", "除", "满", "平", "定", "执", "破", "危", "成", "收", "开", "闭"]
# 彭祖百忌（天干 10 句 + 地支 12 句，民俗定式）
PENGZU_GAN = {
    "甲": "甲不开仓财物耗散", "乙": "乙不栽植千株不长", "丙": "丙不修灶必见灾殃",
    "丁": "丁不剃头头必生疮", "戊": "戊不受田田主不祥", "己": "己不破券二比并亡",
    "庚": "庚不经络织机虚张", "辛": "辛不合酱主人不尝", "壬": "壬不汲水更难提防",
    "癸": "癸不词讼理弱敌强",
}
PENGZU_ZHI = {
    "子": "子不问卜自惹祸殃", "丑": "丑不冠带主不还乡", "寅": "寅不祭祀神鬼不尝",
    "卯": "卯不穿井水泉不香", "辰": "辰不哭泣必主重丧", "巳": "巳不远行财物伏藏",
    "午": "午不苫盖屋主更张", "未": "未不服药毒气入肠", "申": "申不安床鬼祟入房",
    "酉": "酉不宴客醉坐伤雅", "戌": "戌不吃犬作怪上床", "亥": "亥不嫁娶不利新郎",
}
WEEKDAY_CN = ["一", "二", "三", "四", "五", "六", "日"]

# 六十甲子纳音五行（通行本）
NAYIN_WX = {
    '甲子': '金', '乙丑': '金', '丙寅': '火', '丁卯': '火', '戊辰': '木', '己巳': '木', '庚午': '土', '辛未': '土', '壬申': '金', '癸酉': '金',
    '甲戌': '火', '乙亥': '火', '丙子': '水', '丁丑': '水', '戊寅': '土', '己卯': '土', '庚辰': '金', '辛巳': '金', '壬午': '木', '癸未': '木',
    '甲申': '水', '乙酉': '水', '丙戌': '土', '丁亥': '土', '戊子': '火', '己丑': '火', '庚寅': '木', '辛卯': '木', '壬辰': '水', '癸巳': '水',
    '甲午': '金', '乙未': '金', '丙申': '火', '丁酉': '火', '戊戌': '木', '己亥': '木', '庚子': '土', '辛丑': '土', '壬寅': '金', '癸卯': '金',
    '甲辰': '火', '乙巳': '火', '丙午': '水', '丁未': '水', '戊申': '土', '己酉': '土', '庚戌': '金', '辛亥': '金', '壬子': '木', '癸丑': '木',
    '甲寅': '水', '乙卯': '水', '丙辰': '土', '丁巳': '土', '戊午': '火', '己未': '火', '庚申': '木', '辛酉': '木', '壬戌': '水', '癸亥': '水',
}
# 建除十二神 → 宜/忌（通行本，据《协纪辨方书》）
JIANCHU_YIJI = {
    "建": {"宜": "出行 祈福 求嗣 上梁 开市 订婚 动土", "忌": "安葬 修坟 乘船"},
    "除": {"宜": "除服 疗病 解除 沐浴 整容 扫舍 出行", "忌": "求官 上任 嫁娶"},
    "满": {"宜": "祭祀 祈福 开市 交易 立券 安床 纳财", "忌": "动土 安葬 修造"},
    "平": {"宜": "修造 嫁娶 移徙 安床 出行 求医", "忌": "栽种 词讼"},
    "定": {"宜": "冠带 嫁娶 造屋 入学 祈福 纳采", "忌": "词讼 出行 医疗"},
    "执": {"宜": "捕捉 修造 栽种 纳财 收购", "忌": "开市 移徙 出行"},
    "破": {"宜": "破屋 坏垣 求医 治病", "忌": "嫁娶 出行 签约 动土 安葬"},
    "危": {"宜": "安床 祭祀 祈福 捕捉", "忌": "登高 出行 乘船 移徙"},
    "成": {"宜": "嫁娶 开市 入学 动土 立券 交易 出行", "忌": "词讼 诉讼"},
    "收": {"宜": "嫁娶 纳财 入仓 捕捉 纳畜", "忌": "出行 安葬 置产"},
    "开": {"宜": "祭祀 祈福 入学 开市 嫁娶 求嗣 出行 动土", "忌": "安葬 放债"},
    "闭": {"宜": "筑堤 修仓 安葬 补垣 塞穴", "忌": "开市 出行 求医"},
}
# 黄道黑道十二神（值神，按日支）：子日青龙 丑日明堂 … 亥日勾陈
HHDAO_SHEN = {'子': '青龙', '丑': '明堂', '寅': '天刑', '卯': '朱雀', '辰': '金匮', '巳': '天德',
              '午': '白虎', '未': '玉堂', '申': '天牢', '酉': '玄武', '戌': '司命', '亥': '勾陈'}
SHIERSHEN = ['青龙', '明堂', '天刑', '朱雀', '金匮', '天德', '白虎', '玉堂', '天牢', '玄武', '司命', '勾陈']
HUANGDAO = {'青龙', '明堂', '金匮', '天德', '玉堂', '司命'}  # 黄道吉神
# 时辰青龙起法（子午寻申 卯酉起寅 寅申子寻 辰戌龙位 巳亥午存 丑未戌起）
QINGLONG_START = {'子': '申', '午': '申', '卯': '寅', '酉': '寅', '寅': '子', '申': '子',
                  '辰': '辰', '戌': '辰', '巳': '午', '亥': '午', '丑': '戌', '未': '戌'}
# 喜神 / 财神 / 福神 方位（据三僚大通书·天天黄历，各源一致）
XI_SHEN = {'甲': '艮(东北)', '己': '艮(东北)', '乙': '乾(西北)', '庚': '乾(西北)', '丙': '坤(西南)', '辛': '坤(西南)', '丁': '离(正南)', '壬': '离(正南)', '戊': '巽(东南)', '癸': '巽(东南)'}
CAI_SHEN = {'甲': '艮(东北)', '乙': '坤(西南)', '丙': '兑(正西)', '丁': '兑(正西)', '戊': '坎(正北)', '己': '坎(正北)', '庚': '震(正东)', '辛': '震(正东)', '壬': '离(正南)', '癸': '离(正南)'}
FU_SHEN = {'甲': '坎(正北)', '己': '坎(正北)', '丙': '乾(西北)', '辛': '乾(西北)', '乙': '坤(西南)', '庚': '坤(西南)', '丁': '巽(东南)', '壬': '巽(东南)', '戊': '艮(东北)', '癸': '艮(东北)'}

_LUNAR_MONTH = {1: "正", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六",
                7: "七", 8: "八", 9: "九", 10: "十", 11: "冬", 12: "腊"}
_LUNAR_TENS = ["零", "一", "二", "三", "四", "五", "六", "七", "八", "九", "十"]


def _lunar_month_name(lm: int) -> str:
    """sxtwl 农历月：>12 为闰月；1→正月 … 11→冬月 12→腊月。"""
    leap = lm > 12
    m = lm - 12 if leap else lm
    return ("闰" if leap else "") + _LUNAR_MONTH[m] + "月"


def _lunar_day_name(ld: int) -> str:
    if ld == 10:
        return "初十"
    if ld == 20:
        return "二十"
    if ld == 30:
        return "三十"
    if ld <= 9:
        return "初" + _LUNAR_TENS[ld]
    if ld <= 19:
        return "十" + _LUNAR_TENS[ld - 10]
    return "廿" + _LUNAR_TENS[ld - 20]


def _chong_sha(ri_zhi: str) -> dict:
    """日支 → 冲生肖 + 煞方。"""
    pairs = [("子", "午"), ("丑", "未"), ("寅", "申"), ("卯", "酉"), ("辰", "戌"), ("巳", "亥")]
    chong = None
    for a, b in pairs:
        if ri_zhi == a:
            chong = b
        elif ri_zhi == b:
            chong = a
    return {
        "冲": ZHI_SHENG.get(chong, "?") if chong else "?",
        "冲支": chong,
        "煞方": SHA_FANG.get(ri_zhi, ""),
    }


def _jianchu(ri_zhi: str, yue_zhi: str) -> str:
    """建除十二神：日支相对节气月建支的序（建=同支）。"""
    return JIANCHU[(ZHI.index(ri_zhi) - ZHI.index(yue_zhi)) % 12]


def _pengzu(ri_gan: str, ri_zhi: str) -> list:
    return [PENGZU_GAN.get(ri_gan, ""), PENGZU_ZHI.get(ri_zhi, "")]


def _ds_level(verdict: str) -> str:
    if verdict.startswith("吉"):
        return "吉"
    if verdict.startswith("可用"):
        return "可用"
    if verdict.startswith("凶"):
        return "凶"
    return "平"


def _hour_to_zhi(hhmm: str) -> str:
    """HH:MM → 时支（子 23-01）。"""
    h = int(hhmm.split(":")[0])
    return ZHI[((h + 1) // 2) % 12]


def _hour_gz_list(ri_gan: str) -> list:
    """按日干五鼠遁起时干，列十二时辰干支。"""
    base = {"甲": 0, "己": 0, "乙": 2, "庚": 2, "丙": 4, "辛": 4, "丁": 6, "壬": 6, "戊": 8, "癸": 8}[ri_gan]
    out = []
    for hz in range(12):
        gan = GAN[(base + hz) % 10]
        out.append(gan + ZHI[hz])
    return out


def _hour_ji_xiong(ri_zhi: str, ri_gan: str) -> list:
    """十二时辰吉凶（黄道黑道十二神 + 时辰干支）。"""
    start = QINGLONG_START[ri_zhi]
    hz_list = _hour_gz_list(ri_gan)
    out = []
    for hz in range(12):
        zhi = ZHI[hz]
        shen = SHIERSHEN[(hz - ZHI.index(start)) % 12]
        out.append({"时支": zhi, "时干支": hz_list[hz], "时神": shen,
                    "吉凶": "吉" if shen in HUANGDAO else "凶"})
    return out


def _shen_wei(ri_gan: str) -> dict:
    """喜神/财神/福神 方位（据日干）。"""
    return {"喜神": XI_SHEN.get(ri_gan, "-"), "财神": CAI_SHEN.get(ri_gan, "-"),
            "福神": FU_SHEN.get(ri_gan, "-")}


def build_day(shan_text, iso: str, hour: str = "09:00", event: str = "开张") -> dict:
    """生成单日通胜条目。

    shan_text 为 None/空 → 仅出基础通胜（农历/四柱/节气/廿八宿/建除/冲煞/彭祖百忌/黄道/时辰/神位/紫白），
    不叠加斗首层（day["斗首"] = None）。选坐山时再叠加斗首全课+山运+克山家。
    """
    y, m, d = map(int, iso.split("-"))
    dj = dingju(iso, hour)
    p = dj["四柱"]
    ri = p["日柱"]
    ri_gan, ri_zhi = ri[0], ri[1]
    yue_zhi = dj["月建"]["月支"]
    year_zhi = p["年柱"][1]

    # 农历
    sd = sxtwl.fromSolar(y, m, d)
    lunar = _lunar_month_name(sd.getLunarMonth()) + _lunar_day_name(sd.getLunarDay())

    # 节气（当日是否交节）：当前节气交节日，或下一节气交节日，等于当天即标记
    jq = dj["节气"]
    if jq["交节时刻"][:10] == iso:
        jieqi_disp = jq["当前节气"]
    elif jq.get("下节时刻") and jq["下节时刻"][:10] == iso:
        jieqi_disp = jq["下一节气"]
    else:
        jieqi_disp = ""

    # 廿八宿宜忌（民间民事吉凶主线）
    ex = _ershiba_query(iso, event)

    # 通用栏
    jianchu = _jianchu(ri_zhi, yue_zhi)
    chongsha = _chong_sha(ri_zhi)
    pengzu = _pengzu(ri_gan, ri_zhi)
    zhi_shen = HHDAO_SHEN.get(ri_zhi, "?")
    hours = _hour_ji_xiong(ri_zhi, ri_gan)

    # 紫白诀（玄空）：年/月/日/时 入中 + 日紫白九宫
    day_zi = zibai_fly.day_zi_bai(iso)
    year_zi = zibai_fly.year_zi_bai(y)
    month_zi = zibai_fly.month_zi_bai(year_zhi, yue_zhi)
    yang = day_zi["阴阳"] == "阳顺"
    ref_zhi = _hour_to_zhi(hour)
    hour_zi = zibai_fly.hour_zi_bai(ri_zhi, ref_zhi, yang)
    # 日五黄方位（大煞）
    wuhuang = [pal for pal, st in day_zi["九宫"].items() if st == "五黄"]

    day = {
        "公历": iso,
        "农历": lunar,
        "生肖": ZHI_SHENG.get(year_zhi, "?"),
        "星期": "星期" + WEEKDAY_CN[_date(y, m, d).weekday()],
        "四柱": p,
        "日纳音五行": NAYIN_WX.get(ri, "?"),
        "节气": jieqi_disp,
        "廿八宿": {
            "宿名": ex.get("宿名"), "七曜": ex.get("七曜"),
            "吉凶": ex.get("吉凶"),
            "开张宜忌": ex.get("开张宜忌"), "兴工宜忌": ex.get("兴工宜忌"),
        },
        "建除": jianchu,
        "宜": JIANCHU_YIJI[jianchu]["宜"],
        "忌": JIANCHU_YIJI[jianchu]["忌"],
        "黄道": {"值神": zhi_shen, "黄黑": "黄道" if zhi_shen in HUANGDAO else "黑道"},
        "时辰": hours,
        "冲煞": chongsha,
        "彭祖百忌": pengzu,
        "神位": _shen_wei(ri_gan),
        "紫白": {
            "年": {"三元": year_zi["三元"], "入中星": year_zi["星名"]},
            "月": {"月支": month_zi["月支"], "入中星": month_zi["星名"]},
            "日": {"入中星": day_zi["星名"], "阴阳": day_zi["阴阳"], "九宫": day_zi["九宫"]},
            "时": {"时支": hour_zi["时支"], "入中星": hour_zi["星名"], "阴阳": hour_zi["阴阳"]},
            "日五黄方": wuhuang,
        },
        "斗首": None,
    }

    if shan_text:
        ds = doushou(shan_text, p)
        syk = ds.get("山运克山家") or {}
        山运 = syk.get("山运") or {}
        keshan = syk.get("克山家") or []
        verdict = ds.get("综合吉凶", "")
        day["斗首"] = {
            "综合吉凶": verdict,
            "等级": _ds_level(verdict),
            "吉曜": ds.get("吉曜数"), "凶曜": ds.get("凶曜数"), "中曜": ds.get("中曜数"),
            "斗首五行": ds.get("斗首五行"),
            "四柱五曜": ds.get("四柱五曜"),
            "日干化气月令": ds.get("日干化气月令"),
            "山运": 山运,
            "克山家数": syk.get("克山家数"),
            "克山家": keshan,
        }
    return day


def generate_tongsheng(shan_text, year: int, month: int, hour: str = "09:00",
                       event: str = "开张") -> dict:
    """生成某坐山某月的斗首择日通胜（内部工具：逐日 build_day 循环）。"""
    山 = parse_mountain(shan_text)
    try:
        from doushou import _mountain
        shan_wx = _mountain(山)["斗首五行"]
    except Exception:
        shan_wx = "?"

    ndays = calendar.monthrange(year, month)[1]
    meta_ding = dingju(f"{year:04d}-{month:02d}-01", hour)
    yue_zhi = meta_ding["月建"]["月支"]
    sui_ci = meta_ding["四柱"]["年柱"]  # 岁次（立春界，与斗首一致）

    days = [build_day(shan_text, f"{year:04d}-{month:02d}-{d:02d}", hour, event)
            for d in range(1, ndays + 1)]

    return {
        "meta": {
            "坐山": 山,
            "斗首五行": shan_wx,
            "年": year, "月": month,
            "参考时辰": hour,
            "事件": event,
            "农历岁次": sui_ci,
            "月建支": yue_zhi,
        },
        "days": days,
    }


def generate_day(shan_text, iso: str, hour: str = "09:00", event: str = "开张") -> dict:
    """生成单日通胜（每日通胜形态）：给定坐山(可选) + 日期 → 当日完整条目。

    参数：
      shan_text: 坐山文本；为 None/空 时仅出基础通胜（不叠加斗首层）
      iso: 公历日期 YYYY-MM-DD
      hour: 参考时辰 HH:MM（影响时柱；斗首时柱随用事时辰变）
      event: 民间民事事类（开张/兴工），决定廿八宿宜忌取开张类还是兴工类
    返回：
      { meta:{坐山,斗首五行,日期,参考时辰,事件,农历岁次,月建支,含斗首层,说明},
        day: 单日条目（含 斗首 字段，未选坐山时为 None） }
    """
    山 = parse_mountain(shan_text) if shan_text else None
    shan_wx = "-"
    if 山:
        try:
            from doushou import _mountain
            shan_wx = _mountain(山)["斗首五行"]
        except Exception:
            shan_wx = "-"

    day = build_day(shan_text, iso, hour, event)
    yue_zhi = dingju(iso, hour)["月建"]["月支"]

    return {
        "meta": {
            "坐山": 山 if 山 else "（未选）",
            "斗首五行": shan_wx,
            "日期": iso,
            "参考时辰": hour,
            "事件": event,
            "农历岁次": day["四柱"]["年柱"],
            "月建支": yue_zhi,
            "含斗首层": bool(shan_text),
        },
        "day": day,
    }


if __name__ == "__main__":
    import json
    out = generate_day("子山", "2026-10-01", "09:00", "开张")
    print("META:", json.dumps(out["meta"], ensure_ascii=False))
    d1 = out["day"]
    print("\nDAY 公历:", d1["公历"], "农历:", d1["农历"], "生肖:", d1["生肖"], "星期:", d1["星期"])
    print("  四柱:", d1["四柱"], "日纳音:", d1["日纳音五行"])
    print("  节气:", d1["节气"], "建除:", d1["建除"], "黄道:", d1["黄道"], "冲煞:", d1["冲煞"])
    print("  宜:", d1["宜"], "| 忌:", d1["忌"])
    print("  彭祖:", d1["彭祖百忌"], "神位:", d1["神位"], "廿八宿:", d1["廿八宿"])
    print("  紫白:", json.dumps(d1["紫白"], ensure_ascii=False))
    print("  时辰(子/午/戌):", [h for h in d1["时辰"] if h["时支"] in ("子", "午", "戌")])
    c = d1["斗首"]
    print("  斗首:", c["综合吉凶"], "等级:", c["等级"], "山运:", c["山运"].get("山运干支"), c["山运"].get("山运纳音"), "克山家数:", c["克山家数"])
    out2 = generate_day(None, "2026-10-01", "09:00", "开张")
    print("\n[未选坐山] 含斗首层:", out2["meta"]["含斗首层"], "斗首字段:", out2["day"]["斗首"])
    out3 = generate_tongsheng("子山", 2026, 10, "09:00", "开张")
    print("\n[月历工具] 天数:", len(out3["days"]), "首日日柱:", out3["days"][0]["四柱"]["日柱"])
