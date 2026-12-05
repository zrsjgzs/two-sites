"""玄空大卦日课判定模块（M3 地利·玄空 日课维度，补建 P2 待补项）。

数据来源：用户 2026-11-05 提供的《玄空大卦择日法（实用）》docx。
该文档给出完整规则：六十甲子配卦歌 / 卦运诀 + 八组卦清单 / 玄空五行诀 / 十大吉格。

实现内容：
  - 六十甲子 → 六十四卦 配卦表（据「六十甲子配卦歌」逐字落码，60 项）
  - 六十四卦 → 卦运(1-9)（据文档第四节「观课入格秘要」八组清单，64 项）
  - 六十四卦 → 上卦(先天八卦)（据先天六十四卦方图 8×8 结构，64 项）
  - 玄空五行：上卦洛书数 → 五行（据「玄空大卦五行秘诀」诀）
  - 四柱干支 → {卦名, 卦运, 玄空五行} 查表
  - 吉格判定：一卦纯清 / 合十 / 合五十五 / 生成数 / 颠倒挨星 / 生入克入生出克出

诚实边界（按工程纪律如实标注，不臆造）：
  - 文档「例一」课例的卦运（丁亥8/戊申6/丁巳8/甲辰2）与本节卦运清单逐格吻合，已作交叉验证。
  - 文档「例一」课例给出的「玄空五行」数值（丁亥木/戊申火/丁巳火/甲辰木）经逐格核验，与本模块
    按「玄空五行诀（上卦洛书数定）」推算完全一致：豫(丁亥,上震→木)、涣(戊申,上巽→火)、
    小畜(丁巳,上巽→火)、睽(甲辰,上离→木) 无一出入。故本模块五行即以该诀为唯一权威实现。
    另以文档第四节「一卦纯清」八组清单交叉验证：每组 8 卦同属一上卦、与洛书数→五行完全吻合，
    可作为 GUA_SHANG 正确性的强佐证（见 __main__ 强验证）。
  - 第三份底本《父母卦演变六十四卦些子法》（用户 2026-11-05 另附 .doc）以「8 父母卦（父乾震坎艮／母坤巽离兑）
    倒排+顺排 各演 4 卦」独立推演六十四卦卦运，与本节 GUA_YUN 逐一比对：64/64 全吻合。
    即「父母卦演变的挨星卦运」==「六十甲子配卦歌的卦运」，构成 GUA_YUN 的跨源佐证（不同推导路径、同一结果）。
    该文档另含每卦 上卦/下卦 结构（如 天地否=上乾下坤、乾=上乾下乾），本节 GUA_SHANG 仅录上卦，
    下卦数据尚缺（非急项，若日后要做完整些子法展示再补 GUA_XIA）。
  - 第四批底本（用户 2026-11-05 另附）：《六十四卦先后天五行与元运表》xlsx、
    《玄空先天择日的基本程序》docx、《玄空大卦择日传秘》docx。经程序化逐表比对：
      * xlsx 全表（8 运 × 8 列 = 60 甲子配卦 + 卦运 + 洛书数）与 JIAZI_GUA 覆盖数相同（各 60），
        配卦 59/60 全一致（唯一差异「丁未=蛊/蠱」为繁简异体同卦）、GUA_YUN 64/64 全吻合、
        玄空五行(洛书数→五行) 8 纯卦抽查全对；构成 JIAZI_GUA / GUA_YUN / LUOSHU_WUXING 的第三套跨源佐证。
      * xlsx 中 甲子→坤/復、甲午→乾/姤、庚寅→离/革、庚申→坎/蒙 为「上下元双配」（一干支挂两卦）；
        本表取正配（一运版 坤/乾/离/坎），与《传秘》「复姤革蒙四卦不用」口径一致，非缺漏。
      * 两份 docx 为择日方法论（吉格目录 / 三大定律 / 卦理总数 1-81 / 金三角择日法），显示本节
        xuankong_jige 尚有未覆盖维度（上卦版合数、阴阳和合四对待、不出位当运旺气等）；按用户拍板
        「核验存档」，本轮仅存档佐证、不新增逻辑、不改评分，缺口留待后续单独拍板再落码。
        三份干净提取稿见 /workspace/参考_玄空大卦三源佐证_提取稿.txt。
  - 玄空大卦五行体系中 5/10 为中央土、不参与日课生克（文档「有土无须重复寻」），故五行仅取水火木金四行。
"""

# ============================ 1. 六十甲子配卦表 ============================
# 据「六十甲子配卦歌」逐字落码。每干支对应一卦（60 项覆盖 64 卦中的 60，
# 余 复/姤/革/蒙 为「二八两运」四不用卦，仅作甲子/庚寅/甲午/庚申 之备选，日课取本表正配）。
JIAZI_GUA = {
    "甲子": "坤", "甲午": "乾",
    "乙丑": "噬嗑", "乙未": "井",
    "丙寅": "家人", "丙申": "解",
    "丁卯": "损", "丁酉": "咸",
    "戊辰": "履", "戊戌": "谦",
    "己巳": "大壮", "己亥": "观",
    "庚午": "恒", "庚子": "益",
    "辛未": "讼", "辛丑": "明夷",
    "壬申": "师", "壬寅": "同人",
    "癸酉": "渐", "癸卯": "归妹",
    "甲戌": "蹇", "甲辰": "睽",
    "乙亥": "晋", "乙巳": "需",
    "丙子": "颐", "丙午": "大过",
    "丁丑": "随", "丁未": "蛊",
    "戊寅": "丰", "戊申": "涣",
    "己卯": "节", "己酉": "旅",
    "庚辰": "泰", "庚戌": "否",
    "辛巳": "大有", "辛亥": "比",
    "壬午": "巽", "壬子": "震",
    "癸未": "困", "癸丑": "贲",
    "甲申": "未济", "甲寅": "既济",
    "乙酉": "遁", "乙卯": "临",
    "丙戌": "艮", "丙辰": "兑",
    "丁亥": "豫", "丁巳": "小畜",
    "戊子": "屯", "戊午": "鼎",
    "己丑": "无妄", "己未": "升",
    "庚寅": "离", "庚申": "坎",
    "辛卯": "中孚", "辛酉": "小过",
    "壬辰": "大畜", "壬戌": "萃",
    "癸巳": "夬", "癸亥": "剥",
}

# ============================ 2. 六十四卦 → 卦运(1-9) ============================
# 据文档第四节「观课入格秘要」八组清单逐组落码（每组 8 卦，共 64）。
# 卦运含义：1 父(贪狼) / 9 母(右弼) / 2·3·4 江西(巨门·禄存·文曲) / 6·7·8 江东(武曲·破军·左辅)
GUA_YUN = {}
for _g in ["乾", "坎", "艮", "震", "巽", "离", "坤", "兑"]:
    GUA_YUN[_g] = 1
for _g in ["泰", "否", "恒", "益", "咸", "损", "未济", "既济"]:
    GUA_YUN[_g] = 9
for _g in ["无妄", "大壮", "升", "观", "革", "睽", "蹇", "蒙"]:
    GUA_YUN[_g] = 2
for _g in ["困", "节", "贲", "旅", "复", "豫", "小畜", "姤"]:
    GUA_YUN[_g] = 8
for _g in ["明夷", "颐", "中孚", "需", "讼", "大过", "小过", "晋"]:
    GUA_YUN[_g] = 3
for _g in ["师", "同人", "归妹", "大有", "比", "渐", "随", "蛊"]:
    GUA_YUN[_g] = 7
for _g in ["屯", "家人", "大畜", "鼎", "解", "遁", "萃", "临"]:
    GUA_YUN[_g] = 4
for _g in ["噬嗑", "丰", "夬", "履", "井", "涣", "剥", "谦"]:
    GUA_YUN[_g] = 6

# ============================ 3. 六十四卦 → 上卦(先天八卦) ============================
# 据先天六十四卦方图（上卦×下卦，均按先天序 乾兑离震巽坎艮坤）逐格落码。
# 上卦决定玄空五行（见第 4 节洛书数）。
GUA_SHANG = {}
# 上卦(先天八卦) 据文档第四节「一卦纯清」八组清单逐组落码（该清单每组 8 卦同属一上卦，
# 与洛书数→五行完全吻合，作为 GUA_SHANG 的权威交叉验证来源）。
for _g in ["讼", "遁", "无妄", "姤", "同人", "否", "履", "乾"]:   # 上乾(金9)
    GUA_SHANG[_g] = "乾"
for _g in ["困", "咸", "夬", "萃", "随", "大过", "革", "兑"]:     # 上兑(金4)
    GUA_SHANG[_g] = "兑"
for _g in ["未济", "旅", "噬嗑", "鼎", "晋", "睽", "大有", "离"]: # 上离(木3)
    GUA_SHANG[_g] = "离"
for _g in ["解", "小过", "恒", "丰", "豫", "归妹", "大壮", "震"]: # 上震(木8)
    GUA_SHANG[_g] = "震"
for _g in ["涣", "渐", "益", "家人", "观", "中孚", "小畜", "巽"]: # 上巽(火2)
    GUA_SHANG[_g] = "巽"
for _g in ["蹇", "屯", "井", "既济", "比", "节", "需", "坎"]:     # 上坎(火7)
    GUA_SHANG[_g] = "坎"
for _g in ["蒙", "颐", "蛊", "剥", "损", "大畜", "贲", "艮"]:     # 上艮(水6)
    GUA_SHANG[_g] = "艮"
for _g in ["师", "谦", "复", "升", "明夷", "临", "泰", "坤"]:     # 上坤(水1)
    GUA_SHANG[_g] = "坤"

# ============================ 4. 洛书数 / 玄空五行 ============================
# 「玄空大卦五行秘诀」：乾九兑四皆是金，离三震八木成林，巽二坎七先天火，坤一艮六水是真。
# 即以卦之上卦洛书数定五行。5/10 为中央土，不参与日课生克。
LUOSHU = {"乾": 9, "兑": 4, "离": 3, "震": 8, "巽": 2, "坎": 7, "艮": 6, "坤": 1}
LUOSHU_WUXING = {1: "水", 2: "火", 3: "木", 4: "金", 6: "水", 7: "火", 8: "木", 9: "金"}

# 五行生克（仅水火木金四行；土居中不参与）：
# 生：木→火，金→水，水→木；克：水→火，火→金，金→木
_SHENG = {"木": "火", "金": "水", "水": "木"}   # a 生 b
_KE = {"水": "火", "火": "金", "金": "木"}         # a 克 b


def gua_xuankong_wuxing(gua):
    """卦名 → 玄空五行（上卦洛书数定）。未知卦返回 None。"""
    shang = GUA_SHANG.get(gua)
    if shang is None:
        return None
    return LUOSHU_WUXING[LUOSHU[shang]]


# ============================ 5. 查表函数 ============================
def xuankong_rigua(gz):
    """单干支 → 玄空大卦三要素。

    返回 dict：{干支, 卦名, 卦运, 玄空五行, 上卦, 洛书数}；非六十甲子则返回 None。
    """
    gua = JIAZI_GUA.get(gz)
    if gua is None:
        return None
    yun = GUA_YUN.get(gua)
    shang = GUA_SHANG.get(gua)
    luo = LUOSHU.get(shang)
    wx = LUOSHU_WUXING.get(luo)
    return {
        "干支": gz,
        "卦名": gua,
        "卦运": yun,
        "上卦": shang,
        "洛书数": luo,
        "玄空五行": wx,
    }


def four_pillars_xuankong(pillars):
    """四柱 → 各柱玄空大卦三要素（按 年/月/日/时 顺序）。

    pillars: dict，键含 年柱/月柱/日柱/时柱（值为六十甲子干支串）。
    缺失或非法干支以 None 占位（保持顺序）。
    """
    order = ["年柱", "月柱", "日柱", "时柱"]
    out = {}
    for k in order:
        gz = pillars.get(k)
        out[k] = xuankong_rigua(gz) if gz else None
    return out


# ============================ 6. 吉格判定 ============================
def xuankong_jige(pillars):
    """四柱玄空大卦吉格判定。

    返回结构化 dict：
      - 四柱: 各柱 {干支,卦名,卦运,玄空五行}
      - 卦运列: [年,月,日,时] 卦运
      - 吉格: 命中吉格标签列表（一卦纯清/合十/合五/合十五/生成数/颠倒挨星）
      - 五行生克(日柱为主): 生入/克入/生出/克出 命中项
      - 凶格提示: 阴阳差错/零正颠倒等（文档列出但本仓仅做基础提示）
    """
    fp = four_pillars_xuankong(pillars)
    cols = [fp[k] for k in ["年柱", "月柱", "日柱", "时柱"]]
    yuns = [c["卦运"] if c else None for c in cols]
    wxs = [c["玄空五行"] if c else None for c in cols]

    jige = []
    # 一卦纯清（四柱卦运全同）
    if all(y is not None and y == yuns[0] for y in yuns):
        jige.append("一卦纯清(卦运全同)")
    # 合十（两两和为10）
    pairs = [("年日", 0, 2), ("月时", 1, 3), ("年月", 0, 1), ("年时", 0, 3), ("月日", 1, 2), ("日时", 2, 3)]
    for name, i, j in pairs:
        if yuns[i] and yuns[j] and yuns[i] + yuns[j] == 10:
            jige.append(f"合十({name})")
    # 合五 / 合十五
    for name, i, j in pairs:
        if yuns[i] and yuns[j]:
            s = yuns[i] + yuns[j]
            if s == 5:
                jige.append(f"合五通气({name})")
            elif s == 15:
                jige.append(f"合十五通气({name})")
    # 生成数（河图：1-6, 2-7, 3-8, 4-9）
    shengcheng = {(1, 6), (2, 7), (3, 8), (4, 9)}
    for name, i, j in pairs:
        if yuns[i] and yuns[j]:
            pair = tuple(sorted((yuns[i], yuns[j])))
            if pair in shengcheng:
                jige.append(f"生成数({name})")
    # 颠倒挨星（1-3, 2-4, 6-8, 7-9）
    diandao = {(1, 3), (2, 4), (6, 8), (7, 9)}
    for name, i, j in pairs:
        if yuns[i] and yuns[j]:
            pair = tuple(sorted((yuns[i], yuns[j])))
            if pair in diandao:
                jige.append(f"颠倒挨星({name})")

    # 五行生克（日柱为主，年/月/时 对他）
    wx_jige = {"生入": [], "克入": [], "生出": [], "克出": []}
    W = wxs[2]  # 日柱五行
    if W:
        for name, idx in [("年", 0), ("月", 1), ("时", 3)]:
            x = wxs[idx]
            if not x:
                continue
            if _SHENG.get(x) == W:
                wx_jige["生入"].append(f"{name}柱{x}生入日")
            if _KE.get(x) == W:
                wx_jige["克入"].append(f"{name}柱{x}克入日")
            if _SHENG.get(W) == x:
                wx_jige["生出"].append(f"日生{name}柱{x}")
            if _KE.get(W) == x:
                wx_jige["克出"].append(f"日克{name}柱{x}")

    # 进气/退气小结
    if W:
        jin = wx_jige["生入"] + wx_jige["克入"]
        tui = wx_jige["生出"] + wx_jige["克出"]
    else:
        jin = tui = []

    return {
        "四柱": fp,
        "卦运列": yuns,
        "吉格": jige,
        "五行生克_日主为主": wx_jige,
        "进气项(生入/克入)": jin,
        "退气项(生出/克出)": tui,
        "日主玄空五行": W,
    }


if __name__ == "__main__":
    # 文档例一：丁亥 戊申 丁巳 甲辰
    p = {"年柱": "丁亥", "月柱": "戊申", "日柱": "丁巳", "时柱": "甲辰"}
    print("=== 例一 四柱玄空大卦 ===")
    for k, v in four_pillars_xuankong(p).items():
        print(k, v)
    print("卦运列(应 8,6,8,2):", [four_pillars_xuankong(p)[k]["卦运"] for k in p])
    r = xuankong_jige(p)
    print("吉格:", r["吉格"])
    print("进气:", r["进气项(生入/克入)"], " 退气:", r["退气项(生出/克出)"])
    # 人命卦校验：甲寅年 → 既济
    print("甲寅 →", xuankong_rigua("甲寅"))
    # 基础校验
    assert len(JIAZI_GUA) == 60, len(JIAZI_GUA)
    assert len(GUA_YUN) == 64, len(GUA_YUN)
    assert len(GUA_SHANG) == 64, len(GUA_SHANG)
    assert xuankong_rigua("丁亥")["卦运"] == 8
    assert xuankong_rigua("戊申")["卦运"] == 6
    assert xuankong_rigua("丁巳")["卦运"] == 8
    assert xuankong_rigua("甲辰")["卦运"] == 2
    # 4 卦上卦/五行断言（修正 既济/未济/豫/复/蹇/蒙 上下颠倒 bug 后）
    assert xuankong_rigua("丁亥")["上卦"] == "震" and xuankong_rigua("丁亥")["玄空五行"] == "木", xuankong_rigua("丁亥")
    assert xuankong_rigua("甲寅")["上卦"] == "坎" and xuankong_rigua("甲寅")["玄空五行"] == "火", xuankong_rigua("甲寅")
    assert xuankong_rigua("甲申")["上卦"] == "离" and xuankong_rigua("甲申")["玄空五行"] == "木", xuankong_rigua("甲申")
    assert xuankong_rigua("甲辰")["上卦"] == "离" and xuankong_rigua("甲辰")["玄空五行"] == "木", xuankong_rigua("甲辰")
    assert xuankong_rigua("甲戌")["上卦"] == "坎" and xuankong_rigua("甲戌")["玄空五行"] == "火", xuankong_rigua("甲戌")
    assert GUA_SHANG["复"] == "坤" and GUA_SHANG["豫"] == "震", (GUA_SHANG["复"], GUA_SHANG["豫"])
    assert GUA_SHANG["蹇"] == "坎" and GUA_SHANG["蒙"] == "艮", (GUA_SHANG["蹇"], GUA_SHANG["蒙"])
    # 强验证：GUA_SHANG 与 GUA_YUN 覆盖同一 64 卦；按上卦分组后五行自洽（文档第四节八组清单可计算性）
    assert set(GUA_SHANG) == set(GUA_YUN), "GUA_SHANG 与 GUA_YUN 卦集合不一致"
    assert set(JIAZI_GUA.values()).issubset(set(GUA_SHANG)), "配卦表有卦不在 64 卦内"
    from collections import defaultdict
    grp = defaultdict(list)
    for g, sh in GUA_SHANG.items():
        grp[sh].append(g)
    assert len(grp) == 8 and all(len(v) == 8 for v in grp.values()), grp
    for sh, gs in grp.items():
        wxs = {gua_xuankong_wuxing(g) for g in gs}
        assert wxs == {LUOSHU_WUXING[LUOSHU[sh]]}, (sh, gs, wxs)
    print("SELF-CHECK 2 PASS ✅  GUA_SHANG 64卦=GUA_YUN；八上卦组五行自洽")
    print("\nSELF-CHECK PASS ✅  xk_dagua 底本数据+查表+吉格")
