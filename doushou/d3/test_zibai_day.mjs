// -*- coding: utf-8 -*-
// D3-b 日紫白 · 红-first schema 锁测试（三元日白·节气甲子锚）
// 期望源 = api/zibai.py（day_center / day_wuhuang_gong，sxtwl 活源）＋ oracle38.json id40。
// 红-first：本文件先于 zibai_day.mjs 存在而运行 → 必 RED（module not found）；实现就位后转 GREEN。

import { dayCenter, dayWuhuangGong, wuhuangGongFromCenter } from "./zibai_day.mjs";

// oracle：date / 日柱(rizhu) / 期望入中星(center) / 期望五黄方(gong)
// 来源：zibai.py 活源（2024-01-05 即 oracle38.json id40 日五黄唯一例）
const ORA = [
  { date: "2024-01-05", rizhu: "戊辰", center: 5,  gong: "中" },
  { date: "2024-05-15", rizhu: "己卯", center: 1,  gong: "离" },
  { date: "2023-12-25", rizhu: "丁巳", center: 7,  gong: "震" },
  { date: "2000-02-05", rizhu: "癸巳", center: 3,  gong: "兑" },
  { date: "1984-06-18", rizhu: "癸未", center: 5,  gong: "中" },
  { date: "2025-03-03", rizhu: "辛未", center: 5,  gong: "中" },
  { date: "1998-09-09", rizhu: "己未", center: 8,  gong: "坤" },
  { date: "2017-07-07", rizhu: "乙未", center: 8,  gong: "坤" },
  { date: "1977-05-15", rizhu: "壬申", center: 3,  gong: "兑" },
  { date: "2020-02-04", rizhu: "丁丑", center: 5,  gong: "中" },
];

let _fail = 0, _pass = 0;
const fails = [];
function check(name, cond) { if (cond) _pass++; else { _fail++; fails.push(name); } }

for (const o of ORA) {
  check(`dayCenter ${o.date}(${o.rizhu})=${o.center}`, dayCenter(o.date, o.rizhu) === o.center);
  check(`dayWuhuangGong ${o.date}=${o.gong}`, dayWuhuangGong(o.date, o.rizhu) === o.gong);
}

// 与 oracle38.json id40 显式对齐（日五黄唯一例）
check("oracle38 id40 日五黄(2024-01-05)=中", dayWuhuangGong("2024-01-05", "戊辰") === "中");

console.log(`D3 日紫白 schema 锁：pass=${_pass} fail=${_fail}`);
if (_fail > 0) {
  console.log("FAIL LIST:\n - " + fails.join("\n - "));
  process.exit(1);
}
console.log("D3 日紫白 先红后绿：GREEN（算法 + oracle 全过）");
