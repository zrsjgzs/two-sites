# 赛安馆吉祥堂 · 斗首择日 03 版（全检修订）

> 三层架构术数引擎：天时（炉传斗首择日）→ 地利（玄空大卦 / 三元龙门水法）→ 人和（风后奇门 / 大六壬）→ 应用（民事择吉 · 日课贴）。
> 本包为 2026-12-04 全检后的修订版：能在嵌入式 Python（`E:\py311e`）与本机 Python 上直接启动，随包两份验证脚本均可跑通。

---

## 一、启动（三种方式，任选其一）

**1）双击 `启动.bat`（推荐，Windows）**
自动挑选解释器（包内 `python.exe` → `E:\py311e\python.exe` → `py -3` → `python`），起服务并打开浏览器。

**2）命令行（嵌入式 Python 已在本机）**
```
E:\py311e\python.exe start.py 8600
```

**3）命令行（系统 Python 3.11+）**
```
python start.py 8600
```
> `start.py` 已自行把当前目录加入 `sys.path`，所以 `python311._pth` 嵌入式发行版也能找到 `main`，不再是原来那条 `Could not import module "main"`。

## 二、访问地址

| 页面 | 地址 | 说明 |
|---|---|---|
| 工作台入口 | http://127.0.0.1:8600/app/go.html | 七个功能入口 |
| 民事择吉（主流程） | http://127.0.0.1:8600/app/ | 定太极点 → 避凶初筛 → 主法终选 → 日课贴 |
| 每日通胜 | http://127.0.0.1:8600/app/today.html | 生成日为 2026-12-04 的快照卡（可用 `gen_today_tongsheng.py` 重出当日） |
| 术数速查 | http://127.0.0.1:8600/app/tools.html | 斗首排盘 / 奇门排盘 / 玄空大卦 / 问事占断 / 术数基础 |
| 接口文档 | http://127.0.0.1:8600/docs | Swagger UI |
| 健康检查 | http://127.0.0.1:8600/health | 返回 data 文件数 |

## 三、目录结构

```
（包根）
├── 启动.bat                      # Windows 一键启动
├── start.py                      # 服务启动器（自补 sys.path）
├── main.py                       # FastAPI 应用与全部端点
├── data/  csv/  fixtures/  schema/   # 引擎数据与契约（勿改名）
├── static/                       # 前端：index.html / go.html / tools.html / today.html 等
├── d3/                           # 子白（紫白）飞星等辅助模块
├── *.py                          # 引擎模块（doushou / liuren / hecan / qimen / xuankong …）
├── ai_*.py  observability.py  …   # AI 编排、确认门、可观测性（无 Key 亦兜底）
├── ai_pipeline_verify.py         # 端到端验证（28 项）
├── test_no_key_fallback.py       # 无 Key 兜底验证（9 项）
├── 复课重跑_2026-11-22_*.py        # 复课透明化执行层（7 种粒度，历史留档）
└── Dockerfile  requirements.txt
```

## 四、验证（随包可复现）

```
E:\py311e\python.exe ai_pipeline_verify.py     # 期望：通过 28 项，失败 0 项 / ALL VERIFY PASS
E:\py311e\python.exe test_no_key_fallback.py   # 期望：通过 9 项 / NO-KEY FALLBACK PASS
```

## 五、本次全检改动清单

| # | 问题 | 处理 |
|---|---|---|
| 1 | `start.py` 在嵌入式 Python 下报 `Could not import module "main"`（`_pth` 不加入脚本目录） | 启动器显式 `sys.path.insert`，现可正常起服务 |
| 2 | `rule_engine.derive_month_flow` 调 `sxtwl.Time.fromSolar`（该 API 不存在）→ 两份验证脚本直接崩 | 改为 `sxtwl.fromSolar` 并加异常保护 |
| 3 | `test_no_key_fallback.py` 从 `ai_pipeline_verify` 借 `_StubLogger`，导入即连带执行整套验证并崩溃 | 自带 `_StubLogger`，与验证脚本解耦 |
| 4 | 3 个复课脚本 `{RECOGNIZE, "键": 值}` 集合/字典混写，语法错误无法运行 | 改为 `**RECOGNIZE` |
| 5 | 7 个复课脚本写死 `/e/.workbuddy/...` 路径、`gen_*` 写死 `/workspace/...` 输出路径 | 全部改为脚本自定位，本机可直接跑 |
| 6 | `go.html` 七个入口都指向 `index.html?tab=xxx`，而页面不处理 `tab` → 七个按钮落到同一页 | 通胜→`today.html`、民事→`index.html`，其余五项接入新增 `tools.html` |
| 7 | 五个模块（斗首/奇门/玄空/问事/基础）只有 API、无界面，入口等于空转 | 新增 `static/tools.html`：五个模块表单直连已有点位并结构化回显 |
| 8 | `today.html` 停留在 2026-10-23，且生成器输出 `/workspace/api/static` | 生成器路径修正后重出 2026-12-04 通胜卡 |
| 9 | 交付包缺说明与依赖钉版 | 新增本 README、`启动.bat`，`requirements.txt` 补版本区间与 sxtwl |

## 六、接口分组（详见 /docs）

- 基础：`/health`、`/api`、`/api/v1/index`、`/api/v1/layers`
- L0 斗首：`/api/v1/doushou/mountains`、`/stems`、`/tongsheng/day`、`/paipan`、`/scan`
- L1 玄空 / 三元：`/api/v1/xuankong/hexagrams`、`/yun`、`/api/v1/sanyuan/longmen`
- L2 奇门：`/api/v1/qimen/symbols`、`/patterns`、`/dingju`(POST)、`/paipan`(POST)
- L3 民事择吉：`/api/v1/hecan/judge|explain|scan|shichen|zhengwuxing|ritietie|finalize`(POST)
- L4 大六壬：`/api/v1/liuren/judge`、`/api/v1/liuren/panduan`(POST)
- M1 八字 / 时辰：`/api/v1/bazi/pillars`、`/bazi/month_lunar`、`/shichen/*`
- L5 基础：`/api/v1/basics`、`/api/v1/basics/{topic}`、`/api/v1/ershiba/zhiri`

## 七、口径与免责

- 择日必须四柱齐全：`bazi` 传 `{年柱,月柱,日柱,时柱}`（中文字段名），缺柱直接 422 中止，不以三柱择日。
- 民事主法为大六壬、堪舆主法为炉传斗首，独断终选；《协纪辨方书》、相主、辅法只作参考。
- 奇门定局、六壬取课、斗首六亲为简化/通行口径，流派存差异，婚嫁、安葬等重大择吉须对照权威历书并由师傅人工复核。
- 内容属传统民俗/术数文化，仅供研究参考，无科学依据，不构成任何决策或医疗建议。
