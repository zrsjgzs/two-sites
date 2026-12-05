#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
术数知识体系 API（三层架构数据服务 + 奇门排盘计算）

启动：
    pip install fastapi uvicorn
    uvicorn main:app --host 0.0.0.0 --port 8600

文档：
    http://localhost:8600/docs        Swagger UI
    http://localhost:8600/redoc       ReDoc

说明：内容属传统民俗/术数文化，仅供研究参考，无科学依据。
"""
import json
import os
from typing import Annotated, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import AfterValidator, BaseModel, Field, model_validator

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")


def load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


app = FastAPI(
    title="术数知识体系 API",
    description="三层架构（天时·炉传斗首择日 → 地利·玄空大卦 → 人和·风后奇门）数据服务",
    version="1.0.0",
)

# 跨域：前端 App 可能独立部署/跨域联调后端裁决（只读 GET 端点，无写操作，风险可控）。
# 允许任意源 + 预检，确保 /api/v1/riketie 在跨域场景可被 fetch。
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------- 静态应用（术数工作台 UI）

from fastapi.staticfiles import StaticFiles

_STATIC_DIR = os.path.join(BASE, "static")
if os.path.isdir(_STATIC_DIR):
    app.mount("/app", StaticFiles(directory=_STATIC_DIR, html=True), name="app-static")


@app.middleware("http")
async def _no_store_app(request, call_next):
    """/app 静态页面禁用缓存：确保 App/WebView 每次重开都拉取最新版，避免旧页缓存残留。"""
    resp = await call_next(request)
    if request.url.path.startswith("/app"):
        resp.headers["Cache-Control"] = "no-store, must-revalidate"
        resp.headers["Pragma"] = "no-cache"
    return resp

# ---------------------------------------------------------------- 基础

@app.get("/", tags=["基础"])
def root():
    # 应用入口：根路径直接进首页（/app/）；_API_信息保留在 /api
    return RedirectResponse(url="/app/")


@app.get("/api", tags=["基础"])
def api_info():
    """API 元信息（原根路径内容，迁至 /api，便于开发者访问）"""
    return {
        "service": "术数知识体系 API",
        "version": "1.0.0",
        "架构": "天时(L0斗首择日) → 地利(L1玄空大卦) → 人和(L2风后奇门) → 应用(L3)",
        "数据": "data/*.json + csv/*.csv（由 gen_data.py 生成）",
        "文档": "/docs",
        "免责": "传统民俗/术数文化，仅供研究参考，无科学依据",
    }


@app.get("/health", tags=["基础"])
def health():
    files = sorted(os.listdir(DATA))
    return {"status": "ok", "data_files": files, "count": len(files)}


@app.get("/api/v1/index", tags=["基础"])
def api_index():
    """总索引：列出全部可用端点"""
    return {
        "layers": "/api/v1/layers",
        "L0_斗首择日": {
            "二十四山斗首五行与六亲": "/api/v1/doushou/mountains",
            "单山查询": "/api/v1/doushou/mountains/{山}",
            "天干化气/番化/生旺墓绝": "/api/v1/doushou/stems",
            "五曜性质": "/api/v1/doushou/stems#wuyao",
            "斗首择日每日通胜": "/api/v1/doushou/tongsheng/day?shan=子&date=2026-10-01",
            "斗首四柱日课排盘": "/api/v1/doushou/paipan?shan=酉&date=2026-10-22&hour=09:00（或 nian/yue/ri/shi 手填四柱）",
        },
        "L1_玄空大卦": {
            "六十四卦卦运全表": "/api/v1/xuankong/hexagrams",
            "单卦查询": "/api/v1/xuankong/hexagrams/{卦名}",
            "二元八运 vs 三元九运": "/api/v1/xuankong/yun",
        },
        "L1_三元龙门水法": {
            "龙门八局水法（坐山+来水方+去水方+聚潭）": "/api/v1/sanyuan/longmen?shan=戌&in_dir=甲&out_dir=巽&pool=0",
        },
        "L2_风后奇门": {
            "符号系统": "/api/v1/qimen/symbols",
            "吉凶格局表": "/api/v1/qimen/patterns",
            "定局·公历时刻→局数(POST)": "/api/v1/qimen/dingju",
            "排盘计算(POST)": "/api/v1/qimen/paipan",
        },
        "L3_民事择吉": {
            "三才合参裁决·候选日→推荐度(POST)": "/api/v1/hecan/judge",
            "裁决+大模型解读(POST)": "/api/v1/hecan/explain",
        },
        "L4_大六壬判断层": {
            "排盘+三传+六亲+遁干+分类占": "/api/v1/liuren/judge?date=2026-02-10&hour=09:00&zhanlei=求财",
        },
        "L5_基础知识": {
            "目录（十主题+自检清单）": "/api/v1/basics",
            "单主题全表": "/api/v1/basics/{主题}",
            "廿八宿值日查询（商工业软约束）": "/api/v1/ershiba/zhiri?date=YYYY-MM-DD&event=开张",
        },
    }


@app.get("/api/v1/layers", tags=["架构"])
def layers():
    return load("layers.json")


# ---------------------------------------------------------------- L0 斗首择日

@app.get("/api/v1/doushou/mountains", tags=["L0 炉传斗首择日"])
def doushou_mountains(wx: Optional[str] = None):
    """二十四山斗首五行 + 六亲表。可按斗首五行过滤：?wx=土"""
    d = load("doushou_mountains.json")
    rows = d["mountains"]
    if wx:
        rows = [r for r in rows if r["斗首五行"] == wx]
        if not rows:
            raise HTTPException(400, f"斗首五行须为 金/木/水/火/土 之一")
    return {"meta": d["meta"], "count": len(rows), "mountains": rows,
            "liuqin_nature": d["liuqin_nature"], "aliases": d["aliases"]}


@app.get("/api/v1/doushou/mountains/{shan}", tags=["L0 炉传斗首择日"])
def doushou_mountain(shan: str):
    """单山查询，如 /api/v1/doushou/mountains/壬"""
    d = load("doushou_mountains.json")
    for r in d["mountains"]:
        if r["山"] == shan:
            return {"meta": d["meta"], "mountain": r, "liuqin_nature": d["liuqin_nature"],
                    "aliases": d["aliases"]}
    raise HTTPException(404, f"未找到山头「{shan}」，二十四山为：壬子癸丑艮寅甲卯乙辰巽巳丙午丁未坤申庚酉辛戌乾亥")


@app.get("/api/v1/doushou/stems", tags=["L0 炉传斗首择日"])
def doushou_stems():
    """天干化气、番化诀、天干番化五行表、五干化气生旺墓绝表、五星吉凶"""
    return load("doushou_stems.json")


@app.get("/api/v1/doushou/tongsheng/day", tags=["L0 炉传斗首择日"])
def doushou_tongsheng_day(shan: str = None, date: str = "2026-10-01", hour: str = "09:00", event: str = "开张"):
    """斗首择日每日通胜：给定坐山(可选) + 日期，生成当日完整通胜条目。

    - shan: 坐山（可选；如 子 / 子山 / 子山午向）。不选则仅出基础通胜，不叠加斗首层
    - date: 公历日期 YYYY-MM-DD
    - hour: 参考时辰 HH:MM（影响时柱；斗首时柱随用事时辰变）
    - event: 民间民事事类（开张/兴工），决定廿八宿宜忌取开张类或兴工类
    返回：meta(坐山/斗首五行/日期/农历岁次/月建支/含斗首层/说明) + day(单日条目，含 斗首 字段)
    """
    try:
        from tongsheng import generate_day
        return generate_day(shan, date, hour, event)
    except Exception as e:
        raise HTTPException(400, f"通胜生成失败：{e}")


@app.get("/api/v1/doushou/paipan", tags=["L0 炉传斗首择日"])
def doushou_paipan(shan: str, date: Optional[str] = None, hour: str = "09:00",
                   nian: Optional[str] = None, yue: Optional[str] = None,
                   ri: Optional[str] = None, shi: Optional[str] = None):
    """斗首四柱日课排盘（正常择日排盘）：坐山 + 候选日课四柱 → 三层引擎完整输出。

    四柱来源二选一：
    - date + hour：公历日期 + 参考时辰（节气精度换算四柱；hour 影响时柱）
    - nian/yue/ri/shi：手填四柱干支（优先采用）
    返回：meta（坐山/四柱来源/节气月建）+ input + result（doushou() 完整输出：
    四柱五曜全课含旺衰/房份/出入、番化、元辰得令、月令层、规则命中、综合吉凶、山运克山家）
    """
    from doushou import doushou, parse_mountain
    try:
        parse_mountain(shan)
    except KeyError as e:
        raise HTTPException(400, str(e))

    _GAN = "甲乙丙丁戊己庚辛壬癸"
    _ZHI = "子丑寅卯辰巳午未申酉戌亥"
    pillars = None
    src = None
    jieqi = yuejian = None
    if all([nian, yue, ri, shi]):
        for k, v in (("年柱", nian), ("月柱", yue), ("日柱", ri), ("时柱", shi)):
            if len(v) != 2 or v[0] not in _GAN or v[1] not in _ZHI:
                raise HTTPException(400, f"{k}须为两字干支（如 甲子），收到 {v!r}")
        pillars = {"年柱": nian, "月柱": yue, "日柱": ri, "时柱": shi}
        src = "手填四柱"
    elif date:
        try:
            from dingju import dingju as _dj
            res = _dj(date, hour)
            pillars = res["四柱"]
            jieqi = res.get("节气")
            yuejian = res.get("月建")
        except Exception as e:
            raise HTTPException(400, f"公历换算失败（date=YYYY-MM-DD, hour=HH:MM）：{e}")
        src = "公历换算（节气精度）"
    else:
        raise HTTPException(400, "请提供 date+hour（公历日期+时辰）或 nian/yue/ri/shi（手填四柱）")

    try:
        r = doushou(shan, pillars)
    except Exception as e:
        raise HTTPException(400, f"排盘失败：{e}")
    meta = {"接口": "/api/v1/doushou/paipan", "坐山": r["坐山"], "四柱来源": src}
    if jieqi:
        meta["节气"] = jieqi
        meta["月建"] = yuejian
    return {"meta": meta, "input": {"坐山": r["坐山"], "四柱": pillars}, "result": r}


# ---------------------------------------------------------------- C.79-34 显式披露（disclosure）
# scan「候选日」仅为部分判据筛选结果，非全量吉日。disclosure 为产品层诚实告知，
# 详见 docs/完工度地图.md F1。disclosure_version 独立演进，不与判据轴版本耦合。
# 四栏由 C.79-34 wiring 全查 + C.79-35 纠错（T-3）确定；D5-a 据外考 E-1/E-3 更新附注文字并 bump 至 1.1。
# 归类契约（C.79-35 成文，见下方注释）：unwired 须「已实现」正证据；sha 须「全库零接线」正证据，
# 某能力在库但子能力缺正证据可暂留 sha，但 MUST 附注（如六壬定时）；婚娶筛选库整库未接 scan（F6）以伞形条目一把罩住。
# S-1（单一源小单）：本字典已不再在此硬编码——唯一事实源是 fixtures/scan_disclosure.json，
# 此处按其 py 投影装配；如需改动，改 json 后跑 test_scan_disclosure.py 的 S-1 同步锁。
def _load_scan_disclosure() -> dict:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "fixtures", "scan_disclosure.json"), encoding="utf-8") as f:
        _src = json.load(f)
    _d = {"disclosure_version": _src["disclosure_version"], "statement": _src["statement"]}
    for _b, _items in _src["buckets"].items():
        _d[_b] = [_it["py"] for _it in _items]
    return _d


_SCAN_DISCLOSURE = _load_scan_disclosure()
# disclosure 归类契约（成文·C.79-35 T-3）：
#   ① judged_axes        —— scan 已硬算/已定级的判据轴（14 项）。
#   ② unjudged_sha       —— 真空缺或「全库零接线」的未判凶煞；归此须有「整库未接线」正证据。
#                            某能力在库但子能力缺正证据，可暂留 sha，但 MUST 附注说明（如六壬定时）。
#   ③ unjudged_advice    —— 婚帖格式材料（B1–B9，9 项，引擎不立项收口存备）。
#   ④ unwired_capabilities —— 已实现但未接 scan 的能力；归此须有「已实现」正证据，无正证据不得入。
#                            婚娶筛选库（hunqu.marriage_screen 主链）整库未接 scan（F6），以伞形条目一把罩住，不逐项单列。
# disclosure_version  bump 规则（D5-a 修订，取代 C.79-35 旧则）：
#   旧则「仅形状（栏数/键名）变更才 bump」已由总工 D5-a 裁定放宽——附注文字属对外契约，
#   内容修订同样 bump，使下游（PWA／第三方）可凭版本号识别文案变更。故 D5-a 内容修订：1.0 → 1.1。
#   桶容形状未变，仍 14/9/9/4。修订明细入 docs/execution_ledger.md。


@app.get("/api/v1/doushou/scan", tags=["L0 炉传斗首择日"])
def doushou_scan(shan: Optional[str] = None, start: str = None, end: str = None,
                 hour: str = "09:00", event: str = "民事择吉",
                 zhu_birth: Optional[str] = None, zhu_time: str = "12:00",
                 zhu_nianzhu: Optional[str] = None, zhu_yuezhu: Optional[str] = None,
                 zhu_rizhu: Optional[str] = None, zhu_shizhu: Optional[str] = None,
                 date_type: str = "solar", start_run: int = 0, end_run: int = 0,
                 max_days: int = 1827, top: int = 62):
    """择日流程扫描（先避凶，再趋吉）：用事 + 主事人 + 坐山(可选) + 日期区间 → 逐日排盘 → 避凶标注 → 分级排序。

    流程（用户拍板 2026-10-23）：先定事和人 → 排年月日时 → 验成日课；核心八字：先避凶，再趋吉。
    - event   : 用事类型（主用事 7 项或农民历术语；兼容「开业/开张/开市」→开业）
    - zhu_birth : 主事人生辰 YYYY-MM-DD（可选；只填年传 YYYY-06-01 按年中定年命）
    - zhu_nianzhu 等 : 主事人手填四柱（可选；年柱必填两字干支，给了优先于生辰）
    - date_type : start/end 的历法 solar=公历（默认）/ lunar=农历（YYYY-M-D；闰月传 start_run/end_run=1）
    - shan    : 坐山（可选；婚娶/上任/开业/民事可不选，仅走通书层；修造/入火/安葬建议选，叠加斗首层）
    避凶标注（当前可硬算项）：冲主事人生肖 / 月破 / 岁破（日支冲太岁）/ 四离四绝 / 三煞（坐山犯年三煞方）/ 岁破方（坐山犯年岁破方）/ 五黄（年五黄到坐山 L1 否决、日五黄 L2 提示）。
    未判与已实现未接项见响应 disclosure 四栏（单一事实源，见 docs/完工度地图.md F1）；五黄已实装（B6 §二），不臆造。
    """
    from datetime import date, timedelta
    from doushou import doushou, parse_mountain
    from dingju import dingju as _dj
    from tongsheng import build_day
    from zibai_wuhuang import (year_wuhuang_for_date, day_center, wuhuang_gong_from_center,
                      WUHUANG_JUDGE_VERSION, shan_gong, GONG_DIR)
    from tiande import tiande_day
    _TIANDE_GUA = {"申": "坤", "亥": "乾", "寅": "艮", "巳": "巽"}  # 四维卦→本宫地支（卯/午/酉/子四月天德为卦，对外双标呈现）

    _ZHI = "子丑寅卯辰巳午未申酉戌亥"
    _ZHI_SHENG = {"子": "鼠", "丑": "牛", "寅": "虎", "卯": "兔", "辰": "龙", "巳": "蛇",
                  "午": "马", "未": "羊", "申": "猴", "酉": "鸡", "戌": "狗", "亥": "猪"}
    _CHONG_PAIR = {"子": "午", "午": "子", "丑": "未", "未": "丑", "寅": "申", "申": "寅",
                   "卯": "酉", "酉": "卯", "辰": "戌", "戌": "辰", "巳": "亥", "亥": "巳"}
    # 坐山 L1 硬闸（年级否决）：三煞方三方 / 岁破方（年支六冲），依据 B6 §一/§三（协纪卷三十四）
    _SANSHA_THREE = {
        "子": ["巳", "午", "未"], "丑": ["寅", "卯", "辰"], "寅": ["亥", "子", "丑"],
        "卯": ["申", "酉", "戌"], "辰": ["巳", "午", "未"], "巳": ["寅", "卯", "辰"],
        "午": ["亥", "子", "丑"], "未": ["申", "酉", "戌"], "申": ["巳", "午", "未"],
        "酉": ["寅", "卯", "辰"], "戌": ["亥", "子", "丑"], "亥": ["申", "酉", "戌"],
    }  # 岁破方 = 年支六冲，复用 _CHONG_PAIR（子→午…）
    _LI_JJ = {"春分": "四离", "秋分": "四离", "夏至": "四离", "冬至": "四离",
              "立春": "四绝", "立夏": "四绝", "立秋": "四绝", "立冬": "四绝"}
    _RANK = {"吉": 0, "可用": 1, "平": 2, "凶": 3, "极凶": 4}

    # ---- 用事配置（主用事 7 项；农民历术语按「归主类」套用主逻辑，附原文批注） ----
    ycfg = load("yongshi.json")
    ev_map = {e["key"]: e for e in ycfg["用事"]}
    term_map = {t["key"]: t for t in ycfg.get("农民历术语", [])}
    ev_alias = {"开张": "开业", "开业": "开业", "开市": "开业"}
    ev_key = ev_alias.get(event, event)
    if ev_key in ev_map:
        ev = dict(ev_map[ev_key])
    elif ev_key in term_map:
        t = term_map[ev_key]
        ev = dict(ev_map.get(t.get("归主类"), ev_map["民事择吉"]))
        ev["key"] = ev_key
        ev["分类"] = "农民历术语"
        ev["术语批注"] = t["批注"]
        ev["归主类"] = t.get("归主类") or "民事择吉"
    else:
        raise HTTPException(400, "未知用事类型「%s」；可选主用事：%s，或农民历术语 %d 条"
                            % (event, "、".join(ev_map), len(term_map)))

    # ---- 坐山（可选）----
    shan_name = None
    if shan and shan.strip():
        try:
            shan_name = parse_mountain(shan)
        except KeyError as e:
            raise HTTPException(400, str(e))

    # ---- 主事人：手填四柱优先，其次公历生辰 ----
    # 2026-11-04 机主令「择日必须四柱齐全」+《宪法》第十二条第三款：
    #   主事人四柱缺年/月/日/时任一柱即拒入，不得静默以 "-" 占位（那是静默改值、
    #   且是以非四柱论吉凶）。公历生辰路径换算所得四柱同样须齐全。
    _GAN_SET = "甲乙丙丁戊己庚辛壬癸"
    _ZHI_SET = "子丑寅卯辰巳午未申酉亥"
    zhu = None
    if zhu_nianzhu:
        for k, v in (("年柱", zhu_nianzhu), ("月柱", zhu_yuezhu), ("日柱", zhu_rizhu), ("时柱", zhu_shizhu)):
            if v and (len(v) != 2 or v[0] not in _GAN_SET or v[1] not in _ZHI_SET):
                raise HTTPException(400, "主事人%s须为两字干支（如 甲子），收到 %r" % (k, v))
        _miss = [k for k, v in (("年柱", zhu_nianzhu), ("月柱", zhu_yuezhu),
                                ("日柱", zhu_rizhu), ("时柱", zhu_shizhu)) if not (v or "").strip()]
        if _miss:
            raise HTTPException(
                422,
                "主事人四柱不齐（缺 %s）：择日必须四柱齐全（年·月·日·时），已中止。"
                "请补全四柱后再择日。" % "、".join(_miss)
            )
        yz = zhu_nianzhu[1]
        zhu = {"四柱": {"年柱": zhu_nianzhu, "月柱": zhu_yuezhu,
                        "日柱": zhu_rizhu, "时柱": zhu_shizhu},
               "生肖": _ZHI_SHENG.get(yz, "?"), "年支": yz, "来源": "手填四柱"}
    elif zhu_birth and zhu_birth.strip():
        try:
            from bazi import solar_to_bazi
            bz = solar_to_bazi(zhu_birth, zhu_time or "12:00")
            _bmiss = [k for k in ("年柱", "月柱", "日柱", "时柱")
                      if not str((bz.get("四柱") or {}).get(k) or "").strip()]
            if _bmiss:
                raise HTTPException(
                    422,
                    "主事人四柱不齐（缺 %s）：择日必须四柱齐全（年·月·日·时），已中止。"
                    "请改用手填四柱或补全生辰后再择日。" % "、".join(_bmiss)
                )
            yz = bz["四柱"]["年柱"][1]
            zhu = {"生辰": zhu_birth, "年柱": bz["四柱"]["年柱"], "四柱": bz["四柱"],
                   "生肖": _ZHI_SHENG.get(yz, "?"), "年支": yz, "来源": "公历生辰"}
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(400, "主事人生辰换算失败：%s" % e)
    else:
        raise HTTPException(
            422,
            "主事人四柱未提供：择日必须四柱齐全（年·月·日·时），已中止。"
            "请填写主事人四柱（手填四柱或公历生辰）后再择日。"
        )

    # ---- 区间校验（支持农历输入） ----
    if date_type == "lunar":
        import sxtwl

        def _l2s(s, run):
            y, m, d = map(int, s.split("-"))
            sd = sxtwl.fromLunar(y, m, d, bool(run))
            return date(sd.getSolarYear(), sd.getSolarMonth(), sd.getSolarDay())
        try:
            d0 = _l2s(start, start_run)
            d1 = _l2s(end, end_run)
        except Exception as e:
            raise HTTPException(400, "农历日期换算失败（格式 YYYY-M-D，闰月请传闰月标志）：%s" % e)
    else:
        try:
            d0 = date.fromisoformat(start)
            d1 = date.fromisoformat(end)
        except (ValueError, TypeError):
            raise HTTPException(400, "start/end 须为 YYYY-MM-DD 格式")
    if d1 < d0:
        raise HTTPException(400, "起始日期 %s 晚于结束日期 %s" % (start, end))
    n_days = (d1 - d0).days + 1
    if n_days > max_days:
        raise HTTPException(400, "区间 %d 天超过上限 %d 天（约 5 年＝1827 天），请缩短区间或更换用事" % (n_days, max_days))

    ev_cls = ev.get("廿八宿事类") or "开张"   # 廿八宿事类映射（缺省按开张，标注见诚实边界）
    yipei = ev.get("建除宜配")

    rows = []
    d = d0
    while d <= d1:
        iso = d.isoformat()
        try:
            res = _dj(iso, hour)
            p = res["四柱"]
            day = build_day(shan_name, iso, hour, ev_cls)
            r = doushou(shan_name, p) if shan_name else None
        except Exception as e:
            raise HTTPException(400, "%s 排盘失败：%s" % (iso, e))

        ri_zhi = p["日柱"][1]
        tags = []
        yue_zhi = res["月建"]["月支"]
        year_zhi = p["年柱"][1]
        # ---- 坐山 L1 硬闸（年级否决：坐山∈当年三煞方/岁破方 → 全年否决，非按日筛）----
        if shan_name:
            _sha_three = _SANSHA_THREE.get(year_zhi, [])
            if shan_name in _sha_three:
                tags.append("三煞（坐山%s犯%s年三煞方%s）" % (shan_name, year_zhi, "·".join(_sha_three)))
            if shan_name == _CHONG_PAIR.get(year_zhi):
                tags.append("岁破方（坐山%s犯%s年岁破方%s）" % (shan_name, year_zhi, _CHONG_PAIR[year_zhi]))
            # 年五黄（三元九星·协纪卷八·C.79-32 顺逆钉正：base−t 逆推，判据版本 0.2.5）：坐山犯年五黄方 → L1 否决（与三煞/岁破方同构；无坐山零漂移）
            # 0.2.4 顺行误版即废（未出沙箱、未上真机、无遗留）；0.2.5 跳版与 JS 移植并入 D3。
            _yw_gong = year_wuhuang_for_date(d)
            if shan_gong(shan_name) == _yw_gong:
                tags.append("五黄（坐山%s犯%s年五黄方%s（%s））" % (shan_name, year_zhi, _yw_gong, GONG_DIR[_yw_gong]))
        if _CHONG_PAIR.get(ri_zhi) == yue_zhi:
            tags.append("月破（日支%s冲月建%s）" % (ri_zhi, yue_zhi))
        if _CHONG_PAIR.get(ri_zhi) == year_zhi:
            tags.append("岁破（日支%s冲太岁%s）" % (ri_zhi, year_zhi))
        if zhu and _CHONG_PAIR.get(ri_zhi) == zhu["年支"]:
            tags.append("冲主事人（主事人生肖%s，日支%s）" % (zhu["生肖"], ri_zhi))
        jq = res.get("节气", {})
        nxt, nxt_t = jq.get("下一节气"), jq.get("下节时刻", "")
        if nxt in _LI_JJ and nxt_t and nxt_t[:10] == (d + timedelta(days=1)).isoformat():
            tags.append("%s（%s前一日，大事不用）" % (_LI_JJ[nxt], nxt))

        # ---- 日紫白（值日星·三元日白·节气甲子锚）：入明细 + 日五黄 L2 提示（不依赖坐山）----
        _dc = day_center(d)
        day_zibai = {"值日星": _dc, "五黄方": wuhuang_gong_from_center(_dc), "日五黄": _dc == 5}
        if _dc == 5:
            tags.append("日五黄（值日星五黄·日紫白入中宫＝五黄·凶轻不否决）")
        # ---- 天德月德（F7·节气月取·E-2 卡）：通用解煞吉神，诸事皆宜；仅作判据轴标注，不进避凶 tags ----
        _td = tiande_day(iso, hour)

        jc = day.get("建除", "")
        hd = day.get("黄道", {})
        row = {
            "日期": iso,
            "农历": day.get("农历"),
            "四柱": p,
            "建除": jc,
            "黄道": {"值神": hd.get("值神"), "黄黑": hd.get("黄黑")},
            "冲煞": day.get("冲煞"),
            "避凶标注": tags,
            "日紫白": day_zibai,
            "建除宜配": {"宜配": yipei, "命中": bool(yipei and jc in yipei)},
            "廿八宿吉凶": (day.get("廿八宿") or {}).get("吉凶"),
            "天德月德": {
                "天德": (_td["天德"] if _td["天德"] not in _TIANDE_GUA
                         else "%s(%s)" % (_TIANDE_GUA[_td["天德"]], _td["天德"])),
                "月德": _td["月德"], "天德日": _td["天德日"], "月德日": _td["月德日"],
            },
        }
        if r is not None:
            lv = ("极凶" if r["综合吉凶"].startswith("极凶") else
                  "凶" if r["综合吉凶"].startswith("凶") else
                  "可用" if r["综合吉凶"].startswith("可用") else
                  "吉" if r["综合吉凶"].startswith("吉") else "平")
            row["斗首"] = {
                "等级": lv,
                "综合吉凶": r["综合吉凶"],
                "吉曜数": r["吉曜数"], "凶曜数": r["凶曜数"], "中曜数": r["中曜数"],
                "日柱五曜": r["日柱五曜"], "日柱番化吉": r["日柱番化吉"],
                "规则摘要": r["规则命中"][:3],
            }
            row["_rank"] = _RANK[lv]
        else:
            row["斗首"] = None
            row["_rank"] = 99
        rows.append(row)
        d += timedelta(days=1)

    rows.sort(key=lambda x: (len(x["避凶标注"]), x["_rank"], x["日期"]))

    stat = {"总天数": n_days, "避凶违规日数": sum(1 for x in rows if x["避凶标注"])}
    for k in ("吉", "可用", "平", "凶", "极凶"):
        stat[k] = sum(1 for x in rows if (x["斗首"] or {}).get("等级") == k)

    return {
        "meta": {
            "接口": "/api/v1/doushou/scan",
            "用事": {"key": ev["key"], "分类": ev["分类"], "主事人": ev["主事人"],
                     "侧重": ev["侧重"], "建除宜配": yipei, "需坐山": ev["需坐山"],
                     "归主类": ev.get("归主类"), "术语批注": ev.get("术语批注")},
            "坐山": shan_name,
            "斗首五行": (next((m["斗首五行"] for m in load("doushou_mountains.json")["mountains"]
                               if m["山"] == shan_name), None) if shan_name else None),
            "主事人": zhu,
            "四柱来源": "公历换算（节气精度）",
            "历法": "农历输入" if date_type == "lunar" else "公历",
            "参考时辰": hour,
            "区间": [start, end],
            "公历区间": [d0.isoformat(), d1.isoformat()],
            "流程定位": ("先定事和人 → 排年月日时 → 验成日课；先避凶，再趋吉。"
                        "有坐山：通书层+斗首层；无坐山：仅通书层。"
                        "排序：避凶违规少 → 斗首等级高 → 日期先后。"),
        },
        "统计": stat,
        "wuhuang_judge_version": WUHUANG_JUDGE_VERSION,
        "候选日": rows[:top],
        "disclosure": _SCAN_DISCLOSURE,
            "依据待补": "（未判与已实现未接项见响应 disclosure 四栏，单一事实源；五黄已实装·B6 §二，不臆造）",
    }


@app.get("/api/v1/bazi/pillars", tags=["M1 八字"])
def bazi_pillars(date: str, time: str = "12:00", date_type: str = "solar", run: int = 0):
    """生辰 → 四柱干支（+ 生肖/农历对照/年支/日主/喜用神）。

    供前端随生辰变动实时换算主事人八字，无需手填干支。
    - date: 公历 YYYY-MM-DD（date_type=solar 默认）；农历 YYYY-M-D（date_type=lunar）
    - date_type: solar=公历生辰（默认，行为与旧版一致）；lunar=农历生辰
    - run: 农历闰月标志，仅 date_type=lunar 有效；1=闰月、0=平月
    - time: 出生时刻 HH:MM（默认 12:00；不知时辰时按正午，年柱/月柱/日柱不受影响）
    注：年柱以立春为界、月柱以节为界（复用 dingju 节气精度），非农历正月初一分界；
        农历生辰仅用于「农历日期→公历日期」换算，四柱口径与公历生辰完全一致（不按正月初一切换年柱）。
        闰月标志须该年确有此闰月：sxtwl.fromLunar 对无效闰月不报错而是静默算出错误公历日，故以
        sxtwl.getRunMonth(y)==m 前置校验，防止臆造日期（宪法第三条）。
    """
    _ZHI_SHENG = {"子": "鼠", "丑": "牛", "寅": "虎", "卯": "兔", "辰": "龙", "巳": "蛇",
                  "午": "马", "未": "羊", "申": "猴", "酉": "鸡", "戌": "狗", "亥": "猪"}
    if date_type not in ("solar", "lunar"):
        raise HTTPException(400, "date_type 仅支持 solar（公历）/ lunar（农历）")
    try:
        import sxtwl
        from bazi import solar_to_bazi
        from tongsheng import _lunar_month_name, _lunar_day_name
        solar_date = date
        if date_type == "lunar":
            ly, lm, ld = map(int, date.split("-"))
            if not (1 <= lm <= 12 and 1 <= ld <= 30):
                raise ValueError("农历月须 1~12、日须 1~30")
            if run:
                if sxtwl.getRunMonth(ly) != lm:
                    raise ValueError("农历 %d 年无闰 %d 月，闰月标志不成立" % (ly, lm))
            sd = sxtwl.fromLunar(ly, lm, ld, bool(run))
            solar_date = "%04d-%02d-%02d" % (sd.getSolarYear(), sd.getSolarMonth(), sd.getSolarDay())
            # 农历输入的对照直接按用户输入命名（保「闰」字）；sxtwl.fromSolar 反查会丢闰月标记，故不用反查
            lunar_txt = ("闰" if run else "") + _lunar_month_name(lm) + _lunar_day_name(ld)
        else:
            gy, gm, gd = map(int, date.split("-"))
            sd = sxtwl.fromSolar(gy, gm, gd)
            lunar_txt = _lunar_month_name(sd.getLunarMonth()) + _lunar_day_name(sd.getLunarDay())
        r = solar_to_bazi(solar_date, time)
        p = r["四柱"]
        return {
            "公历": solar_date, "农历": lunar_txt, "历法": "农历" if date_type == "lunar" else "公历",
            "时刻": time, "四柱": p,
            "年柱": p["年柱"], "年支": p["年柱"][1],
            "生肖": _ZHI_SHENG.get(p["年柱"][1], "?"),
            "日主": r.get("日主"),
            "喜用神": r.get("喜用神"),
            "节气": r.get("节气"), "月建": r.get("月建"),
            "口径": "年柱以立春分界、月柱以节分界（非农历正月初一）；农历生辰仅换算日期、四柱口径不变；不知时刻者按 12:00，年月日柱不受影响",
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, "生辰换算失败：%s" % e)


@app.get("/api/v1/bazi/month_lunar", tags=["M1 八字"])
def bazi_month_lunar(year: int, month: int):
    """给定公历年月 → 该月每日对应的农历月日标签（供日历农历模式显示）。

    - year/month: 公历年月
    - 返回 {"year","month","labels":[{"d":1,"lunar":"x月初y"}, ...]}
    - 复用 sxtwl.fromSolar 与 tongsheng 农历命名（闰月标「闰」），与日课贴农历口径一致。
    """
    try:
        import calendar, sxtwl
        from tongsheng import _lunar_month_name, _lunar_day_name
        ndays = calendar.monthrange(year, month)[1]
        labels = []
        for d in range(1, ndays + 1):
            sd = sxtwl.fromSolar(year, month, d)
            labels.append({"d": d, "lunar": _lunar_month_name(sd.getLunarMonth()) + _lunar_day_name(sd.getLunarDay())})
        return {"year": year, "month": month, "labels": labels}
    except Exception as e:
        raise HTTPException(400, "农历月历生成失败：%s" % e)


@app.get("/api/v1/shichen/bazi", tags=["M1 八字"])
def shichen_bazi(date: str):
    """选定日 → 当日十二时辰完整四柱（年/月/日柱固定，时柱逐时按五鼠遁推演）。

    供「择时」参考：在已定用事日基础上，把子丑寅卯…亥十二时辰逐一排盘，输出每时辰完整四柱。
    - 年柱以立春为界、月柱以节为界、日柱按日历日（复用 dingju 节气精度，与全系统口径一致）。
    - 时柱：五鼠遁（日干→子时起干）；子时为当日日柱口径（晚子时同用当日日干，不跨日）。
    注：若当日恰逢「节」交节时刻，跨时刻的月柱以各时辰自身 dingju 结果为准（不取单一基准）。
    """
    try:
        from dingju import dingju
        # 十二时辰代表时刻（北京时间）：子时23–01取00:30；其余取各段中点
        reps = ["00:30", "02:00", "04:00", "06:00", "08:00", "10:00",
                "12:00", "14:00", "16:00", "18:00", "20:00", "22:00"]
        names = ["子时 23:00–01:00", "丑时 01:00–03:00", "寅时 03:00–05:00", "卯时 05:00–07:00",
                 "辰时 07:00–09:00", "巳时 09:00–11:00", "午时 11:00–13:00", "未时 13:00–15:00",
                 "申时 15:00–17:00", "酉时 17:00–19:00", "戌时 19:00–21:00", "亥时 21:00–23:00"]
        zhi_order = "子丑寅卯辰巳午未申酉戌亥"
        rows = []
        for i, (rt, nm) in enumerate(zip(reps, names)):
            p = dingju(date, rt)["四柱"]
            rows.append({
                "序": i + 1,
                "时辰": zhi_order[i],
                "时辰名": nm,
                "四柱": {"年柱": p["年柱"], "月柱": p["月柱"], "日柱": p["日柱"], "时柱": p["时柱"]},
            })
        return {
            "日期": date,
            "口径": "年柱以立春为界、月柱以节为界、日柱按日历日；时柱五鼠遁，子时按当日日干（晚子时不跨日）。与全系统 dingju 口径一致。",
            "十二时辰": rows,
        }
    except Exception as e:
        raise HTTPException(400, "十二时辰四柱推演失败（date=YYYY-MM-DD）：%s" % e)


@app.get("/api/v1/yongshi", tags=["L0 炉传斗首择日"])
def yongshi_config():
    """用事类型配置：分类/主事人要求/侧重/建除宜配/需坐山（供前端下拉与流程说明）。"""
    return load("yongshi.json")


# ---------------------------------------------------------------- L1 玄空大卦

@app.get("/api/v1/xuankong/hexagrams", tags=["L1 玄空大卦"])
def xuankong_hexagrams(yun: Optional[int] = None, star: Optional[str] = None,
                       group: Optional[str] = None):
    """六十四卦卦运全表（64 卦，一至九运）。
    过滤：?yun=8 ｜ ?star=左辅 ｜ ?group=江东
    """
    d = load("xuankong_hexagrams.json")
    rows = d["hexagrams"]
    if yun is not None:
        rows = [r for r in rows if r["卦运"] == yun]
    if star:
        rows = [r for r in rows if r["九星"] == star]
    if group:
        rows = [r for r in rows if group in r["三般卦"]]
    if not rows:
        raise HTTPException(400, "过滤无结果。yun 取值 1-9（无5）；star=贪狼/巨门/禄存/文曲/武曲/破军/左辅/右弼；group=父母/江东/江西")
    return {"meta": d["meta"], "count": len(rows), "hexagrams": rows}


@app.get("/api/v1/xuankong/hexagrams/{name}", tags=["L1 玄空大卦"])
def xuankong_hexagram(name: str):
    """单卦查询，如 /api/v1/xuankong/hexagrams/泰 或 /api/v1/xuankong/hexagrams/地天泰"""
    d = load("xuankong_hexagrams.json")
    for r in d["hexagrams"]:
        if r["卦名"] == name or r["全名"] == name:
            return {"meta": d["meta"], "hexagram": r}
    raise HTTPException(404, f"未找到卦「{name}」，可用卦名如：乾/泰/否/既济/需/大畜/小畜 等")


@app.get("/api/v1/xuankong/yun", tags=["L1 玄空大卦"])
def xuankong_yun():
    """二元八运（先天卦运·地运）与三元九运（后天卦运·天运）对照表"""
    return load("xuankong_yun.json")


# ---------------------------------------------------------------- 三元龙门八局水法

@app.get("/api/v1/sanyuan/longmen", tags=["L1 三元龙门水法"])
def sanyuan_longmen(shan: str, in_dir: str, out_dir: str, pool: int = 0):
    """三元龙门八局水法：坐山 + 来水方 + 去水方（+去水方聚潭）→ 八位吉凶判定。

    - shan: 坐山，24山单字或「X山Y向」文本（如 戌 / 戌山乾向）
    - in_dir: 来水方，24山单字（如 甲）
    - out_dir: 去水方，24山单字（如 巽）
    - pool: 去水方外有湖潭/水塘深聚填 1（反局条件）；阳宅路巷当水与真水同论
    返回：坐山卦/向首/八位表、来水去水命中位与级别、消亡败绝/反局/合局、三曜警示、
          库池注、正副窍、分房、逐坐山断语照录、备注（分歧披露）。
    """
    try:
        from longmen_shui import query
        return query(shan, in_dir, out_dir, 聚潭=bool(pool))
    except KeyError as e:
        raise HTTPException(400, f"山名无法识别（需二十四山之一）：{e}")
    except Exception as e:
        raise HTTPException(400, f"水法判定失败：{e}")


# ---------------------------------------------------------------- L2 风后奇门

@app.get("/api/v1/qimen/symbols", tags=["L2 风后奇门"])
def qimen_symbols():
    """奇门符号系统：三奇、六仪、九星、八门、八神、九宫"""
    return load("qimen_symbols.json")


@app.get("/api/v1/qimen/patterns", tags=["L2 风后奇门"])
def qimen_patterns(jx: Optional[str] = None):
    """吉凶格局表（据《烟波钓叟歌》整理）。过滤：?jx=吉 ｜ ?jx=凶"""
    d = load("qimen_patterns.json")
    rows = d["patterns"]
    if jx:
        rows = [r for r in rows if r["吉凶"] == jx]
    return {"meta": d["meta"], "count": len(rows), "patterns": rows}


# ================================================================ 排盘计算
# 转盘奇门（排宫法）：定局由外部给出（或经 /qimen/dingju 自动推算），
# 此处据「局数 + 阴阳遁 + 时柱」推盘。
#
# 旋转规则经五处独立来源交叉验证（三份完整出版盘面 + 两份带值使落宫的实例）：
#   1)《奇门启悟》2002-04-07 08:00 阳遁6局庚辰时（九宫星/干/门/神全）
#   2)《奇门启悟》2005-08-09 12:00 阴遁2局壬午时（九宫星/干/门/神全）
#   3)《奇门遁甲入门篇章》康志刚例：阴遁9局乙巳时（星+门+神）
#   4) 易德轩《奇门遁甲入门(10)》阳遁6局庚辰时（与1同局，值使步数显式枚举）
#   5) 值使门落宫实例两则（2005-08-08 壬申时→震三、2005-12-01 戊辰时→兑七）
# 要点：
#   - 天盘九星与地盘八门同走八宫顺时针环 [坎一,艮八,震三,巽四,离九,坤二,兑七,乾六]，
#     不分阴阳遁恒顺时针；中五无星环位（天禽寄坤二/艮八，乘于本宫星）
#   - 天盘干 = 该宫天盘星「本宫」的地盘干；中五取本地盘干
#   - 值使门自旬首宫起、按洛书九宫数（含中五）阳顺阴逆数「时辰差」步落定，
#     再顺时针布列八门（时辰差 = 时支与旬首支相隔的时辰数）
#   - 八神：值符随时干宫（中五按寄宫），阳遁顺时针、阴遁逆时针
#   - 中五寄宫可选：坤二（永远寄坤二，默认）｜ 二八（阳遁寄艮八、阴遁寄坤二）

GAN = {"甲": 0, "乙": 1, "丙": 2, "丁": 3, "戊": 4, "己": 5, "庚": 6, "辛": 7, "壬": 8, "癸": 9}
ZHI = {"子": 0, "丑": 1, "寅": 2, "卯": 3, "辰": 4, "巳": 5, "午": 6, "未": 7, "申": 8, "酉": 9, "戌": 10, "亥": 11}
GONG = ["坎一", "坤二", "震三", "巽四", "中五", "乾六", "兑七", "艮八", "离九"]
DIR8 = ["北", "西南", "东", "东南", "中", "西北", "西", "东北", "南"]

XUN_MAP = {0: ("甲子", "戊"), 10: ("甲戌", "己"), 8: ("甲申", "庚"),
           6: ("甲午", "辛"), 4: ("甲辰", "壬"), 2: ("甲寅", "癸")}

ZHI_GONG = {"子": 1, "丑": 8, "寅": 8, "卯": 3, "辰": 4, "巳": 4,
            "午": 9, "未": 2, "申": 2, "酉": 7, "戌": 6, "亥": 6}
MINGONG = {"申": "寅", "子": "寅", "辰": "寅",
           "寅": "申", "午": "申", "戌": "申",
           "巳": "亥", "酉": "亥", "丑": "亥",
           "亥": "巳", "卯": "巳", "未": "巳"}

# 八宫顺时针环（转盘奇门天盘/人盘/神盘共用的旋转序；中五不在环上）
CYCLE = [1, 8, 3, 4, 9, 2, 7, 6]
# 环上各宫本星 / 本门（天禽本宫中五，乘于寄宫本星，不独占环位）
STAR_CYCLE = ["天蓬", "天任", "天冲", "天辅", "天英", "天芮", "天柱", "天心"]
DOOR_CYCLE = ["休门", "生门", "伤门", "杜门", "景门", "死门", "惊门", "开门"]
STAR_HOME = {"天蓬": 1, "天任": 8, "天冲": 3, "天辅": 4,
             "天英": 9, "天芮": 2, "天柱": 7, "天心": 6}
SHEN_ORDER = ["值符", "腾蛇", "太阴", "六合", "白虎", "玄武", "九地", "九天"]
YI_QI = ["戊", "己", "庚", "辛", "壬", "癸", "丁", "丙", "乙"]  # 顺布序（阳遁）

TWO_JI = [("癸", "丁", "蛇夭矫", "凶"), ("丁", "癸", "雀入江", "凶"),
          ("乙", "辛", "龙逃走", "凶"), ("辛", "乙", "虎猖狂", "凶")]
KE_YING = {"木": "土", "土": "水", "水": "火", "火": "金", "金": "木"}
GAN_WX = {"甲": "木", "乙": "木", "丙": "火", "丁": "火", "戊": "土",
          "己": "土", "庚": "金", "辛": "金", "壬": "水", "癸": "水"}

JIGONG_DOC = "中五寄宫：坤二（永远寄坤二，默认）｜ 二八（阳遁寄艮八、阴遁寄坤二）"


class PaipanIn(BaseModel):
    jushu: int = Field(..., ge=1, le=9, description="局数 1-9")
    dun: str = Field(..., description="阴阳遁：阳 / 阴")
    shigan: str = Field(..., description="时干：甲~癸")
    shizhi: str = Field(..., description="时支：子~亥")
    rigan: Optional[str] = Field(None, description="日干（用于五不遇时校验，可选）")
    jigong: str = Field("坤二", description=JIGONG_DOC)


@app.post("/api/v1/qimen/paipan", tags=["L2 风后奇门"])
def qimen_paipan(p: PaipanIn):
    """转盘奇门（排宫法）排盘：输入局数、阴阳遁、时柱干支，输出完整盘面。

    含：地盘三奇六仪、旬首/值符/值使、天盘九星与奇仪、八神、八门、空亡、马星、格局提示。
    定局（节气+符头→局数）可用 POST /api/v1/qimen/dingju 由公历时刻自动推算，
    也可直接传其返回的 paipan_input。
    """
    if p.dun not in ("阳", "阴"):
        raise HTTPException(400, "dun 须为「阳」或「阴」")
    if p.shigan not in GAN:
        raise HTTPException(400, f"时干无效：{p.shigan}")
    if p.shizhi not in ZHI:
        raise HTTPException(400, f"时支无效：{p.shizhi}")
    # 中五局（局数=5）按中五寄宫（坤二/二八）处理：天禽乘寄宫本星、值使取寄宫本门，
    # 排盘数学已在天盘星/八门/八神各环支持（含 jigong 寄宫），故不再硬拒（旧注释“局数不取5”过严）。
    if p.jigong not in ("坤二", "二八"):
        raise HTTPException(400, "jigong 须为「坤二」或「二八」")

    d = 1 if p.dun == "阳" else -1
    # 中五寄宫目标宫：坤二=恒2；二八=阳8阴2
    jig = 2 if p.jigong == "坤二" else (8 if p.dun == "阳" else 2)

    def A(palace):
        """旋转定位用的落宫：中五按寄宫目标"""
        return jig if palace == 5 else palace

    # --- 地盘三奇六仪（九宫实布，中五为实宫）---
    dipan = {}
    s = p.jushu - 1
    for i, g in enumerate(YI_QI):
        dipan[(s + d * i) % 9 + 1] = g

    # --- 旬首（据时柱干支）---
    xz = (ZHI[p.shizhi] - GAN[p.shigan]) % 12
    if xz not in XUN_MAP:
        raise HTTPException(400, "时柱干支不配（非六十甲子内）")
    xun_name, xun_gan = XUN_MAP[xz]
    xun_palace = next(g for g, v in dipan.items() if v == xun_gan)

    # --- 空亡 / 马星 ---
    kong = [(xz + 10) % 12, (xz + 11) % 12]
    zhi_rev = {v: k for k, v in ZHI.items()}
    kong_zhi = [zhi_rev[i] for i in kong]
    kong_gong = sorted({ZHI_GONG[z] for z in kong_zhi})
    ma_zhi = MINGONG[p.shizhi]
    ma_gong = ZHI_GONG[ma_zhi]

    # --- 时干落宫（甲隐于旬首六仪之下）---
    shigan_palace = xun_palace if p.shigan == "甲" else next(g for g, v in dipan.items() if v == p.shigan)

    # --- 值符星 / 值使门（旬首落宫的本星本门；中五：值符天禽，值使取寄宫本门）---
    if xun_palace == 5:
        zhifu_star = "天禽"
        zhishi_door = DOOR_CYCLE[CYCLE.index(jig)]
    else:
        zhifu_star = STAR_CYCLE[CYCLE.index(xun_palace)]
        zhishi_door = DOOR_CYCLE[CYCLE.index(xun_palace)]

    # --- 天盘九星：八宫环旋转，位移 = 时干宫 - 旬首宫（中五按寄宫）---
    base_idx = CYCLE.index(A(shigan_palace))
    xun_idx = CYCLE.index(A(xun_palace))
    shift = (base_idx - xun_idx) % 8
    tianpan_star = {}
    for i, st in enumerate(STAR_CYCLE):
        tianpan_star[CYCLE[(i + shift) % 8]] = st
    tianpan_star[5] = "天禽"                    # 中五恒显天禽（本宫）
    rider = STAR_CYCLE[CYCLE.index(jig)]        # 寄宫本星（天芮/天任）乘禽
    rider_palace = next(pg for pg, st in tianpan_star.items() if st == rider and pg != 5)
    tianpan_star[rider_palace] = rider + "(禽)"

    # --- 天盘三奇六仪：该宫天盘星本宫的地盘干；中五取本地盘干 ---
    tianpan_gan = {}
    for pg in range(1, 10):
        if pg == 5:
            tianpan_gan[5] = dipan[5]
        else:
            st = tianpan_star[pg].replace("(禽)", "")
            tianpan_gan[pg] = dipan[STAR_HOME[st]]

    # --- 八门：值使自旬首宫按洛书九宫数（含中五）阳顺阴逆数时辰差步，再顺时针布列 ---
    steps = (ZHI[p.shizhi] - ZHI[zhi_rev[xz]]) % 12
    land = ((xun_palace - 1 + d * steps) % 9) + 1
    if land == 5:
        land = jig                                # 中五无门，按寄宫
    land_idx = CYCLE.index(land)
    val_door_idx = DOOR_CYCLE.index(zhishi_door)
    bamen = {}
    for i, dr in enumerate(DOOR_CYCLE):
        bamen[CYCLE[(land_idx + i - val_door_idx) % 8]] = dr

    # --- 八神：值符随时干宫（中五按寄宫），阳顺阴逆 ---
    shen_base = CYCLE.index(A(shigan_palace))
    bashen = {}
    for i, sh in enumerate(SHEN_ORDER):
        bashen[CYCLE[(shen_base + d * i) % 8]] = sh

    # --- 格局提示（据天盘干加地盘干）---
    hints = []
    for pg in range(1, 10):
        t, di = tianpan_gan.get(pg), dipan.get(pg)
        if not t or not di:
            continue
        if t == "丙" and di == "甲":
            hints.append({"宫": pg, "格局": "鸟跌穴", "吉凶": "吉"})
        if t == "甲" and di == "丙":
            hints.append({"宫": pg, "格局": "龙返首", "吉凶": "吉"})
        if t == "庚" and di == "丙":
            hints.append({"宫": pg, "格局": "白入荧", "吉凶": "凶", "断": "贼即来"})
        if t == "丙" and di == "庚":
            hints.append({"宫": pg, "格局": "荧入白", "吉凶": "吉", "断": "贼须灭"})
        for a, b, nm, jx in TWO_JI:
            if t == a and di == b:
                hints.append({"宫": pg, "格局": nm, "吉凶": jx})
        if t == "乙" and pg == 2:
            hints.append({"宫": pg, "格局": "三奇入墓(乙)", "吉凶": "凶"})
        if t == "丙" and pg == 6:
            hints.append({"宫": pg, "格局": "三奇入墓(丙)", "吉凶": "凶"})
        if t == "丁" and pg == 8:
            hints.append({"宫": pg, "格局": "三奇入墓(丁)", "吉凶": "凶"})

    wuyu = None
    if p.rigan and p.rigan in GAN:
        if KE_YING.get(GAN_WX[p.shigan]) == GAN_WX[p.rigan]:
            wuyu = {"格局": "五不遇时", "吉凶": "凶",
                    "说明": f"时干{p.shigan}({GAN_WX[p.shigan]})克日干{p.rigan}({GAN_WX[p.rigan]})，日月损光明"}

    fuyin = (shift == 0) and (land == A(xun_palace))

    board = []
    for pg in range(1, 10):
        board.append({
            "宫": pg, "宫名": GONG[pg - 1], "方位": DIR8[pg - 1],
            "地盘干": dipan.get(pg), "天盘干": tianpan_gan.get(pg),
            "天盘星": tianpan_star.get(pg), "八门": bamen.get(pg), "八神": bashen.get(pg),
        })

    return {
        "input": {"局数": p.jushu, "阴阳遁": p.dun, "时柱": p.shigan + p.shizhi,
                  "日干": p.rigan, "中五寄宫": p.jigong, "寄宫落宫": GONG[jig - 1]},
        "旬首": {"名": xun_name, "六仪": xun_gan, "落宫": xun_palace, "宫名": GONG[xun_palace - 1]},
        "值符": zhifu_star, "值使": zhishi_door,
        "时干落宫": {"宫": shigan_palace, "宫名": GONG[shigan_palace - 1]},
        "空亡": {"支": kong_zhi, "落宫": [GONG[g - 1] for g in kong_gong]},
        "马星": {"支": ma_zhi, "落宫": GONG[ma_gong - 1]},
        "伏吟": fuyin,
        "五不遇时": wuyu,
        "格局提示": hints,
        "盘面": board,
        "note": ("转盘奇门(排宫法)拆补法排盘；定局可用 /api/v1/qimen/dingju 自动推算；"
                 "星/门/神旋转规则经三份完整出版盘面交叉验证；"
                 "中五寄宫可选（坤二/二八），天禽乘于寄宫本星。"),
        "disclaimer": "传统民俗/术数文化，仅供研究参考，无科学依据",
    }


# ================================================================ L5 基础知识层

BASICS_ALIAS = {
    "yinyang": "阴阳", "xiu": "四象廿八宿", "zhengwuxing": "正五行", "shuangshan": "双山五行",
    "wuhudun": "五虎遁", "wuzidun": "五子遁", "wuyunliuqi": "五运六气",
    "xianhoutian": "先后天八卦", "hetu": "河图洛书", "changsheng": "十二长生",
}


def _basics():
    return load("basics.json")


@app.get("/api/v1/basics", tags=["L5 基础知识"])
def basics_index():
    """基础知识层目录：十个主题 + 生成时自检断言清单（data/basics.json 由 gen_basics.py 生成）"""
    d = _basics()
    checks = d.get("checks", [])
    return {
        "meta": d["meta"],
        "自检断言": {"总数": len(checks),
                 "通过": sum(1 for c in checks if c.startswith("OK")),
                 "失败": sum(1 for c in checks if c.startswith("FAIL")),
                 "清单": checks},
        "topics": {t: {"endpoint": f"/api/v1/basics/{t}",
                       "别名": [a for a, n in BASICS_ALIAS.items() if n == t],
                       "来源等级": d[t].get("source_level"),
                       "来源": d[t].get("source"),
                       "有分歧": bool(d[t].get("争议与边界"))} for t in d["meta"]["topics"]},
    }


@app.get("/api/v1/basics/{topic}", tags=["L5 基础知识"])
def basics_topic(topic: str):
    """单主题全表。可用中文名（如 /api/v1/basics/正五行）或英文名（如 /api/v1/basics/zhengwuxing）

    主题：阴阳 / 四象廿八宿 / 正五行 / 双山五行 / 五虎遁 / 五子遁 / 五运六气 /
    先后天八卦 / 河图洛书 / 十二长生
    """
    d = _basics()
    name = BASICS_ALIAS.get(topic, topic)
    if name not in d or name in ("meta", "checks"):
        raise HTTPException(404, f"未找到主题「{topic}」。可用：{'、'.join(d['meta']['topics'])}，"
                                 f"或英文别名：{', '.join(BASICS_ALIAS)}")
    return d[name]


# ================================================================ 廿八宿值日（L5 基础知识 · 商工业择吉软约束）

from ershiba_xiu import query as _ershiba_query


@app.get("/api/v1/ershiba/zhiri", tags=["L5 基础知识·廿八宿"])
def ershiba_zhiri(date: str, event: str = "开张"):
    """廿八宿值日查询（商工业开张/开业/兴工择吉·软约束维度）。

    - date: 公历 YYYY-MM-DD
    - event: 开张/开业/开市 → 开张类宜忌；兴工/动土/修造 → 兴工类宜忌
    返回：值日宿、七曜、吉凶、开张宜忌、兴工宜忌、事类判定、备注。
    推算锚点 2026-02-17（丙午正月初一,壬戌）= 室宿；三合法交叉验证覆盖 2000-2030。
    """
    try:
        return _ershiba_query(date, event)
    except Exception as e:
        raise HTTPException(400, f"查询失败：{e}")


# ================================================================ 定局引擎（节气+符头 → 局数）

from dingju import dingju as _dingju, DingjuError


class DingjuIn(BaseModel):
    date: str = Field(..., description="公历日期 YYYY-MM-DD")
    time: str = Field(..., description="时刻 HH:MM 或 HH:MM:SS，东八区")


@app.post("/api/v1/qimen/dingju", tags=["L2 风后奇门"])
def qimen_dingju(p: DingjuIn):
    """定局：公历日期+时刻 → 四柱 / 节气 / 符头 / 三元 / 局数（拆补法）。

    严格按节气交节时刻换局；符头取当日往前最近的甲/己日，符头支定元
    （子午卯酉上元、寅申巳亥中元、辰戌丑未下元）；冬至后用阳遁、夏至后用阴遁。
    返回 paipan_input，可直接作为 /api/v1/qimen/paipan 的请求体。
    交节时刻采用寿星天文历（sxtwl），与部分出版物有数分钟至数十分钟差异。
    """
    try:
        return _dingju(p.date, p.time)
    except DingjuError as e:
        raise HTTPException(400, str(e))


# ================================================================ L3 民事择吉·三才合参裁决（P5）

# ---------------------------------------------------------------- 体层四柱完整性闸
# 2026-11-04 机主令「严禁系统以三柱择日」· 宪法级硬拦截（依《择日工程宪法》第五/十一条）
#   福主（婚娶=新娘·女命=太极点）／家人／新郎四柱，皆以「年·月·日·时」为本体，缺一柱即残缺。
#   此前残缺四柱可静默通过：缺时柱/缺月柱时 ti_vetoes 根本不读该柱，不报错、照出结论
#   （实测缺时柱仍出「终选=可用·推荐度44.1」）；缺年柱/日柱则抛 KeyError 崩成 500。
#   二者皆属「以三柱论吉凶」，违用户宪令「四柱都没齐…评什么课」。
#   闸设于**请求模型层**（FastAPI 进端点之前）：缺柱即 422 拒入，任何端点都产不出择日结论。
#   落此层而非埋在 judge_candidate 内的原因：ritietie 端点吞异常（except: pass）、
#   scan 端点逐日吞异常，闸若埋在核心函数会被这两处绕过。
def _require_four_pillars(v, label="福主四柱", required=False):
    """体层四柱完整性闸：缺年/月/日/时任一柱即拒（422，报错为干净原文）。

    required=True 时，**完全不提供四柱**亦拒（而非放行出一份无四柱的择日结论）。
    """
    if v is None:
        if required:
            raise HTTPException(
                422,
                "%s未提供：择日推演必须四柱齐全（年·月·日·时），已中止。"
                "请先填写福主四柱（婚娶=新娘女命）后再择日。" % label
            )
        return v
    if not isinstance(v, dict):
        raise HTTPException(422, "%s格式有误：应为 {年柱,月柱,日柱,时柱} 四柱字典" % label)
    miss = [k for k in ("年柱", "月柱", "日柱", "时柱") if not str(v.get(k) or "").strip()]
    if miss:
        raise HTTPException(
            422,
            "%s不齐（缺 %s）：严禁以三柱择日，已中止。请补全四柱（年·月·日·时）后再择日。"
            % (label, "、".join(miss))
        )
    return v


def _require_family_four_pillars(v):
    """家人多四柱：逐人过完整性闸（家人四柱同为主体，残缺亦属以残缺四柱论吉凶）。"""
    if v is None:
        return v
    for i, item in enumerate(v or []):
        _require_four_pillars(item, "家人%d四柱" % (i + 1))
    return v


# 供 Pydantic 模型标注用（POST 端点自动 422）
# 2026-11-04 机主令「进入择日推演时四柱必须齐全」：福主/事主四柱为**必填**——
#   不提供（None）与提供但不齐，同属「以非四柱论吉凶」，一律拒入。
#   前端三处入口（startBtn/judgeDay/genTie）本已先拦，此闸补的是直连 API 与
#   十二时辰两处（loadShichenRiketie/loadShichenRiketieJudge：getZhu() 返 null 时
#   不带 bazi 上报）绕过后端直出无四柱结论的缺口。
#   注：字段级 AfterValidator 只在「字段被显式提交」时触发；字段整个缺省未传时
#   Pydantic 直接取默认值、validator 根本不跑（实测：bazi 缺省 → HTTP 200 放行）。
#   故「完全不提供」这一档改由基类 _FourPillarBase 的 model_validator 兜住。
FullBazi = Annotated[Optional[dict], AfterValidator(lambda v: _require_four_pillars(v, "福主四柱"))]
FullGroomBazi = Annotated[Optional[dict], AfterValidator(lambda v: _require_four_pillars(v, "新郎四柱"))]
FullFamily = Annotated[Optional[List[dict]], AfterValidator(_require_family_four_pillars)]


class _FourPillarBase(BaseModel):
    """带福主/事主四柱的请求模型共用基类：四柱必填闸。

    2026-11-04 机主令「进入择日推演时四柱必须齐全」：
      - 四柱**完全未提供** → 422（model_validator 兜住字段缺省那一档）；
      - 四柱**提供但缺柱** → 422（字段级 AfterValidator 兜住）；
      两档皆为「以非四柱论吉凶」，一律拒入，不出任何择日结论。
    家人四柱（family）与新郎四柱（groom_bazi）为选填，不在此闸内。
    """

    @model_validator(mode="after")
    def _check_four_pillars_present(self):
        # getattr 兜底：子类未声明 bazi 字段时（如仅 family 的模型）跳过
        if "bazi" in type(self).model_fields and getattr(self, "bazi", None) is None:
            raise HTTPException(
                422,
                "福主四柱未提供：择日推演必须四柱齐全（年·月·日·时），已中止。"
                "请先填写福主四柱（婚娶=新娘女命）后再择日。"
            )
        return self


class HecanIn(_FourPillarBase):
    date: str = Field(..., description="公历日期 YYYY-MM-DD")
    scene: str = Field("开张", description="场景：开张/开业/兴工/动土/修造/婚娶")
    shan: Optional[str] = Field(None, description="坐山（如 艮/子/坤…）；缺省则天时·地利维度跳过")
    hour: str = Field("09:00", description="时辰 HH:mm（影响日课四柱与奇门局）")
    vetoes: Optional[List[str]] = Field(None, description="体层铁定律否决项；非空即硬否决")
    bazi: FullBazi = Field(None, description="体八字四柱 {年柱,月柱,日柱,时柱}；婚娶=新娘/开张=业主/兴工=宅主。提供则自动做六冲硬否决。四柱不齐即 422 拒（严禁以三柱择日）")
    family: FullFamily = Field(None, description="家人多四柱列表（择日真实流程：排福主+家人四柱）；逐人做六冲硬否决（冲本命/冲本体）。家人四柱不齐即拒")
    sex: Optional[str] = Field(None, description="求测人性别：男/女。用于六壬婚姻占视角修正，并与 birth_year 共同推算行年")
    birth_year: Optional[int] = Field(None, description="求测人出生公历年（如 1990）。与 sex 同时给出才推算行年／本命支")
    exclude_dims: Optional[List[str]] = Field(None, description="积木式辅法剔除维（辅法5维内，最多2个；主法不可剔）。辅法=地利·玄空/人和·奇门/神煞·廿八宿/人和·本命贵人/神煞·紫白；传未知或主法维即 422 拒")


@app.post("/api/v1/hecan/judge", tags=["L3 民事择吉"])
def hecan_judge(p: HecanIn):
    """三才合参裁决（两级制）：候选日 → 五维产分 → 铁定律否决 / 加权评分。

    - 体层（新娘/业主八字、坐山）犯硬煞 → 硬否决，不进评分（铁定律）。
    - 五维加权按 plan.md §5 场景模板（动土安葬/婚娶/开业签约）生效，六壬维度随
      体八字年命透传进入加权（未给年命则六壬维度 null 跳过归一，C.6.1.4）。
    - 地利维度「坐山运 vs 日课运」：日课运由日柱干支→纳甲先天卦→二元八运（些子法）推得，非暂缺；日柱不在纳甲四十八局内时中性50并标注（2026-10-30 激活）。
    - 六壬 L1（初传落空亡、三传冲日干寄宫或初传刑日干寄宫；chong 三传全查 / xing 仅初传且含自刑，§4+C.6.6+C.7.1.3）命中 → 候选剔除，否决项标注原因。
    """
    from hecan import judge_candidate
    try:
        return judge_candidate(p.date, p.scene, p.shan, p.hour, p.vetoes, p.bazi, p.family,
                                    birth_year=p.birth_year, sex=p.sex, exclude_dims=p.exclude_dims)
    except ValueError as e:
        raise HTTPException(422, f"exclude_dims 拒入：{e}")
    except Exception as e:
        raise HTTPException(400, f"裁决失败：{e}")


class HecanExplainIn(HecanIn):
    focus: Optional[str] = Field(None, description="用户特别关注（可选），如：赶工期能否用这天")


@app.post("/api/v1/hecan/explain", tags=["L3 民事择吉"])
def hecan_explain_api(p: HecanExplainIn):
    """三才合参裁决 + 大模型解读：先两级制裁决，再由裁决大脑（GLM）做人话解释。

    - 规则层负责定分与铁定律否决；大模型只做综合裁量与人话转译，不修改/臆造任何分数。
    - 归因（哪维拖累/加分）由规则算好后喂给模型，避免小模型数字比较失误。
    """
    from hecan import judge_candidate
    from hecan_explain import explain
    try:
        j = judge_candidate(p.date, p.scene, p.shan, p.hour, p.vetoes, p.bazi, p.family)
        j["详解"] = explain(j, p.focus)
        return j
    except Exception as e:
        raise HTTPException(400, f"解释失败：{e}")


class HecanScanIn(_FourPillarBase):
    start_date: str = Field(..., description="区间起始 公历 YYYY-MM-DD")
    end_date: str = Field(..., description="区间结束 公历 YYYY-MM-DD")
    scene: str = Field("开张", description="场景：开张/开业/兴工/动土/修造/婚娶")
    shan: Optional[str] = Field(None, description="坐山（缺省则天时·地利维度跳过）")
    hour: str = Field("09:00", description="时辰 HH:mm（影响日课四柱与奇门局）")
    vetoes: Optional[List[str]] = Field(None, description="体层铁定律否决项；非空即硬否决")
    bazi: FullBazi = Field(None, description="体八字四柱 {年柱,月柱,日柱,时柱}；婚娶=新娘/开张=业主/兴工=宅主。四柱不齐即 422 拒（严禁以三柱择日）")
    family: FullFamily = Field(None, description="家人多四柱列表；逐人做六冲硬否决（与 judge 同口径）。家人四柱不齐即拒")
    threshold: float = Field(45.0, description="初选阈值：综合推荐度≥此值且无否决→进入初选吉日集")
    exclude_dims: Optional[List[str]] = Field(None, description="积木式辅法剔除维（勾选=参与、未勾=剔除；5辅法内剔除≥3即参与≤2；主法不可剔）。传未知/主法维或参与>2即 422 拒")
    weights: Optional[Dict[str, float]] = Field(None, description="积木配方·③可插拔地基的7维权重覆盖（漏选/None=现状零翻转；主法维不得为0，越界/未知维 422 拒）")


@app.post("/api/v1/hecan/scan", tags=["L3 民事择吉"])
def hecan_scan(p: HecanScanIn):
    """区间批扫（避凶初筛 · 非出单）：一趟扫完主张区间，每日做端到端合参。

    - 复用 judge_candidate 对区间内每个候选日做合参（体层铁律否决 / 五维加权参考 / 六壬L1）。
    - 2026-11-02 机主裁定：废除「综合推荐度≥阈值 排序出单」的打分制出单模式。
      批扫只做两件事：
        ① 铁律否决层命中 → 列入「不宜日」清单（避凶，硬约束，必避）；
        ② 其余列入「可用日」对照（仅呈现各神煞宜忌，不排高下、不评分数、不出吉日榜）。
      分数仅供择日师合参参考，绝不能替代师断、不能批量出单。
    - 区间上限 366 天（约一年）。实测约 0.32 秒/天（92 天≈30 秒，366 天≈2 分钟），
      2026-11-02 机主指令放大区间，仅用于提供更多候选日供挑选，非出单。
    - 注：积木式地基暂缓（机主 2026-10-30 指令），辅法暂按写死五法实现。
    """
    from datetime import date as _date, timedelta as _td
    from hecan import judge_candidate, resolve_exclude, resolve_weights
    # 2026-11-21 机主令·勾选语义：exclude_dims 是入参级约束，须在入口一次校验，
    # 超上限（参与>2）/主法维/未知维 → 422 拒入；不能吞进逐日 try 变成「每日错误」。
    try:
        resolve_exclude(p.exclude_dims, p.scene)
    except ValueError as e:
        raise HTTPException(422, f"exclude_dims 拒入：{e}")
    # 积木配方权重：入参级一次校验（主法维不得0/未知维/越界 → 422），不吞进逐日 try。
    try:
        _weights = resolve_weights(p.weights, p.scene)
    except ValueError as e:
        raise HTTPException(422, f"配方权重拒入：{e}")
    try:
        s = _date.fromisoformat(p.start_date)
        e = _date.fromisoformat(p.end_date)
    except ValueError:
        raise HTTPException(400, "日期格式错误，应为 YYYY-MM-DD")
    if e < s:
        s, e = e, s
    days = (e - s).days + 1
    if days > 366:
        raise HTTPException(400, f"区间过长（{days} 天），上限 366 天（约一年）")
    # 2026-11-04 机主令：日子四柱不齐严禁以三柱择日 —— 批扫须先定时辰，否则整批中止（不进下一步）
    if not (p.hour and str(p.hour).strip()):
        raise HTTPException(422, "用事时辰未定：日子四柱不齐（缺时柱），严禁以三柱择日，批扫已中止。请先择定用事时辰再扫。")
    daily = []
    for i in range(days):
        d = (s + _td(days=i)).isoformat()
        try:
            r = judge_candidate(d, p.scene, p.shan, p.hour, p.vetoes, p.bazi, p.family, exclude_dims=p.exclude_dims, weights=_weights)
            daily.append({
                "日期": d,
                "裁决": r["裁决"],
                "终选": r.get("终选"),      # 唯一权威（与主贴/十二时辰同源）
                "否决项": r["否决项"],      # 全量留档（可追溯），不作分档依据
                "不宜": bool(r.get("不宜")),
                # 2026-11-21 机主令：排盘推演为核心环节——批扫结果逐日携带完整盘面，
                # 供前端「开始择日→排盘」展示。judge_candidate 已实算，此处仅透出（净加法，不动评分）。
                "排盘": r.get("排盘"),
            })
        except Exception as ex:
            daily.append({"日期": d, "错误": str(ex)})
    # 废除打分排序出单：不再按综合推荐度≥阈值筛「初选吉日集」。
    # 改为：按**终选**（唯一权威）分「不宜 / 可用」两栏，不排座次、师断为准。
    # 2026-11-04 机主令·口径统一：分档依据由「否决项非空」改为「终选∈否决/排除」，
    # 否则扫描（按否决项）与日课贴（按终选）两套口径打架，出现「扫描列不宜、同日课贴判可用」。
    不宜日 = [r for r in daily if r.get("不宜")]
    可用日 = [r for r in daily if not r.get("不宜") and not r.get("错误")]
    return {
        "区间": f"{p.start_date} ~ {p.end_date}",
        "场景": p.scene,
        "坐山": p.shan,
        "扫描天数": days,
        "每日结果": daily,
        "不宜日(铁律否决)": 不宜日,
        "可用日(仅供参考·不排座次·师断为准)": 可用日,
        "不宜数": len(不宜日),
        "可用数": len(可用日),
        "口径": "分档依据=终选（否决/排除→不宜；其余→可用）。与日课贴、十二时辰同一权威。",
    }


class ShichenIn(_FourPillarBase):
    date: str = Field(..., description="已定用事日 YYYY-MM-DD")
    bazi: FullBazi = Field(None, description="事主四柱 {年柱,月柱,日柱,时柱}；婚娶=新娘(女命=太极点)。四柱不齐即 422 拒（严禁以三柱择日）")
    shan: Optional[str] = Field(None, description="坐山（可选，预留山家时煞扩展位）")


@app.post("/api/v1/hecan/shichen", tags=["L3 民事择吉"])
def hecan_shichen(p: ShichenIn):
    """十二时辰择时分析：选定日 → 十二时辰按事主四柱推演冲合/贵人/空亡，输出宜忌对照。

    - 真功夫所在：择日不止挑日，更要就定日看十二时辰——哪个与事主相合、哪个犯冲、
      哪个贵人临、哪个落空。2026-11-02 机主指令：每天有十二时辰，要把这十二时辰按事主四柱分析。
    - 不打分、不排序、不替代师断，仅作对照供择日师定「用事时辰」。
    """
    try:
        from shichen import shichen_analysis
        return shichen_analysis(p.date, bazi=p.bazi, shan=p.shan)
    except Exception as e:
        raise HTTPException(400, f"十二时辰分析失败：{e}")


class ZhengwuxingIn(_FourPillarBase):
    date: str = Field(..., description="已定用事日 YYYY-MM-DD")
    bazi: FullBazi = Field(None, description="事主四柱 {年柱,月柱,日柱,时柱}；婚娶=新娘(女命=太极点)。四柱不齐即 422 拒（严禁以三柱择日）")
    shan: Optional[str] = Field(None, description="坐山（二十四山之一）")
    shi: Optional[str] = Field(None, description="用事时辰 HH:MM；给定时柱随之而定、四柱完整参与计算；不给则未定时辰")


@app.post("/api/v1/hecan/zhengwuxing", tags=["L3 民事择吉"])
def hecan_zhengwuxing(p: ZhengwuxingIn):
    """正五行择日：补龙、扶山、相主三栏结构化对照。

    - 正五行是择日学一大宗（区别于斗首/洪范/双山五行，四套体系五行可不同，禁混用）。
    - 坐山不给时以坐山代来龙（城市楼宅/公墓坐向固定），并标注「龙山同气近似」。
    - 不打分、不排序、不替代师断，仅作对照，最终取舍由择日师核定。
    - 2026-11-02 机主指令：正五行择日加入系统。
    """
    try:
        from zhengwuxing import zhengwuxing_analysis
        return zhengwuxing_analysis(p.date, shan=p.shan, bazi=p.bazi, shi=p.shi)
    except Exception as e:
        raise HTTPException(400, f"正五行分析失败：{e}")


class RietieIn(_FourPillarBase):
    template: str = Field("民事", description="模板：民事 / 婚娶 / 风水（不同用事不同用词）")
    date: str = Field(..., description="用事日期 YYYY-MM-DD")
    scene: str = Field("开张", description="场景（影响用词与事类）")
    hour: str = Field("12:00", description="用事时辰 HH:mm；须与 riketie 端点同值，否则两处终选不一致")
    shan: Optional[str] = Field(None, description="坐山（风水/部分民事用）")
    bazi: FullBazi = Field(None, description="福主 / 新娘四柱 {年柱,月柱,日柱,时柱}；婚娶=新娘(女命=太极点)。四柱不齐即 422 拒（严禁以三柱择日）")
    groom_bazi: FullGroomBazi = Field(None, description="婚娶新郎四柱（乾造）；仅婚娶模板用。四柱不齐即拒")
    judge_result: Optional[dict] = Field(None, description="前置 judge/scan 结果（含 final_verdict / 维度 / 婚嫁专项）；不传则仅出骨架")
    note: Optional[str] = Field(None, description="择日师手改备注（可手动调，human-in-the-loop）")
    hunjia_subs: Optional[List[str]] = Field(None, description="婚嫁流程勾选的子项（各独立择日、各出一张日课贴）；不传则按 scene 单目择日（整体正日快捷项或单小项）")


def _strip_jianchu(obj):
    """2026-11-04 机主令：建除定日不用了 —— 递归摘除所有「建除」字段（含 神煞/明细 嵌套）。"""
    if isinstance(obj, dict):
        obj.pop("建除", None)
        for v in obj.values():
            _strip_jianchu(v)
    elif isinstance(obj, list):
        for v in obj:
            _strip_jianchu(v)
    return obj


@app.post("/api/v1/hecan/ritietie", tags=["L3 民事择吉"])
def hecan_ritietie(p: RietieIn):
    """日课贴生成（骨架）：judge 结果 + 模板 → 结构化日课贴 JSON（可手动调基础）。

    - 民事 / 婚娶（女命=太极点）/ 风水 三模板用词各异；本端点输出结构化字段，前端据此渲染并可手改定稿。
    - 组装 final_verdict（主法终选）、吉凶标注、课格（日课四柱）、婚嫁专项（婚娶）、诚信线透出位。
    - 诚信线三项（化曜五行表/番化诀/八类避忌煞）与夫星/天嗣/避胎等婚娶专属字段
      暂为占位，待后续接入实算（用户明言婚娶贴「后继要改」）。
    - 周堂（婚娶·妨谁回避）/ 对冲属相（日支六冲+新娘妨三相）/ 神煞（天德月德·天乙贵人·六合三合天喜黄道·岁破月破）
      已接入实算（规划 7.10），不再为示例占位。
    - 人（择日师）始终是最终权威：note 字段承载手改，署名免责明示仅供参考。
    """
    from dingju import dingju
    from shensha_lib import zhou_tang, chong_dui_shuxiang, shen_sha
    j = p.judge_result or {}
    # 四柱择日：时辰是四柱之一，必带；2026-11-04 机主令：不得静默兜底午时（那是静默改值）——
    # 空时辰即「四柱不齐」，由下方硬闸拒出日课贴，不得降级为三柱择日。
    _calc_hour = (p.hour if (p.hour and str(p.hour).strip()) else "")
    if not _calc_hour:
        raise HTTPException(422, "用事时辰未定：日子四柱不齐（缺时柱），严禁以三柱择日，已中止出课。请先择定用事时辰再生成日课贴。")
    fv = j.get("final_verdict", {}) or {}
    cand = j.get("候选日", {}) or {}
    # 未传前置终选结果时，自行补算一次 —— 否则贴面会把已被主法否决的日子标成「上上吉日」，
    # 与本端点评课总结（据 fv 得出「不可用·否决」）自相矛盾，属静默污染。
    _xj_full = None  # 协纪总评（顾问参诊），供前端民间馆贴渲染
    if not fv.get("终选"):
        try:
            import hecan as _hec
            # 2026-11-04 机主令·根因修正：birth_year 是【公历出生年份 int】，
            # 六壬用它推本命支/行年（liuren.xingnian: int(birth_year)）。
            # 此前此处误传年干字（如"丙"），导致 int("丙") 抛 ValueError → 六壬整段被
            # except 吞掉 → 主法判定由「吉」翻成「平」、维度得分少「事理·六壬」，
            # 造成「judge 端点判吉、日课贴补算判平」的自相矛盾（审计 S1）。
            # 口径统一：与 /hecan/scan、/hecan/judge、/shichen/riketie 一律传 None，
            # 本命支改由 bazi 年柱推（六壬内部已按此路径处理），不臆造年份。
            # 2026-11-04 机主令：补算 judge 必须带上体八字/家人四柱 —— 否则六冲硬否决
            # （冲本命/冲本体）不生效，会出现「扫描判不宜·冲本命、同日课贴却判可用」的自相矛盾。
            # 口径与 /api/v1/hecan/scan、/api/v1/hecan/judge 统一（同一 judge_candidate、同序参）。
            _rj = _hec.judge_candidate(p.date, p.scene, p.shan, _calc_hour, None, p.bazi, None)
            # 2026-11-03 机主令：补算结果整体作为数据源（此前只取 final_verdict，导致
            # 十二时辰日课各卡的维度得分/综合推荐度/等级全部丢失，终选卡缺行显示「—」）。
            j = _rj
            fv = j.get("final_verdict", {}) or {}
            if not cand:
                cand = j.get("候选日", {}) or {}
            _xj_full = j.get("协纪总评") or fv.get("协纪灵魂")
        except Exception:
            pass

    # 2026-11-04 机主令：日子四柱不齐（缺年/月/日/时任一）严禁以三柱择日，禁止进入下一步。
    # 四柱为择日本体（时辰是四柱之一，非事后可选项）：缺柱先以排盘实算补齐，补不齐即拒出日课贴。
    _kg4 = cand.get("日课四柱") or {}
    try:
        _dg4 = dingju(p.date, _calc_hour)["四柱"]
    except Exception:
        _dg4 = {}
    for _k4 in ("年柱", "月柱", "日柱", "时柱"):
        if not str(_kg4.get(_k4) or "").strip() and str((_dg4 or {}).get(_k4) or "").strip():
            _kg4[_k4] = _dg4[_k4]
    _miss4 = [k for k in ("年柱", "月柱", "日柱", "时柱") if not str(_kg4.get(k) or "").strip()]
    if _miss4:
        raise HTTPException(422, "日子四柱不齐（缺 %s）：严禁以三柱择日，已中止出课。请补全年·月·日·时四柱后再生成日课贴。" % "、".join(_miss4))
    cand["日课四柱"] = _kg4

    # 日课日支（周堂/属相/神煞共用）
    rk_ri_zhi = dingju(p.date, _calc_hour)["四柱"]["日柱"][1]
    # 新娘/福主 年支（妨三相用）
    niang_nian_zhi = None
    if p.bazi and p.bazi.get("年柱"):
        yz = p.bazi["年柱"]
        if isinstance(yz, str) and len(yz) >= 2:
            niang_nian_zhi = yz[1]
        elif isinstance(yz, dict):
            niang_nian_zhi = yz.get("年支")

    # 神煞（民事/婚娶/堪舆三类通用必含）
    # niang_nian_zhi：福主/新娘年支（女命=太极点），已在上文从 p.bazi 提取；
    # 传入即实算「天乙贵人真得」（命主年支恰为贵人支之一方为真得）。无 bazi 时为 None（未判）。
    ss = shen_sha(p.date, _calc_hour, niang_nian_zhi)
    # 《协纪辨方书》义例全量神煞 + 卷十一事类宜忌（自有实算，不依赖 judge_result 是否传入）
    _xj_sha, _xj_aff = None, None
    try:
        import xieji_shensha as _XJ
        from dingju import dingju as _djf
        _mz2 = _djf(p.date, _calc_hour)["月建"]["月支"]
        _gz2 = (cand.get("日课四柱") or {}).get("日柱") or None
        if not _gz2:
            _pv = _djf(p.date, _calc_hour)["四柱"]["日柱"]
            _gz2 = _pv
        _xj_sha = _XJ.compute_day_shensha(_mz2, _gz2)
        _xj_sha["月建"] = _mz2
        # 2026-11-04 机主令：建除定日不用了 —— 字段一并摘除（既不展示、也不进仲裁、也不留残迹）
        _xj_sha.pop("建除", None)
        _xd = _xj_sha.get("明细")
        if isinstance(_xd, dict):
            _xd.pop("建除", None)
        import json as _json, os as _os
        _ap = _os.path.join(_os.path.dirname(__file__), "data", "xieji_affairs.json")
        with open(_ap, encoding="utf-8") as _f:
            _aff_cfg = _json.load(_f)
        _m2 = _aff_cfg.get("前端映射", {})
        # 前端映射表键是前端原始用事（如"入宅"）；但 p.scene 可能已是《协纪》归一名（"般移"），
        # 故先查映射表，查不到再直接把 p.scene 当《协纪》事类名，双向兼容
        _af2 = _m2.get(p.scene, p.scene)
        # 婚嫁流程（2026-11-02 纠错：小项与婚娶为同流程下的并列可选子项，非父子吞并）：
        # 勾选 N 个子项 → 每个子项各走一次《协纪》卷十一判定、各出一张日课贴；不合并结论、不打分、师断为准。
        # 未勾选子项 → 按 scene 单目择日（整体正日快捷项"嫁娶"或单小项）。
        _flow = _aff_cfg.get("婚嫁流程", {})
        _subs = []
        for _s in (getattr(p, "hunjia_subs", None) or []):
            _sm = _m2.get(_s, _s)                 # 别名 → 协纪正目
            if _sm in _aff_cfg.get("事类", {}):
                _subs.append(_sm)
            elif _s in _aff_cfg.get("事类", {}):
                _subs.append(_s)
        if _subs:
            _xj_aff = {
                "事类": "婚嫁·各子项独立日课",
                "判定": "各子项独立择日（同流程并列可选，不强制合参、不打分）",
                "子项日课": [_XJ.judge_affair_detail(_mz2, _gz2, _m) for _m in _subs],
                "口径": _flow.get("口径", ""),
            }
        else:
            _xj_aff = _XJ.judge_affair_detail(_mz2, _gz2, _af2) if _af2 else \
                {"事类": p.scene, "判定": "未判（《协纪》卷十一无对应事类）"}
    except Exception as _e2:
        _xj_sha = {"吉神": [], "凶煞": [], "错误": str(_e2)}
        _xj_aff = {"判定": "未判（引擎异常）", "错误": str(_e2)}
    # 2026-11-04 机主令：建除定日不用了 —— 递归摘除所有「建除」字段（含 神煞/明细 嵌套），不留残迹
    _strip_jianchu(_xj_sha)
    _strip_jianchu(_xj_aff)
    # 土王用事后（四立前18日，需真实日期，独立函数）：并入协纪凶煞供前端展示
    if _xj_sha and not _xj_sha.get("错误"):
        try:
            if _XJ.tu_wang_yong_shi(p.date):
                _xj_sha.setdefault("凶煞", []).append("土王用事后")
        except Exception:
            pass
    # 当日定级（诚实口径）：天乙贵人为日干常驻星，天天皆有，绝不能作「上上吉」充要条件；
    # 真正上上吉 = 天/月德(含合)吉神 + 无凶煞；否则按有无吉星/凶煞判 吉/平/凶。
    # 2026-11-04 机主令·口径统一（审计 S3）：定级此前由「铁律否决非空」独立派生，
    # 而铁律否决含协纪事类忌、终选却已将其过滤 → 同一张贴出现
    # 「终选=可用」与「当日定级=不可用」对撞。现令定级**从终选派生**，单一权威。
    # 终选共五值：否决/排除/推荐/可用/参考（见 hecan.final_verdict 分支）。
    _zd = fv.get("终选")
    _jishen = ss["吉神"]
    _has_deryue = any(g.startswith(("天德", "月德")) for g in _jishen)   # 含天德/月德/天德合/月德合
    _has_jixing = any(g.startswith(("六合", "三合", "天喜")) for g in _jishen)
    # 未做终选时不得编造吉级：这一天有没有被主法否决系统并不知道，
    # 直接给「上上吉日」会与评课结论自相矛盾（2026-11-01 实测：同日既现"上上吉日"又现"不可用·否决"）。
    _has_verdict = bool(fv.get("终选") or fv.get("主法判定"))
    if not _has_verdict:
        dingji = "未定级（未经主法终选）"
    elif _zd in ("否决", "排除"):
        dingji = "不可用"
    elif _zd == "推荐":
        dingji = "上上吉日"
    elif _zd == "可用":
        dingji = "吉"
    elif _zd == "参考":
        dingji = "平"
    else:
        # 兜底：无终选值但有主法判定 → 按吉凶煞有无给档（不编造"上上"）
        if ss["凶煞"]:
            dingji = "凶"
        elif _has_deryue:
            dingji = "吉"
        elif _has_jixing:
            dingji = "吉"
        else:
            dingji = "平"

    # 诚信线三项（化曜五行表/番化诀/八类避忌煞）
    # 诚实纪律：严禁向福主/择日师输出"待接入/待"等开发态文字（用户可见失格）。
    # 风水线（有坐山）→ 化曜/番化/八类煞填 doushou 真实数据；
    # 民事线（无坐山）→ 斗首专属三项不输出（呼应"挪风水线"），仅留协纪注（两线都显示）。
    _cx = {}
    _plr = cand.get("日课四柱") or (j.get("候选日", {}) or {}).get("日课四柱")
    if p.shan and _plr:
        try:
            from doushou import doushou as _ds
            _dsr = _ds(p.shan, _plr)
            _ke = _dsr.get("四柱五曜", {}) or {}
            _cols = ("年干", "月干", "日干", "时干")
            if all(c in _ke for c in _cols):
                _cx["化曜五行表"] = "、".join(
                    "%s%s→%s" % (c[0], _ke[c]["干"], _ke[c]["五曜"]) for c in _cols)
                _cx["番化诀"] = "、".join(
                    "%s%s%s→%s" % (c[0], _ke[c]["五曜"], _ke[c]["番化"], _ke[c]["出入"]) for c in _cols)
            # 八类避忌煞：doushou_bajie 实算（Task206，未建/无坐山时不输出该键）
            try:
                from doushou import doushou_bajie as _bj
                _cx["八类避忌煞"] = _bj(p.shan, _plr)
                # 金神方（年家山方煞，DL09 四方口诀）：坐山落金神方 → L1 否决（与三煞/岁破方同构）
                _bj_res = _cx["八类避忌煞"] or {}
                _js = (_bj_res.get("附加煞") or {}).get("金神") or _bj_res.get("金神")
                if _js and _js.startswith("犯"):
                    tags.append("金神方（%s）" % _js)
            except Exception:
                pass
        except Exception:
            pass
    # 协纪驳斗首分歧注：依据 2026-11-02 机主裁定废除该栏（本栏不再透出）。

    # 协纪总评（顾问参诊）：优先取自补算结果，其次取自前置 judge_result / final_verdict.协纪灵魂
    _xj_full = _xj_full or j.get("协纪总评") or fv.get("协纪灵魂") or {}

    # —— 太极点（论吉凶的中心，手工择日第 1 步·立极）——
    # 民事=福主四柱八字为太极点；婚娶=新娘四柱（女命=太极点）；风水=坐山；
    # 葬=坐山为主、亡命（逝者四柱）次之（亡命字段待补，先标主次口径）。
    _is_zang = ('葬' in p.scene) or (p.template == '葬')
    if _is_zang or p.template == '风水':
        _tj = f'坐山 {p.shan}' if p.shan else '坐山（未提供）'
        if _is_zang:
            _tj += '（葬：坐山为主，亡命次之；亡命四柱待补）'
    elif p.template == '婚娶':
        _tj = '新娘四柱（女命=太极点）' + (f'：{p.bazi}' if p.bazi else '（未提供）')
    else:  # 民事（默认）
        _tj = '福主四柱（太极点）' + (f'：{p.bazi}' if p.bazi else '（未提供）')

    # 手工择日六步流水线（固化为结构化清单，供前端展示与可复核）
    _liucheng = [
        "① 立极（定太极点）",
        "② 排四柱（用事日课年/月/日/时干支）",
        "③ 安诸家（正五行底座 → 主力六壬/斗首 → 参诊队，分工批语）",
        "④ 查神煞·制化（协纪神煞库 + 大煞避/中煞制化/小煞照临）",
        "⑤ 协纪参诊（六档等第 × 遇德 → 顾问意见，辅助判断；终论由主法六壬/斗首定夺）",
        "⑥ 出日课贴（民间馆贴格式）",
    ]

    # ---- 相主层：事主四柱 × 日课四柱 上下行对齐论吉凶（2026-11-04 机主令）----
    # 「事主四柱与日课四柱必须上下行对齐论吉凶」：上行事主四柱、下行日课四柱，
    # 逐位论生克冲合，并据底本（《协纪》卷三十三 论相主）列命中项与一条断语。
    # 本层只出断语与命中项，不出终选；终选仍由 hecan 裁决层统一收口（唯一权威）。
    _xz = None
    try:
        from xiangzhu import shangxia_duizhao as _szdz
        _ti_label = ("新娘" if p.template == "婚娶" else
                     ("宅主" if p.template == "风水" else "福主"))
        _xz = _szdz(p.bazi, cand.get("日课四柱") or _kg4, _ti_label, p.scene)
    except Exception:
        _xz = None

    # 2026-11-04 机主令（审计 D1）：主贴补「岁次/农历」——
    #   此前主贴缺此二项，前端渲染「用事历法」时回退到 GET /api/v1/riketie 取，
    #   而那是**第四套裁决口径**（老口径，无相主层、无事类忌降档），与主贴可能不同源，
    #   出现「同一课贴两套结论」。现由主贴自带上历法，前端不必再回退。
    try:
        import sxtwl as _sx
        from tongsheng import _lunar_month_name, _lunar_day_name
        _sd = _sx.fromSolar(*map(int, p.date.split("-")))
        _gzy = "甲乙丙丁戊己庚辛壬癸"[_sd.getYearGZ().tg % 10] + \
               "子丑寅卯辰巳午未申酉戌亥"[_sd.getYearGZ().dz % 12]
        _nl = _lunar_month_name(_sd.getLunarMonth()) + _lunar_day_name(_sd.getLunarDay())
    except Exception:
        _gzy = _nl = ""

    tie = {
        "模板": p.template,
        "用事日期": p.date,
        "岁次": _gzy,
        "农历": _nl,
        "场景": p.scene,
        "坐山": p.shan,
        "太极点": _tj,
        "协纪总评": _xj_full,
        "福主四柱(女命=太极点)": p.bazi,
        "新郎四柱(乾造)": (p.groom_bazi if p.template == "婚娶" else None),
        "课格_日课四柱": cand.get("日课四柱"),
        # 2026-11-04 机主令：上下行对齐（事主四柱 × 日课四柱）——独立专键，与终选分列不混。
        "上下对照(事主×日课)": _xz,
        "终选结论": fv.get("终选"),
        "主法": fv.get("主法"),
        "吉凶标注": {
            "否决项": j.get("否决项"),
            "主法判定": fv.get("主法判定"),
            "辅法判定": fv.get("辅法判定"),
        },
        # 2026-11-04 机主令：内部算分（维度得分）前端从不渲染，且其嵌套明细里夹带建除/黄道/评分残迹，
        # 一并停止透传（净减）；正脉数据另有专键（神煞·紫白 / 和·本命贵人 / 协纪神煞 / 协纪事类）。
        "神煞": {
            "吉神": ss["吉神"],
            "凶煞": ss["凶煞"],
            "当日定级": dingji,
            "天乙贵人真得": ss.get("天乙贵人真得"),
        },
        # 2026-11-01 裁定维度透出：本命四柱天乙贵人（相主·生年天干起贵）+ 紫白飞星，
        # 数据源自 hecan.judge 维度明细（已并入加权）。路径1「天乙贵人·日干神煞参考」仅常驻展示，
        # 与下方「人和·本命贵人」区分（前者天天有、不进评分；后者论生年、进人和维度）。
        "人和·本命贵人": (j.get("维度明细", {}) or {}).get("人和·本命贵人"),
        "神煞·紫白": {k: v for k, v in ((j.get("维度明细", {}) or {}).get("神煞·紫白") or {}).items()
                      if k not in ("评分", "得分")},
        # 《协纪辨方书》义例全量神煞 + 卷十一事类宜忌（2026-11-01 接入）
        # 优先取自有实算，其次取 judge 透传
        "协纪神煞": _xj_sha or (j.get("维度明细", {}) or {}).get("协纪神煞") or None,
        "协纪事类": _xj_aff or (j.get("维度明细", {}) or {}).get("协纪事类") or None,
        # 2026-11-06 机主令：神煞须含主法维度。斗首六亲（坐山+当日四柱推）由 hecan 的 dsr 算出，
        # 仅坐山非空（dsr 已算）时 四柱五曜 非空；主法=六壬 时无需展示。净增透传，不删既有。
        "斗首神煞": (j.get("维度明细", {}) or {}).get("天时·斗首"),
        "诚信线透出(位)": _cx,
        "婚嫁专项": (j.get("婚嫁专项") if p.template == "婚娶" else None),
        "择日师备注": p.note,
        "手工流程": _liucheng,
        "署名免责": "本日课贴由择日师排定，仅供参考，不作任何承诺；吉凶仍请主家斟酌定夺。",
    }
    # 婚娶专属：周堂（妨谁回避）+ 对冲属相（与周堂同效）
    if p.template == "婚娶":
        tie["周堂"] = zhou_tang(p.date)
        tie["对冲属相回避"] = chong_dui_shuxiang(rk_ri_zhi, niang_nian_zhi)
        tie["贴类骨架"] = ["十板贴", "订婚贴", "庚贴", "送日子贴", "迎娶贴", "宴客贴"]
    return tie


# ================================================================ M1 十二时辰完整日课（2026-11-03 机主令：每天十二条完整日课）
# 代表时刻：取各时辰中点，覆盖子→亥；晚子时(23–01)以 00:30 代表（当日日干子时，不跨日）
_SHICHEN_REPS = ["00:30", "02:30", "04:30", "06:30", "08:30", "10:30",
                 "12:30", "14:30", "16:30", "18:30", "20:30", "22:30"]
_SHICHEN_NAMES = ["子时 23:00–01:00", "丑时 01:00–03:00", "寅时 03:00–05:00", "卯时 05:00–07:00",
                  "辰时 07:00–09:00", "巳时 09:00–11:00", "午时 11:00–13:00", "未时 13:00–15:00",
                  "申时 15:00–17:00", "酉时 17:00–19:00", "戌时 19:00–21:00", "亥时 21:00–23:00"]


@app.get("/api/v1/shichen/riketie", tags=["M1 八字"])
def shichen_riketie(date: str, scene: str = "祭祀", template: str = "民事",
                    shan: Optional[str] = None, bazi: Optional[str] = None,
                    groom_bazi: Optional[str] = None, family: Optional[str] = None,
                    note: Optional[str] = None):
    """当天十二时辰完整日课：对选定日期的子→亥十二个时辰逐一生成完整日课贴，返回 12 条完整日课。

    - bazi / groom_bazi / family 为 JSON 字符串（前端 getZhu()/getGroom()/getFamily() 所得），可缺省（太极点标未提供）。
    - 每条日课结构与 /api/v1/hecan/ritietie 完全一致（同口径复用 hecan_ritietie），并补「岁次/农历」字段。
    - 2026-11-04 机主令：每个时辰必须与主贴同口径跑 judge_candidate（带体八字/家人四柱），
      否则十二时辰卡会漏掉六冲硬否决，出现「主贴否决·冲本命、时辰卡却判可用」的自相矛盾。
    """
    import json as _json, sxtwl
    from tongsheng import _lunar_month_name, _lunar_day_name
    from hecan import judge_candidate as _judge
    from shichen import shichen_analysis as _sc_an
    _GZ = "甲乙丙丁戊己庚辛壬癸"
    _ZHI = "子丑寅卯辰巳午未申酉戌亥"
    try:
        bz = _json.loads(bazi) if bazi else None
        gb = _json.loads(groom_bazi) if groom_bazi else None
        fam = _json.loads(family) if family else None
        # 2026-11-04 机主令「严禁系统以三柱择日」+「进入择日推演时四柱必须齐全」：
        #   本端点为 GET（bazi 走 query JSON 串），不过 Pydantic 模型层，
        #   故在此补同一道体层四柱完整性闸，与 POST 各端点同口径；
        #   且福主四柱为**必填**——不提供亦拒（否则十二时辰卡会出一份无四柱的日课）。
        _require_four_pillars(bz, "福主四柱", required=True)
        _require_four_pillars(gb, "新郎四柱")
        _require_family_four_pillars(fam)
        # 岁次/农历按日固定，循环外算一次
        sd = sxtwl.fromSolar(*map(int, date.split("-")))
        gzy = _GZ[sd.getYearGZ().tg % 10] + _ZHI[sd.getYearGZ().dz % 12]
        nl = _lunar_month_name(sd.getLunarMonth()) + _lunar_day_name(sd.getLunarDay())
        # 2026-11-04 机主令（审计 S5 收尾）：时辰卡补「时辰层宜忌」。
        # 此前十二时辰卡只有「日课层终选 + 参诊判定」，缺择时本身的结论，
        # 遂出现「主法判定=凶 与 终选=可用 并排」而读者不知该看哪个（各评各的）。
        # 时辰层（冲年命/日破/空亡/贵人/六合三合）才是「用哪个时辰」的定论，
        # 与日课层的「这一天能不能用」是两层事，必须分层呈现、不得互相顶替。
        # 实算一致性已核：五鼠遁时柱与 sxtwl 逐时辰完全一致（子→亥 12/12）。
        _sc_map = {}
        try:
            _sc = _sc_an(date, bazi=bz, shan=shan)
            for _r in (_sc.get("十二时辰") or []):
                _sc_map[_r.get("时辰")] = _r
        except Exception:
            _sc_map = {}
        out = []
        for rt, nm in zip(_SHICHEN_REPS, _SHICHEN_NAMES):
            # 每时辰独立跑一次合参裁决（口径与主贴/scan/judge 一致：同 judge_candidate、同序参）
            jr = None
            try:
                jr = _judge(date, scene, shan, rt, None, bz, fam)
            except Exception:
                jr = None   # 交由 hecan_ritietie 自行补算（补算同样带体八字）
            p = RietieIn(template=template, date=date, scene=scene, hour=rt,
                         shan=shan, bazi=bz, groom_bazi=gb, judge_result=jr, note=note)
            t = hecan_ritietie(p)
            t["时辰名"] = nm
            t["时辰起止"] = nm.split(" ", 1)[1] if " " in nm else nm
            t["岁次"] = gzy
            t["农历"] = nl
            # 时辰层宜忌：按时支取同一份实算（时辰名首字即支）
            _zhi0 = nm[0] if nm else ""
            _sr = _sc_map.get(_zhi0)
            if _sr:
                t["时辰层宜忌"] = {
                    "时辰": _sr.get("时辰"),
                    "时辰名": _sr.get("时辰名"),
                    "判定": _sr.get("判定"),
                    "宜忌": _sr.get("宜忌"),
                    "口径": ("时辰层：以选定日之日柱起五鼠遁排十二时柱，逐时论其冲年命（时冲年命·大忌）、"
                           "日破（时冲日支）、旬空（落空亡·事虚力弱）、贵人临干、六合三合年命；"
                           "只断「用此时辰可否」，不与日课层终选混同。"),
                }
            out.append(t)
        return {"ok": True, "date": date, "scene": scene, "template": template,
                "count": len(out), "riketie": out}
    except HTTPException:
        raise   # 四柱完整性闸的 422 原样透出（不吞、不改码、不改辞）
    except Exception as e:
        raise HTTPException(400, f"十二时辰日课推演失败：{e}")


# ================================================================ L3 问事·奇门问事占断（M4 延伸）

class WenshiIn(BaseModel):
    question: str = Field(..., description="所问之事，如：我最近财运如何")
    date: Optional[str] = Field(None, description="公历日期 YYYY-MM-DD；缺省取当前日期")
    time: Optional[str] = Field(None, description="时辰 HH:mm；缺省取当前时刻")


@app.post("/api/v1/wenshi", tags=["L3 问事占断"])
def wenshi_api(p: WenshiIn):
    """奇门问事占断：问题 → 事类识别 → 取用神 → 定局排盘 → 用神宫门星神+空亡+格局 → 占断结论。

    - 事类无法识别时以「综合」参断（日干为事体，复用应期裁决）。
    - 用神取法流派众多，本模块取奇门通用共识；不断生肖、不断应期细节、不断绝对化结论。
    """
    from wenshi import wenshi
    try:
        return wenshi(p.question, p.date, p.time)
    except Exception as e:
        raise HTTPException(400, f"问事失败：{e}")


class WenshiExplainIn(WenshiIn):
    focus: Optional[str] = Field(None, description="用户特别关注（可选）")


@app.post("/api/v1/wenshi/explain", tags=["L3 问事占断"])
def wenshi_explain_api(p: WenshiExplainIn):
    """奇门问事占断 + 大模型解答：先规则占断，再由裁决大脑（GLM）做人话转译。

    - 规则层负责定分与结论；大模型只做人话解释，不修改/臆造任何分数与结论。
    """
    from wenshi import wenshi
    from wenshi_explain import explain
    try:
        r = wenshi(p.question, p.date, p.time)
        r["详解"] = explain(r, p.focus)
        return r
    except Exception as e:
        raise HTTPException(400, f"解答失败：{e}")


@app.get("/api/v1/liuren/judge", tags=["L4 大六壬判断层"])
def liuren_judge_api(date: str, hour: str = "09:00", zhanlei: Optional[str] = None,
                     true_solar: bool = False, lon: Optional[float] = None,
                     sex: Optional[str] = None, birth_year: Optional[int] = None):
    """大六壬判断层：排盘 + 三传 + 六亲 + 遁干 +（zhanlei 给定时）分类占。

    - zhanlei 取值：求财 / 求官 / 婚姻 / 疾病 / 出行（对应《合参总篇》分类占口径）
    - 本层只做「六壬致其精」（用神取象、三传发出、空亡刑冲救应），不接坐山、不混盘；
      与斗首/奇门的合参在 scan 合参层处理。
    - true_solar：真太阳时开关，**默认 False（关闭）**。
        false → 按北京时间起课，与开关引入前完全一致；
        true  → 先按站点经度换算为当地真太阳时再起课，
                响应额外含「真太阳时」块（修正量/生效日期时刻/时支/跨日标记）。
      lon：站点东经度数，默认取 DEFAULT_SITE（广东·海丰 115.33°E）。
    - sex + birth_year：求测人性别与出生公历年（均可选）。二者**同时**给出才推算
        行年／本命支，并用于「本命见凶神、破碎临身、岁破月破临身临干、虎蛇临支临命」
        等判据；仅给其一则该组判据不触发（未判，非凶）。
    - 异常（如昴星二期未实现）以 400 返回原因，不臆造结果。
    """
    from liuren import judge
    try:
        return judge(date, hour, zhanlei, sex=sex, true_solar=true_solar, lon=lon,
                     birth_year=birth_year)
    except Exception as e:
        raise HTTPException(400, f"六壬判断失败：{e}")


# 六壬 algorithm_version（附录 C.6.5 三：additive=minor bump，判定口径/权重=major bump）
# 1.0.0 → 1.1.0：qike/judge 增 yue_ling 字段（C.6.4，additive），refs 已留痕
# 1.1.0 → 2.0.0（major，#26 M2-S3 补账，2026-10-24）：
#   ① 六壬维度分公式首版定死（50+20·禄马+20·贵人+10·类神，refs §2.6）——判定口径变更；
#   ② §5 场景权重表生效（动土安葬/婚娶/开业签约三模板）——权重变更；
#   ③ 六壬 L1 并入合参否决项（§4+C.6.6）——否决口径变更。
#   以上三项均属 C.6.5.3 的 major 档，故合票一次上调至 2.0.0。
# 2.0.0 → 3.0.0（major，C.7.1.3 终版，2026-10-24）：
#   xing_ri_gan 口径变更——由"三传支刑日干寄宫"收窄为"初传支（发用）刑日干寄宫"，
#   自刑计入 L1（底本明含，大全1456/5352、指南46）；chong_ri_gan 维持三传全查。
#   属 C.6.5.3 判定口径变更 → major，从 2.0.0 上调至 3.0.0（与 2.0.0 的评分公式 major 分列留痕）。
# 3.0.0 → 3.1.0（minor，M3 纳甲静态表入库，2026-10-24）：
#   新增 data/najia_384.json（384 行京房纳甲表，双底本并联：增删卜易 八宫全图L242-417+
#   浑天甲子章L468-475 / 卜筮全书 纳甲歌L480-483+安世应歌L488 / 溯源 京氏易传L8）。
#   纯 additive 入库（C.13 版本纪律），未改动任何判定逻辑 → minor bump。
#   表入库≠判据激活：M4 玄空判据消费须另立口径裁决（C.8 模式）。
LIUREN_ALGO_VERSION = "3.1.0"
LIUREN_REFS = ["《仪度六壬》", "《大六壬指南》"]
# §6.3 类神映射表八类（缺一即 400，不静默）
LIUREN_ZHANLEI = ["婚娶", "求财", "上任", "安葬", "官司", "疾病", "出行", "考试"]


class LiurenPanduanReq(BaseModel):
    qike: dict = Field(..., description="完整课体（/api/v1/liuren/judge 输出）")
    zhanlei: str = Field(..., description="事类（§6.3 枚举）：" + "/".join(LIUREN_ZHANLEI))
    nian_ming: Optional[str] = Field(None, description="年命支（12 支宫；缺省不判临命线）")
    mountain: Optional[str] = Field(None, description="坐山（仅 12 支宫；24 山归宫口径 M4 拍板）")
    direction: Optional[str] = Field(None, description="向（缺省取山对宫）")


@app.post("/api/v1/liuren/panduan", tags=["L4 大六壬判断层"])
def liuren_panduan_api(p: LiurenPanduanReq):
    """六壬判定（附录 C.6 verdict 新 schema）：临命/到山向双轨 + 刑冲 + 类神得地。

    入参校验（附录 C.6.5 一）：
    - 课体须完整（天地盘·天盘/四课/三传/日柱，缺 → 400）；缺 yue_ling 允许
      （de_di 走 null 降级路径，C.6.4.3）；
    - 事类须在 §6.3 枚举内（缺 → 400 列枚举，不静默）；
    - mountain/direction 仅 12 支宫；24 山格式 → 400（归宫口径 M4 拍板，不预实现映射）；
    - direction 缺省取山对宫（端点层补全；函数层不自动推算纪律不变）。

    出参（附录 C.6.5 二 + C.6.6）：verdict 新 schema（null=未判 / false=判而未到）
    + algorithm_version + reference_texts + l1_veto
    （= chu_kong OR chong_ri_gan OR xing_ri_gan，与 liuren_l1_veto §4 完整口径合一）。
    """
    from liuren import liuren_verdict_struct, ZHI

    q = p.qike
    # ① 课体完整性（§6.1 tp/sk/sc 之引擎对应键）
    tp = (q.get("天地盘") or {}).get("天盘")
    if not isinstance(tp, dict) or not tp:
        raise HTTPException(400, "课体不完整：缺「天地盘·天盘」（§6.1 tp）。"
                                 "请传 /api/v1/liuren/judge 完整输出")
    if not q.get("四课") or not q.get("三传") or not q.get("日柱"):
        raise HTTPException(400, "课体不完整：缺「四课/三传/日柱」（§6.1 sk/sc）。"
                                 "请传 /api/v1/liuren/judge 完整输出")
    # ② 事类枚举校验（不静默忽略）
    if p.zhanlei not in LIUREN_ZHANLEI:
        raise HTTPException(400, "未知事类「%s」；§6.3 枚举：%s（不静默忽略）"
                                 % (p.zhanlei, "、".join(LIUREN_ZHANLEI)))
    # ③ 山向仅 12 支宫；24 山 → 400（归宫口径 M4 拍板，禁止预实现映射）
    for name, val in (("mountain", p.mountain), ("direction", p.direction)):
        if val is not None and val not in ZHI:
            raise HTTPException(400, "%s「%s」非 12 支宫；本端点仅接受 12 支宫"
                                     "（子丑寅卯辰巳午未申酉戌亥）。24 山归宫口径"
                                     " M4 拍板（附录 C.6.5.3），不预实现映射"
                                     % (name, val))
    # ④ direction 缺省取山对宫（端点层补全）
    xiang = p.direction
    if xiang is None and p.mountain:
        xiang = ZHI[(ZHI.index(p.mountain) + 6) % 12]

    try:
        v = liuren_verdict_struct(q, zhanlei=p.zhanlei, nian_ming=p.nian_ming,
                                  shan=p.mountain, xiang=xiang)
    except ValueError as e:
        raise HTTPException(400, f"课体校验失败：{e}")

    # l1_veto（C.6.6 完整化：chu_kong OR chong OR xing，与 liuren_l1_veto 口径合一）
    c = q.get("三传")
    chuan = c["三传"] if isinstance(c, dict) else (c or [])
    chu = chuan[0] if chuan else None
    kong = (q.get("遁干") or {}).get("空亡") or []
    chu_kong = bool(chu) and chu in kong
    l1_basis = []
    if chu_kong:
        l1_basis.append("chu_kong（初传%s落空亡，§4）" % chu)
    if v["chong_ri_gan"]:
        l1_basis.append("chong_ri_gan")
    if v["xing_ri_gan"]:
        l1_basis.append("xing_ri_gan")
    return {
        "verdict": v,
        "algorithm_version": LIUREN_ALGO_VERSION,
        "reference_texts": LIUREN_REFS,
        "l1_veto": {
            "veto": bool(chu_kong or v["chong_ri_gan"] or v["xing_ri_gan"]),
            "依据": l1_basis,
            "chu_kong": chu_kong,
                    "注释": "C.6.6：l1_veto = chu_kong OR chong_ri_gan OR xing_ri_gan，"
                    "与 liuren_l1_veto（§4 完整口径）合一；单一事实源=verdict 判据字段"
                    "+ 三传/遁干空亡",
        },
    }


# ---------------------------------------------------------------- 日课贴裁决（前端联调 · hecan 唯一事实源）
@app.get("/api/v1/riketie", tags=["日课贴"])
def riketie(date: str, hour: str = "09:00", scene: str = "开张",
            birth_year: Optional[int] = None, nv: Optional[str] = None,
            shan: Optional[str] = None, bazi: Optional[str] = None):
    """日课贴裁决聚合：hecan 两级制终选 + 农历换算 + 评课总结，供前端日课贴单一事实源。

    - date: 公历 YYYY-MM-DD
    - hour: 参考时辰 HH:MM
    - scene: 民间事类（开张/婚嫁/动土/...），驱动 hecan 场景词表与铁律
    - birth_year: 福主年命公历年（可选）
    - nv: 女命年干支（婚娶用，可选）
    - shan: 坐山（风水线用，可选）
    - bazi: 福主四柱 JSON 串（**必填**，与主贴 ritietie 同口径）
    返回：gzy(岁次干支年)/nl(农历月日)/shichen(时辰)/verdict(hecan 终选结构)/verdictText(评课总结)/ruleVersion
    """
    if not (hour and str(hour).strip()):
        raise HTTPException(422, "用事时辰未定：日子四柱不齐（缺时柱），严禁以三柱择日，聚合已中止。请先择定用事时辰。")
    hour = hour.strip()
    # 2026-11-04 机主令「进入择日推演时四柱必须齐全」+ 口径统一：
    #   本端点出的是日课贴「评课总结」，此前**不带四柱**跑 judge_candidate，
    #   故相主层不参与 → 实测同一日同一场景出现「评课总结=推荐」而「主贴=可用」
    #   两个结论并存（各评各的）。现令其与主贴同口径：四柱必填且四柱齐全。
    _bz = None
    if bazi:
        try:
            _bz = json.loads(bazi)
        except Exception:
            raise HTTPException(422, "福主四柱格式有误：应为 JSON 串 {年柱,月柱,日柱,时柱}")
    _require_four_pillars(_bz, "福主四柱", required=True)
    try:
        import sxtwl, hecan
        from tongsheng import _lunar_month_name, _lunar_day_name
        _GZ = "甲乙丙丁戊己庚辛壬癸"
        _ZHI = "子丑寅卯辰巳午未申酉戌亥"
        _SHICHEN = ["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]

        sd = sxtwl.fromSolar(*map(int, date.split("-")))
        gzy = _GZ[sd.getYearGZ().tg % 10] + _ZHI[sd.getYearGZ().dz % 12]
        nl = _lunar_month_name(sd.getLunarMonth()) + _lunar_day_name(sd.getLunarDay())
        h = int(hour.split(":")[0])
        shichen = _SHICHEN[(h + 1) // 2 % 12] + "时"

        r = hecan.judge_candidate(date, scene=scene, hour=hour, birth_year=birth_year, shan=shan, bazi=_bz)
        fv = r.get("final_verdict", {})
        # 评课总结文本交由 _verdict_text 统一生成（与日课贴同口径、单一权威，不再各自重算 judge_candidate）
        vt = _verdict_text(fv, scene)

        return {
            "ok": True, "date": date, "hour": hour, "scene": scene,
            "gzy": gzy, "nl": nl, "shichen": shichen,
            "verdict": fv, "verdictText": vt, "ruleVersion": "v0.2.4",
        }
    except Exception as e:
        raise HTTPException(400, f"日课贴裁决失败：{e}")


# ================================================================ L3 终选分析（单一权威：初选 → 终选分析 → 日课贴）
def _verdict_text(fv, scene):
    """评课总结文本：由主法 final_verdict 派生（与日课贴同口径、单一权威）。

    - 终选五值统一口径：否决/排除同为「不可用」（原实现只把「否决」作不可用，
      「排除」落进 else 被写成「本课判定：排除（参考）」，与贴面定级打架，现统一）。
    - 仅生成文本，不重算 judge_candidate（judge_candidate 只在终选分析处算一次）。
    """
    zhongxuan = fv.get("终选")
    if zhongxuan in ("否决", "排除"):
        ties = "；".join(fv.get("铁律否决") or [])
        if ties:
            return ("本课判定：不可用（两级制终选：%s）。铁律否决：%s。"
                    "资格线不救，断不可用于%s，请另择日课。" % (zhongxuan, ties, scene))
        return ("本课判定：不可用（两级制终选：%s）。主法%s判%s，主法主导终选，"
                "不用于%s，请另择日课。" % (zhongxuan, fv.get("主法"), fv.get("主法判定"), scene))
    zhu = fv.get("主法")
    zhu_p = fv.get("主法判定")
    fu = fv.get("辅法判定") or {}
    fu_str = "、".join(["%s%s" % (k, v) for k, v in fu.items() if v])
    return ("本课判定：%s（参考）。主法%s判%s独断终选（吉→推荐／平→可用／凶→排除）%s。"
            "协纪、相主及诸辅法仅供参考、不参与定论，仍须避冲年命与本日诸忌，"
            "最终以择日师核定为准。" %
            (zhongxuan, zhu, zhu_p, ("；辅法" + fu_str) if fu_str else ""))


def compute_daily_analysis(date, scene, shan, hour, template, bazi, groom_bazi, family, note, vetoes=None, hunjia_subs=None, jian=None, jianfu="三七", exclude_dims=None, weights=None):
    """终选分析单一计算点：选中某日后只算一次，集合主日终选 + 协纪 + 神煞 + 正五行/相主
    + 12 时辰择时 + 评课总结。替代此前分散在 judge/ritietie/riketie/shichen 四处各自重算。

    - 不改动任何判定口径：judge_candidate / xieji / liuren / dingju 内部一律不动，只集中调用一次。
    - 主日 judge_candidate 只算一次；日课贴传 judge_result 避免 hecan_ritietie 内部补算；
      评课总结从主日 final_verdict 派生，不再调 /api/v1/riketie 重算。
    - 12 时辰：每时辰仅重算 judge_candidate（hour 变）＋取 shichen_analysis 对应时辰宜忌；
      日层推算由 hecan_ritietie 内部实算（沿用既有实现，不做内部重构）。
    - 产出结构对齐前端既有消费：judge(=judge_candidate 全量) / tie(=ritietie 产出)
      / riketie(={verdict,verdictText}) / shichen(=shichen/riketie.riketie 的 12 条)，
      前端只换数据源、不改渲染逻辑。
    - 兼向（jian）：计算用主山（正山为体），展示用全称（壬山兼子）。2026-11-06 补。
    """
    import hecan as _hec
    from shichen import shichen_analysis as _sc_an
    from doushou import parse_mountain
    # 兼向处理：计算用主山（正山为体），展示用全称（壬山兼子）。
    shan_main = parse_mountain(shan) if shan else None
    if not jian and shan and "兼" in shan:
        import re as _re
        _m = _re.search(r"兼\s*([壬子癸丑艮寅甲卯乙辰巽巳丙午丁未坤申庚酉辛戌乾亥])", shan)
        if _m:
            jian = _m.group(1)
    _display_shan = (shan_main or "") + (("山兼" + jian) if jian else "")
    # 1. 主日终选（全量，含 final_verdict/否决项/维度明细）—— 只算一次
    j = _hec.judge_candidate(date, scene, shan_main, hour, vetoes, bazi, family, None, None, jian, exclude_dims=exclude_dims, weights=weights)
    fv = j.get("final_verdict", {}) or {}
    # 2. 主日日课贴（传 judge_result=j，避免 hecan_ritietie 内部补算 judge_candidate）
    p_main = RietieIn(template=template, date=date, scene=scene, shan=shan_main, hour=hour,
                      bazi=bazi, groom_bazi=groom_bazi, judge_result=j, note=note,
                      hunjia_subs=hunjia_subs)
    tie_main = hecan_ritietie(p_main)
    tie_main["坐山"] = _display_shan
    from chongding import chongdingsha
    tie_main["冲丁煞"] = chongdingsha(shan_main, jian, jianfu)
    # 3. 评课总结（从主日 fv 派生，不重算）
    verdict_text = _verdict_text(fv, scene)
    # 4. 12 时辰择时：逐时辰 judge_candidate(hour 变) + 时辰层宜忌
    _sc_map = {}
    try:
        _sc = _sc_an(date, bazi=bazi, shan=shan_main)
        for _r in (_sc.get("十二时辰") or []):
            _sc_map[_r.get("时辰")] = _r
    except Exception:
        _sc_map = {}
    shichen_list = []
    for rt, nm in zip(_SHICHEN_REPS, _SHICHEN_NAMES):
        jr = _hec.judge_candidate(date, scene, shan_main, rt, vetoes, bazi, family, None, None, jian, exclude_dims=exclude_dims, weights=weights)
        p_t = RietieIn(template=template, date=date, scene=scene, shan=shan_main, hour=rt,
                       bazi=bazi, groom_bazi=groom_bazi, judge_result=jr, note=note)
        t = hecan_ritietie(p_t)
        t["坐山"] = _display_shan
        t["时辰名"] = nm
        t["时辰起止"] = nm.split(" ", 1)[1] if " " in nm else nm
        _zhi0 = nm[0] if nm else ""
        _sr = _sc_map.get(_zhi0)
        if _sr:
            t["时辰层宜忌"] = {
                "时辰": _sr.get("时辰"),
                "时辰名": _sr.get("时辰名"),
                "判定": _sr.get("判定"),
                "宜忌": _sr.get("宜忌"),
                "口径": ("时辰层：以选定日之日柱起五鼠遁排十二时柱，逐时论其冲年命（时冲年命·大忌）、"
                       "日破（时冲日支）、旬空（落空亡·事虚力弱）、贵人临干、六合三合年命；"
                       "只断「用此时辰可否」，不与日课层终选混同。"),
            }
        shichen_list.append(t)
    return {
        "ok": True, "date": date, "scene": scene, "template": template, "shan": shan_main,
        "judge": j,
        "tie": tie_main,
        "riketie": {"verdict": fv, "verdictText": verdict_text, "ruleVersion": "v0.2.4"},
        "shichen": shichen_list,
        "岁次": tie_main.get("岁次"), "农历": tie_main.get("农历"),
    }


class FinalizeIn(_FourPillarBase):
    template: str = Field("民事", description="模板：民事 / 婚娶 / 风水")
    date: str = Field(..., description="用事日期 YYYY-MM-DD")
    scene: str = Field("开张", description="场景（影响用词与事类）")
    shan: Optional[str] = Field(None, description="坐山（可含兼向，如 壬山兼子；风水/部分民事用）")
    jian: Optional[str] = Field(None, description="兼向山（如 子；与主山配合成 壬山兼子）")
    jianfu: Optional[str] = Field("三七", description="兼幅档位（二百四十分金龙气档：一九/二八/三七/四六/五五；默认三七）")
    hour: str = Field("12:00", description="用事时辰 HH:mm")
    bazi: FullBazi = Field(None, description="福主/新娘四柱；四柱不齐即 422 拒")
    groom_bazi: FullGroomBazi = Field(None, description="婚娶新郎四柱（乾造）")
    family: FullFamily = Field(None, description="家人多四柱")
    note: Optional[str] = Field(None, description="择日师手改备注")
    vetoes: Optional[List[str]] = Field(None, description="体层铁定律否决项")
    hunjia_subs: Optional[List[str]] = Field(None, description="婚嫁流程勾选的子项（各独立择日、各出一张日课贴）；不传则按 scene 单目择日")
    exclude_dims: Optional[List[str]] = Field(None, description="积木式辅法剔除维（辅法5维内，最多2个；主法不可剔）。传未知或主法维即 422 拒")
    weights: Optional[Dict[str, float]] = Field(None, description="积木配方·③可插拔地基的7维权重覆盖（漏选/None=现状零翻转；主法维不得为0，越界/未知维 422 拒）")


@app.post("/api/v1/hecan/finalize", tags=["L3 民事择吉"])
def hecan_finalize(p: FinalizeIn):
    """终选分析（单一权威）：选中某日后只算一次，集合主日终选 + 协纪 + 神煞 + 正五行/相主
    + 12 时辰择时 + 评课总结。前端只调一次，替代此前 judge/ritietie/riketie/shichen 四次分散调用。
    四柱齐全硬闸：缺柱即 422 拒，不得静默兜底。
    """
    _require_four_pillars(p.bazi, "福主四柱", required=True)
    _require_four_pillars(p.groom_bazi, "新郎四柱")
    _require_family_four_pillars(p.family)
    if not (p.hour and str(p.hour).strip()):
        raise HTTPException(422, "用事时辰未定：日子四柱不齐（缺时柱），严禁以三柱择日，终选已中止。请先择定用事时辰再终选。")
    try:
        from hecan import resolve_weights as _rw
        _weights = _rw(p.weights, p.scene)
        return compute_daily_analysis(p.date, p.scene, p.shan, p.hour, p.template,
                                     p.bazi, p.groom_bazi, p.family, p.note, p.vetoes,
                                     p.hunjia_subs, p.jian, p.jianfu,
                                     exclude_dims=p.exclude_dims, weights=_weights)
    except ValueError as e:
        raise HTTPException(422, f"入参拒入：{e}")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, f"终选分析失败：{e}")
