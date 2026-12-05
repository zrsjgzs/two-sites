// -*- coding: utf-8 -*-
// D3 JS 移植 · 红-first schema 锁测试（双引擎对账锁第三把锁·执行版）
// 验收期望源 = /workspace/api/test_oracle38_regression.py（zibai 相关子集，外源钉死，不重推）
// 锚点包 v1（总工侧预置）= api/d3/ANCHOR_D3_v1.md
//
// 红-first 协议：本文件先于 zibai.mjs 存在而运行 → 必 RED（module not found）。
// 实现 zibai.mjs 后重跑 → 转 GREEN。改契约须显式改本文件断言。
// D5-a：disclosure_version 1.0→1.1（内容修订亦 bump·总工裁定），附注两条随外考 E-1/E-3 更新。

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const __dirname = dirname(fileURLToPath(import.meta.url));
const FIX = join(__dirname, "..", "fixtures");

// ---- [1] 版本钉（与后端 0.2.5 / disclosure 1.0 同源冻结）----
import {
  WUHUANG_JUDGE_VERSION,
  DISCLOSURE_VERSION,
  DISCLOSURE,
  yearCenter,
  yearWuhuangGong,
  wuhuangGongFromCenter,
  shanGong,
} from "./zibai.mjs";

let _fail = 0;
let _pass = 0;
const fails = [];
function check(name, cond) {
  if (cond) { _pass++; }
  else { _fail++; fails.push(name); }
}

// ---- [1] 版本钉（JS 移植后必须原样展示，零漂移）----
check("版本钉 wuhuang_judge_version=0.2.5", WUHUANG_JUDGE_VERSION === "0.2.5");
check("版本钉 disclosure_version=1.2", DISCLOSURE_VERSION === "1.2");

// ---- [2] disclosure 契约块（C.79-35 终态 = 唯一合法移植对象）----
const J = DISCLOSURE.judged_axes;
const S = DISCLOSURE.unjudged_sha;
const A = DISCLOSURE.unjudged_advice;
const U = DISCLOSURE.unwired_capabilities;

check("桶容 judged=14", J.length === 14);
check("桶容 unjudged_sha=9", S.length === 9);
check("桶容 unjudged_advice=9", A.length === 9);
check("桶容 unwired=4", U.length === 4);

// 两两互斥（四桶并集内无重复项）
const all = [J, S, A, U];
const names = all.flat();
const uniq = new Set(names);
check("四桶两两互斥（并集无重复）", names.length === uniq.size);

// 各桶精确内容（锚点包 v1 钉死，内容变须显式改测试）
const J_exp = ["坐山三煞方","坐山岁破方","年五黄","月破","岁破","冲主事人","四离四绝","日五黄L2","斗首","建除","黄道","廿八宿","冲煞","日紫白"];
const S_exp = ["杨公忌","红沙","四废","大小月建","六壬定时","三娘煞","受死","披麻","流霞"];
const A_exp = ["喜神方","福神方","贵神方","财神方","忌三相","上下车轿方","日破败五鬼方","新人坐立吉方","洞房坐向"];
const U_exp = ["天德月德(F7)","月时紫白(F3)","婚娶筛选库(F6)","山运"];
check("judged 内容精确一致", JSON.stringify(J) === JSON.stringify(J_exp));
check("unjudged_sha 内容精确一致", JSON.stringify(S) === JSON.stringify(S_exp));
check("unjudged_advice 内容精确一致", JSON.stringify(A) === JSON.stringify(A_exp));
check("unwired 内容精确一致", JSON.stringify(U) === JSON.stringify(U_exp));

// sha 附注 + 伞形原文（D5-a · 外考 E-1/E-3 出口；锚点包 v1 此两行已过期，待 v2）
const SHA_NOTE = "占时依人口报时法·UI 选时为其程序化；义理取'不假思索'，从容选时有张力，以界面提示为准";
const UNWIRED_NOTE = "周堂/白虎经钦定原典判为荒唐谬说，因民俗沿用保留";
check("sha* 附注（D5-a 更新）", S.includes("六壬定时") && DISCLOSURE.sha_note === SHA_NOTE);
check("伞形原文（D5-a 更新）", U.includes("婚娶筛选库(F6)") && DISCLOSURE.unwired_note.includes("周堂")
      && DISCLOSURE.unwired_note.includes("当梁勾绞"));
check("伞形官方否定注（E-3）", DISCLOSURE.unwired_note.includes(UNWIRED_NOTE));

// statement 固定语
check("statement 固定语", DISCLOSURE.statement === "候选日为部分判据筛选结果，非全量吉日；未标注凶煞≠无凶煞。");

// ---- [3] oracle 源真值（直引 fixture，不重推）----
const ext = JSON.parse(readFileSync(join(FIX, "oracle_zibai_year_external.json"), "utf-8"));

// 衍象坊 2024–2043（center + wuhuang_gong）
for (const r of ext.yanxiangfang_2024_2043) {
  check(`年入中 ${r.year}=${r.center}`, yearCenter(r.year) === r.center);
  check(`五黄方 ${r.year}->${r.wuhuang_gong}`, wuhuangGongFromCenter(r.center) === r.wuhuang_gong);
}
// 口诀例题序列 1984→1990 / 1994 / 1998（center）
for (const r of ext.jueli_sequence) {
  check(`口诀 ${r.year}=${r.center}`, yearCenter(r.year) === r.center);
}
// 笔记例题 乙丑九紫/丙寅八白/壬申五黄（center）
for (const r of ext.biji) {
  check(`笔记 ${r.year}=${r.center}`, yearCenter(r.year) === r.center);
}
// 多源实值（center + wuhuang_gong）
for (const r of ext.duoyuan) {
  check(`多源 ${r.year}=${r.center}`, yearCenter(r.year) === r.center);
  check(`多源五黄 ${r.year}->${r.wuhuang_gong}`, wuhuangGongFromCenter(r.center) === r.wuhuang_gong);
}

// 已知退化/非退化冒烟（与 test_zibai_year_wuhuang_known 同源，直引 oracle）
check("known 1684 五黄=离（甲子退化·顺逆同值）", yearWuhuangGong(1684) === "离");
check("known 1984 入中=7（甲子退化·顺逆同值）", yearCenter(1984) === 7);
check("known 2024 五黄=兑（逆推钉正）", yearWuhuangGong(2024) === "兑");
check("known 2025 五黄=艮（逆推钉正）", yearWuhuangGong(2025) === "艮");

// 坐山→宫映射抽样（SHAN_TO_GONG 移植）
check("shan_gong 子山=坎", shanGong("子") === "坎");
check("shan_gong 酉山=兑", shanGong("酉") === "兑");
check("shan_gong 午山=离", shanGong("午") === "离");

// ---- 汇总 ----
console.log(`D3 schema 锁：pass=${_pass} fail=${_fail}`);
if (_fail > 0) {
  console.log("FAIL LIST:\n - " + fails.join("\n - "));
  process.exit(1);
}
console.log("D3 先红后绿：GREEN（契约 + oracle 全过）");
