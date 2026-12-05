// -*- coding: utf-8 -*-
// D3 JS 移植 · 年/日紫白执行版（双引擎对账锁第三把锁）
// 移植唯一正确式：年紫白「逐年逆推 base − t_in」（C.79-32 顺逆钉正 0.2.5）；0.2.4 顺行误版即废。
// 期望源 = test_oracle38_regression.py（zibai 子集）+ oracle_zibai_year_external.json（外源钉死）。
// 锚点包 v2 = docs/anchors/ANCHOR_D5_v2.py（总工侧验收期望源，WB 只读不改）；
// 锚点包 v1 = api/d3/ANCHOR_D3_v1.py（已被 v2 取代，仅作历史留档，不作期望源）。

// ---- [1] 版本钉（与后端同源冻结，零漂移）----
export const WUHUANG_JUDGE_VERSION = "0.2.5"; // 判据轴（D3 期间冻结）
export const DISCLOSURE_VERSION = "1.2";      // D5-b：桶变（天德月德 F7 升 judged）bump；改桶/改附注须显式改测试

// ---- 洛书飞布（中宫起顺飞，不动）----
const GONG_ORDER = ["中", "乾", "兑", "艮", "离", "坎", "坤", "震", "巽"];

// 二十四山 → 宫（每宫三山；中宫无山）
const SHAN_TO_GONG = {};
for (const s of "壬子癸") SHAN_TO_GONG[s] = "坎";
for (const s of "丑艮寅") SHAN_TO_GONG[s] = "艮";
for (const s of "甲卯乙") SHAN_TO_GONG[s] = "震";
for (const s of "辰巽巳") SHAN_TO_GONG[s] = "巽";
for (const s of "丙午丁") SHAN_TO_GONG[s] = "离";
for (const s of "未坤申") SHAN_TO_GONG[s] = "坤";
for (const s of "庚酉辛") SHAN_TO_GONG[s] = "兑";
for (const s of "戌乾亥") SHAN_TO_GONG[s] = "乾";

// ---- 五黄判定（供 scan 调用，移植自 zibai.py）----
function _mod9(v) {
  // 1–9 循环模（0 → 9）；兼容负数（JS % 可能为负）
  return (((v - 1) % 9) + 9) % 9 + 1;
}

export function wuhuangGongFromCenter(center) {
  // 入中星 center(1–9) → 顺飞九宫后数字 5（五黄）所在宫位
  const idx = (((5 - center) % 9) + 9) % 9; // 0–8
  return GONG_ORDER[idx];
}

// ---- 年紫白（三元九星）· 0.2.5 逆推唯一正确式 ----
// 上元甲子基准 1864；三元 180 年一周，每元 60 年。
// 年紫白入中 = 元首入中 − 元内年序（逆推，mod9）。元首入中：上元1/中元4/下元7。
const _YUAN_BASE = 1864;

export function yearCenter(year) {
  let t = ((year - _YUAN_BASE) % 180 + 180) % 180; // [0,179]，兼容负年
  let base, tIn;
  if (t < 60) { base = 1; tIn = t; }
  else if (t < 120) { base = 4; tIn = t - 60; }
  else { base = 7; tIn = t - 120; }
  return _mod9(base - tIn); // 逆推（base − t_in）
}

export function yearWuhuangGong(year) {
  return wuhuangGongFromCenter(yearCenter(year));
}

export function shanGong(shanName) {
  return SHAN_TO_GONG[shanName] ?? null;
}

// ---- [2] disclosure 契约块（S-1：由 fixtures/scan_disclosure.json 生成，勿手改）----
// 生成方式：python3.11 api/d3/sync_disclosure.py ；改动请改 json 后重新生成。
// 桶容 14/9/9/4；statement 固定语；sha_note / unwired_note 随源（PWA disclosureStamp 据此上屏）。
export const DISCLOSURE = {
  disclosure_version: DISCLOSURE_VERSION,
  statement: "候选日为部分判据筛选结果，非全量吉日；未标注凶煞≠无凶煞。",
  judged_axes: [
    "坐山三煞方",
    "坐山岁破方",
    "年五黄",
    "月破",
    "岁破",
    "冲主事人",
    "四离四绝",
    "日五黄L2",
    "斗首",
    "建除",
    "黄道",
    "廿八宿",
    "冲煞",
    "日紫白",
    "天德月德",
  ],
  unjudged_sha: [
    "杨公忌",
    "红沙",
    "四废",
    "大小月建",
    "六壬定时",
    "三娘煞",
    "受死",
    "披麻",
    "流霞",
  ],
  unjudged_advice: [
    "喜神方",
    "福神方",
    "贵神方",
    "财神方",
    "忌三相",
    "上下车轿方",
    "日破败五鬼方",
    "新人坐立吉方",
    "洞房坐向",
  ],
  unwired_capabilities: [
    "月时紫白(F3)",
    "婚娶筛选库(F6)",
    "山运",
  ],
  // 外考 E-1 出口：六壬占时口径（《大六壬探原·卷上》「取法有三」，仅人口报时可程序化）
  sha_note: "占时依人口报时法·UI 选时为其程序化；义理取'不假思索'，从容选时有张力，以界面提示为准",
  // 外考 E-3 出口：婚娶筛选库官方否定注（《钦定协纪辨方书》四库本「荒唐谬说/無庸議」）
  unwired_note: "婚娶筛选库＝周堂/白虎/大小利月/不将日/当梁勾绞…整库未接线(F6)；周堂/白虎经钦定原典判为荒唐谬说，因民俗沿用保留",
};


