# -*- coding: utf-8 -*-
"""评分权重常量（K5 裁定收口：唯一来源，禁止分散硬编码）。

口径裁定 K5：以 gen_riketie.score() 为统一内核
    score = BASE + 吉*JI - 凶*XIONG - 空亡*KONGWANG - 冲年命*CHONG，截 CLAMP_LO..CLAMP_HI
gen_selection.score_one 用同一组权重做「相对排序分」（不带基准），保持两出口口径一致。

改此处即全局生效；新增评分出口须 import 本模块，不得再写魔法数。
"""
# 绝对评分（单帖透明分 0-100）：gen_riketie.score 使用
BASE = 60
JI = 8            # 课格/神煞 吉 +8
XIONG = 8         # 凶 -8
KONGWANG = 5      # 日支落空亡 -5
CHONG_PENALTY = 10  # 日冲年命 -10（注意：勿与六冲映射字典 CHONG 重名）
CLAMP_LO = 10
CLAMP_HI = 98

# 相对评分（候选排序分）：权重与绝对一致，仅不带基准（gen_selection.score_one 使用）
REL_JI = JI
REL_XIONG = -XIONG
REL_KONGWANG = -KONGWANG
REL_CHONG = -CHONG_PENALTY
BIFA_JI = 1       # 毕法赋 吉 +1
BIFA_XIONG = 1    # 毕法赋 凶 -1

# 展示分级阈值（相对分）
GOOD_TOT = 8      # 单课格吉即达「优」
BAD_TOT = -8      # 单课格凶即达「劣」
