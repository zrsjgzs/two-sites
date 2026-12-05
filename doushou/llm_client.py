"""M8 大模型客户端（智谱 GLM，OpenAI 兼容 /chat/completions）。

本文件只做「管道」：发送结构化 prompt，返回模型文本。
推理/裁量逻辑在 P5/P7 阶段于本客户端之上构建，不在本文件内。

依赖：仅标准库 + requests（沙箱已预装）。
"""
import requests

from llm_config import LLM_BASE_URL, LLM_API_KEY, DEFAULT_MODEL

TIMEOUT = 60


def chat(user_prompt, system_prompt=None, model=DEFAULT_MODEL,
         temperature=0.3, top_p=0.9, max_tokens=1024):
    """调用 GLM 聊天接口，返回 dict：{content, reasoning, model, error, raw}。"""
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": user_prompt})

    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "top_p": top_p,
        "max_tokens": max_tokens,
    }
    headers = {
        "Authorization": f"Bearer {LLM_API_KEY}",
        "Content-Type": "application/json",
    }
    try:
        resp = requests.post(
            f"{LLM_BASE_URL}/chat/completions",
            json=payload, headers=headers, timeout=TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
        msg = data["choices"][0]["message"]
        # 普通模型取 content；推理模型（glm-4.7-flash）可能 content 为空而 reasoning_content 有值
        content = (msg.get("content") or "").strip()
        reasoning = (msg.get("reasoning_content") or "").strip()
        return {
            "content": content,
            "reasoning": reasoning,
            "model": data.get("model"),
            "error": None,
            "raw": data,
        }
    except requests.RequestException as e:
        return {"content": "", "reasoning": "", "model": model, "error": str(e), "raw": None}


if __name__ == "__main__":
    r = chat("用一句话说明：什么是八字喜用神？",
             system_prompt="你是严谨简洁的术数择吉助手。")
    print("content:", r["content"])
    print("model  :", r["model"])
    print("error  :", r["error"])
