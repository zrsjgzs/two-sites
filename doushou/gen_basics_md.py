#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把 data/basics.json 摊平成《术数基础全典》Markdown（供 AI 检索/入知识库）

用法：
    cd /workspace/api && python3 gen_basics.py      # 先生成 data/basics.json
    cd /workspace/api && python3 gen_basics_md.py   # 再由它产出全典

纪律：本文是 data/basics.json 的**快照**，不是第二份真值源——
      机读一律以 API（/api/v1/basics）为准，本文末已注明。
"""
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "术数基础全典.md")
d = json.load(open(os.path.join(BASE, "data", "basics.json"), encoding="utf-8"))
M = d["meta"]
L = []
A = L.append

A("# 术数基础全典（L5 基础知识层 v1.0）\n")
A("> 由术数知识体系 API 的 `data/basics.json` 自动生成（生成器：`gen_basics.py` + `gen_basics_md.py`）。")
A("> 供 AI 检索、引用、推演时使用；每张表均标注来源与来源等级，有分歧处已如实记载。")
A("> ⚠️ 传统民俗/术数文化，仅供研究参考，**无科学依据**，且**不产出任何医疗建议**。\n")

A("## 目录\n")
for i, t in enumerate(M["topics"], 1):
    A(f"{i}. **{t}** —— 来源等级：{d[t].get('source_level')}")
A("")
A("## 使用纪律\n")
for x in M["discipline"]:
    A(f"- {x}")
A("")


def is_scalar(x):
    return x is None or isinstance(x, (str, int, float))


def dump(v):
    """把任意结构摊平成 Markdown 行"""
    out = []
    if v is None:
        return out
    if isinstance(v, (str, int, float)):
        return [str(v)]
    if isinstance(v, list):
        if not v:
            return out
        if all(is_scalar(x) for x in v):                       # 全标量 → 一行
            return ["、".join(str(x) for x in v)]
        if isinstance(v[0], dict):                             # 对象列表 → 表格
            cols = []
            for r in v:
                for k in r:
                    if k not in cols and not k.startswith("_"):
                        cols.append(k)
            out.append("| " + " | ".join(cols) + " |")
            out.append("|" + "|".join(["---"] * len(cols)) + "|")
            for r in v:
                row = []
                for c in cols:
                    x = r.get(c)
                    if isinstance(x, (dict, list)):
                        x = json.dumps(x, ensure_ascii=False)
                    row.append(str(x) if x is not None else "—")
                out.append("| " + " | ".join(row) + " |")
            return out
        for x in v:                                            # 嵌套列表 → 逐项
            out += dump(x)
        return out
    if isinstance(v, dict):
        if all(is_scalar(x) for x in v.values()) and len(v) >= 3:
            return ["；".join(f"{k}={v[k]}" for k in v if not k.startswith("_"))]   # 扁平字典 → 一行
        for k, x in v.items():
            if k.startswith("_"):
                continue
            sub = dump(x)
            if len(sub) == 1 and not sub[0].startswith("|"):
                out.append(f"**{k}**：{sub[0]}")
            else:
                out.append(f"**{k}**")
                out += sub
            out.append("")
        return out
    return [str(v)]


for t in M["topics"]:
    sec = d[t]
    A(f"\n---\n\n## {sec.get('title') or t}\n")
    A(f"- **来源**：{sec.get('source')}")
    A(f"- **来源等级**：{sec.get('source_level')}")
    A("")
    L += dump({k: v for k, v in sec.items()
               if k not in ("title", "source", "source_level")})

ck = d.get("checks", [])
A("\n---\n\n## 生成时自检断言（表自己校验自己）\n")
A(f"共 {len(ck)} 项，通过 {sum(1 for c in ck if c.startswith('OK'))} 项，"
  f"失败 {sum(1 for c in ck if c.startswith('FAIL'))} 项。\n")
for c in ck:
    A(f"- {c}")

A("\n---\n\n## 与 API 的关系\n")
A("- 端点：`GET /api/v1/basics`（目录，含自检清单）｜`GET /api/v1/basics/{主题}`（单主题全表）")
A("- 主题可用英文别名：yinyang / xiu / zhengwuxing / shuangshan / wuhudun / wuzidun / "
  "wuyunliuqi / xianhoutian / hetu / changsheng")
A("- 本文是上述数据的 Markdown **快照**，机读请一律取 API；**勿以本文为真值源**。")

md = "\n".join(L) + "\n"
open(OUT, "w", encoding="utf-8").write(md)
print(f"生成 {OUT}：{len(md)} 字符，{md.count(chr(10))} 行，表格 {md.count('|---')} 个")
