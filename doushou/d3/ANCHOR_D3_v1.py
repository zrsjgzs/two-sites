# -*- coding: utf-8 -*-
# D3 验收锚点包 v1（总工侧预置，交割报对表专用）· 落定版
# 来源：总工推进令（2026-10-28）附锚点包；此处固化为可复跑脚本，单一事实源。
# 用途：D3 交割报来账时，本包输出即验收期望，WB 侧不得重推任何期望。
import itertools

P = []
P.append("══ D3 验收锚点包 v1（总工侧预置，交割报对表专用）══")
P.append("[1] 版本钉")
P.append("    wuhuang_judge_version = 0.2.5   （判据轴，D3 期间冻结）")
P.append("    disclosure_version    = 1.0     （形状冻结；改桶须显式改测试）")
P.append("[2] disclosure 契约块（C.79-35 终态 = 唯一合法移植对象）")
judged = ["坐山三煞方", "坐山岁破方", "年五黄", "月破", "岁破", "冲主事人", "四离四绝",
          "日五黄L2", "斗首", "建除", "黄道", "廿八宿", "冲煞", "日紫白"]
sha = ["杨公忌", "红沙", "四废", "大小月建", "六壬定时", "三娘煞", "受死", "披麻", "流霞"]
advice = ["喜神方", "福神方", "贵神方", "财神方", "忌三相", "上下车轿方", "日破败五鬼方", "新人坐立吉方", "洞房坐向"]
unwired = ["天德月德(F7)", "月时紫白(F3)", "婚娶筛选库(F6)", "山运"]
sets = [set(x) for x in (judged, sha, advice, unwired)]
ovl = [f"{a}∩{b}" for (a, b), S in zip(itertools.combinations("JSAU", 2),
         [x & y for x, y in itertools.combinations(sets, 2)]) if S]
P.append(f"[2] 契约块: 桶容 {[len(x) for x in (judged, sha, advice, unwired)]} ｜ 互斥 {'OK' if not ovl else ovl} ｜ 并集 {len(set().union(*sets))}")
P.append("    sha* 附注原文: 「六壬在库，定时子能力待外考确认」")
P.append("    伞形原文: 婚娶筛选库＝周堂/白虎/大小利月/不将日/当梁勾绞…整库未接线(F6)")
P.append("    statement: 「候选日为部分判据筛选结果，非全量吉日；未标注凶煞≠无凶煞。」")
P.append("[3] 判据移植验收源 = test_oracle38_regression.py（49 例，外源钉死）")
P.append("    JS 侧用例期望直引该文件，不得重推（宪法第八条对称适用）")
P.append("[4] 先红要求")
P.append("    D3 先红: JS schema 锁测试移植前必红（缺 disclosure/版本钉即红）")
P.append("[5] 交割报申报格式")
P.append("    桶容对表 + 49 例抽样对表数 + 先红证据 + wc -l 真值 + INC 注记转录确认")
print("\n".join(P))
