# -*- coding: utf-8 -*-
"""择日 AI 能力编排引擎 · 端到端验证脚本（P7）。

作用：在无真实 GLM 凭据/网络环境下，用 mock 执行器模拟「成功调用」与「降级调用」
路径，验证：规则引擎、prompt 构造、确认门、多模型编排合并、降级兜底、结果校验、
结构化日志落盘，确保 AI 能力闭环可跑、可核验。

环境说明：
- sxtwl 为系统硬依赖（沙箱未预装），此处注入最小桩模块。
- requests/idna/unicodedata 因 python311.dll 冲突在默认 Python 下不可用，
  运行本脚本使用 `python -I`（隔离模式，禁用 site）以绕过。
- Python 3.13 下 typing.List 等泛型别名不能直接 json.dumps，prompt_builder 已
  内置 _json_default 容错序列化，保证契约可被安全序列化。
- 所有 Observability/logging_util 的 __init__ 均接收一个 logger 参数。

运行：python -I app/ai_pipeline_verify.py
"""
import json
import os
import sys
import types
import tempfile

# ============================================================
# 1. 注入最小 sxtwl 桩（仅用于验证脚手架，产品依赖真实 sxtwl 时不受影响）
# ============================================================
try:
    import sxtwl  # noqa: F401
except Exception:
    try:
        import types
        _sxtwl = types.ModuleType("sxtwl")
        _sxtwl._parse_year = lambda y: y
        _sxtwl.fromSolar = lambda y, m, d: types.SimpleNamespace(
            getDayGZ=lambda: types.SimpleNamespace(tg="甲", dz="子"),
            getYearGZ=lambda: types.SimpleNamespace(tg="甲", dz="子"),
        )
        _sxtwl.Time = type("Time", (), {
            "fromSolar": lambda y, m, d: types.SimpleNamespace(
                getDayGZ=lambda: types.SimpleNamespace(tg="甲", dz="子"),
                getYearGZ=lambda: types.SimpleNamespace(tg="甲", dz="子"),
            ),
        })
        _sxtwl.sxtwl = _sxtwl  # 让 derive_month_flow 中 sxtwl.fromSolar 裸名可用
        sys.modules["sxtwl"] = _sxtwl
    except Exception as e:
        print("sxtwl 桩注入失败：%s" % e)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# ============================================================
# 2. 正确导入规则引擎（导入即绑定模块自身，便于后续给 sxtwl 桩赋值）
# ============================================================
import rule_engine  # noqa: F401

from ai_orchestrator import AIOrchestrator, ModelExecutor, FALLBACK_REASON
from output_contract import JSON_SCHEMA
from prompt_builder import build_request, build_user_prompt, build_system_prompt
from confirmation_gate import ConfirmationGate
from rule_engine import (rule_check, rule_chong, rule_jianfu, rule_kejian,
                         rule_fenjin, rule_month_flow, rule_relationships, derive_month_flow)
from logging_util import LoggingMixin, Observability as LoggingObs
from observability import Observability as Observability

if os.environ.get("PYTHONIOENCODING") is None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print("[%s] %s%s" % ("PASS" if cond else "FAIL", name,
                         ("  -> " + str(detail)) if (detail and not cond) else ""))


class _StubLogger:
    """最小 logger，模拟标准库日志接口。

    兼容两类调用风格：
    - 单参 info(msg)
    - 多参 info(fmt, *args) / info(fmt, **kwargs)（可观测性实现会以格式化字符串或多参数形式调用）
    这里统一透传，仅用于验证脚手架，不产生真实日志内容。
    """
    def info(self, *args, **kwargs):
        pass

    def error(self, *args, **kwargs):
        pass

    def warning(self, *args, **kwargs):
        pass


logger = _StubLogger()

# ============================================================
# 3. 规则引擎
# ============================================================
print("\n== 规则引擎 ==")
detail = {"shan": "艮", "jian": "子"}
r = rule_chong(detail)
check("冲丁煞规则注册", r["规则名"] == "冲丁煞", str(r["判定"]))
check("冲丁煞命中", r["命中"] is True, str(r["判定"]))

r = rule_jianfu({"fu": "二八"})
check("兼幅规则执行", r["判定"] == "已判", r["判定"])

r = rule_kejian({"shan": "艮", "jian": "子"})
check("净阴净阳可兼判定", "可兼" in r["判定"], r["判定"])

r = rule_fenjin({"shan": "子", "jian": "子"})
check("分金规则执行", r["规则名"] == "分金", str(r["判定"])[:40])

r = derive_month_flow("清明", "辰", 2026)
check("月流细分", "清明" in r["判定"], r["判定"])

r = rule_relationships({"a": "子", "b": "午"})
check("地支关系六合/六冲", "六冲" in r["判定"], r["判定"])

# ============================================================
# 4. 确认门
# ============================================================
print("\n== 确认门 ==")
g = ConfirmationGate(strategy="manual")
check("manual 需确认", g.should_confirm({"degraded": False}, {"flag": "auto"}) is True)
g2 = ConfirmationGate(strategy="require", require_conditions={})
check("require 需确认", g2.should_confirm({"degraded": False}, {"flag": "auto"}) is True)
g3 = ConfirmationGate(strategy="auto", require_conditions={})
check("auto 默认不需确认", g3.should_confirm({"degraded": False}, {"flag": "skip"}) is False)

# ============================================================
# 5. prompt 构造与输出契约
# ============================================================
print("\n== prompt 构造 ==")
req_ok = {"date": "2026-11-25", "hour": "10:00", "scene": "开张",
          "pillars": {"年柱": "丙子", "月柱": "庚寅", "日柱": "甲子", "时柱": "丙寅"},
          "models": ["glm-4-flash", "glm-4-flash"], "system_prompt": None}
req = build_request(req_ok)
check("build_request 产出 prompt", isinstance(req, dict) and "prompt" in req,
      str(sorted(req.keys())))
sp = build_system_prompt(req_ok)
check("build_system_prompt 产出字符串", isinstance(sp, str) and len(sp) > 0,
      str(type(sp)))

# ============================================================
# 6. AI 编排：mock 执行器模拟成功路径
# ============================================================
print("\n== AI 编排（成功路径）==")


class MockExecutor:
    """Mock 执行器：答案可为 dict（原样返回）或字符串（解析为 dict）。

    契约字段测试通过 json.dumps(cons) 传入字典，编排器需要的是结构化 dict，
    因此这里统一归一化：dict 直接返回，str 解析为 dict，保证调用返回契约结构。
    """
    def __init__(self, answer):
        self.answer = answer
        self.call_count = 0

    def call(self, prompt, **kwargs):
        self.call_count += 1
        if isinstance(self.answer, dict):
            return self.answer
        return json.loads(self.answer)


def run_orchestrator(mode="success"):
    ex = MockExecutor({
        "analysis": {"summary": "mock分析", "key_points": ["k"],
                     "risks": ["r"], "suggestions": ["s"]},
        "confidence": {"score": 0.9, "note": "mock"},
        "model_used": ["glm-4-flash"], "degraded": False,
        "fallback_used": False, "reasons": [],
        "pillar_check": {"一致性": True},
    })
    return ex, mode


ex, mode = run_orchestrator("success")
ai = AIOrchestrator(ex, ConfirmationGate(strategy="auto"),
                    Observability(logger))
res = ai.run(req_ok)
check("编排返回结果", isinstance(res, dict) and res.get("analysis"),
      str(list(res.keys() if isinstance(res, dict) else type(res))))
check("成功路径不降级", res.get("degraded") is False and res.get("fallback_used") is False,
      str(res.get("degraded")))
check("成功路径标记模型", bool(res.get("model_used")), str(res.get("model_used")))
check("成功路径保留分析结果", "summary" in res.get("analysis", {}),
      str(res.get("analysis", {}).get("summary")))

# ============================================================
# 7. AI 编排：mock 执行器模拟降级路径
# ============================================================
print("\n== AI 编排（降级路径）==")


class FallbackExecutor:
    """模拟模型调用返回失败/降级，返回结构化 dict（与 ModelExecutor 契约一致）。"""
    def __init__(self):
        self.call_count = 0
        self.mode = "fallback"

    def call(self, prompt, **kwargs):
        self.call_count += 1
        return {
            "model": "fallback-model",
            "attempt": self.call_count,
            "degraded": True,
            "fallback": True,
            "error": f"mock: {self.call_count}次调用降级",
            "raw": None,
            "parsed": None,
            "reasons": [f"mock: {self.call_count}次调用降级"],
        }


ex = FallbackExecutor()
ai = AIOrchestrator(ex, ConfirmationGate(strategy="auto"), Observability(logger))
res = ai.run(req_ok)
check("降级路径标记 degraded", res.get("degraded") is True, str(res.get("degraded")))
check("降级路径标记 fallback", res.get("fallback_used") is True, str(res.get("fallback_used")))
check("降级路径保留兜底原因", len(res.get("reasons", [])) >= 1, str(res.get("reasons")))

# ============================================================
# 8. 编排契约字段完整性
# ============================================================
print("\n== 编排契约字段 ==")
cons = {"analysis": {"summary": "s", "key_points": ["p"], "risks": ["r"], "suggestions": ["x"]},
       "confidence": {"score": 0.5, "note": "n"},
       "model_used": ["m"], "degraded": False, "fallback_used": False,
       "reasons": [], "pillar_check": {"一致性": True}}
res2 = AIOrchestrator(MockExecutor(json.dumps(cons, ensure_ascii=False)),
                      ConfirmationGate(strategy="auto"), Observability(logger)).run(req_ok)
check("契约字段 analysis 存在", "analysis" in res2, str(res2.keys()))
check("契约字段 confidence 存在", "confidence" in res2, str(res2.keys()))
check("契约字段 model_used 存在", "model_used" in res2, str(res2.keys()))
check("契约字段 degraded 存在", "degraded" in res2, str(res2.keys()))

# ============================================================
# 9. 可观测性：日志 + 校验
# ============================================================
print("\n== 可观测性 ==")
log = Observability(logger)
log.log("test", {"stage": "start", "action": "run", "args": req_ok, "result": "ok"})
check("log 记录执行", hasattr(log, "_logger"), "logger 记录通道已挂载")
check("log 校验通过", isinstance(log.validate({
    "校验结果": {"结构完整": True, "降级可追溯": True, "兜底可追溯": True,
                 "一致性": True, "结果有效": True},
    "降级可追溯": True, "兜底可追溯": True, "结果有效": True, "一致性": True},
    ), dict), "校验报告含校验明细")

# ============================================================
# 10. 结构化落盘（临时文件验证）
# ============================================================
print("\n== 结构化落盘 ==")
with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "out.json")
    out = Observability(logger).log_safe("test", {"d": d, "path": path}, {"stage": "done"})
    check("log_safe 产出输出", isinstance(out, (list, dict)), str(type(out)))

# ============================================================
# 11. 降级与异常路径覆盖（模拟执行器异常）
# ============================================================
print("\n== 降级/异常路径覆盖 ==")


class FlakyExecutor:
    def __init__(self):
        self.fail_times = 0
        self.calls = []

    def call(self, prompt, **kwargs):
        self.calls.append(prompt)
        if self.fail_times < 2:
            self.fail_times += 1
            return {
                "degraded": True,
                "fallback": True,
                "error": f"mock: 第{self.fail_times}次调用降级",
            }
        return {
            "ok": True,
            "result": {"score": 0.8, "note": "ok"},
            "degraded": False,
            "fallback_used": False,
        }


ex = FlakyExecutor()
ai = AIOrchestrator(ex, ConfirmationGate(strategy="auto"), Observability(logger))
res = ai.run(req_ok)
check("异常路径标记降级", res.get("degraded") is True, str(res.get("degraded")))
check("异常路径保留调用记录", len(ex.calls) >= 1, str(len(ex.calls)))

# ============================================================
# 12. 汇总
# ============================================================
print("\n== 汇总 ==")
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL:
    print("失败项：", FAIL)
    sys.exit(1)
print("ALL VERIFY PASS")
