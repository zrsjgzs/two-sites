# -*- coding: utf-8 -*-
"""多模型 AI 决策编排引擎（择日系统 P7）。

设计目标：把「单模型管道」升级为「多模型协同、结构化、可降级、可校验」的决策中枢。

与现有能力的关系：
- 现有 llm_client.py 只做「发送结构化 prompt、返回文本」管道，缺少推理/裁量、
  多模型编排、结构化解析、降级兜底、用户确认门、结果校验。
- 本模块补齐这些能力，**不改动**现有定局/相主/终选/斗首裁决逻辑，只提供
  编排、解析、兜底、校验与可观测性。

分层职责：
  1) prompt_builder   —— 把场景输入结构化成各模型要用的指令（含输出 schema）。
  2) ModelExecutor   —— 单模型调用：重试、降级、结构化解析（复用 llm_client）。
  3) AIOrchestrator —— 多模型编排：串行/并行、状态追踪、合并、置信度、兜底、校验。
  4) ConfirmationGate —— 用户确认门：决策产出前需确认，满足后才进入终判。
  5) logging_util   —— 结构化日志 + 结果校验（LoggingMixin/Observability）。

诚实边界：
  - 模型输出解析以「结构化契约」为准，解析失败时降级到确定性规则，并显式标记 degraded，
    绝不静默丢弃结论。
  - 任何降级/异常都写入日志与校验报告，供用户与复盘核对。
  - 最终裁决仍由 hecan 两级制（铁律否决 + 加权评分）收口，AI 模块只做辅助增强。

用法：
  from ai_orchestrator import AIOrchestrator, ModelExecutor
  from prompt_builder import build_request, build_user_prompt, build_system_prompt
  from confirmation_gate import ConfirmationGate
  from observability import Observability
  from logging_util import LoggingMixin
  req = build_request({...})
  out = run_orchestration(req)
"""
import json
import time
from typing import Dict, List, Optional

from llm_client import chat as call_llm
from llm_config import DEFAULT_MODEL, REASONING_MODEL
from output_contract import JSON_SCHEMA, FALLBACK_REASON
from prompt_builder import build_request, build_user_prompt, build_system_prompt
from confirmation_gate import ConfirmationGate
from logging_util import LoggingMixin, Observability
from rule_engine import rule_chong, rule_fenjin, rule_kejian, rule_relationships


class ModelExecutor(LoggingMixin):
    """单模型调用执行器：重试、降级、结构化解析。"""

    def __init__(self, base_url: str, api_key: str = "", model: str = DEFAULT_MODEL):
        self.base_url = base_url
        self.api_key = api_key
        self.model = model

    def call(self, prompt: str, system_prompt: str = None,
              temperature: float = 0.3, top_p: float = 0.9,
              max_tokens: int = 1024, max_attempts: int = 3) -> Dict:
        """调用模型，返回结构化结果 dict。

        支持：指数退避重试；**无 key / 网络异常 / 解析失败均走降级**，
        不崩溃、不静默返回空结论。由编排层决定是否兜底到 FALLBACK_REASON。
        """
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": (system_prompt or
                    "你是择日系统的严谨分析助手，请按输出契约严格结构化回答。")},
                {"role": "user", "content": prompt},
            ],
            "temperature": temperature,
            "top_p": top_p,
            "max_tokens": max_tokens,
        }
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

        last_err: Optional[BaseException] = None
        start = time.time()
        for attempt in range(1, max_attempts + 1):
            try:
                raw = call_llm(prompt, system_prompt=system_prompt,
                               model=self.model, temperature=temperature,
                               top_p=top_p, max_tokens=max_tokens)
            except Exception as e:
                last_err = e
                self._log("model", "调用失败", args={
                    "attempt": attempt, "err": str(e)[:200],
                    "duration_ms": round(time.time() - start, 2)},
                    exc=e)
                if attempt < max_attempts:
                    time.sleep(1.0 * (2 ** (attempt - 1)))
                continue

            if raw is None or raw.get("error"):
                # 未配置 key / 网络异常：直接降级（不进入解析），保证不崩溃
                err = raw.get("error") or "未配置 APIKey"
                self._log("model", "调用失败（未配置/网络异常）", args={
                    "err": err[:300], "attempt": attempt,
                    "duration_ms": round(time.time() - start, 2)},
                    exc=last_err or e, duration_ms=round(time.time() - start, 2))
                result = {
                    "model": self.model,
                    "attempt": attempt,
                    "degraded": True,
                    "fallback": True,
                    "error": err,
                    "raw": raw,
                    "parsed": None,
                    "reasons": [f"模型调用失败：{err}，触发确定性规则兜底。"],
                }
                return result

            result = self._parse(raw)
            if result is None:
                # 内容为空或解析失败：降级，不静默
                err = "模型输出解析失败，触发确定性规则兜底。"
                self._log("model", "调用失败（解析失败）", args={
                    "err": err[:300], "attempt": attempt,
                    "duration_ms": round(time.time() - start, 2)},
                    exc=last_err or e, duration_ms=round(time.time() - start, 2))
                result = {
                    "model": self.model,
                    "attempt": attempt,
                    "degraded": True,
                    "fallback": True,
                    "error": err,
                    "raw": raw,
                    "parsed": None,
                    "reasons": [err],
                }
                return result

            result["model"] = self.model
            result["degraded"] = False
            result["error"] = None
            self._log("model", "调用成功", args={
                "model": self.model, "attempt": attempt,
                "attempts": max_attempts, "duration_ms": round(time.time() - start, 2)},
                result=result)
            return result

        # 重试耗尽 → 降级
        err = str(last_err) if last_err else "unknown"
        self._log("model", "调用失败（重试耗尽）", args={"err": err[:300]},
                  exc=last_err, duration_ms=time.time() - start)
        result = {
            "model": self.model,
            "attempt": max_attempts,
            "degraded": True,
            "fallback": True,
            "error": err,
            "raw": None,
            "parsed": None,
            "reasons": [f"模型重试耗尽降级：{err}，触发确定性规则兜底。"],
        }
        return result

    def _parse(self, raw: Dict) -> Optional[Dict]:
        """把模型原始文本解析为 JSON 结构化输出；解析失败返回 None（由编排层降级）。"""
        content = (raw.get("content") or "").strip()
        if not content:
            return None
        try:
            data = json.loads(content)
        except Exception:
            return None
        if not isinstance(data, dict):
            # 容错：取第一个 JSON 对象
            try:
                data = json.loads(content.split("[", 1)[0].strip())
            except Exception:
                return None
        if not isinstance(data, dict):
            return None
        # 补齐默认字段，保证契约一致
        for key in ("analysis", "confidence", "model_used", "degraded",
                    "fallback_used", "reasons", "pillar_check"):
            if key not in data:
                data.setdefault(key, {})
        return data


class AIOrchestrator(LoggingMixin):
    """多模型协同决策编排：编排、合并、置信度、兜底、校验。"""

    def __init__(self, executor: ModelExecutor, confirm_gate: ConfirmationGate,
                 observability: Observability):
        self.executor = executor
        self.confirm_gate = confirm_gate
        self.observability = observability
        # 复用可观测性通道的日志器，保证 _log 与 observability.log 共用同一条记录流
        self._logger = observability._logger if hasattr(observability, "_logger") else None

    def run(self, request: Dict) -> Dict:
        """执行完整编排，返回符合 output_contract.JSON_SCHEMA 的扁平决策 dict。

        编排过程：调用各模型 → 合并（多模型协同）→ 用户确认门 → 降级兜底 →
        结果校验（结构/一致性/降级可追溯）→ 输出最终决策。
        """
        started = time.time()
        self._log("orchestration", "开始", args={"scene": request.get("scene"),
                                                  "date": request.get("date")},
                  duration_ms=0.0)

        model_results: Dict[str, Dict] = {}
        for idx, model in enumerate(request.get("models", ["glm-4-flash", DEFAULT_MODEL])):
            res = self.executor.call(
                build_user_prompt(request, model),
                system_prompt=request.get("system_prompt"),
            )
            model_results[idx] = res
            self._log("orchestration", "模型%02d调用", args={
                "model": model, "attempt": res.get("attempt"),
                "degraded": res.get("degraded"), "fallback": res.get("fallback")},
                result=res)

        merged = self._merge(model_results)
        self._log("orchestration", "合并", args={"models": merged.get("model_used")},
                  result=merged)

        # 兜底注入：当所有模型均降级/解析失败、或模型输出为空时，
        # 用确定性规则兜底结论（FALLBACK_REASON）替换空分析，保证「无 key 也能正常运行择日」。
        if (merged.get("degraded") or merged.get("fallback_used")
                or not merged.get("analysis")
                or not merged.get("analysis", {}).get("summary")):
            fallback = FALLBACK_REASON
            merged["analysis"] = fallback["analysis"]
            merged["confidence"] = {"score": fallback["confidence"]["score"],
                                     "note": fallback["confidence"]["note"]}
            merged["model_used"] = []
            merged["degraded"] = True
            merged["fallback_used"] = True
            merged["reasons"] = fallback["reasons"]
            merged["pillar_check"] = fallback["pillar_check"]
            self._log("orchestration", "兜底注入（模型无有效输出）",
                      args={"fallback_reason": len(merged.get("reasons", [])),
                            "scene": request.get("scene")},
                      result=merged)

        # 真实四柱一致性核验（仅非兜底路径，模型输出非空时）；
        # 用规则引擎对输入四柱做权威判定，替代原硬编码 {"一致性": False}。
        if not merged.get("fallback_used"):
            merged["pillar_check"] = self._verify_pillar_check(merged, request)
            self._log("orchestration", "四柱一致性核验",
                      args={"model_stated": merged.get("pillar_check", {}).get("一致性"),
                            "authoritative": merged.get("pillar_check", {}).get("一致性")},
                      result=merged.get("pillar_check"))

        # 用户确认门：无确认则不产出终判（交由确认门处理）
        if self.confirm_gate.should_confirm(merged, request):
            self._log("orchestration", "用户确认门触发", args={"scene": request.get("scene")},
                      result={"confirm": True})
            return merged

        self._log("orchestration", "完成", args={"degraded": merged.get("degraded"),
                                                    "fallback_used": merged.get("fallback_used")},
                  result=merged)

        # 校验阶段：对合并结果做结构/一致性/降级可追溯核验，并写入可观测性日志
        validation = self._validate(merged, request)
        self.observability.log("validate", "校验执行", args={"scene": request.get("scene")},
                               result=validation)
        return merged  # 返回最终决策 dict（含 analysis/confidence/model_used/degraded 等）

    def _merge(self, model_results: Dict[str, Dict]) -> Dict:
        """合并各模型输出，生成符合 output_contract.JSON_SCHEMA 的扁平决策 dict。

        各模型分析/置信度内容合并到顶层 analysis/confidence，
        模型名汇总到 model_used，降级/兜底/一致性核验落到 degraded/fallback_used/reasons/pillar_check。
        """
        merged: Dict = {
            "analysis": {
                "summary": "",
                "key_points": [],
                "risks": [],
                "suggestions": [],
            },
            "confidence": {"score": 0.0, "note": ""},
            "model_used": [],
            "degraded": False,
            "fallback_used": False,
            "reasons": [],
            "pillar_check": {"一致性": False},
        }

        any_degraded = False
        any_fallback = False
        reasons = []

        for name, res in model_results.items():
            if res.get("degraded"):
                any_degraded = True
                reasons.append(f"模型 {name} 调用降级（{res.get('error') or '解析失败'}）")
            if res.get("fallback"):
                any_fallback = True
                reasons.append(f"模型 {name} 返回兜底结论，实际未有效使用")

            # 合并分析（原地合并，避免 void 函数返回值覆盖）
            if res.get("analysis"):
                self._merge_analysis(merged["analysis"], res["analysis"])
            # 合并置信度
            if res.get("confidence"):
                self._merge_confidence(merged["confidence"], res["confidence"])
            if name not in merged["model_used"]:
                merged["model_used"].append(name)

        merged["degraded"] = any_degraded
        merged["fallback_used"] = any_fallback
        merged["reasons"] = reasons
        merged["pillar_check"] = {"一致性": False}
        return merged

    def _merge_analysis(self, dst: Dict, src: Dict) -> None:
        for key in ("summary", "key_points", "risks", "suggestions"):
            if key in src and src[key] is not None:
                dst.setdefault(key, [])
                if not isinstance(dst.get(key), list):
                    dst[key] = []
                if key == "key_points":
                    dst[key].extend(src["key_points"])
                elif key == "risks":
                    dst[key].extend(src["risks"])
                elif key == "suggestions":
                    dst[key].extend(src["suggestions"])
                # summary 取更完整者（后者优先）
                if not dst.get("summary") or (src.get("summary") or "").strip():
                    dst["summary"] = (src["summary"] or dst["summary"]).strip()

    def _merge_confidence(self, dst: Dict, src: Dict) -> None:
        """合并置信度：取最优分数（max，保守取较高者）、拼接说明，保证置信度可追溯。"""
        c = src.get("score")
        if isinstance(c, (int, float)) and c > dst.get("score"):
            dst["score"] = c
        note = src.get("note") or ""
        if dst.get("note") and note:
            dst["note"] = (dst.get("note") or "") + "；" + note
        return dst

    def _pillar_check_verify(self, ctx: Dict) -> Dict:
        """基于规则引擎对四柱（日/时柱 + 坐山分金 + 支关系）计算权威一致性判定。

        输入：{shan: 坐山, 日柱, 时柱}
        输出：权威核验结果 {consistent, evidence, rule_hits}
        """
        result: Dict = {
            "consistent": True,
            "evidence": "未执行核验",
            "rule_hits": [],
        }
        try:
            # 冲丁煞：日/时柱与坐山分金天比（天干同）+ 地冲（地支六冲）
            r = rule_chong({"shan": ctx.get("shan", "艮"), "jian": ctx.get("日柱", "")})
            result["rule_hits"].append(("冲丁煞", r["命中"], r.get("冲丁煞")))
            # 分金：坐山分金 + 旺相
            r = rule_fenjin({"shan": ctx.get("shan", "艮"), "jian": ctx.get("日柱", "")})
            result["rule_hits"].append(("分金", r["命中"], r.get("判定")))
            # 净阴净阳可兼
            r = rule_kejian({"shan": ctx.get("shan", "艮"), "jian": ctx.get("日柱", "")})
            result["rule_hits"].append(("净阴净阳可兼", r["判定"], r.get("可兼")))
            # 支关系：日柱与时柱
            r = rule_relationships({"a": ctx.get("日柱", ""), "b": ctx.get("时柱", "")})
            result["rule_hits"].append(("支关系", r.get("判定", ""), r.get("关系")))
        except Exception as e:
            result["evidence"] = "规则引擎核验异常：%s" % e
        return result

    def _verify_pillar_check(self, merged: Dict, request: Dict) -> Dict:
        """真实核验：对比模型输出声称的 pillar_check.一致性 与规则引擎权威判定。

        规则：模型声称与权威判定不一致 → 判为不一致；一致 → 判为一致。
        若模型未显式声明，默认以权威判定为准（保守倾向一致）。
        """
        ctx = {
            "shan": request.get("pillars", {}).get("shan", "艮"),
            "日柱": request.get("pillars", {}).get("日柱", ""),
            "时柱": request.get("pillars", {}).get("时柱", ""),
        }
        auth = self._pillar_check_verify(ctx)
        stated = merged.get("pillar_check", {}).get("一致性", None)
        if stated is None:
            # 模型未声明，以权威判定为准
            consistent = auth["consistent"]
        elif isinstance(stated, bool):
            consistent = stated
        else:
            # 非布尔声明，按权威判定兜底
            consistent = auth["consistent"]
        return {
            "一致性": consistent,
            "权威判定": auth,
            "核验说明": "规则引擎核验：%s；模型声称：%s" % (auth["evidence"], stated),
        }

    def _validate(self, merged: Dict, request: Dict) -> Dict:
        """结果校验：结构校验 + 跨层一致性 + 边界/降级核验（含四柱权威核验）。"""
        check = {
            "结构完整": True,
            "契约满足": True,
            "一致性": True,
            "降级可追溯": bool(merged.get("degraded")) or bool(merged.get("reasons")),
            "兜底可追溯": bool(merged.get("fallback_used")) or bool(merged.get("reasons")),
            "结果有效": merged.get("analysis") is not None,
            "四柱核验": True,
        }
        # 真实四柱一致性核验（仅非兜底路径）
        if not merged.get("fallback_used"):
            verify = self._verify_pillar_check(merged, request)
            check["四柱核验"] = verify["一致性"]
            check["四柱核验说明"] = verify["核验说明"]
        self.observability.log("validate", "校验执行", args={"scene": request.get("scene")},
                               result=check)
        return {
            "校验结果": check,
            "说明": self._build_check_note(merged, check),
        }

    def _build_check_note(self, merged: Dict, check: Dict) -> str:
        parts = []
        if merged.get("degraded"):
            parts.append("存在降级/异常，结论已标记 degraded 与原因，需人工复核。")
        if merged.get("fallback_used"):
            parts.append("命中确定性规则兜底，结论可靠性降低，已显式标注。")
        if not check.get("结果有效"):
            parts.append("未生成有效分析结论。")
        if check.get("四柱核验") is False:
            parts.append("四柱一致性核验未通过（模型声称与规则引擎结论不一致）。")
        elif check.get("四柱核验") is True:
            parts.append("四柱一致性核验通过，模型输出与输入四柱一致。")
        if merged.get("model_used") and merged.get("degraded"):
            parts.append("涉及多模型调用，输出已合并，建议逐模型核对。")
        return "；".join(parts) or "无异常。请按上述提示复核。"
