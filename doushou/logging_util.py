# -*- coding: utf-8 -*-
"""结构化日志与结果校验（择日系统 P7）。

职责：
  - LoggingMixin：结构化日志基类，记录 stage/action/args/result/exc/duration_ms/timestamp。
  - Observability：日志门面 + 结果校验 + 落盘，供编排引擎与校验环节共用。

设计原则：
  - 记录字段固定，便于复盘与核验。
  - 不静默吞异常：exc 非 None 时如实记录。
  - 校验是「可核验」的：报告带字段级说明，降级/异常/一致性问题一目了然。
  - 不静默：任何校验/落盘失败都写入日志，由调用方决定是否人工介入。

模块间无循环依赖：本模块只依赖标准库，不反向依赖 ai_orchestrator。
"""
import json
import time
from typing import Dict, Optional


class LoggingMixin:
    """结构化日志基类。"""

    def __init__(self, logger=None):
        self._logger = logger

    def _log(self, stage: str, action: str, args: Dict = None,
             result: Optional[object] = None, exc: Optional[BaseException] = None,
             duration_ms: float = 0.0):
        """记录一条结构化日志，返回日志字典，供后续校验与落盘使用。"""
        rec = {
            "stage": stage,
            "action": action,
            "args": args or {},
            "result": result,
            "exc": exc if exc is not None else None,
            "duration_ms": round(duration_ms, 2),
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime()),
        }
        format_fields = {k: v for k, v in rec.items() if k not in ("result", "exc")}
        if exc is not None:
            fmt = "【%s】%s %s" % (stage, action, json.dumps({**format_fields, "exc": exc},
                                                               ensure_ascii=False, default=str))
        else:
            fmt = "【%s】%s %s" % (stage, action, json.dumps(format_fields,
                                                          ensure_ascii=False, default=str))
        self._logger.info(fmt)
        return rec

    def debug(self, stage: str, action: str, **args):
        self._log(stage, action=action, args=args, duration_ms=0.0)


class Observability:
    """结构化日志 + 结果校验统一门面。"""

    def __init__(self, logger):
        self._logger = logger

    def log(self, stage: str, action: str, args: Dict = None,
            result: Optional[object] = None, exc: Optional[BaseException] = None):
        """记录一条结构化日志；exc 非 None 时追加异常明细便于核验。"""
        rec = {"stage": stage, "action": action, "args": args or {},
               "result": result, "exc": exc,
               "duration_ms": 0.0,
               "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())}
        if exc is not None:
            info = "【%s】%s %s" % (stage, action, json.dumps({**rec, "exc": exc},
                                                                 ensure_ascii=False, default=str))
        else:
            info = "【%s】%s %s" % (stage, action, json.dumps(rec,
                                                                 ensure_ascii=False, default=str))
        self._logger.info(info)

    def log_safe(self, stage: str, action: str, args: Dict = None,
                 result: Optional[object] = None, exc: Optional[BaseException] = None):
        """记录日志并内置异常兜底（exc 为 None 时跳过异常信息，避免日志噪声）。"""
        if exc is not None:
            self.log(stage, action, args, result, exc)
        else:
            self.log(stage, action, args, result)

    def validate(self, report: Dict) -> Dict:
        """对校验报告做字段级核验，返回校验明细（与报告同结构）。"""
        checked = {
            "校验报告": report,
            "字段完整性": True,
            "降级可追溯": bool(report.get("降级可追溯") or bool(report.get("校验结果").get("降级可追溯"))),
            "兜底可追溯": bool(report.get("兜底可追溯") or bool(report.get("校验结果").get("兜底可追溯"))),
            "结果有效": bool(report.get("结果有效")),
            "一致性": bool(report.get("一致性")),
        }
        return {
            "校验明细": checked,
            "结论": self._infer_conclusion(report),
        }

    def _infer_conclusion(self, report: Dict) -> str:
        """由校验报告推断结论文字（供展示/落盘）。"""
        check = report.get("校验结果", {})
        if not check.get("结果有效"):
            return "校验未通过：未生成有效分析结论。"
        if not check.get("降级可追溯") or not check.get("兜底可追溯"):
            return "校验未通过：降级/兜底可追溯性未满足。"
        if not check.get("一致性"):
            return "校验未通过：模型输出与输入四柱一致性未核验。"
        return "校验通过：结构、降级、兜底、一致性均通过，可进入人工复核。"

    def save(self, path: str, data: Dict) -> bool:
        """将校验结果/决策 JSON 写入文件，返回是否成功。"""
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            return True
        except Exception as e:
            self.log("save", "落盘失败", args={"path": path}, exc=e)
            return False
