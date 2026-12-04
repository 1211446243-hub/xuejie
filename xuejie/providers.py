"""自备密钥可选的 OpenAI 兼容接口。以后增加服务商时改这一处。"""

from __future__ import annotations

PROVIDERS = [
    {
        "id": "deepseek",
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-chat",
    },
    {
        "id": "qwen",
        "label": "通义千问",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
    },
    {
        "id": "kimi",
        "label": "Kimi（Moonshot）",
        "base_url": "https://api.moonshot.cn/v1",
        "model": "moonshot-v1-8k",
    },
    {
        "id": "minimax",
        "label": "MiniMax",
        "base_url": "https://api.minimaxi.com/v1",
        "model": "MiniMax-M2",
    },
    {
        "id": "custom",
        "label": "自定义 OpenAI 兼容",
        "base_url": "",
        "model": "",
    },
]

PROVIDER_MAP = {item["id"]: item for item in PROVIDERS}
