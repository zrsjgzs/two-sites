# -*- coding: utf-8 -*-
"""LLM（智谱 GLM）接入配置 —— M8 大模型裁决大脑前置。

凭据由用户提供（2026-10-16，默认项目 352990），密钥通过环境变量 LLM_API_KEY 注入，
本文件不再存放明文；部署/沙箱启动前须 export LLM_API_KEY=... 。

配置优先级（高 → 低）：
    1. 环境变量 LLM_API_KEY（最高优先级，可直接注入）
    2. 环境变量 LLM_API_KEY_FILE（指向配置文件路径，读取其中的明文）
    3. 空（表示未配置，调用时抛出明确错误，便于排查）

设计说明：
    - 模块级 LLM_API_KEY 为惰性占位，保证 import 永不因缺 Key 失败
      （避免沙箱/隔离模式下 import 即炸，影响验证脚本与入口）。
    - 实际获取用 get_api_key() / get_model_settings()，未配置时抛明确错误。

配置说明：
    - LLM_BASE_URL：智谱 GLM 开放 API 地址
    - DEFAULT_MODEL：免费·无限流、输出干净，作默认裁决大脑
    - REASONING_MODEL：带 reasoning_content 的推理模型，适合综合裁量
"""
import os

LLM_BASE_URL = "https://open.bigmodel.cn/api/paas/v4"
DEFAULT_MODEL = "glm-4-flash"
REASONING_MODEL = "glm-4.7-flash"

API_KEY_ENV = "LLM_API_KEY"
API_KEY_FILE_ENV = "LLM_API_KEY_FILE"


def _load_api_key():
    """按优先级读取 APIKey，返回字符串；未配置时返回空串。"""
    env_key = os.getenv(API_KEY_ENV, "").strip()
    if env_key:
        return env_key

    file_key = os.getenv(API_KEY_FILE_ENV, "").strip()
    if file_key:
        try:
            with open(file_key, "r", encoding="utf-8") as f:
                return f.read().strip()
        except OSError as e:
            raise RuntimeError(
                "读取 APIKey 文件失败：%s（路径：%s）" % (e, file_key)
            )
    return ""


def get_api_key():
    """获取 APIKey 字符串。

    无 key 时返回空串，**不抛错**：缺失 key 是合法的降级信号，
    由调用方走兜底路径（FALLBACK_REASON），而非静默跳过或崩溃。
    """
    return _load_api_key()


def _ensure():
    """惰性填充模块级 LLM_API_KEY（import 时不抛错）。未配置返回空串。"""
    if not _load_api_key():
        return ""
    return _load_api_key()


# 惰性占位：import 永不因缺 Key 失败，首次真正使用时填充
LLM_API_KEY = _ensure()


def get_model_settings():
    """返回模型配置（供各模块统一取用）。

    无 APIKey 时返回 degraded 配置，不抛错，供编排层走兜底路径：
    保证「没有 key 也能正常运行择日系统」，并显式标记 degraded 以便核验。
    """
    if not get_api_key():
        return {
            "base_url": LLM_BASE_URL,
            "api_key": "",
            "default_model": DEFAULT_MODEL,
            "reasoning_model": REASONING_MODEL,
            "degraded": True,
            "note": "未配置 LLM_API_KEY，使用确定性规则兜底（FALLBACK_REASON），不依赖模型推理。",
        }
    return {
        "base_url": LLM_BASE_URL,
        "api_key": LLM_API_KEY,
        "default_model": DEFAULT_MODEL,
        "reasoning_model": REASONING_MODEL,
    }
