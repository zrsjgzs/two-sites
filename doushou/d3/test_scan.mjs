// -*- coding: utf-8 -*-
// D4 验收测试 · scan 执行版（双引擎对账第 4/5 把锁）
// 期望源 = api/fixtures/oracle38.json（42 例）直引 —— 不重推、不改期望凑 PASS（宪法第八条对称适用）。
// 判定规则：正向例 tags 须含 expected 精确串；负向例 tags 不得含以 expected 开头者。
import fs from "node:fs";
import { scanTags, rizhu, yearZhi, taiSuiYear, LICHUN_MIN_YEAR, LICHUN_MAX_YEAR } from "./scan.mjs";

let pass = 0, fail = 0;
const failed = [];

function check(name, cond, extra) {
  if (cond) { pass++; } else { fail++; failed.push(name + (extra ? "  ← " + extra : "")); }
}

// ---- oracle 直引（唯一期望源，认可/docs 从 Python 活源 reality check）----
const j = JSON.parse(fs.readFileSync(new URL("../fixtures/oracle38.json", import.meta.url), "utf-8"));
check("oracle38 例数 = 42", j.cases.length === 42, "实为 " + j.cases.length);
check("oracle38 meta.engine_version = 0.2.5", j.meta.engine_version === "0.2.5", j.meta.engine_version);

// ---- 逐对账 42 例 ----
for (const c of j.cases) {
  const tags = scanTags({ date: c.date, hour: c.hour || "12:00", shan: c.shan });
  if (c.negative) {
    const hit = tags.filter((t) => t.startsWith(c.expected));
    check(`id${c.id} 负向·${c.category}`, hit.length === 0,
          "命中了不该命中的 tag: " + JSON.stringify(hit) + " tags=" + JSON.stringify(tags));
  } else {
    check(`id${c.id} 正向·${c.category}`, tags.includes(c.expected),
          "期望 " + c.expected + " 实出 " + JSON.stringify(tags));
  }
}

// ---- 立春时刻界专项（case13/14 判别对：同日不同时 → 太岁年支不同）----
// 2026 立春 = 02-04 04:01（sxtwl 权威表），03:00 在界前、05:00 在界后。
check("立春界 2026-02-04 03:00 → 年支巳", yearZhi("2026-02-04", "03:00") === "巳",
      "实为 " + yearZhi("2026-02-04", "03:00"));
check("立春界 2026-02-04 05:00 → 年支午", yearZhi("2026-02-04", "05:00") === "午",
      "实为 " + yearZhi("2026-02-04", "05:00"));
check("立春界 太岁年 2026-02-03 → 2025", taiSuiYear("2026-02-03", "12:00") === 2025,
      "实为 " + taiSuiYear("2026-02-03", "12:00"));
check("立春界 太岁年 2026-02-04 12:00 → 2026", taiSuiYear("2026-02-04", "12:00") === 2026,
      "实为 " + taiSuiYear("2026-02-04", "12:00"));

// ---- 日柱算法（JDN+49 校准式，Python sxtwl 交叉验证）----
check("日柱 2020-02-21 = 甲午", rizhu("2020-02-21") === "甲午", "实为 " + rizhu("2020-02-21"));
check("日柱 2026-02-04 = 己酉", rizhu("2026-02-04") === "己酉", "实为 " + rizhu("2026-02-04"));
check("日柱 2024-01-05 = 戊辰", rizhu("2024-01-05") === "戊辰", "实为 " + rizhu("2024-01-05"));

// ---- 版本钉与披露契约（随判据移植，零漂移）----
const mod = await import("./scan.mjs");
check("判据轴版本钉 = 0.2.5", mod.WUHUANG_JUDGE_VERSION === "0.2.5", mod.WUHUANG_JUDGE_VERSION);
check("披露版本钉 = 1.2（D5-b 桶变 bump）", mod.DISCLOSURE_VERSION === "1.2", mod.DISCLOSURE_VERSION);
check("disclosure 桶容 15/9/9/3",
      mod.DISCLOSURE.judged_axes.length === 15 && mod.DISCLOSURE.unjudged_sha.length === 9 &&
      mod.DISCLOSURE.unjudged_advice.length === 9 && mod.DISCLOSURE.unwired_capabilities.length === 3,
      JSON.stringify([mod.DISCLOSURE.judged_axes.length, mod.DISCLOSURE.unjudged_sha.length,
                      mod.DISCLOSURE.unjudged_advice.length, mod.DISCLOSURE.unwired_capabilities.length]));

// ---- 立春表覆盖边界（超范围须显式报错，不静默兜底）----
check("立春表覆盖范围 1850–2100", LICHUN_MIN_YEAR === 1850 && LICHUN_MAX_YEAR === 2100,
      LICHUN_MIN_YEAR + "–" + LICHUN_MAX_YEAR);

console.log(`D4 scan 执行版：pass=${pass} fail=${fail}`);
if (fail) { console.log("失败项："); failed.forEach((f) => console.log("  ✗ " + f)); }
process.exit(fail ? 1 : 0);
