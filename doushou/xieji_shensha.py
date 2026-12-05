# -*- coding: utf-8 -*-
"""《钦定协纪辨方书》神煞实算库（卷一至卷八「义例」原文口径）。

纪律：
  1. 每一神煞的定法**逐字依《协纪》历例原文**，注释标注卷次条款；凡原文有讹误者，
     依《协纪》本卷自校（如「守日牢日」互换），不沿用通书旧误。
  2. 只实算「按年月日干支可定」的神煞；需人命的（如本命/行年）不在本库。
  3. 凡本库未覆盖者，调用方必须显式判定为「未判」，不得假装已算。

数据源：docs/sources/b6_xiejibianfang/协纪辨方书_腾讯文档_四库全书本文言文原典_20261027.txt
"""
from typing import Dict, List, Optional, Set

# ============================ 基础常量 ============================
GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"

# 月建（节令月）月支：寅月=正月 ... 丑月=十二月
YUEXI = ["寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥", "子", "丑"]

# 四季分组（按节令月支）
SEASON_OF = {
    "寅": "春", "卯": "春", "辰": "春",
    "巳": "夏", "午": "夏", "未": "夏",
    "申": "秋", "酉": "秋", "戌": "秋",
    "亥": "冬", "子": "冬", "丑": "冬",
}

# 三合局（按日支）
SANHE = {"申": "水", "子": "水", "辰": "水",
         "亥": "木", "卯": "木", "未": "木",
         "寅": "火", "午": "火", "戌": "火",
         "巳": "金", "酉": "金", "丑": "金"}


# ============================ 建除十二神 ============================
# 《协纪》卷五「建除十二神」：
#   「历家以建除满平定执破危成收开闭凡十二日周而复始…其法从月建上起建，与斗杓所指相应，
#     如正月建寅则寅日起建顺行十二辰是也。」
JIANCHU_12 = ["建", "除", "满", "平", "定", "执", "破", "危", "成", "收", "开", "闭"]

# 《协纪》卷五「建除同位异名」：
JIANCHU_ALIAS = {
    "建": ["兵福", "小时", "土府"],
    "除": ["吉期", "兵宝"],
    "满": ["福德", "天巫", "天狗"],
    "平": [],          # 阳月天罡/阴月河魁、死神（按月阴阳，见下）
    "定": ["时阴", "官符", "死气"],
    "执": ["枝德", "小耗"],
    "破": ["大耗"],
    "危": [],
    "成": ["天医", "天喜"],
    "收": [],          # 阳月河魁/阴月天罡
    "开": ["时阳", "生气"],
    "闭": ["血支"],
}

# 《考原》：「除危定执成开为吉，建破平收满闭为凶」
# 历书所谓「建满平收黑，除危定执黄，成开皆可用，闭破不相当」
JIANCHU_JIXIONG = {
    "建": "凶", "除": "吉", "满": "凶", "平": "凶", "定": "吉", "执": "吉",
    "破": "大凶", "危": "吉", "成": "吉", "收": "凶", "开": "吉", "闭": "凶",
}


def jianchu(month_zhi: str, day_zhi: str) -> str:
    """建除十二神：月建上起建，顺行十二辰（《协纪》卷五。""" 
    if month_zhi not in ZHI or day_zhi not in ZHI:
        return ""
    i = (ZHI.index(day_zhi) - ZHI.index(month_zhi)) % 12
    return JIANCHU_12[i]


# ============================ 月令系神煞 ============================
# 《协纪》卷四·天赦：「历例曰：春戊寅、夏甲午、秋戊申、冬甲子」
TIANSHE = {"春": ("戊", "寅"), "夏": ("甲", "午"), "秋": ("戊", "申"), "冬": ("甲", "子")}

# 《协纪》卷四·天愿：「历例曰：天愿者，正月甲午、二月甲戌、三月乙酉、四月丙子、
#   五月丁丑、六月戊午、七月甲寅、八月丙辰、九月辛卯、十月戊辰、十一月甲子、十二月癸未」
TIANYUAN = {
    "寅": "甲午", "卯": "甲戌", "辰": "乙酉", "巳": "丙子", "午": "丁丑", "未": "戊午",
    "申": "甲寅", "酉": "丙辰", "戌": "辛卯", "亥": "戊辰", "子": "甲子", "丑": "癸未",
}

# 《协纪》卷四·母仓：「历例曰：春亥子、夏寅卯、秋辰戌丑未、冬申酉，土王後巳午」
MU_CANG = {
    "春": set("亥子"), "夏": set("寅卯"), "秋": set("辰戌丑未"), "冬": set("申酉"),
}

# 《协纪》卷四·月恩：「历例曰：月恩者，正月丙、二月丁、三月庚、四月己、五月戊、
#   六月辛、七月壬、八月癸、九月庚、十月乙、十一月甲、十二月辛」
#   （《协纪》已改通书「五月十二月月恩之误」，用此本）
YUE_EN = {
    "寅": "丙", "卯": "丁", "辰": "庚", "巳": "己", "午": "戊", "未": "辛",
    "申": "壬", "酉": "癸", "戌": "庚", "亥": "乙", "子": "甲", "丑": "辛",
}

# 《协纪》卷四·四相：「历例曰：春丙丁、夏戊己、秋壬癸、冬甲乙」
#   「惟庚辛者金也，能杀万物，故不用」
SI_XIANG = {"春": set("丙丁"), "夏": set("戊己"), "秋": set("壬癸"), "冬": set("甲乙")}

# 《协纪》卷四·时德：「历例曰：春午、夏辰、秋子、冬寅」
#   「四时天德者，四序中德神也…亦名时德」
SHI_DE = {"春": "午", "夏": "辰", "秋": "子", "冬": "寅"}

# 《协纪》卷四·王官守相民日：「历例曰：王日者春寅夏巳秋申冬亥【今易为官日】，
#   官日者春卯夏午秋酉冬子【今易为王日】，相日者春巳夏申秋亥冬寅，
#   民日者春午夏酉秋子冬卯，守日者春酉夏子秋卯冬午」
#   按：「邵泰衢作历神原始谓守与牢二字相近而讹，易之则吉凶各以类聚…今从之」
#   故本库用春辰夏未秋戌冬丑为守日（《协纪》订正本）
#   《协纪》「又按」引历例互换王日官日，本库从「今易」后的名称：
WANG_GUAN = {   # 王日（今）＝春卯夏午秋酉冬子；官日（今）＝春寅夏巳秋申冬亥
    "王": {"春": "卯", "夏": "午", "秋": "酉", "冬": "子"},
    "官": {"春": "寅", "夏": "巳", "秋": "申", "冬": "亥"},
    "相": {"春": "巳", "夏": "申", "秋": "亥", "冬": "寅"},
    "民": {"春": "午", "夏": "酉", "秋": "子", "冬": "卯"},
    "守": {"春": "辰", "夏": "未", "秋": "戌", "冬": "丑"},
}

# 《协纪》卷四·天恩：「历例曰：常以甲子至戊辰、己卯至癸未、己酉至癸丑，凡一十五日」
def ti_en(gz: str) -> bool:
    """天恩：甲子—戊辰（5日）、己卯—癸未（5日）、己酉—癸丑（5日）。"""
    for start, end in (("甲子", "戊辰"), ("己卯", "癸未"), ("己酉", "癸丑")):
        i, j = _gz_index(start), _gz_index(end)
        k = _gz_index(gz)
        if i <= k <= j:
            return True
    return False


# ============================ 干支系神煞 ============================
# 《协纪》卷五·五合：「历例曰：五合者，寅卯日也」
# 《协纪》卷五·五离【除神】：「历例曰：五离者，申酉日是也」
#   按：「通书以申酉日为除神，与五合对冲之日也，宜沐浴祓除灾眚」
WUHE = set("寅卯")
WULI = set("申酉")

# 《协纪》卷五·重日：「历例曰：重日者，己亥二日也」
ZHONG_RI = {"己亥"}

# 《协纪》卷五·解神：「历例曰：正二月申、三四月戌、五六月子、七八月寅、
#   九十月辰、十一月十二月午」
JIE_SHEN = {
    "寅": "申", "卯": "申", "辰": "戌", "巳": "戌", "午": "子", "未": "子",
    "申": "寅", "酉": "寅", "戌": "辰", "亥": "辰", "子": "午", "丑": "午",
}

# 《协纪》卷五·复日：「历例曰：正七月甲庚、二八月乙辛、四十月丙壬、
#   五十一月丁癸、三九六十二月戊己日」
FU_RI = {
    "寅": set("甲庚"), "申": set("甲庚"),
    "卯": set("乙辛"), "酉": set("乙辛"),
    "巳": set("丙壬"), "亥": set("丙壬"),
    "午": set("丁癸"), "子": set("丁癸"),
    "辰": set("戊己"), "戌": set("戊己"), "未": set("戊己"), "丑": set("戊己"),
}

# 《协纪》卷五·鸣吠日（安葬用）：庚午壬申癸酉壬午甲申乙酉庚寅丙申丁酉壬寅丙午己酉庚申辛酉
MINGFEI = {"庚午", "壬申", "癸酉", "壬午", "甲申", "乙酉", "庚寅",
           "丙申", "丁酉", "壬寅", "丙午", "己酉", "庚申", "辛酉"}
# 《协纪》卷五·鸣吠对日（破土斩草用）：丙寅丁卯丙子辛卯甲午庚子癸卯壬子甲寅乙卯
MINGFEI_DUI = {"丙寅", "丁卯", "丙子", "辛卯", "甲午",
               "庚子", "癸卯", "壬子", "甲寅", "乙卯"}

# 《协纪》卷五·天医：「历例曰：天医者，正月起戌顺行十二辰」
def tian_yi_month(month_zhi: str) -> str:
    """天医：寅月起戌，顺行。"""
    start = ZHI.index("戌")
    return ZHI[(start + YUEXI.index(month_zhi)) % 12]


# ============================ 凶煞 ============================
# 《协纪》卷四·四击：「历例曰：四击者，春戌夏丑秋辰冬未」
SI_JI = {"春": "戌", "夏": "丑", "秋": "辰", "冬": "未"}

# 《协纪》卷四·四耗：「历例曰：春壬子夏乙卯秋戊午冬辛酉」
SI_HAO = {"春": "壬子", "夏": "乙卯", "秋": "戊午", "冬": "辛酉"}

# 《协纪》卷四·四废：「历例曰：春庚申辛酉、夏壬子癸亥、秋甲寅乙卯、冬丙午丁巳」
SI_FEI = {"春": {"庚申", "辛酉"}, "夏": {"壬子", "癸亥"},
          "秋": {"甲寅", "乙卯"}, "冬": {"丙午", "丁巳"}}

# 《协纪》卷五·四忌·四穷：「四忌春甲子夏丙子秋庚子冬壬子」
#   「四穷…历例曰：春乙亥夏丁亥秋辛亥冬癸亥」
SI_JI_RI = {"春": "甲子", "夏": "丙子", "秋": "庚子", "冬": "壬子"}
SI_QIONG = {"春": "乙亥", "夏": "丁亥", "秋": "辛亥", "冬": "癸亥"}

# 《协纪》卷四·五墓：「历例曰：正二月乙未、四五月丙戌、七八月辛丑、
#   十月十一月壬辰、四季月戊辰」
WU_MU = {
    "寅": "乙未", "卯": "乙未", "辰": "戊辰", "巳": "丙戌", "午": "丙戌", "未": "戊辰",
    "申": "辛丑", "酉": "辛丑", "戌": "戊辰", "亥": "壬辰", "子": "壬辰", "丑": "戊辰",
}

# 《协纪》卷四·九空：「历例曰：九空者，正月在辰，逆行四季」
#   （四孟月：正巳申亥月各辰；四仲月各卯；四季月各寅 —— 见原文「五月在卯逆行四仲、
#    九月在寅逆行四孟」同属九坎九焦之例，九空另为「正月在辰逆行四季」）
def jiu_kong(month_zhi: str) -> str:
    """九空：正月(寅)在辰，逆行四季（辰戌丑未倒序）。"""
    seq = ["辰", "丑", "戌", "未"]   # 逆行四季
    return seq[YUEXI.index(month_zhi) % 4]


# 《协纪》卷五·五虚：「历例曰：春巳酉丑、夏申子辰、秋亥卯未、冬寅午戌」
WU_XU = {"春": set("巳酉丑"), "夏": set("申子辰"),
         "秋": set("亥卯未"), "冬": set("寅午戌")}

# 《协纪》卷五·八专：「八专日忌出军嫁娶：丁未、己未、庚申、甲寅、癸丑」
BA_ZHUAN = {"丁未", "己未", "庚申", "甲寅", "癸丑"}

# 《协纪》卷五·触水龙：「触水龙者丙子、癸丑、癸未也」
CHU_SHUI_LONG = {"丙子", "癸丑", "癸未"}

# ============================ 凶煞（第二批 2026-11-01 补齐） ============================
# 以下 22 项逐条依《协纪》卷四至卷六历例原文，源句见各注释（原典全文可检索验证）。

# 《协纪》卷四·月刑（义同岁刑，考原引翼氏风角）：
#   「巳酉丑刑申酉戌」「寅午戌刑巳午未」「申子辰刑寅卯辰」「亥卯未刑亥子丑」
#   → 月建所刑之支（辰午酉亥自刑计入）：寅刑巳、卯刑子、辰刑辰、巳刑申、午刑午、
#     未刑丑、申刑寅、酉刑酉、戌刑未、亥刑亥、子刑卯、丑刑戌
YUE_XING = {"寅": "巳", "卯": "子", "辰": "辰", "巳": "申", "午": "午", "未": "丑",
            "申": "寅", "酉": "酉", "戌": "未", "亥": "亥", "子": "卯", "丑": "戌"}

# 《协纪》卷四·月害：「历例曰正月起巳逆行十二辰」
# 《协纪》卷四·月厌：「历例曰月厌者正月在戌逆行十二辰」
# 《协纪》卷四·厌对/六仪：「历例曰厌对者正月起辰逆行十二辰」；
#   原典按语「厌对之即为六仪也明甚」；天宝历「厌对…又为招摇忌乘船渡水」→ 招摇同位
# 《协纪》卷五·天贼：「李鼎祚曰天贼者正月在丑逆行十二辰」
_NI12_START = {"月害": "巳", "月厌": "戌", "厌对": "辰", "天贼": "丑"}


def _ni12(start_zhi: str, month_zhi: str) -> str:
    """逆行十二辰：正月起 start_zhi，逐月逆退一位。"""
    return ZHI[(ZHI.index(start_zhi) - YUEXI.index(month_zhi)) % 12]


# 《协纪》卷四·劫煞/灾煞/月煞（三合五行绝/胎/养之位，考原）：
#   「劫煞起於絶，灾煞起於尅（劫煞前一辰）」；月煞「正月起丑逆行四季」
#   验证：卷十一正月条「劫煞在亥灾煞在子月煞在丑」与本表寅月行全合
SANHE_JUE = {"火": "亥", "木": "申", "水": "巳", "金": "寅"}   # 劫煞＝三合绝位
SANHE_TAI = {"火": "子", "木": "酉", "水": "午", "金": "卯"}   # 灾煞＝劫煞前一辰（胎位）
YUE_SHA_SEQ = ["丑", "戌", "未", "辰"]                          # 月煞＝正月起丑逆行四季

# 《协纪》卷四·大时：「李鼎祚曰大时者正月起卯逆行四仲」；「大时者咸池也」→ 咸池同位
DA_SHI_SEQ = ["卯", "子", "酉", "午"]
# 《协纪》卷四·天吏：「历例曰天吏者正月起酉逆行四仲」
TIAN_LI_SEQ = ["酉", "午", "卯", "子"]
# 《协纪》卷四·游祸：「李鼎祚曰游祸者正月起巳逆行四孟」
YOU_HUO_SEQ = ["巳", "寅", "亥", "申"]
# 《协纪》卷四·天火：「历例曰天火者正月在子顺行四仲」
TIAN_HUO_SEQ = ["子", "卯", "午", "酉"]

# 《协纪》卷四·往亡：「往亡者正月在寅二月在巳三月在申四月在亥五月在卯六月在午
#   七月在酉八月在子九月在辰十月在未十一月在戌十二月在丑」
WANG_WANG = {"寅": "寅", "卯": "巳", "辰": "申", "巳": "亥", "午": "卯", "未": "午",
             "申": "酉", "酉": "子", "戌": "辰", "亥": "未", "子": "戌", "丑": "丑"}

# 《协纪》卷四·归忌：「历例曰孟月丑仲月寅季月子」
GUI_JI = {"孟": "丑", "仲": "寅", "季": "子"}

# 《协纪》卷四·九坎/九焦：「历例曰正月在辰逆行四季五月在卯逆行四仲九月在寅逆行四孟」
def jiu_kan_jiao(month_zhi: str) -> str:
    idx = YUEXI.index(month_zhi)
    if idx < 4:
        return ["辰", "丑", "戌", "未"][idx]
    if idx < 8:
        return ["卯", "子", "酉", "午"][idx - 4]
    return ["寅", "亥", "申", "巳"][idx - 8]

# 《协纪》卷五·八风（用《协纪》辨讹订正本）：
#   原典义例考辨：「春冲酉用丁丑丁巳日夏冲子用甲申甲辰日秋冲卯用丁亥丁未日
#   冬冲午用甲寅甲戌日。今通书丁巳譌己酉丁亥譌辛未应改正」→ 从订正本
BA_FENG = {"春": {"丁丑", "丁巳"}, "夏": {"甲申", "甲辰"},
           "秋": {"丁亥", "丁未"}, "冬": {"甲寅", "甲戌"}}

# 《协纪》卷五·血忌：「历例曰正月在午戌二月在未亥……十一月在辰申十二月在巳丑」
#   考原：「三合者各与其月建会成三合局也」→ 定法＝月建三合局除月建外之两会辰；
#   正月至十一月逐月全合本义，十二月原典作「巳丑」，金局会辰当为「巳酉」
#   （丑/酉形近之讹），依本库「依《协纪》自校」纪律订正。
_SANHE_MEMBERS = {"火": ("寅", "午", "戌"), "木": ("亥", "卯", "未"),
                  "水": ("申", "子", "辰"), "金": ("巳", "酉", "丑")}


def xue_ji(month_zhi: str) -> Set[str]:
    """血忌：月建三合局除月建支外之两会辰。"""
    return {z for z in _SANHE_MEMBERS[SANHE[month_zhi]] if z != month_zhi}


# 《协纪》卷四·死神：「李鼎祚曰常居月建前三辰」
# 《协纪》卷四·死气：「李鼎祚曰死气者常居月建前四辰」（与建除定日同位）
def si_shen(month_zhi: str) -> str:
    return ZHI[(ZHI.index(month_zhi) + 3) % 12]


def si_qi(month_zhi: str) -> str:
    return ZHI[(ZHI.index(month_zhi) + 4) % 12]


# 《协纪》卷五·月破（日支冲月建）/ 月建（日支同月建）
def yue_po(month_zhi: str, day_zhi: str) -> bool:
    return (ZHI.index(day_zhi) - ZHI.index(month_zhi)) % 12 == 6


def yue_jian(month_zhi: str, day_zhi: str) -> bool:
    return month_zhi == day_zhi


# ============================ 工具 ============================
def _gz_index(gz: str) -> int:
    """干支 → 六十甲子序（0=甲子）。"""
    g, z = gz[0], gz[1]
    for i in range(60):
        if GAN[i % 10] == g and ZHI[i % 12] == z:
            return i
    return -1


# ============================ 山向系土煞（土府/土符/地囊/土王用事后） ============================
# 说明：此四项皆为「修造动土类」土煞，《协纪》卷十一事类「忌」中普遍引用（营建宫室/修宫室/
#       兴造动土/筑堤防/修仓库/修置产室/开渠穿井/安碓磑/补垣/修饰垣墙/平治道涂/破屋坏垣/栽种/破土
#       等忌单均含「土府 土符 地囊 土王用事后」）。均为月+日可定（或日期区间），不依赖坐山。
#       此前引擎只产出月建/月破等，未产出这四项，导致卷十一「忌土府/土符/地囊」落空、判决失真，
#       2026-11-01 补齐。
#
# 土府＝建除「建」日（《协纪》卷五·建除同位异名：建【兵福 小时 土府】）；卷十一「义同土府」同此。
# 土符（《协纪》卷X 历例）：正月丑、二月巳、三月酉、四月寅、五月午、六月戌、
#       七月卯、八月未、九月亥、十月辰、十一月申、十二月子。
TU_FU = {"寅": "丑", "卯": "巳", "辰": "酉", "巳": "寅", "午": "午", "未": "戌",
         "申": "卯", "酉": "未", "戌": "亥", "亥": "辰", "子": "申", "丑": "子"}
# 地囊（《协纪》卷X 历例，逐月两日干支）：
#   正月庚子庚午 二月癸未癸丑 三月甲子甲寅 四月己卯己丑 五月戊辰戊午
#   六月癸未癸巳 七月丙寅丙申 八月丁卯丁巳 九月戊辰戊子 十月庚戌庚子
#   十一月辛未辛酉 十二月乙酉乙未
# ⚠️ 考据争议（必须留痕，不臆改）：《协纪》同卷按语明言世传历例「四十八字中误二十三字」，
#   对二/三/四/十一/十二月的讹误已据考原纳甲校正（如二月乙未譌癸未、三月壬午譌甲寅、十一月辛卯譌辛未）；
#   但五/六/七/八/九/十月的考原纳甲重建与历例存在根本分歧（例：五月历例戊辰戊午 vs 考原壬戌甲辰），
#   按语未予校正。本系统暂以《协纪》正文历例值为准并标注待核。
DI_NANG = {
    "寅": ["庚子", "庚午"], "卯": ["癸未", "癸丑"], "辰": ["甲子", "甲寅"],
    "巳": ["己卯", "己丑"], "午": ["戊辰", "戊午"], "未": ["癸未", "癸巳"],
    "申": ["丙寅", "丙申"], "酉": ["丁卯", "丁巳"], "戌": ["戊辰", "戊子"],
    "亥": ["庚戌", "庚子"], "子": ["辛未", "辛酉"], "丑": ["乙酉", "乙未"],
}


def tu_fu(month_zhi: str) -> str:
    """土符：月支 → 土符所值日支（《协纪》卷X 历例）。"""
    return TU_FU.get(month_zhi, "")


def di_nang(month_zhi: str) -> Set[str]:
    """地囊：月支 → 该月地囊两日干支集合（《协纪》卷X 历例）。"""
    return set(DI_NANG.get(month_zhi, []))


def is_tu_fu(month_zhi: str, day_zhi: str) -> bool:
    return tu_fu(month_zhi) == day_zhi


def is_di_nang(month_zhi: str, day_gz: str) -> bool:
    return day_gz in di_nang(month_zhi)


def tu_wang_yong_shi(date_str: str) -> bool:
    """土王用事：四立之前各旺一十八日（《协纪》卷X「神枢经曰…土於四立之前各旺一十八日」）。

    判定 date_str 是否落在当年四个「四立」（立春/立夏/立秋/立冬）之前 18 日内（不含四立当日）。
    需真实日期（sxtwl 取节气），故独立函数，不入 compute_day_shensha 的月+日签名。
    """
    import datetime as _dt
    try:
        y, m, d = (int(x) for x in date_str.split("-"))
        D = _dt.date(y, m, d)
    except Exception:
        return False
    try:
        import sxtwl
    except Exception:
        return False
    # 四立 jqIndex：立春3 立夏9 立秋15 立冬21；跨年：12月可能落在次年立春前
    idxs = (3, 9, 15, 21)
    cand = []
    for yr in (y, y + 1):
        for q in sxtwl.getJieQiByYear(yr):
            if 0 <= q.jqIndex < 24 and q.jqIndex in idxs:
                dd = sxtwl.JD2DD(q.jd)
                cand.append(_dt.date(dd.Y, dd.M, dd.D))
    for L in cand:
        diff = (L - D).days
        if 0 <= diff < 18:
            return True
    return False


def compute_day_shensha(month_zhi: str, day_gz: str) -> Dict[str, object]:
    """按《协纪》义例，算出该日所值的全部神煞（日月系）。

    参数：
      month_zhi: 节令月建月支（寅=正月）
      day_gz   : 日干支（如「己卯」）

    返回：{'建除':str, '吉神':[...], '凶煞':[...], '明细':{...}}
    """
    if month_zhi not in ZHI or len(day_gz) != 2:
        return {"建除": "", "吉神": [], "凶煞": [], "明细": {}}
    rg, rz = day_gz[0], day_gz[1]
    season = SEASON_OF.get(month_zhi, "")

    ji: List[str] = []
    xiong: List[str] = []
    detail: Dict[str, bool] = {}

    # ---- 建除 ----
    jc = jianchu(month_zhi, rz)
    detail["建除"] = jc

    # ---- 月令系 ----
    if TIANSHE.get(season) == (rg, rz):
        ji.append("天赦")
    if TIANYUAN.get(month_zhi) == day_gz:
        ji.append("天愿")
    if rz in MU_CANG.get(season, set()):
        ji.append("母仓")
    if YUE_EN.get(month_zhi) == rg:
        ji.append("月恩")
    if rg in SI_XIANG.get(season, set()):
        ji.append("四相")
    if SHI_DE.get(season) == rz:
        ji.append("时德")
    if ti_en(day_gz):
        ji.append("天恩")
    for name in ("王", "官", "相", "民", "守"):
        if WANG_GUAN[name].get(season) == rz:
            ji.append(name + "日")

    # ---- 干支系 ----
    if rz in WUHE:
        ji.append("五合")
    if tian_yi_month(month_zhi) == rz:
        ji.append("天医")
    if JIE_SHEN.get(month_zhi) == rz:
        ji.append("解神")
    if day_gz in MINGFEI:
        ji.append("鸣吠")

    # ---- 凶煞 ----
    if rz in WULI:
        xiong.append("五离")
    if day_gz in ZHONG_RI:
        xiong.append("重日")
    if rg in FU_RI.get(month_zhi, set()):
        xiong.append("复日")
    if yue_po(month_zhi, rz):
        xiong.append("月破")
    if yue_jian(month_zhi, rz):
        xiong.append("月建")
    if SI_JI.get(season) == rz:
        xiong.append("四击")
    if SI_HAO.get(season) == day_gz:
        xiong.append("四耗")
    if day_gz in SI_FEI.get(season, set()):
        xiong.append("四废")
    if SI_JI_RI.get(season) == day_gz:
        xiong.append("四忌")
    if SI_QIONG.get(season) == day_gz:
        xiong.append("四穷")
    if WU_MU.get(month_zhi) == day_gz:
        xiong.append("五墓")
    if jiu_kong(month_zhi) == rz:
        xiong.append("九空")
    if rz in WU_XU.get(season, set()):
        xiong.append("五虚")
    if day_gz in BA_ZHUAN:
        xiong.append("八专")
    if day_gz in CHU_SHUI_LONG:
        xiong.append("触水龙")

    # ---- 凶煞第二批（2026-11-01 补齐，逐条见上注释）----
    if YUE_XING.get(month_zhi) == rz:
        xiong.append("月刑")
    if _ni12("巳", month_zhi) == rz:
        xiong.append("月害")
    if _ni12("戌", month_zhi) == rz:
        xiong.append("月厌")
    if SANHE_JUE[SANHE[month_zhi]] == rz:
        xiong.append("劫煞")
    if SANHE_TAI[SANHE[month_zhi]] == rz:
        xiong.append("灾煞")
    if YUE_SHA_SEQ[YUEXI.index(month_zhi) % 4] == rz:
        xiong.append("月煞")
    if DA_SHI_SEQ[YUEXI.index(month_zhi) % 4] == rz:
        xiong.append("大时")            # 咸池同位（《协纪》「大时者咸池也」）
    if TIAN_LI_SEQ[YUEXI.index(month_zhi) % 4] == rz:
        xiong.append("天吏")
    if YOU_HUO_SEQ[YUEXI.index(month_zhi) % 4] == rz:
        xiong.append("游祸")
    if TIAN_HUO_SEQ[YUEXI.index(month_zhi) % 4] == rz:
        xiong.append("天火")
    if WANG_WANG.get(month_zhi) == rz:
        xiong.append("往亡")
    if rz == GUI_JI[("孟", "仲", "季")[YUEXI.index(month_zhi) % 3]]:
        xiong.append("归忌")
    if _ni12("丑", month_zhi) == rz:
        xiong.append("天贼")
    if si_shen(month_zhi) == rz:
        xiong.append("死神")
    if si_qi(month_zhi) == rz:
        xiong.append("死气")
    if _ni12("辰", month_zhi) == rz:
        xiong.append("厌对")            # 原典：厌对「又为招摇」→ 招摇同位
        xiong.append("招摇")
    if jiu_kan_jiao(month_zhi) == rz:
        xiong.append("九坎")            # 九坎九焦同历例同位
        xiong.append("九焦")
    if day_gz in BA_FENG.get(season, set()):
        xiong.append("八风")
    if rz in xue_ji(month_zhi):
        xiong.append("血忌")

    # ---- 山向系土煞（2026-11-01 补齐；月+日可定，不依赖坐山）----
    # 土府＝建日（卷五建除同位异名）；此前未产出，致卷十一「忌土府」落空，特此补出
    if jc == "建":
        xiong.append("土府")
    if is_tu_fu(month_zhi, rz):
        xiong.append("土符")
    if is_di_nang(month_zhi, day_gz):
        xiong.append("地囊")

    # 六仪（吉神）＝厌对同位（原典按语「厌对之即为六仪也明甚」）
    if _ni12("辰", month_zhi) == rz:
        ji.append("六仪")
    # 建除所合凶辰：闭日=血支、破日=大耗、执日=小耗等
    for alias in JIANCHU_ALIAS.get(jc, []):
        if alias in ("血支", "大耗", "小耗"):
            xiong.append(alias)

    return {"建除": jc, "吉神": ji, "凶煞": xiong, "明细": detail}


# ============================ 事类宜忌判定 ============================
def judge_affair(month_zhi: str, day_gz: str, affair: Dict[str, List[str]]) -> Dict:
    """按《协纪》卷十一「用事」所载该事之宜忌，判此日可否。

    affair: {'宜': [神煞名...], '忌': [神煞名...]}（已由卷十一解析）
    """
    got = compute_day_shensha(month_zhi, day_gz)
    ji_set = set(got["吉神"]) | ({got["建除"] + "日"} if got["建除"] else set())
    xiong_set = set(got["凶煞"]) | ({got["建除"]} if got["建除"] in ("破",) else set())

    # 宜中命中
    hit_ji = [x for x in affair.get("宜", []) if _hit(x, ji_set, got)]
    hit_xiong = [x for x in affair.get("忌", []) if _hit(x, xiong_set, got)]

    if hit_xiong:
        verdict = "不可用"
    elif hit_ji:
        verdict = "可用"
    else:
        verdict = "慎用（无宜神）"
    return {"判定": verdict, "命中宜": hit_ji, "命中忌": hit_xiong, "神煞": got}


def _hit(word: str, pool: Set[str], got: Dict) -> bool:
    """匹配：'开日' 对建除开；'天德' 对天德/天德合；'三合' 对三合（另算）。"""
    if not word:
        return False
    if word in pool:
        return True
    # 「X日」形式 → 建除 X 或 X日
    if word.endswith("日") and len(word) == 2:
        return got.get("建除") == word[0]
    # 「天德」涵盖「天德合」
    for p in pool:
        if p.startswith(word):
            return True
    return False


# ============================ 事类宜忌引擎 ============================
_AFFAIRS: Optional[Dict] = None


def _load_affairs() -> Dict:
    """载入《协纪》卷十一事类宜忌表（api/data/xieji_affairs.json）。"""
    global _AFFAIRS
    if _AFFAIRS is None:
        import json, os
        p = os.path.join(os.path.dirname(__file__), "data", "xieji_affairs.json")
        with open(p, encoding="utf-8") as f:
            _AFFAIRS = json.load(f)["事类"]
    return _AFFAIRS


def affairs_list() -> List[str]:
    return list(_load_affairs().keys())


def judge_affair_detail(month_zhi: str, day_gz: str, affair_name: str) -> Dict:
    """按《协纪》卷十一该事之宜忌，判此日。返回可读明细。"""
    affairs = _load_affairs()
    rule = affairs.get(affair_name)
    if not rule:
        # 别名兜底：找不到就明说，不猜
        return {"事类": affair_name, "判定": "未判（《协纪》卷十一无此事类）",
                "命中宜": [], "命中忌": [], "宜神": [], "忌神": [], "神煞": {}}

    got = compute_day_shensha(month_zhi, day_gz)
    jc = got["建除"]
    day_pool: Set[str] = set(got["吉神"])
    xiong_pool: Set[str] = set(got["凶煞"])
    # 建除十二神本身也是「X日」：开日/成日/满日/…
    if jc:
        day_pool.add(jc + "日")

    hit_ji = _match_list(rule.get("宜", []), day_pool)
    hit_xiong = _match_list(rule.get("忌", []), xiong_pool)

    # 判决口径（依《协纪》「宜忌相为经纬」）：
    #   有忌 → 不可用；无忌有宜 → 可用；无忌无宜 → 平（无宜可依）
    if hit_xiong:
        verdict = "不可用"
        reason = "犯忌：" + "、".join(hit_xiong)
    elif hit_ji:
        verdict = "可用"
        reason = "得宜：" + "、".join(hit_ji)
    else:
        verdict = "平（无宜无忌）"
        reason = "既无宜神亦无犯忌"

    return {"事类": affair_name, "判定": verdict, "理由": reason,
            "命中宜": hit_ji, "命中忌": hit_xiong,
            "宜神全": rule.get("宜", []), "忌神全": rule.get("忌", []),
            "神煞": got}


def _match_list(words: List[str], pool: Set[str]) -> List[str]:
    out = []
    for w in words:
        if w in pool:
            out.append(w)
            continue
        # 「天德」涵盖「天德合」；「天愿」不涵盖
        if any(p.startswith(w) and p != w for p in pool) and w in ("天德", "月德"):
            out.append(w + "（合）")
            continue
        # 「X日」形式（开日/成日/满日…）已并入 pool
    return out
