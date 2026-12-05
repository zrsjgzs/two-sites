"""三才合参裁决引擎（P5）。

两级制（用户 2026-10-16 拍板锁定）：
  1) 铁定律否决层：体层（新娘/业主八字、坐山）犯硬煞 → 硬否决，不进评分。
  2) 加权评分层：五维加权汇总 → 综合推荐度(0-100)。

维度与权重（M2-S3 #26 起按 plan.md §5 场景模板生效：动土安葬/婚娶/开业签约，
六壬维度随体八字年命透传进入加权；未给 scene 时回退静态兼容表 WEIGHTS）：
  动土安葬：斗首0.35 / 六壬0.25 / 奇门0.20 / 民俗0.15 / 玄空0.05 / 本命贵人0.10 / 紫白0.10
  婚娶：    斗首0.15 / 六壬0.30 / 奇门0.20 / 民俗0.25 / 玄空0.10 / 本命贵人0.10 / 紫白0.05
  开业签约：斗首0.15 / 六壬0.30 / 奇门0.25 / 民俗0.20 / 玄空0.10 / 本命贵人0.05 / 紫白0.05
  体层为否决项，不占加权权重。

  2026-11-01 裁定（依《协纪辨方书》，主工程师职权落码）：
   - 「人和·本命贵人」：用事人生年天干起天乙贵（协纪·相主"论生年不论生日"5927 +
     浮天空亡"本命贵人禄马制之"6092）。仅当 givene 体八字年干 / birth_year 可推年干时
     才塞入 dims，否则跳过归一（不臆造）。得分由 shensha_lib.benming_tianyi 实算。
   - 「神煞·紫白」：日/年紫白飞星，吉白(1/6/8/9)加分、五黄(5)减分、余中平，不硬否决
     （协纪"紫白…吉星也…次之"5845；中宫五黄凶1045）。动土修造重方位→权重最高(0.10)。
   judge() 仅对「出现的维度」归一，故新增两维为叠加信号，自动重归一、不破坏既有五维相对比例。

诚实边界（不臆造，缺数据处标注待补）：
  - 地利维度「坐山运 vs 日课运」：日课运由日柱干支→纳甲先天卦→二元八运（些子法）推得；日柱不在京房纳甲四十八局内时本维度中性50并标注（2026-10-30 激活）。
  - 地利维度「玄空大卦日课吉格」（2026-11-05 补建，P2 待补项）：四柱干支→六十四卦→卦运/玄空五行/十大吉格，据《玄空大卦择日法（实用）》逐字落码（见 xk_dagua.py）；
    与些子法并行评估，维度分取二者较高者；大卦日课不依赖纳甲，故京房纳甲缺日课运时仍照常评估。
  - 体层否决规则为可插拔列表；本骨架只负责执行传入的否决项，不内置未核实的煞规则。
  - 各维度得分由对应子模块产出：M2 斗首 / M3 玄空 / M4 奇门 / M8 廿八宿。
"""
from typing import Dict, List, Optional

from liuren import LIUREN_DIM, liuren_dimension_score, liuren_l1_veto

# 五维权重（静态兼容表：judge 未给 scene 时沿用；既有行为不变）
# 2026-11-01 裁定：新增「人和·本命贵人」「神煞·紫白」两维（叠加信号，民生默认权重各 0.08）。
# 核心四维保持原值（和=1.0，兼容不变），两叠加维额外追加，总权重 1.08；judge() 仅对出现维度相对归一。
WEIGHTS: Dict[str, float] = {
    "天时·斗首": 0.28,
    # 2026-11-21 补：六壬维度 2026-11-01 加入三张场景表时漏了本兼容表，
    # 致「中立场景（祭祀等）+ 只用主法（全不勾）」时 dims 仅剩六壬、W 无此键→报「dims 未包含任何已知维度」。
    # 六壬为民事主法，权重与斗首对齐 0.28；judge 仅对 dims 出现的键归一，故不影响既有场景。
    LIUREN_DIM: 0.28,
    "地利·玄空": 0.27,
    "人和·奇门": 0.25,
    "神煞·廿八宿": 0.20,
    "人和·本命贵人": 0.08,
    "神煞·紫白": 0.08,
}

# 场景权重表（plan.md §5 拍板；M2-S3 #26 起生效，六壬维度随年命透传进入加权）
# 维度名对照：民俗=神煞·廿八宿。2026-11-01 裁定：每模板叠加本命贵人/紫白两维权重。
#   本命贵人：动土/婚娶 0.10、开业 0.05（相主·生年贵人，制煞化凶为用，见协纪5927/6092）
#   紫白：动土 0.10、婚娶/开业 0.05（动土修造重方位紫白，见协纪5845/1045）
# 注：judge() 仅对出现的维度归一，故叠加两维后原五维相对比例不变，仅总权重被两维稀释（预期行为）。
SCENE_WEIGHTS: Dict[str, Dict[str, float]] = {
    "动土安葬": {"天时·斗首": 0.35, LIUREN_DIM: 0.25, "人和·奇门": 0.20,
               "神煞·廿八宿": 0.15, "地利·玄空": 0.05,
               "人和·本命贵人": 0.10, "神煞·紫白": 0.10},
    "婚娶":     {"天时·斗首": 0.15, LIUREN_DIM: 0.30, "人和·奇门": 0.20,
               "神煞·廿八宿": 0.25, "地利·玄空": 0.10,
               "人和·本命贵人": 0.10, "神煞·紫白": 0.05},
    "开业签约": {"天时·斗首": 0.15, LIUREN_DIM: 0.30, "人和·奇门": 0.25,
               "神煞·廿八宿": 0.20, "地利·玄空": 0.10,
               "人和·本命贵人": 0.05, "神煞·紫白": 0.05},
}

# 场景 → §5 模板（未命中回退 WEIGHTS 兼容表）
# 场景别名 → 正名（§5 统一词表，见 docs/口径裁定记录.md K6）。
# 同时收录正名自映射，使引擎层用正名直接调用时 SCENE_MAP.get 不落空，
# 避免主法误判（风水线误挂六壬）/权重回退（漏斗首维度）。N1 修复 2026-11-01。
SCENE_MAP = {"兴工": "动土安葬", "动土": "动土安葬", "修造": "动土安葬",
             "婚娶": "婚娶", "开张": "开业签约", "开业": "开业签约",
             "动土安葬": "动土安葬", "开业签约": "开业签约"}
# 《协纪辨方书》卷十一事类正名 / 前端民事 30 项用事 → 三类模板。
# 2026-11-01 补：前端 SCENE_MAP 已把用事归一为「开市/般移/纳财…」等协纪正名送后端，
# 而本表原先只登记 8 个旧场景，导致 p.scene='般移' 时 _tpl=None、主法选择与权重双双落空。
# 归属原则：只登记「与三类模板之一在理法上同类」的用事。
#   - 经营/交易类（开市/立劵/纳财…）→ 开业签约
#   - 婚嫁类 → 婚娶
#   - 营建/丧葬/动土类 → 动土安葬
# 其余民生诸事（祭祀/祈福/出行/入学…）理法与三类模板皆不同，
# 有意不登记，仍走 WEIGHTS 中立兼容表 —— 不擅自套用开业签约权重（待拍板）。
_XIEJI_JINGYING = ("开市", "立劵交易", "纳财", "求财", "挂匾", "交易", "立券")
_XIEJI_HUN = ("嫁娶", "纳采", "问名", "纳吉", "纳征", "请期", "订盟", "裁衣",
              "合帐", "上头", "亲迎", "归宁", "纳婿", "安床", "安牀")
_XIEJI_KANYU = ("动土", "破土", "起基动土", "竖柱", "上梁", "安门", "作灶",
                "修造动土", "拆卸", "开井开池", "盖屋合脊", "修坟", "启攒",
                "安葬", "立碑", "谢土", "开生坟", "合寿木", "成除服",
                "移柩", "入殓", "出火", "平治道涂", "修造", "安香", "竖柱上梁",
                "破屋坏垣", "补垣塞穴", "开渠穿井", "修仓库", "作厕", "饰垣墙",
                "苦盖", "伐木")
for _s in _XIEJI_JINGYING:
    SCENE_MAP.setdefault(_s, "开业签约")
for _s in _XIEJI_HUN:
    SCENE_MAP.setdefault(_s, "婚娶")
for _s in _XIEJI_KANYU:
    SCENE_MAP.setdefault(_s, "动土安葬")


def _weights_for(scene: Optional[str]) -> Dict[str, float]:
    """场景 → 权重表：命中 §5 模板用场景表，否则回退 WEIGHTS（兼容旧行为）。"""
    tpl = SCENE_MAP.get(scene) if scene else None
    return SCENE_WEIGHTS.get(tpl, WEIGHTS) if tpl else WEIGHTS


# 积木配方·③可插拔地基（2026-11-25 机主拍板）：7 维权重覆盖。
# 契约：不选配方(weights=None) → 完全走 _weights_for 现状，逐项零翻转；
#       选中配方 → 仅覆盖加权 W（综合推荐度/排序），不动铁律否决层、不动主法二元判定。
# 护栏：主法维（scene 定斗首/六壬）权重不得为 0（守"主法为体"）；维名合法、0≤w≤1、至少一维>0。
_WEIGHT_KEYS = ["天时·斗首", LIUREN_DIM, "地利·玄空", "人和·奇门",
                "神煞·廿八宿", "人和·本命贵人", "神煞·紫白"]


def _main_dim(scene: Optional[str]) -> str:
    """场景 → 主法维度名（堪舆/动土安葬=斗首，其余=六壬）。与 judge_candidate 主法归属同口径。"""
    tpl = SCENE_MAP.get(scene) if scene else None
    return "天时·斗首" if tpl == "动土安葬" else LIUREN_DIM


def resolve_weights(weights, scene: Optional[str] = None):
    """归一化配方权重入参 → 合法 W 或 None（不覆盖）。

    - None（未选配方）→ 返回 None，judge 走 _weights_for 现状（零翻转）。
    - 传入 dict：键须在 7 维内、值为 0~1 数字、至少一维>0；主法维权重须>0。
                归一化到和为 1（weights 是配比，绝对量无意义）；只对给出的维归一，
                未给出的维不参与（与 judge「仅对出现维度归一」一致）。
    - 非法 → ValueError（端点转 422 拒入，不静默改值）。
    """
    if weights is None:
        return None
    if not isinstance(weights, dict) or not weights:
        raise ValueError("配方权重须为非空对象（7 维配比）；不选配方请留空。")
    out: Dict[str, float] = {}
    for k, v in weights.items():
        k = str(k).strip()
        if k not in _WEIGHT_KEYS:
            raise ValueError(f"配方权重含未知维度「{k}」：仅 7 维可覆盖（{'、'.join(_WEIGHT_KEYS)}）。")
        try:
            f = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"配方权重「{k}」非数字：{v}")
        if f < 0 or f > 1:
            raise ValueError(f"配方权重「{k}」={v} 越界：须在 0~1。")
        out[k] = f
    if sum(out.values()) <= 0:
        raise ValueError("配方权重至少一维须大于 0。")
    _md = _main_dim(scene)
    if out.get(_md, 0) <= 0:
        raise ValueError(f"主法维「{_md}」权重不得为 0（主法为体，不可剔除）；请给主法留正权重。")
    # 归一化到和为 1（配比语义，不放大绝对量）。
    _s = sum(out.values())
    return {k: round(v / _s, 6) for k, v in out.items()}


def _grade(total: float) -> str:
    if total >= 80:
        return "上吉"
    if total >= 65:
        return "吉"
    if total >= 50:
        return "平"
    return "凶"


# 积木式可选·辅法维度（exclude_dims 可剔除项）：除主法外的 5 维。
# 主法（天时·斗首 / 事理·六壬）为体，由场景模板 SCENE_MAP 定，**不可剔除**；剔除主法须另走主法切换，不在本开关范围。
_EXCLUDE_DIMS = ["地利·玄空", "人和·奇门", "神煞·廿八宿", "人和·本命贵人", "神煞·紫白"]


def resolve_exclude(exclude, scene: Optional[str] = None) -> List[str]:
    """归一化 exclude_dims 入参 → 合法剔除维度列表（仅辅法维）。

    契约（2026-11-21 机主令·勾选语义：勾=参与、未勾=剔除）：
      - 每项必须是 _EXCLUDE_DIMS 内维度名，否则抛 ValueError（端点转 422 拒入，不静默忽略）。
      - 参与数 ≤ 2（即剔除数 ≥ 3）：全不勾=剔5个→只用主法；勾1=剔4个→加1辅法；
        勾2=剔3个→加2辅法。勾 3 个以上（剔<3）抛 ValueError（积木式"最多加2个辅法"上限）。
      - 主法维（天时·斗首/事理·六壬）不在 _EXCLUDE_DIMS，被传入即拒绝（避免拆"主法为体"）。
      - 去重保序，返回实际剔除的维度名列表（judge() 据此在聚合前从 dims 过滤）。
    """
    # 字段缺省(None)=用户未勾选任何辅法=「全不勾=只用主法」=剔除全部辅法。
    # 显式传空 [] 则按「剔除0个=勾5个」交给下方上限校验拒绝（不静默改值）。
    if exclude is None:
        return list(_EXCLUDE_DIMS)
    out: List[str] = []
    for x in exclude:
        x = str(x).strip()
        if not x:
            continue
        if x not in _EXCLUDE_DIMS:
            raise ValueError(
                f"exclude_dims 含不可剔除/未知维度「{x}」：仅辅法维可剔除（{('、'.join(_EXCLUDE_DIMS))}），"
                f"主法（天时·斗首/事理·六壬）为体不可剔除。")
        if x not in out:
            out.append(x)
    # 勾=参与、未勾=剔除：5 辅法中参与 ≤2 ⟺ 剔除 ≥3。剔除<3 说明勾了>2个辅法，超上限。
    if len(out) < 3:
        _n_join = len(_EXCLUDE_DIMS) - len(out)
        raise ValueError(
            f"辅法参与数 {_n_join} 超过上限 2（勾选=参与：全不勾=只用主法；勾1=加1辅法；勾2=加2辅法；"
            f"最多勾2个辅法参与）。当前剔除 {len(out)} 个辅法维，须至少剔除 3 个。")
    return out


def judge(dims: Dict[str, float], vetoes: Optional[List[str]] = None,
          scene: Optional[str] = None, exclude_dims: Optional[List[str]] = None,
          weights: Optional[Dict[str, float]] = None) -> dict:
    """裁决入口。

    参数：
      dims   : {维度名: 得分(0-100)}，维度名须为所用权重表的键（可缺省，缺省按权重归一）。
      vetoes : 体层铁定律否决项列表（非空即硬否决，不进评分）。
      scene  : 场景（别名 开张/开业/兴工/动土/修造/婚娶，或正名 动土安葬/开业签约/婚娶）→ 按 plan.md §5 场景权重表加权；
               未命中模板时回退 WEIGHTS 兼容表（行为同旧版）。
      exclude_dims : 积木式可选·辅法剔除维（勾选=参与、未勾=剔除；参与≤2即剔除≥3；主法不可剔）。
               缺省 None = 全不勾 = 只用主法（剔除全部辅法）。剔除维在聚合前从 dims 过滤，权重表零改动。
               传未知/主法维或参与>2 抛 ValueError（端点转 422）。
      weights : 积木配方·③可插拔地基的 7 维权重覆盖（2026-11-25）。None=不选=现状零翻转；
               传入则仅覆盖加权 W（只覆盖给出的维，未给维保留场景默认），不动铁律/主法二元判定。
               经 resolve_weights 校验（主法维不得为 0）。
    返回：
      { 推荐, 裁决, 否决项, 综合推荐度, 等级, 维度得分, 权重, 理由[] }
    """
    vetoes = list(vetoes or [])
    W = _weights_for(scene)
    # 积木配方覆盖：只改加权 W；resolve_weights 已校验（主法维>0、7维合法、归一）。
    _ov = resolve_weights(weights, scene)
    if _ov:
        W = dict(W)
        W.update(_ov)
    # 积木式辅法剔除：剔除维在聚合前从 dims 过滤（权重表不动，仅对剩余维度归一化）。
    _ex = resolve_exclude(exclude_dims, scene)
    dims = {k: v for k, v in dims.items() if k not in _ex}
    if vetoes:
        return {
            "推荐": False,
            "裁决": "否决",
            "否决项": vetoes,
            "综合推荐度": 0,
            "等级": "否决",
            "维度得分": dict(dims),
            "权重": dict(W),
            "理由": [f"铁定律否决：{v}" for v in vetoes],
        }

    # 只对出现的维度归一化加权（缺省维度按权重占比重算）
    keys = [k for k in W if k in dims]
    if not keys:
        raise ValueError("dims 未包含任何已知维度")
    wsum = sum(W[k] for k in keys)
    total = sum(dims[k] * W[k] for k in keys) / wsum

    total = round(total, 1)
    return {
        "推荐": total >= 65,
        "裁决": "通过",
        "否决项": [],
        "综合推荐度": total,
        "等级": _grade(total),
        "维度得分": {k: dims[k] for k in keys},
        "权重": {k: W[k] for k in keys},
        "理由": [f"{k}: {dims[k]}（权重 {W[k] / wsum:.2f}）" for k in keys],
    }


def _jx_to_score(jx):
    """综合吉凶文本 → 0-100 分。吉课75 / 平50 / 凶课25 / 缺省50。"""
    if jx is None:
        return 50
    if "凶" in jx:
        return 25
    if "吉" in jx:
        return 75
    return 50


def judge_candidate(date_str, scene="开张", shan=None, hour="09:00", vetoes=None, bazi=None, family=None,
                    birth_year=None, sex=None, jian=None, exclude_dims=None, weights=None):
    """端到端：候选日 → 五维产分 → 两级制裁决。

    参数：
      date_str : 公历日期 YYYY-MM-DD
      scene    : 场景（别名 开张/开业/兴工/动土/修造/婚娶，或正名 动土安葬/开业签约/婚娶；入口归一化为正名）
      shan     : 坐山（如 '艮'）；缺省则天时·斗首 / 地利·玄空维度跳过
      hour     : 时辰 HH:mm（影响日课四柱与奇门局）
      vetoes   : 体层铁定律否决项（如新娘/业主八字犯煞、坐山犯三煞），非空即硬否决
      bazi     : 体八字四柱 {年柱,月柱,日柱,时柱}；年柱支作年命透传六壬 B 线临命判据
                 （M2-S3 #26）；缺省则六壬维度 null 不参与（跳过归一，C.6.1.4）
    返回：judge() 结果 + 候选日/维度明细。

    六壬 L1（#26 ③，§4+C.6.6）：实算透出（六壬L1/六壬L1理由字段）。
    2026-11-01 裁定：L1 不再并入否决项（原"候选剔除"废止，见《口径裁定记录.md》
    2026-11-01-L1）——评分通道已按 C.6.2 计入同一刑冲判据，L1 闸门属重复惩罚。
    """
    from dingju import dingju
    from ershiba_xiu import shensha_score
    from doushou import doushou as _ds, parse_mountain
    from xuankong import shan_to_xuankong, _GUA_TO_YUN, xiezi_relation
    from najia_data import ganzhi_to_xiantian
    from xk_dagua import xuankong_jige

    from bazi import ti_vetoes
    # N1 修复：场景名归一化（别名→正名，正名自映射），避免主法误判与权重落空。
    # 归一化后下游 SCENE_MAP.get / scene=="婚娶" 判断均基于 §5 正名。
    scene = SCENE_MAP.get(scene, scene)
    dj = dingju(date_str, hour)
    pillars = dj["四柱"]
    pi = dj["paipan_input"]
    # 体层铁定律自动判定（六冲）+ 手动否决项合并
    auto_vetoes = ti_vetoes(bazi, pillars, scene, family) if bazi else []
    all_vetoes = (list(vetoes) if vetoes else []) + auto_vetoes
    dims, detail = {}, {}
    # 积木式辅法剔除（净加法：权重表零改动，仅对剩余维度归一化）。
    # 主法（天时·斗首/事理·六壬）为体不可剔，其他 5 维可剔 0~2 个；未知/主法维抛 ValueError。
    _ex = resolve_exclude(exclude_dims, scene)
    # Phase 2 (C1/C2)：基础神煞铁律否决（十恶大败/四离四绝/月忌/阴差阳错·婚）+ 信息项露出
    from shensha_lib import calendar_vetoes, shensha_detail, zhou_tang
    _cal_v = calendar_vetoes(date_str, pillars["日柱"], marriage=(scene == "婚娶"))
    all_vetoes = all_vetoes + _cal_v
    # 铁律否决：冲丁煞（分金硬煞） + 阴府（正/傍·口令权威）
    _shan_main = parse_mountain(shan) if shan else None
    _jian = jian
    if _jian is None and shan and "兼" in shan:
        for _c in shan.split("兼")[-1]:
            if _c in "壬子癸丑艮寅甲卯乙辰巽巳丙午丁未坤申庚酉辛戌乾亥":
                _jian = _c; break
    # 1) 冲丁煞：坐山兼向分金 → 天比地冲（分金干同、支六冲）；日/时柱命中即硬否决
    #    2026-11-07 起读「冲丁煞候选」列表：兼向=1 个旺相分金、正山=2 条旺相线、
    #    不可兼=0（阴阳驳杂分金不判，不否决）。正山两条命中任一即否（古法正中不立，保守取或）。
    if _shan_main:
        from chongding import chongdingsha as _cd_sha
        _cd = _cd_sha(_shan_main, _jian)
        _cd_list = _cd.get("冲丁煞候选") or []
        if _cd_list:
            _ri = pillars.get("日柱"); _shi = pillars.get("时柱")
            _cd_shan = "%s%s" % (_shan_main, ("兼" + _jian) if _jian else "（正山·旺相二线）")
            for _cdg in _cd_list:
                if _ri == _cdg:
                    all_vetoes.append("冲丁煞（分金硬煞）：坐山%s，日柱犯%s（天比地冲分金，主伤丁）" % (_cd_shan, _cdg))
                elif _shi == _cdg:
                    all_vetoes.append("冲丁煞（分金硬煞）：坐山%s，时柱犯%s（天比地冲分金，主伤丁）" % (_cd_shan, _cdg))
    # 2) 阴府（正阴府/傍阴府·口令权威）：否决=True 即硬否决；已化解不进否决项，留痕入维度明细
    from doushou import yinfu_koujue as _yf_kj
    _yf = _yf_kj(shan, pillars)
    if _yf.get("否决"):
        all_vetoes.append("阴府（%s）：%s" % (_yf["状态"], _yf["文本"]))
    elif _yf.get("已化解"):
        # 2026-11-07 机主裁定：死阴府铁律否决，但有化解则解除否决；口径留痕，非静默删否决。
        # detail 随 judge 结果透出（finalize/scan/十二时辰同用），供「为何由不宜转可用」追溯。
        detail["阴府化解留痕"] = {
            "状态": _yf["状态"], "文本": _yf["文本"],
            "制化干": _yf["制化干"], "命中干": _yf["命中干"],
            "口径": "死阴府铁律否决，因日课四柱见制化干依『化气制化』解除（机主 2026-11-07 裁定；冲丁煞以避为主、不化解）",
        }
    # 3) 金神方（年家山方煞，DL09 四方口诀 4 源一致）：坐山落当年金神方 → 硬否决
    #    （与三煞/岁破方同构，年家凶方、动土大忌、凶不可制；戊癸年四源皆缺→无金神方，不否决）
    if _shan_main:
        from doushou import _JINSHEN, _SHAN_ZHI
        _yg_j = pillars["年柱"][0]
        _js_set = _JINSHEN.get(_yg_j, set())
        _山支_j = _SHAN_ZHI.get(_shan_main)
        if _js_set and _山支_j in _js_set:
            all_vetoes.append("金神方（年家山方煞）：坐山%s落%s年金神方（%s），动土大忌、凶不可制" % (_shan_main, _yg_j, "·".join(sorted(_js_set))))
    detail["基础神煞"] = shensha_detail(date_str, hour, pillars["日柱"], scene == "婚娶")

    # 协纪神煞（《钦定协纪辨方书》卷三至卷八义例全量实算）：
    # 月令系（天赦/天愿/母仓/月恩/四相/时德/天恩/王官守相民日）
    # + 干支系（五合/天医/解神/鸣吠）+ 凶煞（月破/建/四击/四耗/四废/四忌/四穷/
    # 五墓/九空/五虚/八专/触水龙/复日/重日/五离/血支/大耗/小耗）。
    # 月建取**节令月支**（dingju 给），非农历月支——黄道起例同理，见宪法学习之宪。
    try:
        import xieji_shensha as _XJ
        from shensha_lib import dingju as _dj
        _mz = _dj(date_str, hour)["月建"]["月支"]
        detail["协纪神煞"] = _XJ.compute_day_shensha(_mz, pillars["日柱"])
        detail["协纪神煞"]["月建"] = _mz
        # 2026-11-04 机主令·边界澄清（审计 S2 根因之三）：
        # 机主令「建除定日不用了」指的是**不用建除做定日/定级/排序**（展示层、排序层不出现建除），
        # 并非把建除从《协纪》卷十一仲裁依据中抹除。卷十一「用事」原文
        # 「铺注万年书则以事为经，以神为纬……依事之次第察其所宜忌之日而分注之，则轻重去取可辨矣」，
        # 其「神」之构成即含建除十二神（平日/开日/成日/满日…）——六档等第表（xieji_grade.BAD_GOD_DIC）
        # 逐条以建除日名为触发条件。此前把建除整个摘除，等第恒为「无」、
        # 协纪灵魂失去主要依据，终选退化为「从宜亦从忌」的默认值。
        # 现区分两层：**仲裁层保留建除为卷十一原文判据**（内部计算，不透出、不展示）；
        # **展示层/排序层不出现建除**（由 _strip_jianchu 在响应组装前统一摘除）。
        _XJ_build = (detail["协纪神煞"] or {}).get("建除")
        detail["协纪神煞"].pop("建除", None)
        _xd = detail["协纪神煞"].get("明细")
        if isinstance(_xd, dict):
            _xd.pop("建除", None)
        # 事类宜忌（《协纪》卷十一）：按前端用事名→卷十一事类映射后实判
        import json as _json, os as _os
        _ap = _os.path.join(_os.path.dirname(__file__), "data", "xieji_affairs.json")
        with open(_ap, encoding="utf-8") as _f:
            _aff = _json.load(_f)
        _map = _aff.get("前端映射", {})
        # 查序：前端用事名映射 → 协纪正名直查事类表（归一化后的 scene 如「般移」
        # 本身即卷十一事类名，不经映射表；2026-11-01 修正此前正名落空致"未判"）
        _affair = _map.get(scene) or (scene if scene in _aff.get("事类", {}) else None)
        detail["协纪事类"] = _XJ.judge_affair_detail(_mz, pillars["日柱"], _affair) if _affair \
            else {"事类": scene, "判定": "未判（《协纪》卷十一无对应事类）"}
        # 裁定 2026-11-01-事类升格：《协纪》卷十一「宜忌相为经纬」，事类忌神命中
        # 即"诸事不宜"之辰，必须参与终选（否则贴面「事类不可用」与终选「可用」矛盾）。
        # 事类未判/平/可用不影响终选（无忌不阻），仅忌神命中升格铁律。
        _affv = (detail["协纪事类"] or {}).get("命中忌") or []
        if _affv:
            all_vetoes.append("协纪事类忌（%s）：%s" % (_affair or scene, "、".join(_affv)))
    except Exception as _e:  # 诚实：算不出就显式标注，不假装已算
        detail["协纪神煞"] = {"吉神": [], "凶煞": [], "错误": str(_e)}
        detail["协纪事类"] = {"判定": "未判（引擎异常）", "错误": str(_e)}

    # ---- 协纪总评（六档等第仲裁，源自《协纪》卷十一铺注条例）----
    # 机主 2026-11-04 指令定格为纪律：协纪辨方书为「顾问」，参与辅助判断（非唯一权威）；
    # 各师傅批语为「参诊输入」，终论主体为民事·大六壬 / 堪舆·炉传斗首（主法为体），铁律否决最上。
    # 算法见 xieji_grade.arbitrate（等第×遇德→四档取舍）。
    # 注：result 在下方 judge() 之后才创建，此处先算入局部变量 _xj_zp，挂接推迟到 result 定义后。
    _xj_zp = None
    try:
        from xieji_grade import arbitrate as _xj_arbitrate
        _xj_got = detail.get("协纪神煞") or {}
        _xj_mz = _xj_got.get("月建") or (pillars.get("月柱") or [None, None])[1]
        _xj_names = list(_xj_got.get("吉神", [])) + list(_xj_got.get("凶煞", []))
        # 建除日名为《协纪》卷十一铺注之「神」，六档等第表逐条以其为触发条件
        # （平日/开日/成日/满日…）。仅作仲裁输入，不透出、不展示（展示层由 _strip_jianchu 摘除）。
        if _XJ_build:
            _xj_names.append(str(_XJ_build) + "日")
        _xj_yg = pillars.get("年柱", "")
        _xj_yg = _xj_yg[0] if isinstance(_xj_yg, str) and len(_xj_yg) >= 1 else None
        _xj_dgz = pillars.get("日柱", "")
        _xj_zp = _xj_arbitrate(_xj_mz, _xj_names, _xj_yg, _xj_dgz)
    except Exception as _e:
        _xj_zp = {"等第": -1, "等第名": "未判（引擎异常）", "遇德": False,
                  "取舍": "从宜亦从忌", "终选": "参考", "命中条目": [],
                  "诚实边界": str(_e)}

    # 神煞·廿八宿（软约束）
    ss = shensha_score(date_str, scene)
    dims["神煞·廿八宿"] = ss["得分"]
    detail["神煞·廿八宿"] = ss

    if shan:
        # 天时·斗首
        dsr = _ds(shan, pillars)
        dims["天时·斗首"] = _jx_to_score(dsr.get("综合吉凶"))
        detail["天时·斗首"] = {"综合吉凶": dsr.get("综合吉凶"), "吉曜": dsr.get("吉曜数"),
                              "凶曜": dsr.get("凶曜数"), "中曜": dsr.get("中曜数"),
                              # 2026-11-06 机主令：神煞须含主法维度——斗首六亲（元辰/武财/廉子/贪官/破军）
                              # 由坐山(斗首五行)+当日四柱(化气)推，补齐「主法+用事四柱+福主四柱」三源之主法层。
                              "四柱五曜": dsr.get("四柱五曜"),
                              "规则命中": dsr.get("规则命中")}
        # 山运 + 克山家（洪范五行体系，P6）：并入斗首明细供合参展示与铁定律否决参考
        if dsr.get("山运克山家"):
            sy = dsr["山运克山家"]
            detail["天时·斗首"]["山运"] = sy["山运"]
            detail["天时·斗首"]["克山家"] = sy["克山家"]
            detail["天时·斗首"]["克山家数"] = sy["克山家数"]
        # 地利·玄空：两大玄空体系并行评估（净增不删既有些子法逻辑）
        #   1) 些子法（坐山运 vs 日课运，日柱→纳甲先天卦→二元八运）—— M3 玄空模块既有逻辑，保持不变
        #   2) 玄空大卦日课吉格（四柱→六十四卦→卦运/玄空五行/十大吉格）—— 据《玄空大卦择日法（实用）》补建（P2 待补项）
        #   维度分取二者较高者（任一门派吉应即抬升维度；些子法成绩保留），detail 透明展示两部分。
        # 注：京房纳甲仅纳 48 个干支（约 60 甲子之 80%），余者不在纳甲局内→日课运暂缺、中性50并标注
        sk = shan_to_xuankong(parse_mountain(shan))   # 坐山为体：先归一化（"子山"→"子"）再查，避免 get_by_shan 落空致 400
        shan_yun = sk["坐山运(地运)"]
        rizhu = pillars["日柱"]
        try:
            rk_gua = ganzhi_to_xiantian(rizhu)            # 日柱干支 → 纳甲先天卦
        except KeyError:
            rk_gua = None
        rk_yun = _GUA_TO_YUN.get(rk_gua) if rk_gua else None
        rel = xiezi_relation(shan_yun, rk_yun)
        if "一卦纯清(同运)" in rel:
            xk_score = 82
        elif "合十" in rel or "通气(同元)" in rel:
            xk_score = 66
        else:
            xk_score = 50

        # —— 新增：玄空大卦日课吉格（xk_dagua，补建 P2 待补项）——
        # 四柱兼容 "甲子" 字符串 与 ["甲","子"] 列表两种形态，统一归一为字符串再查表
        def _gz_str(v):
            if isinstance(v, (list, tuple)) and len(v) == 2:
                return v[0] + v[1]
            return v
        _pillars_xk = {k: _gz_str(pillars.get(k)) for k in ("年柱", "月柱", "日柱", "时柱")}
        dagua = xuankong_jige(_pillars_xk)
        _jige = dagua["吉格"]
        _jin = dagua["进气项(生入/克入)"]
        _tui = dagua["退气项(生出/克出)"]
        # 大卦评分：基础50；一卦纯清(重格)+20，其余吉格每项+6；进气每项+4、退气每项-3；封顶95、保底40
        _dagua_score = 50
        if any("一卦纯清" in j for j in _jige):
            _dagua_score += 20
        _dagua_score += 6 * sum(1 for j in _jige if "一卦纯清" not in j)
        _dagua_score += 4 * len(_jin) - 3 * len(_tui)
        _dagua_score = max(40, min(95, _dagua_score))

        # 维度分 = 些子法 与 大卦评分 之较高者（纳入大卦吉应，些子法成绩保留，净增不删原逻辑）
        xk_total = max(xk_score, _dagua_score)
        dims["地利·玄空"] = xk_total
        detail["地利·玄空"] = {
            "坐山运": shan_yun, "先天卦": sk["先天卦"],
            "日课日柱": rizhu, "日课先天卦(纳甲)": rk_gua, "日课运": rk_yun,
            "些子关系": rel, "些子评分": xk_score,
            "大卦日课": {
                "卦运列": dagua["卦运列"],
                "吉格": _jige,
                "进气项": _jin,
                "退气项": _tui,
                "日主玄空五行": dagua["日主玄空五行"],
                "评分": _dagua_score,
            },
            "评分": xk_total,
            "标注": ("日柱" + _gz_str(rizhu) + "不在京房纳甲四十八局内，日课运暂缺，些子法维度中性50；"
                     "玄空大卦日课吉格照常评估（不依赖纳甲）"
                     if rk_gua is None else
                     "日课运由日柱→纳甲先天卦→二元八运推得做些子判定；玄空大卦日课吉格并行评估（两大玄空体系互补）"),
        }

    # 人和·奇门（定局 → 排盘 → 应期裁决）
    from main import qimen_paipan, PaipanIn
    from qimen_yingqi import qimen_yingqi
    board = qimen_paipan(PaipanIn(**pi))
    m4 = qimen_yingqi(board, pi.get("rigan"))
    dims["人和·奇门"] = m4["得分"]
    detail["人和·奇门"] = {"得分": m4["得分"], "等级": m4["等级"], "日干落宫": m4["日干落宫"]}

    # ---- 事理·六壬（M2-S3，#26：verdict 结构化 → 维度分；§5 场景权重生效）----
    # 数据链：体八字(bazi)年柱支 → 年命 → verdict_struct B 线判据 → 维度分（C.6 双轨）；
    # 年命缺失 → 六壬维度 null 不参与（B 线临命维度以事主年命为主体），明细注明（C.6.1.4）。
    # 年柱支作年命（兼容 "甲子" 字符串与 ["甲","子"] 列表两种四柱形态，取支位）
    nian_ming = None
    if bazi:
        _yz = bazi.get("年柱")
        if isinstance(_yz, str) and len(_yz) >= 2:
            nian_ming = _yz[1]
        elif isinstance(_yz, (list, tuple)) and len(_yz) >= 2:
            nian_ming = _yz[1]
    # 方案B（裁定 2026-11-01-真得）：bazi 缺失但有 birth_year 时，由生年推年支补 nian_ming，
    # 使日课贴「贵人临命+20」六壬维度真正参与加权（此前仅透传行年、nian_ming 恒 None → 维度 null 不参与）。
    if nian_ming is None and birth_year:
        try:
            import sxtwl as _sx
            _dz = _sx.fromSolar(int(birth_year), 1, 1).getYearGZ().dz % 12
            nian_ming = "子丑寅卯辰巳午未申酉戌亥"[_dz]
        except Exception:
            pass
    _L, _L_err = None, None
    try:
        from liuren import judge as _lj
        # P1-4：birth_year + sex 给定时 judge 才挂「行年」（本命支／行年上神），
        #       供 liuren_verdict 的本命见凶神、虎蛇临支临命等判据取用；缺省则不挂载。
        _L = _lj(date_str, hour, sex=sex, birth_year=birth_year)
        # 裁定 2026-11-01（主工程师职权，用户宪法授权）：L1（初传空亡/三传刑冲日干）
        # 从铁律否决降为凶象透出。理由：① liuren_verdict（吉/平/凶）已按 C.6.2 刑冲
        # 判据计入同一凶象，L1 闸门属重复惩罚；② L1 注释自注"依据待核"，与铁律
        # 地位自相矛盾；③《协纪辨方书》义例：日之不可用唯在凶煞（月破/四离四绝等），
        # 六壬课体凶象依占断综合论，单象不否决（德合贵可解，大六壬通例）。
        # 详见《口径裁定记录.md》裁定 2026-11-01-L1。
        _l1 = liuren_l1_veto(_L)                # ③ L1 实算：凶象透出，不再剔除候选
        detail["六壬L1"] = _l1["veto"]
        detail["六壬L1理由"] = _l1["reasons"]
        if nian_ming:
            _sc = liuren_dimension_score(_L, zhanlei=scene, nian_ming=nian_ming)
            dims[LIUREN_DIM] = _sc["得分"]
            detail[LIUREN_DIM] = _sc
        else:
            detail[LIUREN_DIM] = {"维度": LIUREN_DIM, "得分": None, "参与": False,
                                  "标注": "未给体八字（年命）：B 线临命维度不参与，"
                                          "跳过归一（C.6.1.4）"}
    except Exception as e:
        _L_err = str(e)
        detail[LIUREN_DIM] = {"维度": LIUREN_DIM, "得分": None, "参与": False,
                              "标注": f"六壬计算跳过：{e}"}

    # ---- 人和·本命贵人（2026-11-01 裁定，协纪·相主"论生年不论生日"5927）----
    # 用事人生年天干起天乙贵 → 查贵人支是否落日课日/时/年/月柱（人堆贵）+ 力量检查。
    # 仅当年干可得（体八字年干 / birth_year 推年干）才塞入 dims，否则跳过归一（不臆造）。
    owner_year_gan = None
    if bazi:
        _yz = bazi.get("年柱")
        if isinstance(_yz, str) and len(_yz) >= 2:
            owner_year_gan = _yz[0]
        elif isinstance(_yz, (list, tuple)) and len(_yz) >= 2:
            owner_year_gan = _yz[0]
    if owner_year_gan is None and birth_year:
        try:
            import sxtwl as _sx
            _yg = _sx.fromSolar(int(birth_year), 1, 1).getYearGZ().tg % 10
            owner_year_gan = "甲乙丙丁戊己庚辛壬癸"[_yg]
        except Exception:
            owner_year_gan = None
    if owner_year_gan:
        try:
            from shensha_lib import benming_tianyi
            _bm = benming_tianyi(owner_year_gan, pillars)
            if _bm.get("可用"):
                dims["人和·本命贵人"] = _bm["得助"]
                detail["人和·本命贵人"] = _bm
            else:
                detail["人和·本命贵人"] = {"维度": "人和·本命贵人", "参与": False,
                                          "标注": "；".join(_bm.get("理由", ["年干无法起贵"]))}
        except Exception as _e:
            detail["人和·本命贵人"] = {"维度": "人和·本命贵人", "参与": False,
                                      "标注": f"本命贵人计算跳过：{_e}"}
    else:
        detail["人和·本命贵人"] = {"维度": "人和·本命贵人", "得分": None, "参与": False,
                                  "标注": "未给体八字（年干）/生年：不臆造，不参与加权"}

    # ---- 神煞·紫白（2026-11-01 裁定，协纪"紫白…吉星也…次之"5845；中宫五黄凶1045）----
    # 日紫白(值日星)为体，年紫白(入中星)为调；吉白(1/6/8/9)加分、五黄(5)减分、余中平，不硬否决。
    try:
        from zibai_fly import day_zi_bai, year_zi_bai
        _y4 = int(date_str.split("-")[0])
        _dc = day_zi_bai(date_str)["入中星"]          # 日紫白入中星 1-9
        _yc = year_zi_bai(_y4)["入中星"]              # 年紫白入中星 1-9
        def _star_score(s):
            if s in (1, 6, 8, 9):
                return 85          # 一白/六白/八白/九紫：吉白
            if s == 5:
                return 40          # 五黄：凶（轻，不否决）
            return 60              # 二黑/三碧/四绿/七赤：中平
        _zb = _star_score(_dc)
        _adj = 5 if _yc in (1, 6, 8, 9) else (-5 if _yc == 5 else 0)
        _zb_score = max(0, min(100, _zb + _adj))
        dims["神煞·紫白"] = _zb_score
        detail["神煞·紫白"] = {"日紫白入中星": _dc, "年紫白入中星": _yc,
                            "日紫白星名": {1:"一白",2:"二黑",3:"三碧",4:"四绿",5:"五黄",6:"六白",7:"七赤",8:"八白",9:"九紫"}[_dc],
                            "年紫白星名": {1:"一白",2:"二黑",3:"三碧",4:"四绿",5:"五黄",6:"六白",7:"七赤",8:"八白",9:"九紫"}[_yc],
                            "评分": _zb_score}
    except Exception as _e:
        detail["神煞·紫白"] = {"维度": "神煞·紫白", "参与": False,
                            "标注": f"紫白计算跳过：{_e}"}

    result = judge(dims, all_vetoes, scene=scene, exclude_dims=exclude_dims, weights=weights)
    result["协纪总评"] = _xj_zp      # 协纪灵魂（六档等第仲裁，见上文 _xj_zp 计算）
    result["候选日"] = {"日期": date_str, "场景": scene, "坐山": shan, "时辰": hour,
                      "日课四柱": pillars, "奇门局": pi,
                      "体八字": bazi, "自动否决": auto_vetoes}
    result["维度明细"] = detail
    result["剔除维度"] = _ex   # 积木式辅法剔除维（已生效的辅法剔除；主法不在其中）

    # ---- 三系统矩阵裁决（叠加结论，不动现有加权主逻辑；依据用户2026-10-23矩阵）----
    from qimen_yingqi import qimen_verdict as _qv
    from liuren import liuren_verdict as _lv
    qi = _qv(m4["等级"])                              # 奇门二元（吉/平/凶）
    ds = _ds_to_binary(dsr.get("综合吉凶")) if shan else None   # 斗首二元（需坐山）
    if _L is not None:
        try:
            _v = _lv(_L["日柱"][0], _L["四课"], _L["三传"]["三传"], _L["遁干"]["空亡"],
                     shensha=_L.get("神煞"), qike=_L, zhanlei=scene)
            liu, liu_reasons = _v["verdict"], _v["reasons"]
        except Exception as e:
            liu, liu_reasons = "平", [f"六壬判定跳过：{e}"]
        # Phase 4 (A2)：六壬禄马贵人到山到向发传正判（风水线，shan 给定时接入；K4）
        # 仅风水线（有坐山）接入；民事线坐山未传，发传未判，不覆盖。
        # 到山/到向发传=True → 大六壬正判·吉（辅法强信号）；未到(False)不强制凶，保留 _lv 原判（避免过杀）。
        if shan:
            try:
                from liuren import liuren_verdict_struct
                _struct = liuren_verdict_struct(_L, zhanlei=scene, nian_ming=nian_ming, shan=shan)
                result["六壬发传判定"] = _struct
                _lds, _grx = _struct.get("lu_ma_dao_shan"), _struct.get("gui_ren_dao_xiang")
                if _lds or _grx:
                    liu, liu_reasons = "吉", liu_reasons + ["禄马贵人到山到向发传为正（大六壬正判·吉）"]
            except Exception as e:
                result.setdefault("六壬发传判定", {"异常": str(e)})
    else:
        liu, liu_reasons = "平", [f"六壬判定跳过：{_L_err}"]
    m = _matrix(ds, qi, liu)
    m["维度"] = {"斗首": ds, "奇门": qi, "六壬": liu}
    m["六壬理由"] = liu_reasons
    m["诚实边界"] = "用户三系统矩阵为参考框架，非铁律；斗首凶一票否决；只供参考。"
    result["三系统矩阵结论"] = m

    # ---- 婚嫁专项（仅婚娶场景 + 提供新娘八字时）----
    if scene == "婚娶" and bazi:
        from hunqu import linyue, is_bujian
        import sxtwl as _sx
        _y, _mo, _da = (int(x) for x in date_str.split("-"))
        _sd = _sx.fromSolar(_y, _mo, _da)
        _lm = _sd.getLunarMonth(); _lm_base = _lm if _lm <= 12 else _lm - 12
        _rg, _rz = pillars["日柱"][0], pillars["日柱"][1]
        _nv_zhi = bazi["年柱"][1]
        _xingjia = linyue(_nv_zhi, _lm_base)
        # 不将日按节气月支查表（立春后属寅月…，非农历月）——与 marriage_screen 一致
        _yue_zhi = pillars["月柱"][1]
        _yue_idx = "寅卯辰巳午未申酉戌亥子丑".index(_yue_zhi) + 1
        _bj = is_bujian(_yue_idx, _rg, _rz)
        if _xingjia == "大利" and _bj:
            _hj = "优选：大利月 + 不将日"
        elif _xingjia == "大利":
            _hj = "可用：大利月（非不将日）"
        elif _xingjia == "小利_妨媒人":
            _hj = "次选：小利月（妨媒人，可权用）"
        else:
            _hj = f"谨慎：{_xingjia}（非大利/小利月）"
        # Phase 3 (C5)：婚娶硬约束 —— 行嫁月 / 周堂值凶 升格铁律否决（属「不可能用之日」）
        _zt = zhou_tang(date_str)
        _hard = []
        if _xingjia in ("夫主", "女身"):
            _hard.append("行嫁月犯%s月（婚娶大忌）" % _xingjia)
        if _zt.get("吉凶") == "凶" or _zt.get("周堂煞七日"):
            _hard.append("周堂值凶（%s%s）" % (_zt.get("落位"),
                       "·周堂煞七日" if _zt.get("周堂煞七日") else ""))
        # 非阴阳不将日：传统「宜用不将日」属「宜」非「禁」，依《口径裁定记录》2026-11-01-L1
        # 「铁律否决只保留不可能用之日」，故不作铁律否决（非硬禁），降为协纪事类忌 → 终选「排除」。
        # 注：data/hunqu.json 的「不将日._日表」条目方向存疑——所列条目全为干支同阴阳（即
        # 阳将/阴将忌日），与该文件自述原理「阳干配阴支乃为不将」相反，判定方向疑似颠倒。
        # 此处依数据纪律不擅改用户数据，仅就判定口径降级；数据疑点已上报机主裁定。
        if not _bj:
            all_vetoes.append("协纪事类忌（婚娶·不将日）：非阴阳不将日（宜用不将日，非硬禁，终选排除）")
        if _hard:
            all_vetoes = all_vetoes + _hard
            # 2026-11-04 机主令：否决项单一权威 —— 婚娶硬约束是在 judge() 之后才并入的，
            # 若不同步，会出现「终选=否决（因周堂值凶）」却「否决项=[]」的自相矛盾。
            result["否决项"] = list(all_vetoes)
            result["裁决"] = "否决"
            result["推荐"] = False
            result["理由"] = list(result.get("理由") or []) + [
                "铁定律否决：" + v for v in _hard]
        result["婚嫁专项"] = {
            "农历": f"{_lm_base}月{_sd.getLunarDay()}日",
            "行嫁月": _xingjia,
            "不将日": _bj,
            "周堂": _zt.get("落位"), "周堂吉凶": _zt.get("吉凶"), "周堂煞七日": _zt.get("周堂煞七日"),
            "硬约束": _hard,
            "年命冲": bool(auto_vetoes),
            "结论": _hj,
        }

    # ---- 终选分档（主法为体·协纪顾问，铁律最上）----
    # 2026-11-04 机主令（定格为纪律）：
    #   **民事择日以大六壬为主体；堪舆择日以炉传斗首为主体。**
    #   **协纪辨方书为顾问，参与辅助判断**（不再单独定论；其口径不明时亦为工程顾问依据）。
    # 主法归属已核：堪舆 26 场景（动土/破土/竖柱/上梁/安门/作灶/修造/安葬…）全归
    #   动土安葬模板 → 主法=斗首；民事 30 场景 + 婚娶 全归六壬（未登记模板者取默认六壬）。
    # 铁律否决最上（不进评分、不被主法吉翻案）。
    _LINE_MAIN = {"动土安葬": "斗首", "婚娶": "六壬", "开业签约": "六壬"}
    _tpl = SCENE_MAP.get(scene)
    _main = _LINE_MAIN.get(_tpl, "六壬")
    # 2026-11-06 机主令：民事择日若填坐山 → 按风水择日方式（坐山为太极点，主法=炉传斗首）。
    # 主法原仅由 scene→SCENE_MAP 决定（不看坐山），故在此补坐山分支，
    # 使「民事+坐山」与「堪舆」统一归入斗首为体；婚娶无坐山、不参与。
    if shan and _tpl != "婚娶":
        _main = "斗首"
    _main_v = ds if _main == "斗首" else liu   # 主法二元判定（ds/liu ∈ 吉/平/凶/None）
    _aux = {"奇门": qi, "六壬": liu}
    _aux.pop(_main, None)                       # 主法不计入辅法集

    _xjs = result.get("协纪总评") or {}
    _xj_qu = _xjs.get("取舍")                   # 从宜不从忌/从宜亦从忌/从忌不从宜/诸事皆忌
    # 铁律分层（机主 2026-11-02 令：协纪的事，先问协纪）：
    # 「协纪事类忌」是协纪内部低层判断，已由协纪总评（卷十一六档仲裁·遇德解凶）收口，
    # 不再以铁律身份压过协纪总评；非协纪来源的硬禁（月忌日/六冲/十恶大败/四离四绝/
    # 婚娶硬煞等）仍最上，协纪总评无权推翻。
    _v_hard = [v for v in all_vetoes if not str(v).startswith("协纪事类忌")]
    _aff_jit = [v for v in all_vetoes if str(v).startswith("协纪事类忌")]

    # ---- 相主层（事主四柱 × 日课四柱 上下行对齐）→ 参与终选 ----
    # 2026-11-04 机主令「事主四柱与日课四柱必须上下行对齐论吉凶」：
    # 相主层不只是展示，须真实参与定论，否则会出现「上下对照断语=此课于福主不宜」
    # 而「终选=推荐·上上吉日」的对撞（用户最恨的各说各话）。
    # 底本依据（卷三十三 论相主）：
    #   5928「古人皆论生年之天干……或取禄马贵人不冲命克命而又补龙扶山则上上吉课也」
    #        → 「冲命」是上上吉课的否定条件，故冲命之日不得判「推荐」。
    #   5940「太岁冲命最凶，月次之，日又次之，时为轻」→ 轻重有别：
    #        太岁冲命最重（压过协纪的「吉足胜凶」）；月冲命次之；日/时冲命为轻。
    #   5939 天克地冲「最凶」→ 已升格铁律否决（在 ti_vetoes 内）。
    _xz_dz = None
    try:
        from xiangzhu import shangxia_duizhao as _szdz
        _ti_lbl = {"婚娶": "新娘", "动土安葬": "宅主", "开业签约": "业主"}.get(scene, "福主")
        _xz_dz = _szdz(bazi, pillars, _ti_lbl, scene)
    except Exception:
        _xz_dz = None
    _xz_jian = []
    _xz_chong_heavy = False   # 冲命·凶莫堪矣（北冲南命／西冲东命）—— 最重
    _xz_chong_light = False   # 冲命·止主是非（东冲西不动／南冲北不移）—— 轻
    _xz_yr = False            # 犯本命羊刃（5942「四柱切忌多见」）—— 重忌但不否决
    _xz_ny = False            # 日辰纳音克本命纳音（6337）—— 重忌但不否决
    if _xz_dz:
        for _h in (_xz_dz.get("命中") or []):
            _xz_jian.append(_h)
            _d = _h.get("断", "")
            if "凶莫堪矣" in _d:
                _xz_chong_heavy = True
            elif "冲命·" in _d and "轻" in _d:
                _xz_chong_light = True
            if "羊刃" in _d:
                _xz_yr = True
            if "纳音相克" in _d:
                _xz_ny = True
    if _xz_dz:
        detail["相主·上下对照"] = _xz_dz

    # ---- 终选定档（2026-11-25 机主拍板：主法独断，协纪/相主仅参考）----
    # 机主令原文：「除了主法有权判断，其他的只作参考用。」
    # 口径落地：
    #   ① 铁律硬禁（非协纪，不可能用之日）→ 否决，最上，主法吉凶不能翻案；
    #   ② 主法三档直接定终选（2026-11-25 机主拍板 A 乐观映射）：
    #        主法吉 → 推荐；主法平 → 可用；主法凶 → 排除；主法未判（斗首无坐山）→ 参考。
    #   ③ 协纪六档等第、事类忌、相主层（重冲/羊刃/纳音）**只作参考展示**，
    #      写进 final_verdict.参考意见，不再参与 _fv 定档。
    # 数据纪律：协纪/相主各项计算逐项照旧执行（明细不丢、断语不删），仅从「定档」退为「参考」。
    _main_v_bin = _main_v if _main_v in ("吉", "平", "凶") else None
    _MAIN_GRADE = {"吉": "推荐", "平": "可用", "凶": "排除"}
    _main_clamp = []   # 键名沿用（前端读取），语义改为「主法定档事由」
    if _v_hard:
        _fv = "否决"
        _main_clamp.append("铁律硬禁（%d项）→ 否决；主法判定「%s」不翻案"
                           % (len(_v_hard), _main_v or "未判"))
    else:
        _fv = _MAIN_GRADE.get(_main_v_bin, "参考")
        _main_clamp.append("%s判%s → 终选%s（主法定档）"
                           % (_main, _main_v or "未判", _fv))

    # 参考意见（协纪/相主照常展示，明确标注不参与定档）
    _ref = []
    if _xj_qu:
        _ref.append("协纪取舍「%s」（仅供参考，不参与定档）" % _xj_qu)
    if _aff_jit:
        _ref.append("协纪事类忌 %d 项（仅供参考，不参与定档）" % len(_aff_jit))
    if _xz_chong_heavy:
        _ref.append("相主重冲·凶莫堪矣（仅供参考，不参与定档）")
    _xz_down = []
    if _xz_chong_light:
        _xz_down.append("冲命止主是非（东冲西不动／南冲北不移）")
    if _xz_yr:
        _xz_down.append("犯本命羊刃（四柱切忌多见）")
    if _xz_ny:
        _xz_down.append("日辰纳音克本命纳音")
    if _xz_down:
        _ref.append("相主重忌：" + "、".join(_xz_down) + "（仅供参考，不参与定档）")
    result["final_verdict"] = {
        "终选": _fv,
        "协纪灵魂": _xjs,
        "主法": _main,
        "主法判定": _main_v,
        "辅法判定": _aux,
        "铁律否决": all_vetoes,
        "事类忌": _aff_jit,
        "相主降档": _xz_down,
        "主法钳档": _main_clamp,
        "参考意见": _ref,   # 2026-11-25：协纪/相主由「参与定档」退为「仅供参考」
        "定论主体": ("%s（%s）" % (_main, "炉传斗首" if _main == "斗首" else "大六壬")),
        "说明": ("2026-11-25 机主令：除了主法有权判断，其他的只作参考用。"
                 "铁律硬禁（不可能用之日）否决最上，主法吉凶不能翻案；"
                 "主法三档直接定终选——吉→推荐、平→可用、凶→排除、未判→参考。"
                 "协纪辨方书、相主层、奇门等一切辅法均只作参考展示（明细留档），不参与定档。"),
        "事类忌口径": ("《协纪》卷十一铺注条例的事类忌与六档等第，2026-11-25 起仅作参考展示："
                   "其取舍仍全量留档（协纪灵魂），但不再决定终选档位，终选由铁律＋主法独断。"),
        "主法钳制口径": ("主法为体：民事=大六壬、堪舆=炉传斗首。主法判吉 → 推荐；"
                   "主法判平 → 可用；主法判凶 → 排除；主法未判（斗首无坐山）→ 参考。"
                   "铁律硬禁仍最上为否决。"),
        "协纪顾问口径": ("《钦定协纪辨方书》在本系统中的作用（2026-11-25 收窄）：纯参考展示——"
                   "六档等第、事类宜忌照常算出并留档，但不参与终选定档；口径不明时仍可作工程顾问参考（WB 问之）。"),
    }
    # 2026-11-04 机主令·口径统一：终选是唯一权威（扫描/主贴/十二时辰同用）。
    # 此前「裁决」（据 judge() 的否决项）与「终选」（据 _v_hard）两套口径并存：
    # 协纪事类忌在否决项里、却被终选过滤 → 同一响应出现「裁决=否决」而「终选=可用」，
    # 扫描按否决项列不宜、日课贴按终选判可用（审计 S2/S3）。
    # 现令：裁决随终选走；否决项仍全量留档（可追溯），但不再是分档依据。
    result["裁决"] = "否决" if _fv == "否决" else "通过"
    result["终选"] = _fv
    # 分档用（供扫描端按同一权威分「不宜日/可用日」）
    result["不宜"] = (_fv in ("否决", "排除"))

    # ---- 毕法赋透传（引擎已在 _L 实算，供前端「六壬综合断」渲染；此处仅透出，不另算）----
    # 防「不报错的错误」：_L 为 None（六壬跳过）时给空骨架，避免前端取数崩溃。
    if _L is not None:
        result["毕法赋"] = _L.get("毕法赋", [])
        result["六壬判定"] = _L.get("verdict")
    else:
        result["毕法赋"] = []
        result["六壬判定"] = None

    # ---- 排盘透传（2026-11-21 机主令：排盘推演为择日最核心环节，开始择日下一步即排盘）----
    # 两个主法引擎已在上方实算（六壬 _L=liuren.judge 四课三传天地盘、斗首 dsr=doushou 五曜课格），
    # 此处仅把**完整盘面**整体透出，供前端排盘推演展示；不新增计算、不动任何评分口径。
    # 六壬为 None（跳过）时给 None，前端据此显示「本课主法（六壬）排盘未参与」。
    result["排盘"] = {
        "六壬": _L if _L is not None else None,
        "斗首": dsr if shan else None,
        "奇门局": pi,
        "日课四柱": pillars,
    }

    # 2026-11-04 机主令：建除只在【仲裁层内部】作卷十一铺注之「神」参与等第计算，
    # 响应中一律不出现（既不展示、也不留残迹）。此处统一递归摘除（净减）。
    _strip_jianchu(result)

    return result


def _strip_jianchu(obj):
    """递归摘除所有「建除」字段（含 基础神煞/协纪事类/明细 等嵌套处）。"""
    if isinstance(obj, dict):
        obj.pop("建除", None)
        for v in list(obj.values()):
            _strip_jianchu(v)
    elif isinstance(obj, list):
        for v in obj:
            _strip_jianchu(v)
    return obj


def _ds_to_binary(jx):
    """斗首综合吉凶文本 → 吉/平/凶 二元。凶→凶；吉→吉；其余平。"""
    if not jx:
        return "平"
    if "凶" in jx:
        return "凶"
    if "吉" in jx:
        return "吉"
    return "平"


def _matrix(ds, qi, liu):
    """三系统矩阵裁决（依据用户 2026-10-23 矩阵）。

    斗首为体、一票否决；奇门/六壬为用、补维度。
      ds/qi/liu ∈ {吉,平,凶}（None 按平处理）。
    返回：结论/置信度/标注/依据。
    """
    ds = ds or "平"
    qi = qi or "平"
    liu = liu or "平"
    if ds == "凶":
        return {"结论": "排除", "置信度": "—", "标注": "斗首凶，直接排除，不起奇门六壬",
                "依据": "用户矩阵：凶 — — 直接排除"}
    if ds == "吉":
        if qi == "吉" and liu == "吉":
            return {"结论": "推荐", "置信度": "高", "标注": "斗首/奇门/六壬三吉，高置信推荐"}
        if qi == "凶" and liu == "吉":
            return {"结论": "可用", "置信度": "中高", "标注": "时辰/方位有阻，注意某环节"}
        if qi == "吉" and liu == "凶":
            return {"结论": "可用", "置信度": "中高", "标注": "事可成但人事推进有阻力，注意协调"}
        if qi == "凶" and liu == "凶":
            return {"结论": "谨慎", "置信度": "中低", "标注": "日课本身好，但执行层面风险多，建议换候选或加预案"}
        return {"结论": "可用", "置信度": "中", "标注": "有维度中性，综合可用，结合实情"}
    # ds == 平（含无坐山缺斗首维度）
    return {"结论": "参考", "置信度": "中低", "标注": "斗首中性或未定纲，仅作参考，建议补坐山"}


if __name__ == "__main__":
    demo = judge({"天时·斗首": 75, "地利·玄空": 70, "人和·奇门": 80, "神煞·廿八宿": 58})
    print("全齐示例:", demo["综合推荐度"], demo["等级"])
    print("否决示例:", judge({"天时·斗首": 75}, vetoes=["坐山犯三煞"])["裁决"])
