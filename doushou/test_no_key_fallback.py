# -*- coding: utf-8 -*-
"""无 key 兜底场景测试：模拟 LLM_API_KEY 未配置，验证择日系统仍可正常运行并产出
结构化兜底结论（FALLBACK_REASON），不崩溃、不静默空结果、可核验、可落盘。
"""
import os
import sys
import types
import json

# 1) 注入 sxtwl 桩（沙箱无 sxtwl）
try:
    import sxtwl  # noqa
except Exception:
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
    sys.modules["sxtwl"] = _sxtwl

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ai_orchestrator import AIOrchestrator, ModelExecutor, FALLBACK_REASON
from confirmation_gate import ConfirmationGate
from observability import Observability
from output_contract import JSON_SCHEMA
from llm_config import LLM_API_KEY


class _StubLogger:
    """最小 logger（本脚本自带，避免 import ai_pipeline_verify 时把整套端到端验证连带执行）。"""

    def info(self, *args, **kwargs):
        pass

    def error(self, *args, **kwargs):
        pass

    def warning(self, *args, **kwargs):
        pass


# 2) 显式禁止注入 key，模拟「无 key」环境
os.environ["LLM_API_KEY"] = ""

# 3) 构造一个所有模型都会降级的执行器（模拟无 key / 网络异常）
class EmptyKeyExecutor(ModelExecutor):
    def __init__(self):
        super().__init__(base_url="https://open.bigmodel.cn/api/paas/v4",
                         api_key="", model="glm-4-flash")
        self.calls = 0

    def call(self, prompt, system_prompt=None, temperature=0.3, top_p=0.9,
             max_tokens=1024, max_attempts=3):
        self.calls += 1
        return {"content": "", "reasoning": "", "model": self.model,
                "error": "未配置 LLM_API_KEY", "raw": None, "parsed": None}

obs = Observability(_StubLogger())
o = AIOrchestrator(EmptyKeyExecutor(), ConfirmationGate(strategy="auto"), obs)

print("=== 无 key 兜底场景测试 ===")
req = {"scene": "开张", "date": "2026-11-25", "models": ["glm-4-flash", "glm-4-flash"]}
res = o.run(req)

checks = []
checks.append(("run 返回 dict", isinstance(res, dict)))
checks.append(("degraded 标记为 True", res.get("degraded") is True))
checks.append(("fallback_used 标记为 True", res.get("fallback_used") is True))
checks.append(("analysis 非空（兜底结论）", bool(res.get("analysis", {}).get("summary"))))
checks.append(("reasons 非空（可追溯）", len(res.get("reasons", [])) >= 1))
checks.append(("model_used 为空（未调用真实模型）", res.get("model_used") == []))
checks.append(("pillar_check 有兜底标记", res.get("pillar_check", {}).get("一致性") is False))

print("\n--- 逐项检查 ---")
for name, cond in checks:
    print(("[PASS] " if cond else "[FAIL] ") + name)

# 4) 兜底注入核验：合并后应被 FALLBACK_REASON 替换空分析
inv = FALLBACK_REASON
merged = res
checks.append(("兜底注入替换空分析", merged.get("analysis") == inv["analysis"]
                and merged.get("confidence") == {"score": 0.35, "note": "兜底模型置信度，低于模型输出。"}
                and merged.get("model_used") == []
                and merged.get("degraded") is True
                and merged.get("fallback_used") is True))
if not checks[-1][1]:
    print("\n[DEBUG] 实际 analysis:", json.dumps(merged.get("analysis"), ensure_ascii=False, indent=2)[:400])
    print("[DEBUG] 期望 analysis:", json.dumps(inv["analysis"], ensure_ascii=False, indent=2)[:400])

# 5) 可观测性落盘核验
tmp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "no_key_fallback_out.json")
obs.log("validate", "校验执行", args={"scene": req.get("scene")},
        result=res)
ok = obs.save(tmp, res)
checks.append(("结构化结果可落盘", ok is True and os.path.exists(tmp)))
print("落盘文件：%s（存在=%s）" % (tmp, os.path.exists(tmp)))

print("\n=== 结果 ===")
print("通过 %d 项，失败 %d 项" % (sum(1 for c in checks if c[1]), sum(1 for c in checks if not c[1])))
if any(not c[1] for c in checks):
    sys.exit(1)
print("NO-KEY FALLBACK PASS")
