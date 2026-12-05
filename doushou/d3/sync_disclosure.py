#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S-1 · disclosure 单一事实源 → 端上执行版同步器。

唯一事实源：api/fixtures/scan_disclosure.json
本脚本把其中的 js 投影 + notes 生成到 api/d3/zibai.mjs 的 disclosure 契约块。

纪律：
  * 写kraken进去，手改 zibai.mjs 的 DISCLOSURE 段会被下次生成覆盖——改内容请改 json。
  * 运行后须跑：node api/d3/test_zibai.mjs 与 python3.11 -m pytest api/test_scan_disclosure.py
    二者含「落点一致性锁」，改一漏余者必红。

用法：python3.11 api/d3/sync_disclosure.py [--check]
      --check 只比对不写入（返回码 1 表示不一致）
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "..", "fixtures", "scan_disclosure.json")
TARGET = os.path.join(ROOT, "zibai.mjs")

BEGIN = "// ---- [2] disclosure 契约块"
END_RE = re.compile(r"^\};$", re.M)


def load_src():
    with open(SRC, encoding="utf-8") as f:
        return json.load(f)


def js_array(items):
    """输出多行紧凑数组字面量。"""
    lines = []
    for it in items:
        lines.append('    "%s",' % it["js"])
    return "\n".join(lines)


def render(src):
    b = src["buckets"]
    notes = src["notes"]
    return f'''{BEGIN}（S-1：由 fixtures/scan_disclosure.json 生成，勿手改）----
// 生成方式：python3.11 api/d3/sync_disclosure.py ；改动请改 json 后重新生成。
// 桶容 14/9/9/4；statement 固定语；sha_note / unwired_note 随源（PWA disclosureStamp 据此上屏）。
export const DISCLOSURE = {{
  disclosure_version: DISCLOSURE_VERSION,
  statement: "{src["statement"]}",
  judged_axes: [
{js_array(b["judged_axes"])}
  ],
  unjudged_sha: [
{js_array(b["unjudged_sha"])}
  ],
  unjudged_advice: [
{js_array(b["unjudged_advice"])}
  ],
  unwired_capabilities: [
{js_array(b["unwired_capabilities"])}
  ],
  // 外考 E-1 出口：六壬占时口径（《大六壬探原·卷上》「取法有三」，仅人口报时可程序化）
  sha_note: "{notes["六壬定时"]}",
  // 外考 E-3 出口：婚娶筛选库官方否定注（《钦定协纪辨方书》四库本「荒唐谬说/無庸議」）
  unwired_note: "{notes["婚娶筛选库(F6)"]}",
}};
'''


def main():
    src = load_src()
    new = render(src)
    with open(TARGET, encoding="utf-8") as f:
        text = f.read()
    i = text.find(BEGIN)
    if i < 0:
        raise SystemExit("未定位到 disclosure 契约块起点：" + BEGIN)
    m = END_RE.search(text, i)
    if not m:
        raise SystemExit("未定位到 disclosure 契约块结尾 '};'")
    old = text[i:m.end()]
    if old == new.rstrip("\n") + "\n" or old.strip() == new.strip():
        print("已同步：zibai.mjs disclosure 段与单一源一致（无需写入）")
        return 0
    if "--check" in sys.argv:
        print("不一致：zibai.mjs disclosure 段落后于单一源")
        print("--- 现有 ---\n" + old[:400])
        print("--- 应为 ---\n" + new[:400])
        return 1
    out = text[:i] + new + text[m.end():]
    with open(TARGET, "w", encoding="utf-8") as f:
        f.write(out)
    print(f"已写入 {TARGET}：disclosure 段 {len(old)} → {len(new)} 字符")
    return 0


if __name__ == "__main__":
    sys.exit(main())
